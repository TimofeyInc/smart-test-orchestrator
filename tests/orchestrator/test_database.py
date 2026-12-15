
import sqlite3

import pytest

from orchestrator.database import Database


STARTED_AT = "2026-01-01T12:00:00+00:00"


@pytest.fixture
def database(tmp_path):
    """Создаёт отдельную временную базу для каждого теста."""
    return Database(str(tmp_path / "history.db"))


def make_result(
    node_id="test_example",
    status="passed",
    duration=1.0,
    attempts=None,
):
    """Формирует результат выполнения теста."""
    return {
        "node_id": node_id,
        "status": status,
        "duration": duration,
        "job_number": 1,
        "attempts": attempts or [],
    }


def test_database_initialization(database):
    """Проверка создания пустой базы данных."""
    statistics = database.get_statistics()

    assert statistics["runs"] == 0
    assert statistics["tests"] == 0
    assert statistics["results"] == 0
    assert statistics["attempts"] == 0


def test_save_run(database):
    """Проверка сохранения запуска."""
    run_id = database.save_run(
        results=[make_result()],
        started_at=STARTED_AT,
        duration=1.0,
    )

    assert run_id == 1

    statistics = database.get_statistics()

    assert statistics["runs"] == 1
    assert statistics["tests"] == 1
    assert statistics["results"] == 1


def test_read_history(database):
    """Проверка чтения сохранённых результатов."""
    database.save_run(
        results=[make_result(duration=2.5)],
        started_at=STARTED_AT,
        duration=2.5,
    )

    history = database.get_history()

    assert len(history) == 1
    assert history[0]["node_id"] == "test_example"
    assert history[0]["status"] == "passed"
    assert history[0]["duration"] == pytest.approx(2.5)
    assert history[0]["job_number"] == 1


def test_multiple_runs(database):
    """Проверка накопления истории без дублирования тестов."""
    for _ in range(3):
        database.save_run(
            results=[make_result()],
            started_at=STARTED_AT,
            duration=1.0,
        )

    statistics = database.get_statistics()

    # Один тест может иметь несколько результатов.
    assert statistics["runs"] == 3
    assert statistics["tests"] == 1
    assert statistics["results"] == 3


def test_multiple_tests(database):
    """Проверка сохранения нескольких тестов."""
    results = [
        make_result(node_id="test_a"),
        make_result(node_id="test_b"),
        make_result(node_id="test_c"),
    ]

    database.save_run(
        results=results,
        started_at=STARTED_AT,
        duration=3.0,
    )

    statistics = database.get_statistics()

    assert statistics["runs"] == 1
    assert statistics["tests"] == 3
    assert statistics["results"] == 3


def test_save_attempts(database):
    """Проверка сохранения диагностических повторов."""
    result = make_result(
        status="failed",
        attempts=[
            {"duration": 1.0, "status": "failed"},
            {"duration": 1.0, "status": "passed"},
        ],
    )

    database.save_run(
        results=[result],
        started_at=STARTED_AT,
        duration=3.0,
    )

    attempts = database.get_attempts()

    assert len(attempts) == 2
    assert attempts[0]["attempt_number"] == 1
    assert attempts[0]["status"] == "failed"
    assert attempts[1]["attempt_number"] == 2
    assert attempts[1]["status"] == "passed"

    # Успешный повтор не изменяет основной результат.
    assert database.get_history()[0]["status"] == "failed"


def test_database_persistence(tmp_path):
    """Проверка сохранности данных между подключениями."""
    path = str(tmp_path / "persistent.db")

    first_database = Database(path)

    first_database.save_run(
        results=[make_result()],
        started_at=STARTED_AT,
        duration=1.0,
    )

    second_database = Database(path)

    assert second_database.get_statistics()["runs"] == 1
    assert second_database.get_statistics()["results"] == 1


def test_duplicate_result(database):
    """Запрет повторного результата в одном запуске."""
    with pytest.raises(sqlite3.IntegrityError):
        database.save_run(
            results=[make_result(), make_result()],
            started_at=STARTED_AT,
            duration=2.0,
        )

    # При ошибке транзакция должна быть отменена.
    assert database.get_statistics()["runs"] == 0
    assert database.get_statistics()["results"] == 0


def test_invalid_status(database):
    """Запрет сохранения неизвестного статуса."""
    with pytest.raises(sqlite3.IntegrityError):
        database.save_run(
            results=[make_result(status="unknown")],
            started_at=STARTED_AT,
            duration=1.0,
        )

    assert database.get_statistics()["runs"] == 0


def test_negative_duration(database):
    """Запрет отрицательной длительности теста."""
    with pytest.raises(sqlite3.IntegrityError):
        database.save_run(
            results=[make_result(duration=-1.0)],
            started_at=STARTED_AT,
            duration=1.0,
        )

    assert database.get_statistics()["runs"] == 0


def test_foreign_key_integrity(database):
    """Проверка контроля внешних ключей."""
    with pytest.raises(sqlite3.IntegrityError):
        with database.connect() as connection:
            connection.execute(
                """
                INSERT INTO test_results (
                    run_id,
                    test_id,
                    duration,
                    status,
                    job_number
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (999, 999, 1.0, "passed", 1),
            )


def test_special_characters(database):
    """Проверка безопасного сохранения идентификаторов."""
    node_id = "test_example[O'Reilly]"

    database.save_run(
        results=[make_result(node_id=node_id)],
        started_at=STARTED_AT,
        duration=1.0,
    )

    assert database.get_history()[0]["node_id"] == node_id
