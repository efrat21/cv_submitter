"""Staged migration of existing checkout data into the application data root."""

from __future__ import annotations

import json
import gc
import logging
import os
import shutil
import sqlite3
import tempfile
import copy
from pathlib import Path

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

log = logging.getLogger(__name__)


def verify_database(path: str | Path) -> None:
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(f"Database not found: {target}")
    connection = sqlite3.connect(target)
    try:
        result = connection.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise sqlite3.DatabaseError("SQLite integrity check failed")
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if version > 1:
            raise RuntimeError(
                f"Database schema {version} is newer than supported schema 1"
            )
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        if "jobs" not in tables:
            raise sqlite3.DatabaseError("SQLite database is missing the jobs table")
        connection.execute("SELECT COUNT(*) FROM jobs").fetchone()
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
    staged_targets: dict[Path, Path] = {}
    source_files = {
        "jobs.db": target / "jobs.db",
        "candidate_profile.json": target / "candidate_profile.json",
        "candidate_preferences.json": target / "candidate_preferences.json",
        "google_oauth_client.json": target / "secrets" / "client_secret.json",
        "gmail_token.json": target / "secrets" / "token_gmail.json",
        "calendar_token.json": target / "secrets" / "token_calendar.json",
    }

    with tempfile.TemporaryDirectory(
        prefix=".migration-", dir=target, ignore_cleanup_errors=True
    ) as temp_name:
        temp_root = Path(temp_name)
        backup_targets: dict[Path, Path | None] = {}
        published: list[Path] = []
        try:
            for source_name, destination in source_files.items():
                source_path = source / "data" / source_name
                if not source_path.is_file():
                    continue
                staged = temp_root / destination.relative_to(target)
                staged.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_path, staged)
                if source_name == "jobs.db":
                    verify_database(staged)
                    source_schema = schema_version(staged)
                    shutil.copy2(
                        source_path,
                        temp_root / f"jobs.db.bak-{source_schema}",
                    )
                    verify_database(staged)
                elif source_name in {
                    "candidate_profile.json",
                    "candidate_preferences.json",
                    "google_oauth_client.json",
                    "gmail_token.json",
                    "calendar_token.json",
                }:
                    json.loads(staged.read_text(encoding="utf-8"))
                if source_name in {
                    "google_oauth_client.json",
                    "gmail_token.json",
                    "calendar_token.json",
                }:
                    try:
                        staged.chmod(0o600)
                    except (AttributeError, OSError):
                        pass
                staged_targets[destination] = staged
                copied.append(source_name)

            urls = source / "data" / "daily_urls.txt"
            if urls.is_file():
                config_file = target / "config.json"
                if config_file.is_file():
                    config = json.loads(config_file.read_text(encoding="utf-8"))
                    if not isinstance(config, dict):
                        raise ValueError("Existing config.json must be an object")
                    config_backup_data = copy.deepcopy(config)
                else:
                    from job_agent.config import default_config

                    config = default_config()
                    config_backup_data = copy.deepcopy(config)
                existing = config.setdefault("websites", [])
                if not isinstance(existing, list):
                    raise ValueError("Existing config websites must be a list")
                for line in urls.read_text(encoding="utf-8").splitlines():
                    clean = line.strip()
                    if not clean or clean.startswith("#"):
                        continue
                    url = clean.split("|", 1)[0].strip()
                    if url and url not in existing:
                        existing.append(url)
                staged_config = temp_root / "config.json"
                atomic_write_json(staged_config, config)
                staged_targets[config_file] = staged_config
                staged_config_backup = temp_root / "config.json.bak"
                atomic_write_json(staged_config_backup, config_backup_data)
                staged_targets[target / "config.json.bak"] = staged_config_backup
                copied.append("daily_urls.txt")

            db_backup = next(temp_root.glob("jobs.db.bak-*"), None)
            if db_backup is not None:
                staged_targets[target / db_backup.name] = db_backup
            if (
                (target / "config.json").is_file()
                and target / "config.json" in staged_targets
                and target / "config.json.bak" not in staged_targets
            ):
                config_backup = temp_root / "config.json.bak"
                shutil.copy2(target / "config.json", config_backup)
                staged_targets[target / "config.json.bak"] = config_backup

            for destination, staged in staged_targets.items():
                destination.parent.mkdir(parents=True, exist_ok=True)
                existing_backup: Path | None = None
                if destination.exists():
                    existing_backup = temp_root / "active-backups" / destination.relative_to(target)
                    existing_backup.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(destination, existing_backup)
                backup_targets[destination] = existing_backup
                gc.collect()
                os.replace(staged, destination)
                published.append(destination)
        except Exception as exc:
            rollback_errors: list[str] = []
            for destination in reversed(published):
                try:
                    old = backup_targets[destination]
                    if old is None:
                        destination.unlink(missing_ok=True)
                    else:
                        shutil.copy2(old, destination)
                except OSError as rollback_error:
                    rollback_errors.append(
                        f"could not restore {destination.name}: {rollback_error}"
                    )
            failures = [str(exc), *rollback_errors]
            return {"copied": [], "failed": failures}

    if copied:
        log.info(
            "Existing data migration completed: copied=%s db_schema=%s",
            ",".join(copied),
            schema_version(target / "jobs.db") if (target / "jobs.db").is_file() else "n/a",
        )
    return {"copied": copied, "failed": []}


def migrate_data(*args, **kwargs):
    return migrate_existing_data(*args, **kwargs)


def check_database_schema(path: str | Path, *, supported_schema: int = 1) -> None:
    """Refuse to open a database newer than this executable understands."""
    current = schema_version(path)
    if current > supported_schema:
        raise RuntimeError(
            f"Database schema {current} is newer than supported schema {supported_schema}. "
            "Restore the previous executable or the pre-migration data backup."
        )
