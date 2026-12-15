
import argparse
import csv
import json
import subprocess
import sys
import tempfile

from pathlib import Path
from statistics import mean, stdev
from time import perf_counter


# Добавляем корневой каталог проекта в путь импорта.
ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from orchestrator.collector import collect_tests, run_tests
from orchestrator.scheduler import TestScheduler
from orchestrator.metrics import MetricsCalculator


TEST_PATH = "tests/demo/test_application.py"
JOB_COUNT = 3
REPETITIONS = 3

OUTPUT_DIR = ROOT_DIR / "experiments" / "benchmark_results"


def write_json(path, data):
    """Сохраняет структурированные данные в JSON."""
    with path.open("w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=4,
        )


def validate_results(node_ids, results):
    """Проверяет полноту и успешность выполнения тестов."""
    actual_ids = [
        result["node_id"]
        for result in results
    ]

    if sorted(actual_ids) != sorted(node_ids):
        raise RuntimeError(
            "Получен неполный или дублирующийся набор тестов"
        )

    if any(
        result["status"] != "passed"
        for result in results
    ):
        raise RuntimeError(
            "Эксперимент требует только успешных стабильных тестов"
        )


def worker(input_path, output_path):
    """Выполняет назначенную группу в отдельном процессе."""

    with Path(input_path).open(
        "r", encoding="utf-8"
    ) as file:
        job = json.load(file)

    started = perf_counter()

    results = run_tests(job["tests"])

    duration = perf_counter() - started

    validate_results(job["tests"], results)

    # Сохраняем фактическую длительность группы.
    report = {
        "job_number": job["job_number"],
        "job_type": "regular",
        "test_count": len(job["tests"]),
        "estimated_duration": job["estimated_duration"],
        "duration": duration,
        "results": results,
    }

    write_json(Path(output_path), report)


def run_parallel(jobs):
    """Одновременно запускает независимые процессы Python."""

    with tempfile.TemporaryDirectory() as directory:
        directory = Path(directory)

        prepared_jobs = []

        # Подготавливаем входные файлы до начала измерения.
        for job in jobs:
            if not job["tests"]:
                continue

            number = job["job_number"]

            input_path = directory / f"input_{number}.json"
            output_path = directory / f"output_{number}.json"
            log_path = directory / f"job_{number}.log"

            write_json(input_path, job)

            prepared_jobs.append({
                "input": input_path,
                "output": output_path,
                "log": log_path,
            })

        processes = []
        started = perf_counter()

        try:
            # Сначала запускаем все процессы.
            for item in prepared_jobs:
                with item["log"].open(
                    "w", encoding="utf-8"
                ) as log_file:
                    process = subprocess.Popen(
                        [
                            sys.executable,
                            str(Path(__file__).resolve()),
                            "--worker",
                            str(item["input"]),
                            str(item["output"]),
                        ],
                        cwd=ROOT_DIR,
                        stdout=log_file,
                        stderr=subprocess.STDOUT,
                    )

                processes.append((process, item))

            # Ожидаем завершения уже запущенных процессов.
            for process, item in processes:
                process.wait(timeout=300)

                if process.returncode != 0:
                    log = item["log"].read_text(
                        encoding="utf-8",
                        errors="replace",
                    )

                    raise RuntimeError(
                        f"Ошибка выполнения группы:\n{log}"
                    )

            wall_duration = perf_counter() - started

            reports = []

            # Собираем результаты после завершения всех групп.
            for _, item in processes:
                with item["output"].open(
                    "r", encoding="utf-8"
                ) as file:
                    reports.append(json.load(file))

            return reports, wall_duration

        finally:
            # При ошибке не оставляем фоновые процессы.
            for process, _ in processes:
                if process.poll() is None:
                    process.kill()
                    process.wait()


