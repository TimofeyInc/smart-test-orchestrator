import time

from demo_app.application import TaskManager


def test_permanent_failure():
    """Имитирует постоянную ошибку приложения."""

    manager = TaskManager()

    # Имитируем длительность операции.
    time.sleep(1.0)

    task = manager.add_task("Тестовая задача")

    # Намеренно проверяем неверное ожидаемое значение.
    # Тест должен завершаться ошибкой при каждом запуске.
    assert task.completed is True