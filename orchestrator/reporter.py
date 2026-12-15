class TestReporter:
    """Формирование итогового отчёта тестирования."""

    def summarize(
        self,
        results: list[dict],
        known_flaky: set[str],
        new_flaky: set[str],
    ) -> dict:
        """Анализирует результаты и определяет статус запуска."""

        blocking_failures = []
        flaky_failures = []

        for result in results:
            if result["status"] != "failed":
                continue

            # Учитываем принадлежность к карантину до запуска.
            if result["node_id"] in known_flaky:
                flaky_failures.append(result)
            else:
                blocking_failures.append(result)

        # Падения обычных тестов блокируют успешное завершение.
        if blocking_failures:
            status = "FAILED"
            exit_code = 1
        elif flaky_failures:
            status = "SUCCESS_WITH_WARNINGS"
            exit_code = 0
        else:
            status = "SUCCESS"
            exit_code = 0

        return {
            "status": status,
            "exit_code": exit_code,
            "total": len(results),
            "passed": sum(
                r["status"] == "passed" for r in results
            ),
            "failed": sum(
                r["status"] == "failed" for r in results
            ),
            "skipped": sum(
                r["status"] == "skipped" for r in results
            ),
            "blocking_failures": blocking_failures,
            "flaky_failures": flaky_failures,
            "new_flaky": sorted(new_flaky),
        }

    def print_report(self, summary: dict) -> None:
        """Выводит итоговый отчёт в терминал."""

        print(f"\n{'=' * 60}")
        print("ИТОГОВЫЙ ОТЧЁТ ТЕСТИРОВАНИЯ")
        print(f"{'=' * 60}")

        print(f"Статус: {summary['status']}")
        print(f"Всего тестов: {summary['total']}")
        print(f"Успешных: {summary['passed']}")
        print(f"Неуспешных: {summary['failed']}")
        print(f"Пропущенных: {summary['skipped']}")

        print(
            f"Блокирующих падений: "
            f"{len(summary['blocking_failures'])}"
        )
        print(
            f"Падений известных flaky-тестов: "
            f"{len(summary['flaky_failures'])}"
        )
        print(
            f"Новых flaky-тестов: "
            f"{len(summary['new_flaky'])}"
        )

        # Выводим тесты, требующие внимания разработчика.
        if summary["blocking_failures"]:
            print("\nБЛОКИРУЮЩИЕ ПАДЕНИЯ:")

            for result in summary["blocking_failures"]:
                print(f"\n[FAILED] {result['node_id']}")

                attempts = result.get("attempts", [])

                # Показываем последовательность результатов.
                statuses = [result["status"]]
                statuses.extend(
                    attempt["status"] for attempt in attempts
                )

                print(
                    "  Результаты попыток: "
                    + " -> ".join(statuses)
                )

                if result["node_id"] in summary["new_flaky"]:
                    print("  Обнаружен признак нестабильности.")
                    print("  Карантин со следующего запуска.")
                else:
                    print("  Требуется проверка разработчиком.")

        # Падения карантинных тестов выводим отдельно.
        if summary["flaky_failures"]:
            print("\nПРЕДУПРЕЖДЕНИЯ:")

            for result in summary["flaky_failures"]:
                print(f"[WARNING] {result['node_id']}")

        if summary["new_flaky"]:
            print("\nНОВЫЕ FLAKY-ТЕСТЫ:")

            for node_id in summary["new_flaky"]:
                print(f"[FLAKY] {node_id}")

        print(f"\nКод завершения: {summary['exit_code']}")
        print(f"{'=' * 60}")