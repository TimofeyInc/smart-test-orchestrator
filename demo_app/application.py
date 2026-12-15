# Демонстрационное приложение для проверки CI-оркестратора.
from dataclasses import dataclass


@dataclass
class Task:
    """Модель задачи."""

    id: int
    title: str
    completed: bool = False


class TaskManager:
    """Управление списком задач."""

    def __init__(self):
        self._tasks: dict[int, Task] = {}
        self._next_id = 1

    @staticmethod
    def _validate_title(title: str) -> str:
        # Проверяем название перед созданием или изменением задачи.
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Название задачи не может быть пустым")

        return title.strip()

    def add_task(self, title: str) -> Task:
        title = self._validate_title(title)

        task = Task(id=self._next_id, title=title)
        self._tasks[task.id] = task

        # Каждая новая задача получает уникальный идентификатор.
        self._next_id += 1

        return task

    def get_task(self, task_id: int) -> Task:
        if task_id not in self._tasks:
            raise KeyError(f"Задача {task_id} не найдена")

        return self._tasks[task_id]

    def get_all_tasks(self) -> list[Task]:
        return list(self._tasks.values())

    def rename_task(self, task_id: int, title: str) -> Task:
        task = self.get_task(task_id)
        task.title = self._validate_title(title)

        return task

    def complete_task(self, task_id: int) -> Task:
        task = self.get_task(task_id)
        task.completed = True

        return task

    def delete_task(self, task_id: int) -> None:
        # Проверяем существование задачи перед удалением.
        self.get_task(task_id)
        del self._tasks[task_id]

    def filter_tasks(self, completed: bool) -> list[Task]:
        return [
            task for task in self._tasks.values()
            if task.completed == completed
        ]
