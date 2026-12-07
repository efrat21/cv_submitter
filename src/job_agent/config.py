"""Configuration and runtime path settings for DEV.BG Job Agent."""

from __future__ import annotations

import os
import sys
import json
import tempfile
from pathlib import Path
from typing import Any, Dict


def frozen_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent.parent


def resolve_data_dir(explicit: str | os.PathLike[str] | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env_value = os.environ.get("JOB_AGENT_DATA_DIR")
    if env_value:
        return Path(env_value).expanduser().resolve()
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return (Path(local_app_data).expanduser() / "JobAgent").resolve()
    return (Path.home() / ".job-agent").resolve()


def set_data_dir(path: str | os.PathLike[str] | None = None) -> Path:
    resolved = resolve_data_dir(path)
    resolved.mkdir(parents=True, exist_ok=True)
    os.environ["JOB_AGENT_DATA_DIR"] = str(resolved)
    global DATA_DIR, DEFAULT_DB_PATH
    DATA_DIR = resolved
    DEFAULT_DB_PATH = resolved / "jobs.db"
    return resolved


def jobs_db_path() -> Path:
    return resolve_data_dir() / "jobs.db"


def profile_path() -> Path:
    return resolve_data_dir() / "candidate_profile.json"


def preferences_path() -> Path:
    return resolve_data_dir() / "candidate_preferences.json"


def daily_urls_path() -> Path:
    return resolve_data_dir() / "daily_urls.txt"


def cv_path(filename: str = "cv.txt") -> Path:
    return resolve_data_dir() / "cv" / filename


def default_cv_upload_path() -> Path:
    configured = load_config().get("cv_upload_path")
    if isinstance(configured, str) and configured.strip():
        return Path(configured).expanduser()
    return cv_path("candidate.pdf")


def letters_dir() -> Path:
    return resolve_data_dir() / "letters"


def oauth_client_path() -> Path:
    return resolve_data_dir() / "secrets" / "client_secret.json"


def gmail_token_path() -> Path:
    return resolve_data_dir() / "secrets" / "token_gmail.json"


def calendar_token_path() -> Path:
    return resolve_data_dir() / "secrets" / "token_calendar.json"


def logs_dir() -> Path:
    return resolve_data_dir() / "logs"


def config_path() -> Path:
    return resolve_data_dir() / "config.json"


def browsers_dir() -> Path:
    return resolve_data_dir() / "browsers"


def default_config() -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "name": "",
        "email": "",
        "cv_upload_path": "",
        "websites": [],
        "remote": {
            "chat": False,
            "evaluation": False,
            "cover_letter": True,
        },
        "providers": {
            "chat": "ollama",
            "evaluation": "ollama",
            "cover_letter": "off",
        },
        "google": {
            "gmail": False,
            "calendar": False,
        },
    }


def load_config(path: str | os.PathLike[str] | None = None) -> Dict[str, Any]:
    target = Path(path) if path is not None else config_path()
    if not target.is_file():
        return default_config()
    data = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("config.json must contain a JSON object")
    version = data.get("schema_version", 1)
    if not isinstance(version, int):
        raise ValueError("config.json has invalid schema_version")
    if version > 1:
        raise RuntimeError(
            f"Config schema {version} is newer than supported schema 1. "
            "Restore the previous executable or config.json.bak."
        )
    if version < 1:
        if target.is_file():
            backup = target.with_name("config.json.bak")
            if not backup.exists():
                import shutil
                shutil.copy2(target, backup)
        data["schema_version"] = 1
        atomic_write_json(target, data)
    defaults = default_config()
    for key, value in defaults.items():
        data.setdefault(key, value.copy() if isinstance(value, dict) else value)
    if isinstance(data.get("remote"), dict):
        for key, value in defaults["remote"].items():
            data["remote"].setdefault(key, value)
    if isinstance(data.get("providers"), dict):
        for key, value in defaults["providers"].items():
            data["providers"].setdefault(key, value)
    if isinstance(data.get("google"), dict):
        for key, value in defaults["google"].items():
            data["google"].setdefault(key, value)
    return data


def atomic_write_json(path: str | os.PathLike[str], data: Dict[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def save_config(config: Dict[str, Any], path: str | os.PathLike[str] | None = None) -> None:
    target = Path(path) if path is not None else config_path()
    saved = dict(config)
    saved.setdefault("schema_version", 1)
    atomic_write_json(target, saved)


BASE_DIR = frozen_base_dir()
DATA_DIR = resolve_data_dir()
DEFAULT_DB_PATH = DATA_DIR / "jobs.db"

# Scraper configuration
DEFAULT_JOBS_URL = "https://dev.bg/company/jobs/ml-ai-data/"
DEFAULT_MAX_JOBS = 10
DEFAULT_MAX_PAGES = 1
