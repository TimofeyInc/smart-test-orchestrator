import json
import subprocess
import sys
import tempfile

from pathlib import Path

import pytest


class TestCollector:
    """Плагин pytest для сбора идентификаторов тестов."""

    def __init__(self):
        self.node_ids: list[str] = []

    def pytest_collection_finish(self, session):
        # Хук вызывается после завершения обнаружения тестов.
        self.node_ids = [
            item.nodeid for item in session.items
        ]


def collect_tests(test_path: str) -> list[str]:
    """Обнаруживает тесты без их выполнения."""

    collector = TestCollector()

    exit_code = pytest.main(
        [test_path, "--collect-only", "-q"],
        plugins=[collector],
    )

    if exit_code == pytest.ExitCode.NO_TESTS_COLLECTED:
        return []

    # Ошибки обнаружения не должны приводить к неполному распределению.
    if exit_code != pytest.ExitCode.OK:
        raise RuntimeError(
            f"Ошибка обнаружения тестов. Код: {exit_code}"
        )

    return collector.node_ids


class ResultCollector:
    """Плагин pytest для сбора результатов выполнения."""

    def __init__(self):
        self.results: dict[str, dict] = {}

    def pytest_runtest_logreport(self, report):
        # Pytest формирует отчёт для каждой фазы теста.
        node_id = report.nodeid

        if node_id not in self.results:
            self.results[node_id] = {
                "node_id": node_id,
                "duration": 0.0,
                "status": "passed",
            }

        result = self.results[node_id]

        # Учитываем подготовку, выполнение и завершение теста.
        result["duration"] += report.duration

        # Ошибка любой фазы означает неуспешный результат.
        if report.failed:
            result["status"] = "failed"
        elif report.skipped and result["status"] != "failed":
            result["status"] = "skipped"


def run_tests(node_ids: list[str]) -> list[dict]:
    """Выполняет выбранные тесты и возвращает результаты."""

    # Пустой список не должен запускать все тесты проекта.
    if not node_ids:
        return []

    collector = ResultCollector()

    exit_code = pytest.main(
        [*node_ids, "-q", "--tb=short"],
        plugins=[collector],
    )

    # Падение отдельных тестов является штатной ситуацией.
    if exit_code not in (
        pytest.ExitCode.OK,
        pytest.ExitCode.TESTS_FAILED,
    ):
        raise RuntimeError(
            f"Ошибка запуска тестов. Код: {exit_code}"
        )

    # Проверяем полноту полученных результатов.
    if set(collector.results) != set(node_ids):
        raise RuntimeError(
            "Получены неполные результаты тестирования"
        )

    return list(collector.results.values())


def run_isolated_test(node_id: str) -> dict:
    """Выполняет один тест в отдельном процессе Python."""

    # Создаём временный каталог для передачи результата.
    with tempfile.TemporaryDirectory() as directory:
        result_path = Path(directory) / "result.json"

        # Используем Python из текущего виртуального окружения.
        process = subprocess.run(
            [
                sys.executable,
                "-m",
                "orchestrator.collector",
                node_id,
                str(result_path),
            ],
            check=False,
        )

        # Проверяем успешность работы дочернего процесса.
        if process.returncode != 0 or not result_path.exists():
            raise RuntimeError(
                f"Ошибка изолированного запуска: {node_id}"
            )

        with result_path.open("r", encoding="utf-8") as file:
            result = json.load(file)

        if result["node_id"] != node_id:
            raise RuntimeError(
                "Получен результат другого теста"
            )

        return result


def retry_failed_tests(
    results: list[dict],
    known_flaky: set[str],
    max_retries: int = 2,
) -> list[dict]:
    """Повторно выполняет упавшие неизвестные flaky-тесты."""

    if max_retries < 0:
        raise ValueError(
            "Количество повторов не может быть отрицательным"
        )

    for result in results:
        node_id = result["node_id"]
        result["attempts"] = []

        # Успешные и пропущенные тесты не повторяем.
        if result["status"] != "failed":
            continue

        # Известные flaky-тесты не требуют повторной диагностики.
        if node_id in known_flaky:
            continue

        for number in range(1, max_retries + 1):
            print(
                f"\nПовторная попытка {number}/{max_retries}: "
                f"{node_id}",
                flush=True,
            )

            attempt = run_isolated_test(node_id)

            # Сохраняем попытку отдельно от основного результата.
            result["attempts"].append({
                "duration": attempt["duration"],
                "status": attempt["status"],
            })

            print(
                f"Результат попытки: {attempt['status']} | "
                f"{attempt['duration']:.3f} сек."
            )

            # Успешный повтор является признаком нестабильности.
            if attempt["status"] == "passed":
                print("Обнаружен признак flaky-теста")
                break

    return results


def isolated_worker():
    """Точка входа для дочернего процесса."""

    if len(sys.argv) != 3:
        raise ValueError(
            "Необходимо передать идентификатор теста и путь отчёта"
        )

    node_id = sys.argv[1]
    result_path = Path(sys.argv[2])

    results = run_tests([node_id])

    # Передаём структурированный результат родительскому процессу.
    with result_path.open("w", encoding="utf-8") as file:
        json.dump(
            results[0],
            file,
            ensure_ascii=False,
            indent=4,
        )


if __name__ == "__main__":
    isolated_worker()
