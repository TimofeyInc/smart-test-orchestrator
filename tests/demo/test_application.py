import time

import pytest

from demo_app.application import TaskManager


@pytest.fixture
def manager():
    # Каждый тест получает независимый экземпляр TaskManager.
    return TaskManager()


# Создание задач — 5 тестов.

@pytest.mark.parametrize("title, delay", [
    ("Изучить Python", 0.1),
    ("Написать отчёт", 0.3),
    ("Проверить код", 1.0),
    ("Подготовить презентацию", 4.0),
    ("Запустить тестирование", 8.0),
])
def test_add_task(manager, title, delay):
    time.sleep(delay)

    task = manager.add_task(title)

    assert task.id == 1
    assert task.title == title
    assert task.completed is False


# Проверка некорректных названий — 5 тестов.

@pytest.mark.parametrize("title, delay", [
    ("", 0.2),
    ("   ", 0.5),
    (None, 1.5),
    (123, 2.0),
    ("\t\n", 5.0),
])
def test_invalid_title(manager, title, delay):
    time.sleep(delay)

    # Проверяем, что приложение отклоняет некорректные данные.
    with pytest.raises(ValueError):
        manager.add_task(title)


# Получение задач — 5 тестов.

@pytest.mark.parametrize("count, delay", [
    (1, 0.1),
    (2, 0.4),
    (5, 1.0),
    (10, 3.0),
    (20, 6.0),
])
def test_get_task(manager, count, delay):
    time.sleep(delay)

    for i in range(count):
        manager.add_task(f"Задача {i + 1}")

    task = manager.get_task(count)

    assert task.id == count
    assert task.title == f"Задача {count}"


# Переименование задач — 5 тестов.

@pytest.mark.parametrize("new_title, delay", [
    ("Новое название", 0.2),
    ("Обновлённая задача", 0.5),
    ("  Название с пробелами  ", 2.0),
    ("Задача № 1", 4.0),
    ("Task updated", 7.0),
])
def test_rename_task(manager, new_title, delay):
    time.sleep(delay)

    task = manager.add_task("Старое название")
    manager.rename_task(task.id, new_title)

    assert manager.get_task(task.id).title == new_title.strip()


# Завершение задач — 5 тестов.

@pytest.mark.parametrize("count, delay", [
    (1, 0.1),
    (2, 0.3),
    (3, 1.5),
    (5, 3.0),
    (10, 5.0),
])
def test_complete_task(manager, count, delay):
    time.sleep(delay)

    for i in range(count):
        task = manager.add_task(f"Задача {i + 1}")
        manager.complete_task(task.id)

    # Все созданные задачи должны быть завершены.
    assert len(manager.filter_tasks(True)) == count
    assert len(manager.filter_tasks(False)) == 0


# Удаление задач — 5 тестов.

@pytest.mark.parametrize("count, delay", [
    (1, 0.2),
    (2, 0.4),
    (3, 2.0),
    (5, 4.0),
    (10, 6.0),
])
def test_delete_task(manager, count, delay):
    time.sleep(delay)

    for i in range(count):
        manager.add_task(f"Задача {i + 1}")

    manager.delete_task(count)

    assert len(manager.get_all_tasks()) == count - 1

    with pytest.raises(KeyError):
        manager.get_task(count)
