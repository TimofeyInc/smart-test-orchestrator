
import argparse
import json
import os
import sys
import time
import traceback

from datetime import datetime, timezone
from pathlib import Path

from orchestrator.collector import (
    collect_tests,
    run_tests,
    retry_failed_tests,
)
from orchestrator.database import Database
from orchestrator.flaky import FlakyDetector
from orchestrator.scheduler import TestScheduler
from orchestrator.metrics import MetricsCalculator
from orchestrator.reporter import TestReporter


WORK_DIR = Path("reports/ci")
PLAN_PATH = WORK_DIR / "plan.json"
RESULTS_DIR = WORK_DIR / "results"
SUMMARY_PATH = WORK_DIR / "summary.json"
DB_PATH = "data/ci_history.db"


def write_json(path: Path, data: dict) -> None:
    """Сохраняет структурированные данные в JSON."""

    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=4,
        )


def read_json(path: Path) -> dict:
    """Загружает данные из JSON."""

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def prepare(args) -> int:
    """Подготавливает план параллельного тестирования."""

    started_at = datetime.now(timezone.utc).isoformat()

    database = Database(DB_PATH)
    detector = FlakyDetector()
    scheduler = TestScheduler(job_count=args.jobs)
    calculator = MetricsCalculator()

    history = database.get_history()
    attempts = database.get_attempts()

    known_flaky = detector.detect(history, attempts)

    # Поддерживаем одну или несколько областей тестирования.
    test_paths = args.test_path or ["tests/demo"]
    tests = []

    for test_path in test_paths:
        tests.extend(collect_tests(test_path))

    # Исключаем дублирование при пересечении каталогов.
    tests = list(dict.fromkeys(tests))

    if not tests:
        raise RuntimeError("Тесты не обнаружены")

    # Учитываем только flaky-тесты выбранной области.
    known_flaky = set(known_flaky) & set(tests)

    plan = scheduler.create_plan(
        node_ids=tests,
        history=history,
        flaky_tests=known_flaky,
    )

    plan_metrics = calculator.calculate_plan_metrics(plan)

    execution_jobs = []

    # Формируем список непустых обычных групп.
    for job in plan["jobs"]:
        if job["tests"]:
            execution_jobs.append({
                **job,
                "job_type": "regular",
            })

    # Добавляем карантинную группу при необходимости.
    if plan["flaky_job"]["tests"]:
        execution_jobs.append({
            **plan["flaky_job"],
            "job_type": "flaky",
        })

    plan_data = {
        "started_at": started_at,
        "commit_sha": os.getenv("GITHUB_SHA"),
        "workflow_run_id": os.getenv("GITHUB_RUN_ID"),
        "workflow_attempt": os.getenv("GITHUB_RUN_ATTEMPT"),
        "job_count": args.jobs,
        "tests": tests,
        "known_flaky": sorted(known_flaky),
        "jobs": execution_jobs,
        "plan_metrics": plan_metrics,
        "round_robin_jobs": plan["round_robin_jobs"],
        "estimates": plan["estimates"],
    }

    # Удаляем устаревшие локальные отчёты групп.
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    for path in RESULTS_DIR.glob("job_*.json"):
        path.unlink()

    SUMMARY_PATH.unlink(missing_ok=True)

    write_json(PLAN_PATH, plan_data)

    # Формируем динамическую матрицу GitHub Actions.
    matrix = {
        "include": [
            {
                "job_number": job["job_number"],
                "job_type": job["job_type"],
            }
            for job in execution_jobs
        ]
    }

    github_output = os.getenv("GITHUB_OUTPUT")

    if github_output:
        with open(
            github_output,
            "a",
            encoding="utf-8",
        ) as file:
            file.write(
                f"matrix={json.dumps(matrix)}\n"
            )

    print("\nПЛАН ТЕСТИРОВАНИЯ")
    print(f"Всего тестов: {len(tests)}")
    print(f"Известных flaky: {len(known_flaky)}")

    for job in execution_jobs:
        print(
            f"Job {job['job_number']} | "
            f"Тип: {job['job_type']} | "
            f"Тестов: {len(job['tests'])} | "
            f"Прогноз: "
            f"{job['estimated_duration']:.3f} сек."
        )

    print(
        f"\nПрогноз LPT: "
        f"{plan_metrics['lpt_duration']:.3f} сек."
    )

    print(
        f"Прогноз Round Robin: "
        f"{plan_metrics['round_robin_duration']:.3f} сек."
    )

    print(
        f"Прогнозируемое ускорение: "
        f"{plan_metrics['estimated_speedup']:.2f}x"
    )

    print(f"\nПлан сохранён: {PLAN_PATH}")

    return 0


