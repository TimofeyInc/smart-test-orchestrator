import random
import time

import pytest

from demo_app.application import TaskManager


@pytest.mark.parametrize(
    "failure_probability, delay",
    [
        (0.2, 0.5),
        (0.3, 1.0),
        (0.4, 2.0),
        (0.5, 3.0),
        (0.6, 5.0),
    ],
    ids=["case_01", "case_02", "case_03", "case_04", "case_05"],
)
def test_unstable_operation(failure_probability, delay):
    manager = TaskManager()

    # Имитируем длительную операцию.
    time.sleep(delay)

    # Проверяем реальную функциональность приложения.
    task = manager.add_task("Тестовая задача")
    manager.complete_task(task.id)

    assert manager.get_task(task.id).completed is True

    # Имитируем случайный сбой внешнего сервиса.
    if random.random() < failure_probability:
        pytest.fail("Имитация временного сбоя внешнего сервиса")
