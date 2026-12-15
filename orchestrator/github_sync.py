"""Загрузка последней доступной истории GitHub Actions."""
import json
import shutil
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

REPOSITORY = "TimofeyInc/smart-test-orchestrator"


def gh(*args):
    """Выполняет GitHub CLI без оболочки и с ограничением времени."""
    if not shutil.which("gh"):
        raise RuntimeError("Установите GitHub CLI и перезапустите VS Code.")
    result = subprocess.run(
        ["gh", *args], capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=90,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Ошибка GitHub CLI")
    return result.stdout


def sync_history(data_dir):
    """Заменяет локальную копию только после проверки скачанной базы."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    destination = data_dir / "cloud_history_latest.db"
    runs = json.loads(gh(
        "run", "list", "--repo", REPOSITORY, "--workflow", "tests.yml",
        "--branch", "main", "--status", "completed", "--limit", "30",
        "--json", "databaseId,url",
    ))
    # Учитываем завершённые запуски независимо от итогового статуса.
    for run in runs:
        run_id = run["databaseId"]
        artifacts = json.loads(gh(
            "api", "--paginate", "--slurp",
            f"repos/{REPOSITORY}/actions/runs/{run_id}/artifacts?per_page=100",
        ))
        available = [a for page in artifacts for a in page["artifacts"]
                     if not a["expired"] and a["name"].startswith("test-history-")]
        if not available:
            continue
        artifact = max(available, key=lambda a: a["id"])
        # Временная папка на том же диске позволяет атомарно заменить файл.
        with tempfile.TemporaryDirectory(dir=data_dir) as temporary:
            gh("run", "download", str(run_id), "--repo", REPOSITORY,
               "--name", artifact["name"], "--dir", temporary)
            source = Path(temporary) / "ci_history.db"
            if not source.is_file() or not source.stat().st_size:
                raise RuntimeError("В артефакте отсутствует база истории.")
            with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
                if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise RuntimeError("Скачанная база повреждена.")
                if not connection.execute("SELECT COUNT(*) FROM workflow_runs").fetchone()[0]:
                    raise RuntimeError("Скачанная история пуста.")
            source.replace(destination)
        return run
    raise RuntimeError("В последних 30 завершённых запусках нет доступной истории.")
