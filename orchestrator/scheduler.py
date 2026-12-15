from collections import defaultdict
from statistics import mean


class TestScheduler:
    """Планирование параллельного выполнения тестов."""

    def __init__(
        self,
        job_count: int = 3,
        history_window: int = 10,
        default_duration: float = 1.0,
    ):
        # Проверяем параметры планировщика.
        if job_count < 1:
            raise ValueError("Количество джоб должно быть положительным")

        if history_window < 1:
            raise ValueError("Размер окна должен быть положительным")

        if default_duration <= 0:
            raise ValueError("Длительность должна быть положительной")

        self.job_count = job_count
        self.history_window = history_window
        self.default_duration = default_duration

    def estimate_durations(
        self,
        node_ids: list[str],
        history: list[dict],
    ) -> dict[str, float]:
        """Оценивает длительность выполнения каждого теста."""

        grouped_history = defaultdict(list)

        # Пропущенные тесты не отражают реальное время выполнения.
        for result in history:
            if result["status"] != "skipped":
                grouped_history[result["node_id"]].append(result)

        estimates = {}

        for node_id in node_ids:
            results = grouped_history[node_id]

            # Используем последние доступные результаты теста.
            recent_results = sorted(
                results,
                key=lambda result: result["run_id"],
            )[-self.history_window:]

            if recent_results:
                estimates[node_id] = mean(
                    result["duration"]
                    for result in recent_results
                )

        # Для новых тестов используем среднюю известную длительность.
        fallback = (
            mean(estimates.values())
            if estimates
            else self.default_duration
        )

        for node_id in node_ids:
            estimates.setdefault(node_id, fallback)

        return estimates

    def create_jobs(self) -> list[dict]:
        """Создаёт пустые группы для параллельного выполнения."""

        return [
            {
                "job_number": number,
                "tests": [],
                "estimated_duration": 0.0,
            }
            for number in range(1, self.job_count + 1)
        ]

    def distribute_lpt(
        self,
        node_ids: list[str],
        estimates: dict[str, float],
    ) -> list[dict]:
        """Распределяет тесты по алгоритму LPT."""

        jobs = self.create_jobs()

        # Сначала назначаем наиболее длительные тесты.
        sorted_tests = sorted(
            node_ids,
            key=lambda node_id: estimates[node_id],
            reverse=True,
        )

        for node_id in sorted_tests:
            # Выбираем джобу с минимальной текущей загрузкой.
            job = min(
                jobs,
                key=lambda item: item["estimated_duration"],
            )

            job["tests"].append(node_id)
            job["estimated_duration"] += estimates[node_id]

        return jobs

    def distribute_round_robin(
        self,
        node_ids: list[str],
        estimates: dict[str, float],
    ) -> list[dict]:
        """Распределяет тесты по очереди между джобами."""

        jobs = self.create_jobs()

        for index, node_id in enumerate(node_ids):
            # Циклически выбираем следующую джобу.
            job = jobs[index % self.job_count]

            job["tests"].append(node_id)
            job["estimated_duration"] += estimates[node_id]

        return jobs

    def create_plan(
        self,
        node_ids: list[str],
        history: list[dict],
        flaky_tests: set[str],
    ) -> dict:
        """Формирует полный план выполнения тестов."""

        estimates = self.estimate_durations(
            node_ids,
            history,
        )

        # Разделяем обычные и нестабильные тесты.
        regular_tests = [
            node_id for node_id in node_ids
            if node_id not in flaky_tests
        ]

        isolated_tests = [
            node_id for node_id in node_ids
            if node_id in flaky_tests
        ]

        jobs = self.distribute_lpt(
            regular_tests,
            estimates,
        )

        # Формируем отдельную группу нестабильных тестов.
        flaky_job = {
            "job_number": self.job_count + 1,
            "tests": isolated_tests,
            "estimated_duration": sum(
                estimates[node_id]
                for node_id in isolated_tests
            ),
        }

        # Сохраняем альтернативное распределение для сравнения.
        round_robin_jobs = self.distribute_round_robin(
            regular_tests,
            estimates,
        )

        return {
            "estimates": estimates,
            "jobs": jobs,
            "flaky_job": flaky_job,
            "round_robin_jobs": round_robin_jobs,
        }