def execute(args) -> int:
    """Выполняет одну назначенную группу тестов."""

    plan = read_json(PLAN_PATH)

    job = next(
        (
            item for item in plan["jobs"]
            if item["job_number"] == args.job
        ),
        None,
    )

    if job is None:
        raise ValueError(
            f"Группа {args.job} отсутствует в плане"
        )

    print(f"\nВыполнение Job {args.job}")
    print(f"Тип группы: {job['job_type']}")
    print(f"Количество тестов: {len(job['tests'])}")

    start_time = time.perf_counter()

    results = run_tests(job["tests"])

    # Известные flaky не проходят диагностические повторы.
    results = retry_failed_tests(
        results=results,
        known_flaky=set(plan["known_flaky"]),
        max_retries=2,
    )

    duration = time.perf_counter() - start_time

    for result in results:
        result["job_number"] = args.job

    report = {
        "started_at": plan["started_at"],
        "workflow_run_id": plan["workflow_run_id"],
        "workflow_attempt": plan["workflow_attempt"],
        "job_number": args.job,
        "job_type": job["job_type"],
        "test_count": len(results),
        "estimated_duration": job["estimated_duration"],
        "duration": duration,
        "results": results,
    }

    report_path = RESULTS_DIR / f"job_{args.job}.json"

    write_json(report_path, report)

    print(f"\nГруппа завершена за {duration:.3f} сек.")
    print(f"Отчёт сохранён: {report_path}")

    # Падения тестов оцениваются в finalize.
    # Ошибки самого оркестратора обрабатываются отдельно.
    return 0


