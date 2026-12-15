# Smart Test Orchestrator — команды для демонстрации

## 1. Переход в папку проекта

```powershell
cd D:\VS_Code_Projects\smart-test-orchestrator
```

## 2. Активация виртуального окружения

```powershell
.\.venv\Scripts\Activate.ps1
```

Если активация запрещена:

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope Process
```

## 3. Запуск аналитического дашборда

```powershell
python -m streamlit run dashboard/app.py
```

Адрес: http://localhost:8501

Остановка сервера: Ctrl+C.

## 4. Запуск автоматизированных тестов оркестратора

```powershell
python -m pytest tests/orchestrator -q
```

Ожидаемый результат: 93 passed.

Подробный вывод:

```powershell
python -m pytest tests/orchestrator -v
```

## 5. Обнаружение демонстрационных тестов

```powershell
python -m pytest tests/demo --collect-only -q
```

Ожидаемый результат: 35 обнаруженных тестов.

## 6. Запуск стабильных демонстрационных тестов

```powershell
python -m pytest tests/demo/test_application.py -v
```

## 7. Запуск искусственных flaky-тестов

```powershell
python -m pytest tests/demo/test_flaky.py -v
```

Результат зависит от случайных падений.

## 8. Сравнительный эксперимент LPT и Round Robin

```powershell
python experiments/benchmark.py
```

Эксперимент занимает несколько минут.

## 9. Проверка состояния Git

```powershell
git status
```

Просмотр истории коммитов:

```powershell
git log --oneline -10
```

## 10. Автоматический запуск CI

После изменения файла demo_app/application.py:

```powershell
git add demo_app/application.py
git commit -m "Update demo application"
git push
```

Перейти в GitHub Actions и показать автоматически запущенный workflow.

## 11. Ручной запуск CI

GitHub → Actions → Smart Test Orchestrator → Run workflow.

Стандартные параметры:

- job_count: 3
- reset_history: false
- include_failure: false

## 12. Просмотр сохранённых баз данных

```powershell
Get-ChildItem data -Filter *.db
```

## 13. Установка проекта на другом компьютере

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

После установки запустить тесты оркестратора и Streamlit.