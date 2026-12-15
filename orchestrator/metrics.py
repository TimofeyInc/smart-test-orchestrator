
class MetricsCalculator:
    """Расчёт показателей эффективности оркестратора."""

    @staticmethod
    def calculate_improvement(
        baseline: float,
        optimized: float,
    ) -> float:
        """Рассчитывает процент сокращения времени."""

        # Защищаем вычисления от деления на ноль.
        if baseline <= 0:
            return 0.0

        return (baseline - optimized) / baseline * 100

    @staticmethod
    def calculate_speedup(
        sequential: float,
        parallel: float,
    ) -> float:
        """Рассчитывает коэффициент ускорения."""

        if parallel <= 0:
            return 0.0

        return sequential / parallel

    @staticmethod
    def calculate_imbalance(
        durations: list[float],
    ) -> float:
        """Рассчитывает неравномерность загрузки групп."""

        if not durations:
            return 0.0

        maximum = max(durations)

        if maximum <= 0:
            return 0.0

        # Сравниваем наиболее и наименее загруженные группы.
        return (maximum - min(durations)) / maximum * 100

    def calculate_plan_metrics(self, plan: dict) -> dict:
        """Рассчитывает прогнозируемую эффективность плана."""

        lpt_loads = [
            job["estimated_duration"]
            for job in plan["jobs"]
        ]

        round_robin_loads = [
            job["estimated_duration"]
            for job in plan["round_robin_jobs"]
        ]

        flaky_duration = plan["flaky_job"]["estimated_duration"]

        # Учитываем изолированную группу в обоих алгоритмах.
        lpt_duration = max(
            max(lpt_loads, default=0.0),
            flaky_duration,
        )

        round_robin_duration = max(
            max(round_robin_loads, default=0.0),
            flaky_duration,
        )

        sequential_duration = sum(
            plan["estimates"].values()
        )

        return {
            "sequential_duration": sequential_duration,
            "lpt_duration": lpt_duration,
            "round_robin_duration": round_robin_duration,
            "flaky_duration": flaky_duration,

            "estimated_speedup": self.calculate_speedup(
                sequential_duration,
                lpt_duration,
            ),

            "lpt_improvement": self.calculate_improvement(
                round_robin_duration,
                lpt_duration,
            ),

            "lpt_imbalance": self.calculate_imbalance(
                lpt_loads,
            ),

            "round_robin_imbalance": self.calculate_imbalance(
                round_robin_loads,
            ),
        }

    def calculate_execution_metrics(
        self,
        results: list[dict],
        job_statistics: list[dict],
    ) -> dict:
        """Рассчитывает показатели выполненного тестирования."""

        job_durations = [
            job["duration"]
            for job in job_statistics
        ]

        # Находим длительность самой долгой группы.
        parallel_duration = max(
            job_durations,
            default=0.0,
        )

        total_job_duration = sum(job_durations)

        # Основные результаты не включают повторные попытки.
        test_duration = sum(
            result["duration"]
            for result in results
        )

        retry_count = sum(
            len(result.get("attempts", []))
            for result in results
        )

        retry_duration = sum(
            attempt["duration"]
            for result in results
            for attempt in result.get("attempts", [])
        )

        return {
            "total_tests": len(results),

            "passed": sum(
                result["status"] == "passed"
                for result in results
            ),

            "failed": sum(
                result["status"] == "failed"
                for result in results
            ),

            "skipped": sum(
                result["status"] == "skipped"
                for result in results
            ),

            "parallel_duration": parallel_duration,
            "total_job_duration": total_job_duration,
            "test_duration": test_duration,
            "retry_count": retry_count,
            "retry_duration": retry_duration,
        }
