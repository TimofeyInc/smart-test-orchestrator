
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


class Database:
    """Управление историей выполнения тестов."""

    def __init__(self, db_path: str = "data/history.db"):
        self.db_path = Path(db_path)

        # Создаём каталог базы данных, если он отсутствует.
        self.db_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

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
        """Создаёт отсутствующие таблицы базы данных."""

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
                    attempt_number INTEGER NOT NULL
                        CHECK (attempt_number >= 1),
                    duration REAL NOT NULL CHECK (duration >= 0),
                    status TEXT NOT NULL CHECK (
                        status IN ('passed', 'failed', 'skipped')
                    ),

                    FOREIGN KEY (result_id)
                        REFERENCES test_results(id)
                        ON DELETE CASCADE,

                    UNIQUE (result_id, attempt_number)
                );

                CREATE TABLE IF NOT EXISTS run_metrics (
                    run_id INTEGER PRIMARY KEY,

                    execution_mode TEXT NOT NULL CHECK (
                        execution_mode IN ('local', 'ci')
                    ),

                    status TEXT NOT NULL CHECK (
                        status IN (
                            'SUCCESS',
                            'SUCCESS_WITH_WARNINGS',
                            'FAILED'
                        )
                    ),

                    job_count INTEGER NOT NULL
                        CHECK (job_count >= 1),

                    total_tests INTEGER NOT NULL,
                    passed INTEGER NOT NULL,
                    failed INTEGER NOT NULL,
                    skipped INTEGER NOT NULL,

                    blocking_failures INTEGER NOT NULL,
                    flaky_failures INTEGER NOT NULL,
                    known_flaky_count INTEGER NOT NULL,
                    new_flaky_count INTEGER NOT NULL,

                    sequential_duration REAL NOT NULL,
                    lpt_duration REAL NOT NULL,
                    round_robin_duration REAL NOT NULL,
                    flaky_duration REAL NOT NULL,

                    estimated_speedup REAL NOT NULL,
                    lpt_improvement REAL NOT NULL,
                    lpt_imbalance REAL NOT NULL,
                    round_robin_imbalance REAL NOT NULL,

                    parallel_duration REAL NOT NULL,
                    total_job_duration REAL NOT NULL,
                    test_duration REAL NOT NULL,

                    retry_count INTEGER NOT NULL,
                    retry_duration REAL NOT NULL,

                    FOREIGN KEY (run_id)
                        REFERENCES workflow_runs(id)
                        ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS job_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id INTEGER NOT NULL,

                    job_number INTEGER NOT NULL
                        CHECK (job_number >= 1),

                    job_type TEXT NOT NULL CHECK (
                        job_type IN ('regular', 'flaky')
                    ),

                    test_count INTEGER NOT NULL
                        CHECK (test_count >= 0),

                    estimated_duration REAL NOT NULL
                        CHECK (estimated_duration >= 0),

                    duration REAL NOT NULL
                        CHECK (duration >= 0),

                    FOREIGN KEY (run_id)
                        REFERENCES workflow_runs(id)
                        ON DELETE CASCADE,

                    UNIQUE (run_id, job_number)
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
        metrics: dict | None = None,
        job_statistics: list[dict] | None = None,
    ) -> int:
        """Сохраняет запуск, результаты, попытки и статистику."""

        with self.connect() as connection:
            cursor = connection.execute("""
                INSERT INTO workflow_runs (
                    started_at,
                    commit_sha,
                    duration
                )
                VALUES (?, ?, ?)
            """, (
                started_at,
                commit_sha,
                duration,
            ))

            run_id = cursor.lastrowid

            for result in results:
                node_id = result["node_id"]

                # Регистрируем тест только при первом появлении.
                connection.execute("""
                    INSERT INTO tests (
                        node_id,
                        first_seen_at
                    )
                    VALUES (?, ?)
                    ON CONFLICT(node_id) DO NOTHING
                """, (
                    node_id,
                    datetime.now(timezone.utc).isoformat(),
                ))

                test = connection.execute("""
                    SELECT id
                    FROM tests
                    WHERE node_id = ?
                """, (node_id,)).fetchone()

                # Сохраняем первоначальный результат теста.
                cursor = connection.execute("""
                    INSERT INTO test_results (
                        run_id,
                        test_id,
                        duration,
                        status,
                        job_number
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

                # Сохраняем диагностические попытки отдельно.
                for number, attempt in enumerate(
                    result.get("attempts", []),
                    start=1,
                ):
                    connection.execute("""
                        INSERT INTO test_attempts (
                            result_id,
                            attempt_number,
                            duration,
                            status
                        )
                        VALUES (?, ?, ?, ?)
                    """, (
                        result_id,
                        number,
                        attempt["duration"],
                        attempt["status"],
                    ))

            # Статистика необязательна для старых вызовов метода.
            if metrics is not None:
                self._save_metrics(
                    connection,
                    run_id,
                    metrics,
                )

            if job_statistics is not None:
                self._save_job_results(
                    connection,
                    run_id,
                    job_statistics,
                )

            return run_id

    def _save_metrics(
        self,
        connection,
        run_id: int,
        metrics: dict,
    ):
        """Сохраняет общую статистику запуска."""

        # Используем фиксированный список допустимых столбцов.
        columns = (
            "execution_mode",
            "status",
            "job_count",
            "total_tests",
            "passed",
            "failed",
            "skipped",
            "blocking_failures",
            "flaky_failures",
            "known_flaky_count",
            "new_flaky_count",
            "sequential_duration",
            "lpt_duration",
            "round_robin_duration",
            "flaky_duration",
            "estimated_speedup",
            "lpt_improvement",
            "lpt_imbalance",
            "round_robin_imbalance",
            "parallel_duration",
            "total_job_duration",
            "test_duration",
            "retry_count",
            "retry_duration",
        )

        values = [
            metrics[column]
            for column in columns
        ]

        column_names = ", ".join(columns)

        placeholders = ", ".join(
            ["?"] * (len(columns) + 1)
        )

        # Значения передаются через параметры SQL-запроса.
        connection.execute(
            f"""
                INSERT INTO run_metrics (
                    run_id,
                    {column_names}
                )
                VALUES ({placeholders})
            """,
            (run_id, *values),
        )

    def _save_job_results(
        self,
        connection,
        run_id: int,
        job_statistics: list[dict],
    ):
        """Сохраняет статистику отдельных групп."""

        for job in job_statistics:
            connection.execute("""
                INSERT INTO job_results (
                    run_id,
                    job_number,
                    job_type,
                    test_count,
                    estimated_duration,
                    duration
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                run_id,
                job["job_number"],
                job["job_type"],
                job["test_count"],
                job["estimated_duration"],
                job["duration"],
            ))

    def get_history(self) -> list[dict]:
        """Возвращает полную историю тестирования."""

        with self.connect() as connection:
            rows = connection.execute("""
                SELECT
                    r.run_id,
                    t.node_id,
                    r.duration,
                    r.status,
                    r.job_number,
                    w.started_at
                FROM test_results AS r

                JOIN tests AS t
                    ON r.test_id = t.id

                JOIN workflow_runs AS w
                    ON r.run_id = w.id

                ORDER BY r.run_id, r.id
            """).fetchall()

            return [dict(row) for row in rows]

    def get_attempts(self) -> list[dict]:
        """Возвращает историю дополнительных попыток."""

        with self.connect() as connection:
            rows = connection.execute("""
                SELECT
                    r.run_id,
                    t.node_id,
                    r.status AS original_status,
                    a.attempt_number,
                    a.duration,
                    a.status
                FROM test_attempts AS a

                JOIN test_results AS r
                    ON a.result_id = r.id

                JOIN tests AS t
                    ON r.test_id = t.id

                ORDER BY
                    r.run_id,
                    r.id,
                    a.attempt_number
            """).fetchall()

            return [dict(row) for row in rows]

    def get_runs(self) -> list[dict]:
        """Возвращает историю запусков оркестратора."""

        with self.connect() as connection:
            rows = connection.execute("""
                SELECT *
                FROM workflow_runs
                ORDER BY id
            """).fetchall()

            return [dict(row) for row in rows]

    def get_run_metrics(self) -> list[dict]:
        """Возвращает показатели эффективности запусков."""

        with self.connect() as connection:
            rows = connection.execute("""
                SELECT
                    m.*,
                    w.started_at,
                    w.commit_sha,
                    w.duration AS run_duration

                FROM run_metrics AS m

                JOIN workflow_runs AS w
                    ON m.run_id = w.id

                ORDER BY m.run_id
            """).fetchall()

            return [dict(row) for row in rows]

    def get_job_results(
        self,
        run_id: int | None = None,
    ) -> list[dict]:
        """Возвращает статистику всех или выбранных джоб."""

        with self.connect() as connection:
            # При необходимости ограничиваем выборку запуском.
            if run_id is None:
                rows = connection.execute("""
                    SELECT *
                    FROM job_results
                    ORDER BY run_id, job_number
                """).fetchall()

            else:
                rows = connection.execute("""
                    SELECT *
                    FROM job_results
                    WHERE run_id = ?
                    ORDER BY job_number
                """, (run_id,)).fetchall()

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
