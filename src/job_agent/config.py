"""Configuration and runtime path settings for DEV.BG Job Agent."""

from __future__ import annotations

import os
import sys
from pathlib import Path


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


BASE_DIR = frozen_base_dir()
DATA_DIR = resolve_data_dir()
DEFAULT_DB_PATH = DATA_DIR / "jobs.db"

# Scraper configuration
DEFAULT_JOBS_URL = "https://dev.bg/company/jobs/ml-ai-data/"
DEFAULT_MAX_JOBS = 10
DEFAULT_MAX_PAGES = 1
