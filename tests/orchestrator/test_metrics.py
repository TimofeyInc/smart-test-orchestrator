 
import pytest

from orchestrator.metrics import MetricsCalculator
from orchestrator.scheduler import TestScheduler as Scheduler


@pytest.fixture
def calculator():
    """Создаёт экземпляр калькулятора метрик."""
    return MetricsCalculator()


@pytest.mark.parametrize(
    "baseline, optimized, expected",
    [
        (100.0, 80.0, 20.0),
        (100.0, 100.0, 0.0),
        (100.0, 120.0, -20.0),
        (50.0, 25.0, 50.0),
    ],
)
def test_improvement(
    calculator, baseline, optimized, expected
):
    """Проверка расчёта преимущества алгоритма."""
    result = calculator.calculate_improvement(
        baseline, optimized
    )

    assert result == pytest.approx(expected)


@pytest.mark.parametrize(
    "sequential, parallel, expected",
    [
        (90.0, 30.0, 3.0),
        (100.0, 25.0, 4.0),
        (50.0, 50.0, 1.0),
        (50.0, 100.0, 0.5),
    ],
)
def test_speedup(
    calculator, sequential, parallel, expected
):
    """Проверка коэффициента ускорения."""
    result = calculator.calculate_speedup(
        sequential, parallel
    )

    assert result == pytest.approx(expected)


@pytest.mark.parametrize(
    "durations, expected",
    [
        ([10.0, 10.0, 10.0], 0.0),
        ([10.0, 5.0], 50.0),
        ([10.0, 0.0], 100.0),
        ([5.0], 0.0),
        ([20.0, 15.0, 10.0], 50.0),
    ],
)
def test_imbalance(calculator, durations, expected):
    """Проверка расчёта дисбаланса групп."""
    result = calculator.calculate_imbalance(durations)

    assert result == pytest.approx(expected)


def test_plan_metrics(calculator):
    """Проверка метрик сформированного плана."""
    scheduler = Scheduler(job_count=2)

    durations = {
        "A": 8.0,
        "B": 2.0,
        "C": 6.0,
        "D": 4.0,
    }

    history = [
        {
            "run_id": 1,
            "node_id": node_id,
            "duration": duration,
            "status": "passed",
        }
        for node_id, duration in durations.items()
    ]

    plan = scheduler.create_plan(
        node_ids=list(durations),
        history=history,
        flaky_tests=set(),
    )

    metrics = calculator.calculate_plan_metrics(plan)

    # Сравниваем вычисленные метрики с ручным расчётом.
    assert metrics["sequential_duration"] == pytest.approx(20.0)
    assert metrics["lpt_duration"] == pytest.approx(10.0)
    assert metrics["round_robin_duration"] == pytest.approx(14.0)
    assert metrics["estimated_speedup"] == pytest.approx(2.0)
    assert metrics["lpt_improvement"] == pytest.approx(
        4 / 14 * 100
    )
    assert metrics["lpt_imbalance"] == pytest.approx(0.0)


def test_flaky_job_in_plan_metrics(calculator):
    """Карантинная группа влияет на общее время."""
    scheduler = Scheduler(job_count=2)

    durations = {
        "A": 4.0,
        "B": 4.0,
        "C": 12.0,
    }

    history = [
        {
            "run_id": 1,
            "node_id": node_id,
            "duration": duration,
            "status": "passed",
        }
        for node_id, duration in durations.items()
    ]

    plan = scheduler.create_plan(
        node_ids=list(durations),
        history=history,
        flaky_tests={"C"},
    )

    metrics = calculator.calculate_plan_metrics(plan)

    # Самая длительная группа определяет прогноз времени.
    assert metrics["flaky_duration"] == pytest.approx(12.0)
    assert metrics["lpt_duration"] == pytest.approx(12.0)
    assert metrics["round_robin_duration"] == pytest.approx(12.0)
    assert metrics["sequential_duration"] == pytest.approx(20.0)


def test_execution_metrics(calculator):
    """Проверка фактических метрик выполнения."""
    results = [
        {
            "node_id": "A",
            "status": "passed",
            "duration": 4.0,
            "job_number": 1,
            "attempts": [],
        },
        {
            "node_id": "B",
            "status": "failed",
            "duration": 6.0,
            "job_number": 2,
            "attempts": [
                {"status": "failed", "duration": 2.0},
                {"status": "passed", "duration": 3.0},
            ],
        },
    ]

    job_statistics = [
        {
            "job_number": 1,
            "job_type": "regular",
            "test_count": 1,
            "estimated_duration": 4.0,
            "duration": 5.0,
        },
        {
            "job_number": 2,
            "job_type": "regular",
            "test_count": 1,
            "estimated_duration": 6.0,
            "duration": 12.0,
        },
    ]

    metrics = calculator.calculate_execution_metrics(
        results,
        job_statistics,
    )

    # Отдельно учитываем основное время и повторы.
    assert metrics["test_duration"] == pytest.approx(10.0)
    assert metrics["retry_count"] == 2
    assert metrics["retry_duration"] == pytest.approx(5.0)
    assert metrics["parallel_duration"] == pytest.approx(12.0)
    assert metrics["total_job_duration"] == pytest.approx(17.0)