def run_experiment(
    algorithm,
    repetition,
    jobs,
    node_ids,
    sequential_duration,
    calculator,
):
    """Выполняет один сравнительный прогон."""

    print(
        f"\n{algorithm}: повторение "
        f"{repetition}/{REPETITIONS}",
        flush=True,
    )

    reports, wall_duration = run_parallel(jobs)

    results = [
        result
        for report in reports
        for result in report["results"]
    ]

    validate_results(node_ids, results)

    # Используем существующий модуль расчёта метрик.
    metrics = calculator.calculate_execution_metrics(
        results,
        reports,
    )

    durations = [
        report["duration"]
        for report in reports
    ]

    estimated_duration = max(
        job["estimated_duration"]
        for job in jobs
    )

    parallel_duration = metrics["parallel_duration"]

    row = {
        "algorithm": algorithm,
        "repetition": repetition,
        "job_count": len(reports),
        "total_tests": metrics["total_tests"],
        "passed": metrics["passed"],
        "failed": metrics["failed"],
        "estimated_duration": estimated_duration,
        "parallel_duration": parallel_duration,
        "wall_duration": wall_duration,
        "total_job_duration": metrics["total_job_duration"],
        "test_duration": metrics["test_duration"],
        "imbalance": calculator.calculate_imbalance(
            durations
        ),
        "speedup": calculator.calculate_speedup(
            sequential_duration,
            wall_duration,
        ),
    }

    for report in reports:
        print(
            f"  Job {report['job_number']}: "
            f"{report['test_count']} тестов | "
            f"прогноз {report['estimated_duration']:.3f} с | "
            f"факт {report['duration']:.3f} с"
        )

    print(
        f"  Самая долгая группа: {parallel_duration:.3f} с"
    )

    print(
        f"  Полное время: {wall_duration:.3f} с"
    )

    print(
        f"  Дисбаланс: {row['imbalance']:.2f}%"
    )

    return row, reports


def summarize(rows, calculator):
    """Рассчитывает средние показатели алгоритмов."""

    summary = {}

    for algorithm in ("LPT", "Round Robin"):
        selected = [
            row for row in rows
            if row["algorithm"] == algorithm
        ]

        summary[algorithm] = {
            "repetitions": len(selected),
        }

        # Усредняем показатели всех повторений.
        for field in (
            "estimated_duration",
            "parallel_duration",
            "wall_duration",
            "total_job_duration",
            "test_duration",
            "imbalance",
            "speedup",
        ):
            summary[algorithm][field] = mean(
                row[field] for row in selected
            )

        durations = [
            row["parallel_duration"]
            for row in selected
        ]

        summary[algorithm]["duration_stdev"] = (
            stdev(durations)
            if len(durations) > 1
            else 0.0
        )

    lpt = summary["LPT"]
    rr = summary["Round Robin"]

    # Отдельно сравниваем прогнозы и реальные измерения.
    summary["comparison"] = {
        "estimated_improvement":
            calculator.calculate_improvement(
                rr["estimated_duration"],
                lpt["estimated_duration"],
            ),
        "actual_improvement":
            calculator.calculate_improvement(
                rr["parallel_duration"],
                lpt["parallel_duration"],
            ),
        "wall_time_improvement":
            calculator.calculate_improvement(
                rr["wall_duration"],
                lpt["wall_duration"],
            ),
    }

    return summary


def save_csv(path, rows):
    """Сохраняет таблицу для дальнейшего анализа."""

    with path.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0]),
        )

        writer.writeheader()
        writer.writerows(rows)


