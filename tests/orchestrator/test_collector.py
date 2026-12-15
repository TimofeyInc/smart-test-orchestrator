
from types import SimpleNamespace

import pytest

from orchestrator import collector


def make_result(status="failed", node_id="test_example"):
    """Формирует основной результат тестирования."""
    return {
        "node_id": node_id,
        "status": status,
        "duration": 1.0,
    }


def test_collection_hook():
    """Проверка сбора идентификаторов тестов."""
    plugin = collector.TestCollector()

    session = SimpleNamespace(items=[
        SimpleNamespace(nodeid="test_a"),
        SimpleNamespace(nodeid="test_b"),
    ])

    plugin.pytest_collection_finish(session)

    assert plugin.node_ids == ["test_a", "test_b"]


@pytest.mark.parametrize(
    "statuses, expected",
    [
        (["passed", "passed", "passed"], "passed"),
        (["passed", "failed", "passed"], "failed"),
        (["passed", "skipped", "passed"], "skipped"),
        (["passed", "passed", "failed"], "failed"),
        (["failed", "skipped"], "failed"),
    ],
)
def test_result_collection(statuses, expected):
    """Проверка объединения результатов фаз pytest."""
    plugin = collector.ResultCollector()

    for status in statuses:
        report = SimpleNamespace(
            nodeid="test_example",
            duration=1.0,
            failed=status == "failed",
            skipped=status == "skipped",
        )

        plugin.pytest_runtest_logreport(report)

    result = plugin.results["test_example"]

    assert result["status"] == expected
    assert result["duration"] == pytest.approx(len(statuses))


def test_empty_test_list(monkeypatch):
    """Пустой список не должен запускать все тесты."""

    def unexpected_call(*args, **kwargs):
        pytest.fail("Pytest не должен быть вызван")

    monkeypatch.setattr(
        collector.pytest, "main", unexpected_call
    )

    assert collector.run_tests([]) == []


@pytest.mark.parametrize("status", ["passed", "skipped"])
def test_no_retry_for_non_failed(monkeypatch, status):
    """Успешные и пропущенные тесты не повторяются."""

    def unexpected_retry(node_id):
        pytest.fail("Диагностический повтор не требуется")

    monkeypatch.setattr(
        collector, "run_isolated_test", unexpected_retry
    )

    results = collector.retry_failed_tests(
        [make_result(status)],
        known_flaky=set(),
    )

    assert results[0]["attempts"] == []


def test_no_retry_for_known_flaky(monkeypatch):
    """Известные flaky не требуют повторной диагностики."""

    def unexpected_retry(node_id):
        pytest.fail("Известный flaky не должен повторяться")

    monkeypatch.setattr(
        collector, "run_isolated_test", unexpected_retry
    )

    results = collector.retry_failed_tests(
        [make_result()],
        known_flaky={"test_example"},
    )

    assert results[0]["attempts"] == []


def test_retry_success(monkeypatch):
    """Успешный повтор завершает диагностику."""
    calls = []

    def fake_retry(node_id):
        calls.append(node_id)
        return make_result("passed", node_id)

    monkeypatch.setattr(
        collector, "run_isolated_test", fake_retry
    )

    results = collector.retry_failed_tests(
        [make_result()],
        known_flaky=set(),
        max_retries=2,
    )

    assert len(calls) == 1
    assert results[0]["attempts"][0]["status"] == "passed"

    # Основное падение не заменяется успешным повтором.
    assert results[0]["status"] == "failed"


def test_second_retry_success(monkeypatch):
    """Проверка успешной второй попытки."""
    statuses = iter(["failed", "passed"])

    def fake_retry(node_id):
        return make_result(next(statuses), node_id)

    monkeypatch.setattr(
        collector, "run_isolated_test", fake_retry
    )

    results = collector.retry_failed_tests(
        [make_result()],
        known_flaky=set(),
        max_retries=2,
    )

    attempts = results[0]["attempts"]

    assert len(attempts) == 2
    assert attempts[0]["status"] == "failed"
    assert attempts[1]["status"] == "passed"


def test_retry_limit(monkeypatch):
    """Проверка ограничения количества повторов."""
    calls = []

    def fake_retry(node_id):
        calls.append(node_id)
        return make_result("failed", node_id)

    monkeypatch.setattr(
        collector, "run_isolated_test", fake_retry
    )

    results = collector.retry_failed_tests(
        [make_result()],
        known_flaky=set(),
        max_retries=2,
    )

    assert len(calls) == 2
    assert len(results[0]["attempts"]) == 2

    assert all(
        attempt["status"] == "failed"
        for attempt in results[0]["attempts"]
    )


def test_zero_retries(monkeypatch):
    """Проверка отключения диагностических повторов."""

    def unexpected_retry(node_id):
        pytest.fail("Повторы отключены")

    monkeypatch.setattr(
        collector, "run_isolated_test", unexpected_retry
    )

    results = collector.retry_failed_tests(
        [make_result()],
        known_flaky=set(),
        max_retries=0,
    )

    assert results[0]["attempts"] == []


def test_invalid_retry_count():
    """Проверка отрицательного количества повторов."""
    with pytest.raises(ValueError):
        collector.retry_failed_tests(
            [make_result()],
            known_flaky=set(),
            max_retries=-1,
        )
