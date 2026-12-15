import sqlite3

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


class Database:
    """Управление историей выполнения тестов."""

    def __init__(self, db_path: str = "data/history.db"):
        self.db_path = Path(db_path)

        # Создаём каталог базы данных, если он отсутствует.
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self.initialize()

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row

        # Включаем контроль внешних ключей SQLite.
        connection.execute("PRAGMA foreign_keys = ON")

        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self):
        """Создаёт таблицы при первом запуске."""

        with self.connect() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS workflow_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at TEXT NOT NULL,
                    commit_sha TEXT,
                    duration REAL NOT NULL CHECK (duration >= 0)
                );

                CREATE TABLE IF NOT EXISTS tests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    node_id TEXT NOT NULL UNIQUE,
                    first_seen_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS test_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id INTEGER NOT NULL,
                    test_id INTEGER NOT NULL,
                    duration REAL NOT NULL CHECK (duration >= 0),
                    status TEXT NOT NULL CHECK (
                        status IN ('passed', 'failed', 'skipped')
                    ),
                    job_number INTEGER NOT NULL DEFAULT 1,

                    FOREIGN KEY (run_id)
                        REFERENCES workflow_runs(id)
                        ON DELETE CASCADE,

                    FOREIGN KEY (test_id)
                        REFERENCES tests(id)
                        ON DELETE CASCADE,

                    UNIQUE (run_id, test_id)
                );

                CREATE TABLE IF NOT EXISTS test_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    result_id INTEGER NOT NULL,
                    attempt_number INTEGER NOT NULL CHECK (
                        attempt_number >= 1
                    ),
                    duration REAL NOT NULL CHECK (duration >= 0),
                    status TEXT NOT NULL CHECK (
                        status IN ('passed', 'failed', 'skipped')
                    ),

                    FOREIGN KEY (result_id)
                        REFERENCES test_results(id)
                        ON DELETE CASCADE,

                    UNIQUE (result_id, attempt_number)
                );

                CREATE INDEX IF NOT EXISTS idx_results_test
                    ON test_results(test_id);
            """)

    def save_run(
        self,
        results: list[dict],
        started_at: str,
        duration: float,
        commit_sha: str | None = None,
    ) -> int:
        """Сохраняет запуск, результаты и повторные попытки."""

        with self.connect() as connection:
            cursor = connection.execute("""
                INSERT INTO workflow_runs (
                    started_at, commit_sha, duration
                )
                VALUES (?, ?, ?)
            """, (started_at, commit_sha, duration))

            run_id = cursor.lastrowid

            for result in results:
                node_id = result["node_id"]

                # Регистрируем тест только при первом появлении.
                connection.execute("""
                    INSERT INTO tests (node_id, first_seen_at)
                    VALUES (?, ?)
                    ON CONFLICT(node_id) DO NOTHING
                """, (
                    node_id,
                    datetime.now(timezone.utc).isoformat(),
                ))

                test = connection.execute("""
                    SELECT id FROM tests WHERE node_id = ?
                """, (node_id,)).fetchone()

                # Сохраняем первоначальный результат теста.
                cursor = connection.execute("""
                    INSERT INTO test_results (
                        run_id, test_id, duration,
                        status, job_number
                    )
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    run_id,
                    test["id"],
                    result["duration"],
                    result["status"],
                    result.get("job_number", 1),
                ))

                result_id = cursor.lastrowid

                # Сохраняем дополнительные попытки отдельно.
                for number, attempt in enumerate(
                    result.get("attempts", []), start=1
                ):
                    connection.execute("""
                        INSERT INTO test_attempts (
                            result_id, attempt_number,
                            duration, status
                        )
                        VALUES (?, ?, ?, ?)
                    """, (
                        result_id,
                        number,
                        attempt["duration"],
                        attempt["status"],
                    ))

            return run_id

    def get_history(self) -> list[dict]:
        """Возвращает полную историю тестирования."""

        with self.connect() as connection:
            # Объединяем результаты с информацией о тестах и запусках.
            rows = connection.execute("""
                SELECT
                    r.run_id,
                    t.node_id,
                    r.duration,
                    r.status,
                    r.job_number,
                    w.started_at
                FROM test_results AS r
                JOIN tests AS t ON r.test_id = t.id
                JOIN workflow_runs AS w ON r.run_id = w.id
                ORDER BY r.run_id, r.id
            """).fetchall()

            return [dict(row) for row in rows]

    def get_attempts(self) -> list[dict]:
        """Возвращает историю дополнительных попыток."""

        with self.connect() as connection:
            # Связываем попытки с основными результатами тестов.
            rows = connection.execute("""
                SELECT
                    r.run_id,
                    t.node_id,
                    r.status AS original_status,
                    a.attempt_number,
                    a.duration,
                    a.status
                FROM test_attempts AS a
                JOIN test_results AS r ON a.result_id = r.id
                JOIN tests AS t ON r.test_id = t.id
                ORDER BY r.run_id, r.id, a.attempt_number
            """).fetchall()

            return [dict(row) for row in rows]

    def get_statistics(self) -> dict:
        """Возвращает количество сохранённых записей."""

        with self.connect() as connection:
            return {
                "runs": connection.execute(
                    "SELECT COUNT(*) FROM workflow_runs"
                ).fetchone()[0],

                "tests": connection.execute(
                    "SELECT COUNT(*) FROM tests"
                ).fetchone()[0],

                "results": connection.execute(
                    "SELECT COUNT(*) FROM test_results"
                ).fetchone()[0],

                "attempts": connection.execute(
                    "SELECT COUNT(*) FROM test_attempts"
                ).fetchone()[0],
            }