def finalize(args) -> int:
    """Объединяет результаты и сохраняет историю."""

    plan = read_json(PLAN_PATH)

    database = Database(DB_PATH)
    detector = FlakyDetector()
    calculator = MetricsCalculator()
    reporter = TestReporter()

    all_results = []
    job_statistics = []

    expected_files = {
        f"job_{job['job_number']}.json"
        for job in plan["jobs"]
    }

    actual_files = {
        path.name
        for path in RESULTS_DIR.glob("job_*.json")
    }

    # Проверяем наличие отчётов всех запланированных групп.
    if actual_files != expected_files:
        raise RuntimeError(
            "Неполный или некорректный набор отчётов. "
            f"Отсутствуют: {expected_files - actual_files}. "
            f"Лишние: {actual_files - expected_files}"
        )

    for job in plan["jobs"]:
        job_number = job["job_number"]

        report = read_json(
            RESULTS_DIR / f"job_{job_number}.json"
        )

        # Не допускаем смешивания результатов разных запусков.
        for field in (
            "started_at",
            "workflow_run_id",
            "workflow_attempt",
        ):
            if report[field] != plan[field]:
                raise RuntimeError(
                    "Отчёт относится к другому запуску"
                )

        if report["job_number"] != job_number:
            raise RuntimeError("Неверный номер группы")

        if report["job_type"] != job["job_type"]:
            raise RuntimeError("Неверный тип группы")

        results = report["results"]

        actual_tests = [
            result["node_id"]
            for result in results
        ]

        # Проверяем соответствие результатов исходному плану.
        if (
            len(actual_tests) != len(job["tests"])
            or set(actual_tests) != set(job["tests"])
        ):
            raise RuntimeError(
                f"Некорректные результаты Job {job_number}"
            )

        for result in results:
            if result["job_number"] != job_number:
                raise RuntimeError(
                    "Неверная принадлежность теста к группе"
                )

        all_results.extend(results)

        job_statistics.append({
            "job_number": job_number,
            "job_type": job["job_type"],
            "test_count": len(results),
            "estimated_duration": job["estimated_duration"],
            "duration": report["duration"],
        })

    # Проверяем полноту выполнения всего набора тестов.
    executed_tests = [
        result["node_id"]
        for result in all_results
    ]

    if (
        len(executed_tests) != len(plan["tests"])
        or set(executed_tests) != set(plan["tests"])
    ):
        raise RuntimeError(
            "Обнаружены пропущенные или повторяющиеся тесты"
        )

    known_flaky = set(plan["known_flaky"])

    history = database.get_history()
    attempts = database.get_attempts()

    # Временно дополняем историю текущими результатами,
    # чтобы определить новые flaky до записи в SQLite.
    next_run_id = max(
        (run["id"] for run in database.get_runs()),
        default=0,
    ) + 1

    for result in all_results:
        history.append({
            "run_id": next_run_id,
            "node_id": result["node_id"],
            "duration": result["duration"],
            "status": result["status"],
        })

        for number, attempt in enumerate(
            result.get("attempts", []),
            start=1,
        ):
            attempts.append({
                "run_id": next_run_id,
                "node_id": result["node_id"],
                "original_status": result["status"],
                "attempt_number": number,
                "duration": attempt["duration"],
                "status": attempt["status"],
            })

    detected_flaky = detector.detect(history, attempts)

    new_flaky = (
        set(detected_flaky)
        & set(plan["tests"])
    ) - known_flaky

    summary = reporter.summarize(
        results=all_results,
        known_flaky=known_flaky,
        new_flaky=new_flaky,
    )

    execution_metrics = (
        calculator.calculate_execution_metrics(
            results=all_results,
            job_statistics=job_statistics,
        )
    )

    metrics = {
        **plan["plan_metrics"],
        **execution_metrics,
        "execution_mode": args.mode,
        "status": summary["status"],
        "job_count": plan["job_count"],
        "blocking_failures": len(
            summary["blocking_failures"]
        ),
        "flaky_failures": len(
            summary["flaky_failures"]
        ),
        "known_flaky_count": len(known_flaky),
        "new_flaky_count": len(new_flaky),
    }

    started_at = datetime.fromisoformat(
        plan["started_at"]
    )

    duration = (
        datetime.now(timezone.utc) - started_at
    ).total_seconds()

    # Сохраняем результаты и метрики одной транзакцией.
    run_id = database.save_run(
        results=all_results,
        started_at=plan["started_at"],
        duration=duration,
        commit_sha=plan["commit_sha"],
        metrics=metrics,
        job_statistics=job_statistics,
    )

    write_json(SUMMARY_PATH, {
        "run_id": run_id,
        "duration": duration,
        "summary": summary,
        "metrics": metrics,
        "jobs": job_statistics,
        "detected_flaky": detected_flaky,
    })

    print(f"\nЗапуск №{run_id} сохранён в SQLite")

    print("\nПОКАЗАТЕЛИ ЭФФЕКТИВНОСТИ")

    print(
        f"Прогноз LPT: "
        f"{metrics['lpt_duration']:.3f} сек."
    )

    print(
        f"Прогноз Round Robin: "
        f"{metrics['round_robin_duration']:.3f} сек."
    )

    print(
        f"Длительность самой долгой группы: "
        f"{metrics['parallel_duration']:.3f} сек."
    )

    print(
        f"Суммарное время групп: "
        f"{metrics['total_job_duration']:.3f} сек."
    )

    print(
        f"Время от подготовки до объединения: "
        f"{duration:.3f} сек."
    )

    print(
        f"Преимущество LPT: "
        f"{metrics['lpt_improvement']:.2f}%"
    )

    print(
        f"Дополнительных попыток: "
        f"{metrics['retry_count']}"
    )

    reporter.print_report(summary)

    print(f"\nИтоговый отчёт: {SUMMARY_PATH}")

    return summary["exit_code"]


def main() -> int:
    """Обрабатывает команды CI-оркестратора."""

    parser = argparse.ArgumentParser(
        description="Smart Test Orchestrator"
    )

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    prepare_parser = commands.add_parser("prepare")

    prepare_parser.add_argument(
        "--jobs",
        type=int,
        default=3,
    )

    prepare_parser.add_argument(
        "--test-path",
        action="append",
    )

    execute_parser = commands.add_parser("execute")

    execute_parser.add_argument(
        "--job",
        type=int,
        required=True,
    )

    finalize_parser = commands.add_parser("finalize")

    finalize_parser.add_argument(
        "--mode",
        choices=["local", "ci"],
        default="ci",
    )

    args = parser.parse_args()

    if args.command == "prepare":
        return prepare(args)

    if args.command == "execute":
        return execute(args)

    if args.command == "finalize":
        return finalize(args)

    return 2


if __name__ == "__main__":
    try:
        sys.exit(main())

    except Exception:
        traceback.print_exc()
        sys.exit(2)
