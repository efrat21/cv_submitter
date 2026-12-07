"""Staged migration of existing checkout data into the application data root."""

from __future__ import annotations

import json
import gc
import shutil
import sqlite3
from pathlib import Path
from typing import Iterable

from job_agent.config import (
    atomic_write_json,
    config_path,
    jobs_db_path,
    oauth_client_path,
    gmail_token_path,
    calendar_token_path,
    preferences_path,
    profile_path,
)


def verify_database(path: str | Path) -> None:
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(f"Database not found: {target}")
    connection = sqlite3.connect(target)
    try:
        result = connection.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise sqlite3.DatabaseError("SQLite integrity check failed")
        connection.execute("PRAGMA schema_version").fetchone()
    finally:
        connection.close()


def schema_version(path: str | Path) -> int:
    target = Path(path)
    if not target.is_file():
        return 0
    connection = sqlite3.connect(target)
    try:
        row = connection.execute("PRAGMA user_version").fetchone()
        return int(row[0] if row else 0)
    finally:
        connection.close()


def staged_copy(source: str | Path, destination: str | Path) -> Path:
    source_path = Path(source)
    destination_path = Path(destination)
    if not source_path.is_file():
        raise FileNotFoundError(f"Source file not found: {source_path}")
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    staged = destination_path.with_name(destination_path.name + ".staged")
    shutil.copy2(source_path, staged)
    return staged


def migrate_existing_data(
    source_root: str | Path,
    *,
    target_root: str | Path | None = None,
    confirmed: bool = False,
) -> dict:
    if not confirmed:
        raise PermissionError("Existing data migration requires user confirmation")

    source = Path(source_root)
    target = Path(target_root) if target_root is not None else config_path().parent
    target.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    failed: list[str] = []

    legacy_files = {
        "jobs.db": target / "jobs.db",
        "candidate_profile.json": target / "candidate_profile.json",
        "candidate_preferences.json": target / "candidate_preferences.json",
        "google_oauth_client.json": target / "secrets" / "client_secret.json",
        "gmail_token.json": target / "secrets" / "token_gmail.json",
        "calendar_token.json": target / "secrets" / "token_calendar.json",
    }
    for source_name, destination in legacy_files.items():
        source_path = source / "data" / source_name
        if not source_path.is_file():
            continue
        try:
            staged = staged_copy(source_path, destination)
            if source_name == "jobs.db":
                verify_database(staged)
                backup = target / f"jobs.db.bak-{schema_version(staged)}"
                shutil.copy2(source_path, backup)
            if source_name in {"google_oauth_client.json", "gmail_token.json", "calendar_token.json"}:
                try:
                    staged.chmod(0o600)
                except (AttributeError, OSError):
                    pass
            gc.collect()
            staged.replace(destination)
            copied.append(source_name)
        except Exception as exc:
            failed.append(f"{source_name}: {exc}")

    urls = source / "data" / "daily_urls.txt"
    if urls.is_file():
        try:
            lines = [
                line.strip()
                for line in urls.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.startswith("#")
            ]
            if lines:
                config_file = target / "config.json"
                if config_file.is_file():
                    config = json.loads(config_file.read_text(encoding="utf-8"))
                else:
                    from job_agent.config import default_config
                    config = default_config()
                existing = list(config.get("websites") or [])
                imported: list[str] = []
                for line in lines:
                    url = line.split("|", 1)[0].strip()
                    if url and url not in existing:
                        existing.append(url)
                        imported.append(url)
                config["websites"] = existing
                if config_file.is_file():
                    shutil.copy2(config_file, target / "config.json.bak")
                atomic_write_json(config_file, config)
                copied.append("daily_urls.txt")
        except Exception as exc:
            failed.append(f"daily_urls.txt: {exc}")

    return {"copied": copied, "failed": failed}


def migrate_data(*args, **kwargs):
    return migrate_existing_data(*args, **kwargs)


def check_database_schema(path: str | Path, *, supported_schema: int = 1) -> None:
    """Refuse to open a database newer than this executable understands."""
    current = schema_version(path)
    if current > supported_schema:
        raise RuntimeError(
            f"Database schema {current} is newer than supported schema {supported_schema}. "
            "Restore the newer executable or the pre-migration data backup."
        )
