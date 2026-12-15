
import sys
import time
from datetime import datetime, timezone

from orchestrator.collector import (
    collect_tests,
    run_tests,
    retry_failed_tests,
)
from orchestrator.database import Database
from orchestrator.flaky import FlakyDetector
from orchestrator.scheduler import TestScheduler
from orchestrator.reporter import TestReporter


def main() -> int:
    database = Database()
    detector = FlakyDetector()
    scheduler = TestScheduler(job_count=3)
    reporter = TestReporter()

    started_at = datetime.now(timezone.utc).isoformat()
    start_time = time.perf_counter()

    # Загружаем накопленную историю выполнения.
    history = database.get_history()
    attempts = database.get_attempts()

    known_flaky = detector.detect(history, attempts)

    print(f"\nИзвестных flaky-тестов: {len(known_flaky)}")

    # Обнаруживаем все тесты демонстрационного приложения.
    tests = collect_tests("tests/demo")

    if not tests:
        print("Тесты не обнаружены")
        return 2

    print(f"\nОбнаружено тестов: {len(tests)}")

    # Формируем план с учётом истории и нестабильности.
    plan = scheduler.create_plan(
        node_ids=tests,
        history=history,
        flaky_tests=set(known_flaky),
    )

    jobs = plan["jobs"]
    flaky_job = plan["flaky_job"]

    print("\nПлан распределения тестов:")

    for job in jobs:
        print(
            f"Job {job['job_number']} | "
            f"Тестов: {len(job['tests'])} | "
            f"Оценка: {job['estimated_duration']:.3f} сек."
        )

    print(
        f"Flaky Job {flaky_job['job_number']} | "
        f"Тестов: {len(flaky_job['tests'])} | "
        f"Оценка: {flaky_job['estimated_duration']:.3f} сек."
    )

    # Сравниваем прогнозируемую нагрузку двух алгоритмов.
    lpt_duration = max(
        job["estimated_duration"] for job in jobs
    )

    round_robin_duration = max(
        job["estimated_duration"]
        for job in plan["round_robin_jobs"]
    )

    flaky_duration = flaky_job["estimated_duration"]

    # Изолированная группа также влияет на общее время.
    lpt_total = max(lpt_duration, flaky_duration)
    round_robin_total = max(
        round_robin_duration,
        flaky_duration,
    )

    sequential_duration = sum(plan["estimates"].values())

    print("\nПрогноз времени выполнения:")
    print(f"Последовательно: {sequential_duration:.3f} сек.")
    print(f"Round Robin: {round_robin_total:.3f} сек.")
    print(f"LPT: {lpt_total:.3f} сек.")

    if lpt_total > 0:
        speedup = sequential_duration / lpt_total

        print(
            f"Прогнозируемое ускорение: {speedup:.2f}x"
        )

    if round_robin_total > 0:
        improvement = (
            (round_robin_total - lpt_total)
            / round_robin_total
            * 100
        )

        print(
            "Сокращение времени относительно Round Robin: "
            f"{improvement:.2f}%"
        )

    all_results = []
    job_statistics = []

    # Локально выполняем группы последовательно.
    execution_jobs = [*jobs, flaky_job]

    for job in execution_jobs:
        job_number = job["job_number"]
        job_tests = job["tests"]

        # Не запускаем группы без назначенных тестов.
        if not job_tests:
            print(f"\nJob {job_number}: пропущена")
            continue

        print(f"\n{'=' * 60}")
        print(f"Выполнение Job {job_number}")
        print(f"Количество тестов: {len(job_tests)}")
        print(f"{'=' * 60}")

        job_start = time.perf_counter()

        results = run_tests(job_tests)

        # Диагностируем только ранее неизвестные flaky-тесты.
        results = retry_failed_tests(
            results=results,
            known_flaky=set(known_flaky),
            max_retries=2,
        )

        job_duration = time.perf_counter() - job_start

        # Связываем каждый результат с его группой.
        for result in results:
            result["job_number"] = job_number

        all_results.extend(results)

        job_statistics.append({
            "job_number": job_number,
            "duration": job_duration,
            "test_count": len(results),
        })

        print(
            f"\nJob {job_number} завершена "
            f"за {job_duration:.3f} сек."
        )

    # Проверяем, что каждый обнаруженный тест выполнен один раз.
    executed_tests = [
        result["node_id"] for result in all_results
    ]

    if (
        len(executed_tests) != len(tests)
        or set(executed_tests) != set(tests)
    ):
        raise RuntimeError(
            "Обнаружены пропущенные или повторяющиеся тесты"
        )

    duration = time.perf_counter() - start_time

    # Сохраняем все группы как единый запуск оркестратора.
    run_id = database.save_run(
        results=all_results,
        started_at=started_at,
        duration=duration,
    )

    print(f"\nЗапуск №{run_id} сохранён в базе данных")

    # Повторно анализируем историю после её обновления.
    flaky_tests = detector.detect(
        database.get_history(),
        database.get_attempts(),
    )

    new_flaky = set(flaky_tests) - set(known_flaky)

    print("\nОбнаруженные flaky-тесты:")

    if not flaky_tests:
        print("Нестабильные тесты не обнаружены")

    for node_id, information in flaky_tests.items():
        print(f"\n{node_id}")

        print(
            f"  Успешных запусков: {information['passed']}"
        )
        print(
            f"  Неуспешных запусков: {information['failed']}"
        )
        print(
            f"  Доля ошибок: {information['failure_rate']:.1%}"
        )
        print(
            f"  Метод: {', '.join(information['reasons'])}"
        )

        if node_id in new_flaky:
            print("  Обнаружен в текущем запуске")

    # Подсчитываем основные результаты тестирования.
    passed = sum(
        result["status"] == "passed"
        for result in all_results
    )

    failed = sum(
        result["status"] == "failed"
        for result in all_results
    )

    skipped = sum(
        result["status"] == "skipped"
        for result in all_results
    )

    retry_count = sum(
        len(result["attempts"])
        for result in all_results
    )

    retry_duration = sum(
        attempt["duration"]
        for result in all_results
        for attempt in result["attempts"]
    )

    print("\nФактическая длительность групп:")

    for job in job_statistics:
        print(
            f"Job {job['job_number']} | "
            f"Тестов: {job['test_count']} | "
            f"Время: {job['duration']:.3f} сек."
        )

    # Оцениваем время при одновременном выполнении групп.
    simulated_parallel_duration = max(
        (job["duration"] for job in job_statistics),
        default=0.0,
    )

    print("\nСтатистика текущего запуска:")
    print(f"Выполнено тестов: {len(all_results)}")
    print(f"Успешных: {passed}")
    print(f"Неуспешных: {failed}")
    print(f"Пропущенных: {skipped}")
    print(f"Дополнительных попыток: {retry_count}")
    print(f"Длительность повторов: {retry_duration:.3f} сек.")
    print(f"Новых flaky-тестов: {len(new_flaky)}")
    print(f"Фактическое локальное время: {duration:.3f} сек.")

    print(
        "Расчётное параллельное время: "
        f"{simulated_parallel_duration:.3f} сек."
    )

    statistics = database.get_statistics()

    print("\nСтатистика базы данных:")
    print(f"Всего запусков: {statistics['runs']}")
    print(f"Уникальных тестов: {statistics['tests']}")
    print(f"Всего результатов: {statistics['results']}")
    print(f"Дополнительных попыток: {statistics['attempts']}")
    print(f"Обнаружено flaky-тестов: {len(flaky_tests)}")

    # Формируем итоговый статус после сохранения истории.
    summary = reporter.summarize(
        results=all_results,
        known_flaky=set(known_flaky),
        new_flaky=new_flaky,
    )

    reporter.print_report(summary)

    # Передаём итоговый код завершения вызывающей системе.
    return summary["exit_code"]


if __name__ == "__main__":
    try:
        sys.exit(main())

    except Exception as error:
        # Внутренние ошибки отделяем от падений тестов.
        print(
            f"\n[ERROR] Ошибка оркестратора: {error}",
            file=sys.stderr,
        )

        sys.exit(2)
