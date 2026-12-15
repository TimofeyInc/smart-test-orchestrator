
import pytest

from orchestrator.scheduler import TestScheduler as Scheduler


def test_lpt_distribution():
    """Проверка распределения тестов алгоритмом LPT."""
    scheduler = Scheduler(job_count=3)

    estimates = {
        "A": 8.0,
        "B": 7.0,
        "C": 6.0,
        "D": 5.0,
        "E": 4.0,
        "F": 3.0,
        "G": 2.0,
        "H": 1.0,
        "I": 1.0,
    }

    jobs = scheduler.distribute_lpt(
        list(estimates),
        estimates,
    )

    # Проверяем нагрузку каждой сформированной группы.
    durations = sorted(
        job["estimated_duration"] for job in jobs
    )

    assert durations == [12.0, 12.0, 13.0]


def test_lpt_improvement():
    """Проверка преимущества LPT на заданном наборе."""
    scheduler = Scheduler(job_count=2)

    estimates = {
        "A": 8.0,
        "B": 2.0,
        "C": 6.0,
        "D": 4.0,
    }

    lpt_jobs = scheduler.distribute_lpt(
        list(estimates),
        estimates,
    )

    rr_jobs = scheduler.distribute_round_robin(
        list(estimates),
        estimates,
    )

    # Сравниваем нагрузку наиболее длительных групп.
    lpt_duration = max(
        job["estimated_duration"] for job in lpt_jobs
    )

    rr_duration = max(
        job["estimated_duration"] for job in rr_jobs
    )

    assert lpt_duration == 10.0
    assert rr_duration == 14.0
    assert lpt_duration < rr_duration


def test_round_robin_distribution():
    """Проверка циклического распределения."""
    scheduler = Scheduler(job_count=2)

    estimates = {
        "A": 1.0,
        "B": 2.0,
        "C": 3.0,
        "D": 4.0,
    }

    jobs = scheduler.distribute_round_robin(
        list(estimates),
        estimates,
    )

    assert jobs[0]["tests"] == ["A", "C"]
    assert jobs[1]["tests"] == ["B", "D"]

    assert jobs[0]["estimated_duration"] == 4.0
    assert jobs[1]["estimated_duration"] == 6.0


def test_estimation_without_history():
    """Проверка первого запуска без истории."""
    scheduler = Scheduler(
        default_duration=1.0,
    )

    estimates = scheduler.estimate_durations(
        ["A", "B", "C"],
        [],
    )

    assert estimates == {
        "A": 1.0,
        "B": 1.0,
        "C": 1.0,
    }


def test_estimation_from_history():
    """Проверка расчёта средней длительности."""
    scheduler = Scheduler()

    history = [
        {
            "run_id": 1,
            "node_id": "A",
            "duration": 2.0,
            "status": "passed",
        },
        {
            "run_id": 2,
            "node_id": "A",
            "duration": 4.0,
            "status": "passed",
        },
    ]

    estimates = scheduler.estimate_durations(
        ["A"],
        history,
    )

    assert estimates["A"] == pytest.approx(3.0)


def test_new_test_estimation():
    """Проверка оценки ранее неизвестного теста."""
    scheduler = Scheduler()

    history = [
        {
            "run_id": 1,
            "node_id": "A",
            "duration": 2.0,
            "status": "passed",
        },
        {
            "run_id": 1,
            "node_id": "B",
            "duration": 6.0,
            "status": "passed",
        },
    ]

    estimates = scheduler.estimate_durations(
        ["A", "B", "C"],
        history,
    )

    # Новый тест получает среднюю известную длительность.
    assert estimates["C"] == pytest.approx(4.0)


def test_history_window():
    """Проверка ограничения глубины истории."""
    scheduler = Scheduler(history_window=2)

    history = [
        {
            "run_id": run_id,
            "node_id": "A",
            "duration": duration,
            "status": "passed",
        }
        for run_id, duration in [
            (1, 100.0),
            (2, 4.0),
            (3, 6.0),
        ]
    ]

    estimates = scheduler.estimate_durations(
        ["A"],
        history,
    )

    # Первый результат находится за пределами окна.
    assert estimates["A"] == pytest.approx(5.0)


def test_skipped_results_ignored():
    """Проверка исключения пропущенных тестов из оценки."""
    scheduler = Scheduler()

    history = [
        {
            "run_id": 1,
            "node_id": "A",
            "duration": 4.0,
            "status": "passed",
        },
        {
            "run_id": 2,
            "node_id": "A",
            "duration": 0.0,
            "status": "skipped",
        },
    ]

    estimates = scheduler.estimate_durations(
        ["A"],
        history,
    )

    assert estimates["A"] == pytest.approx(4.0)


def test_flaky_isolation():
    """Проверка формирования карантинной группы."""
    scheduler = Scheduler(job_count=3)

    plan = scheduler.create_plan(
        node_ids=["A", "B", "C", "D", "E"],
        history=[],
        flaky_tests={"D", "E"},
    )

    regular_tests = [
        node_id
        for job in plan["jobs"]
        for node_id in job["tests"]
    ]

    # Нестабильные тесты отсутствуют в обычных группах.
    assert set(regular_tests) == {"A", "B", "C"}

    assert set(plan["flaky_job"]["tests"]) == {"D", "E"}
    assert plan["flaky_job"]["job_number"] == 4


def test_no_missing_or_duplicate_tests():
    """Проверка полноты распределения."""
    scheduler = Scheduler(job_count=3)

    tests = [
        f"test_{number}"
        for number in range(20)
    ]

    plan = scheduler.create_plan(
        node_ids=tests,
        history=[],
        flaky_tests={"test_5", "test_10"},
    )

    distributed = [
        node_id
        for job in [*plan["jobs"], plan["flaky_job"]]
        for node_id in job["tests"]
    ]

    # Каждый исходный тест должен присутствовать ровно один раз.
    assert len(distributed) == len(tests)
    assert sorted(distributed) == sorted(tests)


def test_more_jobs_than_tests():
    """Проверка избыточного количества групп."""
    scheduler = Scheduler(job_count=5)

    estimates = {"A": 2.0, "B": 3.0}

    jobs = scheduler.distribute_lpt(
        list(estimates),
        estimates,
    )

    assert len(jobs) == 5

    empty_jobs = [
        job for job in jobs
        if not job["tests"]
    ]

    assert len(empty_jobs) == 3


def test_empty_test_list():
    """Проверка обработки пустого набора тестов."""
    scheduler = Scheduler(job_count=3)

    plan = scheduler.create_plan(
        node_ids=[],
        history=[],
        flaky_tests=set(),
    )

    assert all(
        not job["tests"]
        for job in plan["jobs"]
    )

    assert plan["flaky_job"]["tests"] == []


@pytest.mark.parametrize(
    "parameters",
    [
        {"job_count": 0},
        {"job_count": -1},
        {"history_window": 0},
        {"history_window": -1},
        {"default_duration": 0},
        {"default_duration": -1},
    ],
)
def test_invalid_parameters(parameters):
    """Проверка обработки некорректных параметров."""
    with pytest.raises(ValueError):
        Scheduler(**parameters)
