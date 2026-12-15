from collections import defaultdict


class FlakyDetector:
    """Обнаружение нестабильных тестов по истории и повторам."""

    def __init__(
        self,
        history_window: int = 10,
        min_failures: int = 2,
        failure_threshold: float = 0.2,
    ):
        # Проверяем корректность параметров алгоритма.
        if history_window < 2:
            raise ValueError("Размер окна должен быть не менее 2")

        if min_failures < 1:
            raise ValueError("Количество падений должно быть положительным")

        if not 0 < failure_threshold < 1:
            raise ValueError("Порог должен находиться между 0 и 1")

        self.history_window = history_window
        self.min_failures = min_failures
        self.failure_threshold = failure_threshold

    def detect(
        self,
        history: list[dict],
        attempts: list[dict],
    ) -> dict[str, dict]:
        """Возвращает обнаруженные flaky-тесты и их статистику."""

        grouped_history = defaultdict(list)
        grouped_attempts = defaultdict(list)

        # Группируем основные результаты по идентификаторам тестов.
        for result in history:
            grouped_history[result["node_id"]].append(result)

        for attempt in attempts:
            grouped_attempts[attempt["node_id"]].append(attempt)

        flaky_tests = {}

        for node_id, results in grouped_history.items():
            # Используем только последние результаты данного теста.
            recent_results = sorted(
                results,
                key=lambda result: result["run_id"],
            )[-self.history_window:]

            passed = sum(
                result["status"] == "passed"
                for result in recent_results
            )

            failed = sum(
                result["status"] == "failed"
                for result in recent_results
            )

            # Пропущенные тесты не участвуют в расчёте доли ошибок.
            total = passed + failed
            failure_rate = failed / total if total else 0.0

            detected_by_history = (
                passed > 0
                and failed >= self.min_failures
                and failure_rate >= self.failure_threshold
            )

            recent_run_ids = {
                result["run_id"]
                for result in recent_results
            }

            # Учитываем повторы только в пределах текущего окна истории.
            recent_attempts = [
                attempt
                for attempt in grouped_attempts[node_id]
                if attempt["run_id"] in recent_run_ids
            ]

            detected_by_retry = any(
                attempt["original_status"] == "failed"
                and attempt["status"] == "passed"
                for attempt in recent_attempts
            )

            # Достаточно выполнения одного из двух критериев.
            if detected_by_history or detected_by_retry:
                reasons = []

                if detected_by_history:
                    reasons.append("history")

                if detected_by_retry:
                    reasons.append("retry")

                flaky_tests[node_id] = {
                    "node_id": node_id,
                    "passed": passed,
                    "failed": failed,
                    "total": total,
                    "failure_rate": failure_rate,
                    "reasons": reasons,
                }

        return flaky_tests
