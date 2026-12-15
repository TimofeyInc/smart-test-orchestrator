
import pytest

from orchestrator.reporter import TestReporter as Reporter


def make_result(node_id, status, attempts=None):
    """Формирует результат для итогового отчёта."""
    return {
        "node_id": node_id,
        "status": status,
        "duration": 1.0,
        "attempts": attempts or [],
    }


def test_success():
    """Все тесты успешно выполнены."""
    reporter = Reporter()

    summary = reporter.summarize(
        results=[
            make_result("test_a", "passed"),
            make_result("test_b", "passed"),
        ],
        known_flaky=set(),
        new_flaky=set(),
    )

    assert summary["status"] == "SUCCESS"
    assert summary["exit_code"] == 0
    assert summary["passed"] == 2


def test_blocking_failure():
    """Падение обычного теста блокирует CI."""
    reporter = Reporter()

    summary = reporter.summarize(
        results=[make_result("test_a", "failed")],
        known_flaky=set(),
        new_flaky=set(),
    )

    assert summary["status"] == "FAILED"
    assert summary["exit_code"] == 1
    assert len(summary["blocking_failures"]) == 1


def test_known_flaky_failure():
    """Падение известного flaky не блокирует CI."""
    reporter = Reporter()

    summary = reporter.summarize(
        results=[make_result("test_a", "failed")],
        known_flaky={"test_a"},
        new_flaky=set(),
    )

    assert summary["status"] == "SUCCESS_WITH_WARNINGS"
    assert summary["exit_code"] == 0
    assert len(summary["flaky_failures"]) == 1
    assert summary["blocking_failures"] == []


def test_known_flaky_passed():
    """Известный flaky может успешно выполниться."""
    reporter = Reporter()

    summary = reporter.summarize(
        results=[make_result("test_a", "passed")],
        known_flaky={"test_a"},
        new_flaky=set(),
    )

    assert summary["status"] == "SUCCESS"
    assert summary["exit_code"] == 0
    assert summary["flaky_failures"] == []


def test_new_flaky_failure():
    """Новый flaky блокирует текущий запуск."""
    reporter = Reporter()

    summary = reporter.summarize(
        results=[
            make_result(
                "test_a",
                "failed",
                attempts=[
                    {"status": "passed", "duration": 1.0}
                ],
            )
        ],
        known_flaky=set(),
        new_flaky={"test_a"},
    )

    # Карантин применяется только со следующего запуска.
    assert summary["status"] == "FAILED"
    assert summary["exit_code"] == 1
    assert summary["new_flaky"] == ["test_a"]


def test_mixed_failures():
    """Обычные падения имеют приоритет над карантинными."""
    reporter = Reporter()

    summary = reporter.summarize(
        results=[
            make_result("regular", "failed"),
            make_result("flaky", "failed"),
        ],
        known_flaky={"flaky"},
        new_flaky=set(),
    )

    assert summary["status"] == "FAILED"
    assert summary["exit_code"] == 1
    assert len(summary["blocking_failures"]) == 1
    assert len(summary["flaky_failures"]) == 1


def test_result_statistics():
    """Проверка подсчёта основных результатов."""
    reporter = Reporter()

    summary = reporter.summarize(
        results=[
            make_result("test_a", "passed"),
            make_result("test_b", "passed"),
            make_result("test_c", "failed"),
            make_result("test_d", "skipped"),
        ],
        known_flaky=set(),
        new_flaky=set(),
    )

    assert summary["total"] == 4
    assert summary["passed"] == 2
    assert summary["failed"] == 1
    assert summary["skipped"] == 1


def test_skipped_test():
    """Пропущенный тест не считается падением."""
    reporter = Reporter()

    summary = reporter.summarize(
        results=[make_result("test_a", "skipped")],
        known_flaky=set(),
        new_flaky=set(),
    )

    assert summary["exit_code"] == 0
    assert summary["failed"] == 0
    assert summary["skipped"] == 1


@pytest.mark.parametrize(
    "status, known_flaky, expected",
    [
        ("passed", set(), "SUCCESS"),
        ("failed", set(), "FAILED"),
        ("failed", {"test_a"}, "SUCCESS_WITH_WARNINGS"),
    ],
)
def test_print_report(capsys, status, known_flaky, expected):
    """Проверка вывода итогового статуса в терминал."""
    reporter = Reporter()

    summary = reporter.summarize(
        results=[make_result("test_a", status)],
        known_flaky=known_flaky,
        new_flaky=set(),
    )

    reporter.print_report(summary)

    output = capsys.readouterr().out

    assert "ИТОГОВЫЙ ОТЧЁТ" in output
    assert f"Статус: {expected}" in output
