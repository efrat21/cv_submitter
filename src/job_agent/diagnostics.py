"""Diagnostics, redacted log export, and browser setup."""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import subprocess
import sys
import zipfile
import urllib.request
import urllib.error
from pathlib import Path
from typing import Iterable

from job_agent.config import (
    browsers_dir,
    jobs_db_path,
    load_config,
    logs_dir,
    oauth_client_path,
    gmail_token_path,
    calendar_token_path,
)


SECRET_RE = re.compile(
    r"(?i)(authorization\s*[:=]\s*bearer\s+|api[_-]?key\s*[:=]\s*|"
    r"(?:access|refresh|client)[_-]?token\s*[:=]\s*|client_secret\s*[:=]\s*)"
    r"[^\s,;]+"
)


def redact_text(text: str) -> str:
    return SECRET_RE.sub("[REDACTED]", text)


def _check(name: str, status: str, detail: str) -> dict:
    return {"name": name, "status": status, "detail": detail}


def run_doctor() -> tuple[list[dict], int]:
    checks: list[dict] = []
    from job_agent.config import resolve_data_dir

    data_dir = resolve_data_dir()
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        writable = os.access(data_dir, os.W_OK)
    except OSError:
        writable = False
    checks.append(_check(
        "Data directory",
        "OK" if writable else "FAIL",
        str(data_dir),
    ))

    try:
        config = load_config()
        version = config.get("schema_version")
        known = isinstance(version, int) and version == 1
        checks.append(_check(
            "Config",
            "OK" if known else "FAIL",
            f"schema_version={version}",
        ))
    except Exception as exc:
        checks.append(_check("Config", "FAIL", redact_text(str(exc))))

    db_path = jobs_db_path()
    try:
        if not db_path.is_file():
            raise sqlite3.DatabaseError("database has not been initialized")
        with sqlite3.connect(db_path) as connection:
            connection.execute("PRAGMA integrity_check").fetchone()
        checks.append(_check("Database", "OK", str(db_path)))
    except Exception as exc:
        checks.append(_check("Database", "FAIL", redact_text(str(exc))))

    client = oauth_client_path()
    checks.append(_check(
        "Google OAuth client",
        "OK" if client.is_file() else "WARNING",
        str(client),
    ))

    gmail_authorized = gmail_token_path().is_file()
    calendar_authorized = calendar_token_path().is_file()
    checks.append(_check(
        "Gmail authorization",
        "OK" if gmail_authorized else "WARNING",
        "authorized" if gmail_authorized else "not authorized",
    ))
    checks.append(_check(
        "Calendar authorization",
        "OK" if calendar_authorized else "WARNING",
        "authorized" if calendar_authorized else "not authorized",
    ))

    executable = shutil.which("chromium") or shutil.which("chrome")
    browser = executable or browsers_dir()
    installed = executable is not None or any(browsers_dir().rglob("chrome.exe"))
    checks.append(_check(
        "Chromium",
        "OK" if installed else "WARNING",
        str(browser),
    ))

    try:
        with urllib.request.urlopen(
            "http://localhost:11434/api/tags", timeout=1
        ) as response:
            data = response.read()
        ollama_status = "OK"
        ollama_detail = "reachable"
    except (urllib.error.URLError, TimeoutError, OSError):
        ollama_status = "WARNING"
        ollama_detail = "unreachable"
    checks.append(_check("Ollama", ollama_status, ollama_detail))

    try:
        remote = load_config().get("remote", {})
        providers = load_config().get("providers", {})
        remote_detail = (
            f"chat={bool(remote.get('chat', False))}; "
            f"evaluation={bool(remote.get('evaluation', False))}; "
            f"cover_letter={bool(remote.get('cover_letter', False))}; "
            f"chat_provider={providers.get('chat', 'ollama')}; "
            f"evaluation_provider={providers.get('evaluation', 'ollama')}; "
            f"cover_letter_provider={providers.get('cover_letter', 'gemini')}"
        )
    except Exception as exc:
        remote_detail = redact_text(str(exc))
    checks.append(_check("Remote processing opt-ins", "OK", remote_detail))

    has_failures = any(check["status"] == "FAIL" for check in checks)
    return checks, 1 if has_failures else 0


def export_logs(destination: str | Path) -> Path:
    target = Path(destination).expanduser()
    if target.suffix.casefold() != ".zip":
        target = target.with_suffix(".zip")
    target.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for log_file in sorted(logs_dir().rglob("*")):
            if not log_file.is_file():
                continue
            if log_file.suffix.casefold() not in {".log", ".txt", ".jsonl", ".json"}:
                continue
            archive.writestr(
                log_file.relative_to(logs_dir()).as_posix(),
                redact_text(log_file.read_text(encoding="utf-8", errors="replace")),
            )
    return target


def install_browser() -> dict:
    from job_agent.config import set_data_dir

    browsers_dir().mkdir(parents=True, exist_ok=True)
    previous = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(browsers_dir())
    try:
        result = subprocess.run(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            check=False,
            capture_output=True,
            text=True,
        )
    finally:
        if previous is None:
            os.environ.pop("PLAYWRIGHT_BROWSERS_PATH", None)
        else:
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = previous
    if result.returncode != 0:
        raise RuntimeError(redact_text(result.stderr or result.stdout or "Browser install failed"))
    return {"browsers_dir": str(browsers_dir()), "status": "installed"}