def main():
    """Проводит полный сравнительный эксперимент."""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    scheduler = TestScheduler(job_count=JOB_COUNT)
    calculator = MetricsCalculator()

    print("=" * 60)
    print("СРАВНИТЕЛЬНЫЙ ЭКСПЕРИМЕНТ LPT / ROUND ROBIN")
    print("=" * 60)

    node_ids = collect_tests(TEST_PATH)

    if len(node_ids) != 30:
        raise RuntimeError(
            f"Ожидалось 30 тестов, получено {len(node_ids)}"
        )

    print(f"\nОбнаружено стабильных тестов: {len(node_ids)}")
    print(f"Количество групп: {JOB_COUNT}")
    print(f"Повторений каждого алгоритма: {REPETITIONS}")

    # Выполняем предварительный последовательный прогон.
    print("\nПредварительный последовательный прогон...")

    sequential_job = {
        "job_number": 1,
        "tests": node_ids,
        "estimated_duration": 0.0,
    }

    baseline_reports, sequential_duration = run_parallel(
        [sequential_job]
    )

    baseline_results = baseline_reports[0]["results"]

    validate_results(node_ids, baseline_results)

    print(
        f"Последовательное выполнение: "
        f"{sequential_duration:.3f} с"
    )

    # Формируем единую неизменяемую историю для сравнения.
    history = [
        {
            **result,
            "run_id": 1,
        }
        for result in baseline_results
    ]

    plan = scheduler.create_plan(
        node_ids=node_ids,
        history=history,
        flaky_tests=set(),
    )

    plan_metrics = calculator.calculate_plan_metrics(plan)

    print("\nПРОГНОЗИРУЕМЫЕ ПОКАЗАТЕЛИ")

    print(
        f"LPT: {plan_metrics['lpt_duration']:.3f} с"
    )

    print(
        f"Round Robin: "
        f"{plan_metrics['round_robin_duration']:.3f} с"
    )

    print(
        f"Преимущество LPT: "
        f"{plan_metrics['lpt_improvement']:.2f}%"
    )

    write_json(OUTPUT_DIR / "baseline.json", {
        "sequential_duration": sequential_duration,
        "history": history,
        "plan": plan,
        "plan_metrics": plan_metrics,
    })

    algorithms = {
        "LPT": plan["jobs"],
        "Round Robin": plan["round_robin_jobs"],
    }

    rows = []
    details = []

    for repetition in range(1, REPETITIONS + 1):

        # Чередуем порядок для уменьшения влияния прогрева.
        order = (
            ["LPT", "Round Robin"]
            if repetition % 2 == 1
            else ["Round Robin", "LPT"]
        )

        for algorithm in order:
            row, reports = run_experiment(
                algorithm=algorithm,
                repetition=repetition,
                jobs=algorithms[algorithm],
                node_ids=node_ids,
                sequential_duration=sequential_duration,
                calculator=calculator,
            )

            rows.append(row)

            details.append({
                **row,
                "jobs": reports,
            })

            # Сохраняем результаты после каждого прогона.
            save_csv(
                OUTPUT_DIR / "runs.csv",
                rows,
            )

            write_json(
                OUTPUT_DIR / "details.json",
                details,
            )

    summary = summarize(rows, calculator)

    summary["sequential_duration"] = sequential_duration
    summary["job_count"] = JOB_COUNT
    summary["test_count"] = len(node_ids)

    write_json(
        OUTPUT_DIR / "summary.json",
        summary,
    )

    summary_rows = [
        {
            "algorithm": algorithm,
            **summary[algorithm],
        }
        for algorithm in ("LPT", "Round Robin")
    ]

    save_csv(
        OUTPUT_DIR / "summary.csv",
        summary_rows,
    )

    print("\n" + "=" * 60)
    print("ИТОГИ СРАВНИТЕЛЬНОГО ЭКСПЕРИМЕНТА")
    print("=" * 60)

    for algorithm in ("LPT", "Round Robin"):
        data = summary[algorithm]

        print(f"\n{algorithm}")

        print(
            f"  Среднее время самой долгой группы: "
            f"{data['parallel_duration']:.3f} с"
        )

        print(
            f"  Среднее полное время: "
            f"{data['wall_duration']:.3f} с"
        )

        print(
            f"  Стандартное отклонение: "
            f"{data['duration_stdev']:.3f} с"
        )

        print(
            f"  Средний дисбаланс: "
            f"{data['imbalance']:.2f}%"
        )

        print(
            f"  Среднее ускорение: "
            f"{data['speedup']:.3f}x"
        )

    comparison = summary["comparison"]

    print("\nПРЕИМУЩЕСТВО LPT")

    print(
        f"  Прогнозируемое: "
        f"{comparison['estimated_improvement']:.2f}%"
    )

    print(
        f"  По времени самой долгой группы: "
        f"{comparison['actual_improvement']:.2f}%"
    )

    print(
        f"  По полному времени: "
        f"{comparison['wall_time_improvement']:.2f}%"
    )

    print(f"\nРезультаты сохранены: {OUTPUT_DIR}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--worker",
        nargs=2,
        metavar=("INPUT", "OUTPUT"),
    )

    args = parser.parse_args()

    if args.worker:
        worker(*args.worker)
    else:
        main()
