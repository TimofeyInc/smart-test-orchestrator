# Smart Test Orchestrator — инструкция для демонстрации

## 1. Переход в папку проекта

```powershell
cd D:\VS_Code_Projects\smart-test-orchestrator
```

## 2. Активация виртуального окружения

```powershell
.\.venv\Scripts\Activate.ps1
```

Если выполнение скриптов запрещено:

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope Process
```

После этого повторить активацию.

## 3. Запуск аналитического дашборда

```powershell
python -m streamlit run dashboard/app.py
```

Адрес: http://localhost:8501

Остановка сервера: Ctrl+C.

## 4. Синхронизация истории с GitHub Actions

Проверка GitHub CLI:

```powershell
gh --version
gh auth status
```

При необходимости установка:

```powershell
winget install --id GitHub.cli
```

Авторизация:

```powershell
gh auth login
```

Просмотр последних запусков:

```powershell
gh run list --repo TimofeyInc/smart-test-orchestrator --limit 5
```

Обновление дашборда:

1. Дождаться завершения workflow.
2. Перейти в Streamlit.
3. Нажать «Получить историю из GitHub».
4. Дождаться сообщения об успешном обновлении.

База автоматически сохраняется в data/cloud_history_latest.db и выбирается в интерфейсе.

Ручное скачивание артефактов не требуется.

## 5. Ручной запуск CI

GitHub → Actions → Smart Test Orchestrator → Run workflow.

Стандартные параметры:

- job_count: 3
- reset_history: false
- include_failure: false

Дополнительные сценарии:

- job_count: 5 — изменение количества параллельных групп.
- reset_history: true — запуск с чистой историей.
- include_failure: true — проверка обработки блокирующего падения.

Для обычной демонстрации не сбрасывать накопленную историю.

## 6. Автоматический запуск CI

Внести небольшое изменение в demo_app/application.py, например добавить комментарий.

```powershell
git add demo_app/application.py
git commit -m "Demonstration update"
git push
```

Перейти в GitHub Actions и показать автоматически запущенный workflow.

## 7. Проверка тестов оркестратора

```powershell
python -m pytest tests/orchestrator -q
```

Ожидаемый результат: 93 passed.

Подробный вывод:

```powershell
python -m pytest tests/orchestrator -v
```

## 8. Обнаружение демонстрационных тестов

```powershell
python -m pytest tests/demo --collect-only -q
```

Ожидаемый результат: 35 обнаруженных тестов.

## 9. Запуск стабильных тестов

```powershell
python -m pytest tests/demo/test_application.py -v
```

## 10. Запуск нестабильных тестов

```powershell
python -m pytest tests/demo/test_flaky.py -v
```

Результат зависит от случайных падений.

## 11. Сравнительный эксперимент

```powershell
python experiments/benchmark.py
```

Эксперимент занимает несколько минут. На защите рекомендуется показывать заранее сохранённые результаты.

Результаты проведённого эксперимента:

- Последовательное выполнение: 69,784 сек.
- Среднее максимальное время группы LPT: 23,320 сек.
- Среднее максимальное время группы Round Robin: 26,312 сек.
- Преимущество LPT по максимальному времени группы: 11,37%.
- Ускорение по полному времени параллельного эксперимента LPT: 2,961 раза.
- Дисбаланс LPT: 0,07%.
- Дисбаланс Round Robin: 19,01%.

## 12. Просмотр сохранённых баз данных

```powershell
Get-ChildItem data -Filter *.db
```

Актуальная облачная история:

data/cloud_history_latest.db

При отсутствии интернета можно выбрать ранее сохранённую базу в дашборде.

## 13. Проверка состояния Git

```powershell
git status
git log --oneline -10
```

## 14. Установка на другом компьютере

Необходимо наличие Python 3.11.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Для синхронизации с GitHub дополнительно установить GitHub CLI и выполнить авторизацию.

Для просмотра локальных баз GitHub CLI не требуется.

## 15. Сценарий демонстрации

1. Показать структуру проекта в VS Code.
2. Показать ручной или автоматический запуск CI.
3. Продемонстрировать параллельные группы и карантинную группу.
4. Показать итоговый отчёт выполнения.
5. Перейти в Streamlit.
6. Нажать «Получить историю из GitHub».
7. Продемонстрировать вкладки:
   - Обзор.
   - История запусков.
   - Распределение тестов.
   - Flaky-тесты.
8. Показать результаты сравнительного эксперимента.

## 16. Подготовка к защите

- [ ] Открыть презентацию и демонстрационное видео.
- [ ] Открыть проект в VS Code.
- [ ] Активировать виртуальное окружение.
- [ ] Проверить авторизацию GitHub CLI.
- [ ] Открыть GitHub Actions.
- [ ] Запустить Streamlit.
- [ ] Синхронизировать актуальную историю.
- [ ] Проверить наличие резервных локальных баз.
- [ ] Открыть DEMO.md в отдельной вкладке.

При отсутствии интернета использовать сохранённую историю и заранее записанное демонстрационное видео.