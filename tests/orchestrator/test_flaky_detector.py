
import pytest

from orchestrator.flaky import FlakyDetector


def make_history(statuses, node_id="test_example"):
    """Формирует искусственную историю выполнения теста."""
    return [
        {
            "run_id": index,
            "node_id": node_id,
            "status": status,
            "duration": 1.0,
        }
        for index, status in enumerate(statuses, start=1)
    ]


def test_empty_history():
    """Проверка отсутствия истории."""
    detector = FlakyDetector()

    assert detector.detect([], []) == {}


def test_stable_test():
    """Стабильный тест не должен попадать в карантин."""
    detector = FlakyDetector()
    history = make_history(["passed"] * 10)

    assert detector.detect(history, []) == {}


def test_permanent_failure():
    """Постоянное падение не является признаком flaky."""
    detector = FlakyDetector()
    history = make_history(["failed"] * 10)

    assert detector.detect(history, []) == {}


def test_detection_by_history():
    """Обнаружение нестабильности по истории."""
    detector = FlakyDetector()

    history = make_history(
        ["passed"] * 8 + ["failed"] * 2
    )

    result = detector.detect(history, [])

    assert "test_example" in result

    information = result["test_example"]

    assert information["passed"] == 8
    assert information["failed"] == 2
    assert information["failure_rate"] == pytest.approx(0.2)
    assert "history" in information["reasons"]


def test_insufficient_failures():
    """Одного падения недостаточно для исторического критерия."""
    detector = FlakyDetector()
    history = make_history(["passed", "failed"])

    assert detector.detect(history, []) == {}


def test_failure_rate_below_threshold():
    """Доля падений ниже установленного порога."""
    detector = FlakyDetector(failure_threshold=0.3)

    history = make_history(
        ["passed"] * 8 + ["failed"] * 2
    )

    assert detector.detect(history, []) == {}


def test_detection_by_retry():
    """Обнаружение flaky уже при первом запуске."""
    detector = FlakyDetector()
    history = make_history(["failed"])

    attempts = [
        {
            "run_id": 1,
            "node_id": "test_example",
            "original_status": "failed",
            "status": "passed",
        }
    ]

    result = detector.detect(history, attempts)

    assert "test_example" in result
    assert result["test_example"]["reasons"] == ["retry"]


def test_failed_retries():
    """Неуспешные повторы не подтверждают нестабильность."""
    detector = FlakyDetector()
    history = make_history(["failed"])

    attempts = [
        {
            "run_id": 1,
            "node_id": "test_example",
            "original_status": "failed",
            "status": "failed",
        }
        for _ in range(2)
    ]

    assert detector.detect(history, attempts) == {}


def test_both_detection_methods():
    """Одновременное выполнение обоих критериев."""
    detector = FlakyDetector()

    history = make_history(
        ["passed", "failed", "passed", "failed"]
    )

    attempts = [
        {
            "run_id": 2,
            "node_id": "test_example",
            "original_status": "failed",
            "status": "passed",
        }
    ]

    result = detector.detect(history, attempts)

    assert set(result["test_example"]["reasons"]) == {
        "history",
        "retry",
    }


def test_skipped_results():
    """Пропуски не учитываются в доле падений."""
    detector = FlakyDetector()

    history = make_history(
        ["passed", "passed", "failed", "failed", "skipped"]
    )

    result = detector.detect(history, [])

    information = result["test_example"]

    assert information["total"] == 4
    assert information["failure_rate"] == pytest.approx(0.5)


def test_history_window():
    """Старые падения исключаются из окна анализа."""
    detector = FlakyDetector(history_window=10)

    history = make_history(
        ["failed", "failed"] + ["passed"] * 10
    )

    assert detector.detect(history, []) == {}


def test_expired_retry_evidence():
    """Старые диагностические повторы перестают учитываться."""
    detector = FlakyDetector(history_window=10)

    history = make_history(
        ["failed"] + ["passed"] * 10
    )

    attempts = [
        {
            "run_id": 1,
            "node_id": "test_example",
            "original_status": "failed",
            "status": "passed",
        }
    ]

    assert detector.detect(history, attempts) == {}


def test_multiple_tests():
    """Независимая классификация нескольких тестов."""
    detector = FlakyDetector()

    history = (
        make_history(["passed"] * 5, "stable")
        + make_history(["failed"] * 5, "broken")
        + make_history(
            ["passed", "failed", "passed", "failed"],
            "unstable",
        )
    )

    result = detector.detect(history, [])

    # Только нестабильный тест должен попасть в карантин.
    assert set(result) == {"unstable"}


@pytest.mark.parametrize(
    "parameters",
    [
        {"history_window": 1},
        {"history_window": 0},
        {"min_failures": 0},
        {"min_failures": -1},
        {"failure_threshold": 0},
        {"failure_threshold": 1},
        {"failure_threshold": -0.1},
        {"failure_threshold": 1.1},
    ],
)
def test_invalid_parameters(parameters):
    """Проверка некорректных параметров детектора."""
    with pytest.raises(ValueError):
        FlakyDetector(**parameters)
