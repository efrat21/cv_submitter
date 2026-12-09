"""Deterministic first-run setup and profile preference collection."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import urlparse, urlunparse

from job_agent.adapters.registry import create_default_registry
from job_agent.config import (
    atomic_write_json,
    config_path,
    load_config,
    oauth_client_path,
    preferences_path,
    profile_path,
    save_config,
)
from job_agent.models import CandidatePreferences, CandidateProfile


InputFn = Callable[[str], str]


def _input(prompt: str, input_fn: InputFn | None = None) -> str:
    if input_fn is None:
        return input(prompt)
    return input_fn(prompt)


def _cancelled(value: str) -> bool:
    return value.strip().casefold() in {"cancel", "q", "quit", "ctrl+c"}


def _atomic_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    os.close(fd)
    try:
        shutil.copy2(source, temporary)
        os.replace(temporary, destination)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def _commit_profile_files(files: dict[Path, dict | None]) -> None:
    backups: dict[Path, Path | None] = {}
    with tempfile.TemporaryDirectory(prefix=".setup-") as directory:
        backup_root = Path(directory)
        try:
            for path in files:
                backup: Path | None = None
                if path.is_file():
                    backup = backup_root / str(len(backups))
                    shutil.copy2(path, backup)
                backups[path] = backup
            for path, data in files.items():
                if data is None:
                    path.unlink(missing_ok=True)
                else:
                    atomic_write_json(path, data)
        except Exception:
            for path, backup in reversed(list(backups.items())):
                if backup is None:
                    path.unlink(missing_ok=True)
                else:
                    _atomic_copy(backup, path)
            raise


def _configure_remote_cover_letters(
    config: dict,
    *,
    input_fn: InputFn | None = None,
) -> bool:
    remote = config.setdefault("remote", {})
    enabled = bool(remote.get("cover_letter", True))
    state = "enabled" if enabled else "disabled"
    choice = "Y/n" if enabled else "y/N"
    answer = _input(
        "Remote cover letters are currently "
        f"{state}; they send your candidate profile and job details to Gemini. "
        f"Enable? [{choice}]: ",
        input_fn,
    ).strip().casefold()
    if _cancelled(answer):
        raise KeyboardInterrupt
    if answer in {"y", "yes", "on"}:
        enabled = True
    elif answer in {"n", "no", "off"}:
        enabled = False
    elif answer:
        raise ValueError("Remote cover-letter choice must be yes or no")
    remote["cover_letter"] = enabled
    return enabled


def _configure_llm_capabilities(
    config: dict,
    *,
    input_fn: InputFn | None = None,
) -> dict[str, str | bool]:
    remote = config.setdefault("remote", {})
    providers = config.setdefault("providers", {})

    chat_default = str(providers.get("chat", "ollama")).casefold()
    if chat_default not in {"off", "ollama", "gemini"}:
        print(
            "The saved chat provider is no longer supported. Choose Gemini, "
            "local Ollama, or off."
        )
        chat_default = "off"
    chat_choice = _input(
        "Chat provider: off, local ollama, or gemini "
        "(Gemini sends chat and tool results to Google) "
        f"[{chat_default}]: ",
        input_fn,
    ).strip().casefold()
    if _cancelled(chat_choice):
        raise KeyboardInterrupt
    if chat_choice in {"", "keep"}:
        chat_choice = chat_default
    if chat_choice not in {"off", "ollama", "gemini"}:
        raise ValueError("Chat provider must be off, ollama, or gemini")
    chat_provider = chat_choice
    remote["chat"] = chat_provider == "gemini"
    providers["chat"] = chat_provider

    evaluation_default = str(providers.get("evaluation", "ollama")).casefold()
    if evaluation_default not in {"off", "ollama", "gemini"}:
        print(
            "The saved evaluation provider is no longer supported. Choose "
            "Gemini, local Ollama, or off."
        )
        evaluation_default = "off"
    evaluation_choice = _input(
        "Evaluation provider: off, local ollama, or gemini "
        "(Gemini sends candidate and job data to Google) "
        f"[{evaluation_default}]: ",
        input_fn,
    ).strip().casefold()
    if _cancelled(evaluation_choice):
        raise KeyboardInterrupt
    if evaluation_choice in {"", "keep"}:
        evaluation_choice = evaluation_default
    if evaluation_choice not in {"off", "ollama", "gemini"}:
        raise ValueError("Evaluation provider must be off, ollama, or gemini")
    evaluation_provider = evaluation_choice
    remote["evaluation"] = evaluation_provider == "gemini"
    providers["evaluation"] = evaluation_provider

    providers["cover_letter"] = "gemini"
    return {
        "chat": remote["chat"],
        "chat_provider": chat_provider,
        "evaluation": remote["evaluation"],
        "evaluation_provider": evaluation_provider,
        "cover_letter": bool(remote.get("cover_letter", True)),
        "cover_letter_provider": "gemini",
    }


def validate_email(value: str) -> bool:
    value = value.strip()
    return "@" in value and "." in value.rsplit("@", 1)[-1]


def validate_url(value: str) -> tuple[bool, str]:
    try:
        parsed = urlparse(value.strip())
        if parsed.scheme != "https" or not parsed.hostname:
            return False, "URL must use HTTPS and include a hostname"
        create_default_registry().for_url(value)
        return True, ""
    except KeyError:
        return False, "Unsupported host; use DEV.BG, Jobs.bg, or LinkedIn"
    except Exception as exc:
        return False, str(exc)


def normalize_url(value: str) -> str:
    parsed = urlparse(value.strip())
    return urlunparse(("https", parsed.netloc, parsed.path, "", parsed.query, ""))


def load_preferences(path: str | Path | None = None) -> CandidatePreferences:
    target = Path(path) if path is not None else preferences_path()
    if not target.is_file():
        return CandidatePreferences()
    data = json.loads(target.read_text(encoding="utf-8"))
    return CandidatePreferences.from_dict(data)


def import_candidate_preferences(
    source: str | Path,
    destination: str | Path | None = None,
) -> Path:
    source_path = Path(source).expanduser()
    if not source_path.is_file():
        raise FileNotFoundError(f"Candidate preferences not found: {source_path}")
    raw = json.loads(source_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Candidate preferences must contain a JSON object")
    parsed = CandidatePreferences.from_dict(raw)
    if not parsed.target_roles:
        raise ValueError("Candidate preferences must include at least one target role")

    target = Path(destination) if destination is not None else preferences_path()
    atomic_write_json(target, raw)
    return target


def import_candidate_profile(
    source: str | Path,
    destination: str | Path | None = None,
    *,
    candidate_name: str = "",
) -> Path:
    source_path = Path(source).expanduser()
    if not source_path.is_file():
        raise FileNotFoundError(f"Candidate profile not found: {source_path}")
    raw = json.loads(source_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Candidate profile must contain a JSON object")

    profile = CandidateProfile.from_dict(raw)
    if not (profile.skills or profile.experience or profile.summary):
        raise ValueError(
            "Candidate profile must include at least skills, experience, or a summary"
        )
    if not raw.get("name") and candidate_name:
        raw["name"] = candidate_name

    target = Path(destination) if destination is not None else profile_path()
    atomic_write_json(target, raw)
    return target


def collect_preferences(
    existing: CandidatePreferences | None = None,
    *,
    input_fn: InputFn | None = None,
) -> CandidatePreferences:
    current = existing or CandidatePreferences()
    result = current.to_dict()

    def collect_list(field: str, label: str, required: bool = False) -> list[str]:
        current_values = list(result[field] or [])
        if current_values:
            keep = _input(
                f"{label} (current: {', '.join(current_values)}). Keep/change/remove/skip: ",
                input_fn,
            ).strip().casefold()
            if _cancelled(keep):
                raise KeyboardInterrupt
            if keep in {"keep", "skip", ""}:
                return current_values
            if keep == "remove":
                values: list[str] = []
            else:
                values = []
        else:
            values = []

        while True:
            value = _input(f"{label} (one value, blank to finish): ", input_fn).strip()
            if _cancelled(value):
                raise KeyboardInterrupt
            if not value:
                break
            if value not in values:
                values.append(value)
        if required and not values:
            raise ValueError(f"At least one {label.lower()} is required")
        return values

    result["target_roles"] = collect_list("target_roles", "Target roles", required=True)
    result["locations"] = collect_list("locations", "Locations")
    result["avoid_roles"] = collect_list("avoid_roles", "Avoided roles")
    result["deal_breakers"] = collect_list("deal_breakers", "Deal-breakers")
    result["strong_skills"] = collect_list("strong_skills", "Strong skills")
    result["medium_skills"] = collect_list("medium_skills", "Medium skills")
    result["learning_skills"] = collect_list("learning_skills", "Learning skills")

    existing_models = ", ".join(result["work_models"]) if result["work_models"] else "none"
    raw = _input(
        f"Work models (remote, hybrid, onsite; current: {existing_models}): ",
        input_fn,
    ).strip()
    if _cancelled(raw):
        raise KeyboardInterrupt
    if raw and raw.casefold() not in {"keep", "skip"}:
        models = [item.strip().casefold() for item in raw.split(",") if item.strip()]
        invalid = [item for item in models if item not in {"remote", "hybrid", "onsite"}]
        if invalid:
            raise ValueError("Work models must be remote, hybrid, or onsite")
        result["work_models"] = models

    raw = _input(
        f"Maximum required years (blank/no limit; current: {result['max_required_years']}): ",
        input_fn,
    ).strip()
    if _cancelled(raw):
        raise KeyboardInterrupt
    if raw.casefold() in {"remove", "none", "no limit"}:
        result["max_required_years"] = None
    elif raw:
        try:
            maximum = float(raw)
        except ValueError as exc:
            raise ValueError("Maximum required years must be numeric") from exc
        if maximum < 0:
            raise ValueError("Maximum required years cannot be negative")
        result["max_required_years"] = maximum

    raw = _input(f"Notes (current: {result['notes']}): ", input_fn).strip()
    if _cancelled(raw):
        raise KeyboardInterrupt
    if raw and raw.casefold() not in {"keep", "skip"}:
        result["notes"] = raw

    return CandidatePreferences.from_dict(result)


def save_preferences(
    preferences: CandidatePreferences,
    path: str | Path | None = None,
) -> Path:
    target = Path(path) if path is not None else preferences_path()
    atomic_write_json(target, preferences.to_dict())
    return target


def setup_profile(
    *,
    input_fn: InputFn | None = None,
    cv_path: str | Path | None = None,
) -> dict:
    config = load_config()
    name = _input(
        f"Name (current: {config.get('name') or 'not set'}; blank keeps current): ",
        input_fn,
    ).strip()
    if _cancelled(name):
        raise KeyboardInterrupt
    name = name or str(config.get("name") or "").strip()
    if not name:
        raise ValueError("Name is required")

    email = _input(
        f"Email (current: {config.get('email') or 'not set'}; blank keeps current): ",
        input_fn,
    ).strip()
    if _cancelled(email):
        raise KeyboardInterrupt
    email = email or str(config.get("email") or "").strip()
    if not validate_email(email):
        raise ValueError("A valid email address is required")

    cover_letters_enabled = _configure_remote_cover_letters(
        config,
        input_fn=input_fn,
    )
    llm_settings = _configure_llm_capabilities(config, input_fn=input_fn)

    candidate_profile = profile_path()
    profile_source: str | Path | None = None
    if candidate_profile.is_file():
        profile_action = _input(
            "Candidate profile exists: keep/import another/remove/cancel [keep]: ",
            input_fn,
        ).strip().casefold()
        if _cancelled(profile_action):
            raise KeyboardInterrupt
        if profile_action in {"import", "another", "replace"}:
            profile_source = _input(
                "Path to an existing candidate_profile.json (blank to cancel): ",
                input_fn,
            ).strip()
            if not profile_source:
                raise KeyboardInterrupt
        elif profile_action == "remove":
            profile_source = ""
    else:
        profile_source = _input(
            "Path to candidate_profile.json (or 'skip' to continue without evaluation): ",
            input_fn,
        ).strip()
        if _cancelled(profile_source):
            raise KeyboardInterrupt
        if profile_source.casefold() in {"", "skip"}:
            profile_source = None

    existing_preferences_path = preferences_path()
    external_preferences: Path | None = None
    if existing_preferences_path.is_file():
        existing = load_preferences()
    else:
        source = _input(
            "Path to candidate_preferences.json (blank to enter preferences): ",
            input_fn,
        ).strip()
        if _cancelled(source):
            raise KeyboardInterrupt
        if source:
            external_preferences = Path(source).expanduser()
            if not external_preferences.is_file():
                raise FileNotFoundError(
                    f"Candidate preferences not found: {external_preferences}"
                )
            raw_preferences = json.loads(
                external_preferences.read_text(encoding="utf-8")
            )
            if not isinstance(raw_preferences, dict):
                raise ValueError("Candidate preferences must contain a JSON object")
            existing = CandidatePreferences.from_dict(raw_preferences)
            if not existing.target_roles:
                raise ValueError(
                    "Candidate preferences must include at least one target role"
                )
        else:
            existing = CandidatePreferences()
    action = "keep"
    if existing.target_roles:
        action = _input("Preferences exist: keep/edit/replace/cancel: ", input_fn).strip().casefold()
    if _cancelled(action):
        raise KeyboardInterrupt
    if action in {"replace", "edit"}:
        base = CandidatePreferences() if action == "replace" else existing
        preferences = collect_preferences(base, input_fn=input_fn)
    else:
        preferences = existing
    if not preferences.target_roles:
        preferences = collect_preferences(preferences, input_fn=input_fn)

    selected_cv = cv_path
    if selected_cv is None:
        cv_answer = _input(
            "Optional CV file path (.txt, .pdf, or .docx; blank to skip): ", input_fn
        ).strip()
        if _cancelled(cv_answer):
            raise KeyboardInterrupt
        selected_cv = cv_answer or None

    cv_source: Path | None = None
    cv_destination: Path | None = None
    if selected_cv is not None:
        cv_source = Path(selected_cv).expanduser()
        if not cv_source.is_file():
            raise FileNotFoundError(f"CV file not found: {cv_source}")
        if cv_source.suffix.casefold() not in {".txt", ".pdf", ".docx"}:
            raise ValueError("CV files must use .txt, .pdf, or .docx format")
        cv_destination = (
            Path(profile_path()).parent / "cv" / f"candidate{cv_source.suffix.casefold()}"
        )
        config["cv_upload_path"] = str(cv_destination.resolve())

    profile_data: dict | None = None
    if profile_source:
        source_path = Path(profile_source).expanduser()
        if not source_path.is_file():
            raise FileNotFoundError(f"Candidate profile not found: {source_path}")
        profile_data = json.loads(source_path.read_text(encoding="utf-8"))
        if not isinstance(profile_data, dict):
            raise ValueError("Candidate profile must contain a JSON object")
        if not profile_data.get("name"):
            profile_data["name"] = name
    elif cv_source is not None:
        from job_agent.cv_parser import parse_cv

        profile_data = parse_cv(cv_source)
        profile_data["name"] = name
        review = _input(
            "CV profile generated: keep or replace with an existing profile? [keep]: ",
            input_fn,
        ).strip().casefold()
        if _cancelled(review):
            raise KeyboardInterrupt
        if review in {"replace", "import"}:
            replacement = _input(
                "Path to candidate_profile.json (blank to cancel): ",
                input_fn,
            ).strip()
            if _cancelled(replacement) or not replacement:
                raise KeyboardInterrupt
            replacement_path = Path(replacement).expanduser()
            if not replacement_path.is_file():
                raise FileNotFoundError(
                    f"Candidate profile not found: {replacement_path}"
                )
            profile_data = json.loads(replacement_path.read_text(encoding="utf-8"))
            if not isinstance(profile_data, dict):
                raise ValueError("Candidate profile must contain a JSON object")
            profile_data.setdefault("name", name)
        elif review not in {"", "keep"}:
            raise ValueError("Choose keep or replace")

    if profile_data is not None:
        profile = CandidateProfile.from_dict(profile_data)
        if not (profile.skills or profile.experience or profile.summary):
            raise ValueError(
                "Candidate profile must include at least skills, experience, or a summary"
            )

    config["name"] = name
    config["email"] = email
    files = {
        config_path(): config,
        existing_preferences_path: preferences.to_dict(),
    }
    if profile_data is not None:
        files[candidate_profile] = profile_data
    if profile_source == "":
        files[candidate_profile] = None
    if external_preferences is not None:
        files[existing_preferences_path] = preferences.to_dict()

    if cv_source is not None and cv_destination is not None:
        cv_destination.parent.mkdir(parents=True, exist_ok=True)
        cv_backup: Path | None = None
        if cv_destination.is_file():
            cv_backup = cv_destination.with_name(cv_destination.name + ".setup-backup")
            shutil.copy2(cv_destination, cv_backup)
        try:
            _atomic_copy(cv_source, cv_destination)
            _commit_profile_files(files)
        except Exception:
            if cv_backup is None:
                cv_destination.unlink(missing_ok=True)
            else:
                _atomic_copy(cv_backup, cv_destination)
            raise
        finally:
            if cv_backup is not None:
                cv_backup.unlink(missing_ok=True)
    else:
        _commit_profile_files(files)
    return {
        "name": name,
        "email": email,
        "remote_cover_letters": cover_letters_enabled,
        "llm": llm_settings,
        "cv": str(cv_destination) if cv_destination is not None else "unavailable",
        "candidate_profile": (
            str(candidate_profile)
            if candidate_profile.is_file() and profile_source != ""
            else "unavailable"
        ),
        "preferences": preferences.to_dict(),
    }


def setup_websites(
    urls: Iterable[str] | None = None,
    *,
    input_fn: InputFn | None = None,
) -> list[str]:
    config = load_config()
    configured = list(config.get("websites") or [])
    if urls is None:
        working = list(configured)
        while True:
            raw = _input(
                "Websites: add/remove/list/done/cancel [done]: ", input_fn
            ).strip()
            if _cancelled(raw):
                raise KeyboardInterrupt
            action = raw.casefold() or "done"
            if action == "done":
                configured = working
                break
            if action == "list":
                for item in working:
                    print(item)
                continue
            if action == "add":
                url = _input("HTTPS listing URL: ", input_fn).strip()
                if _cancelled(url):
                    raise KeyboardInterrupt
                valid, error = validate_url(url)
                if not valid:
                    raise ValueError(error)
                normalized = normalize_url(url)
                if normalized not in working:
                    working.append(normalized)
                continue
            if action == "remove":
                url = _input("URL to remove: ", input_fn).strip()
                if _cancelled(url):
                    raise KeyboardInterrupt
                normalized = normalize_url(url)
                if normalized not in working:
                    raise ValueError("That URL is not configured")
                working.remove(normalized)
                continue
            raise ValueError("Choose add, remove, list, done, or cancel")
    else:
        updated = list(configured)
        for url in urls:
            if _cancelled(url):
                raise KeyboardInterrupt
            valid, error = validate_url(url)
            if not valid:
                raise ValueError(error)
            normalized = normalize_url(url)
            if normalized not in updated:
                updated.append(normalized)
        configured = updated
    config["websites"] = configured
    save_config(config)
    return configured


def setup_google(
    gmail: bool = False,
    calendar: bool = False,
    client_file: str | Path | None = None,
    *,
    input_fn: InputFn | None = None,
    authorize_fn: Callable[[str], None] | None = None,
) -> dict:
    if not gmail and not calendar:
        raw_services = _input(
            "Enable Gmail, Calendar, both, or neither? [neither]: ", input_fn
        ).strip().casefold()
        if _cancelled(raw_services):
            raise KeyboardInterrupt
        if raw_services in {"gmail", "calendar", "both"}:
            gmail = raw_services in {"gmail", "both"}
            calendar = raw_services in {"calendar", "both"}
        elif raw_services not in {"", "neither", "none", "skip"}:
            raise ValueError("Choose Gmail, Calendar, both, or neither")
    if not gmail and not calendar:
        config = load_config()
        google = config.setdefault("google", {})
        google["gmail"] = False
        google["calendar"] = False
        save_config(config)
        return {"gmail": {"status": "skipped"}, "calendar": {"status": "skipped"}}

    if input_fn is None:
        print(
            "Gmail access is read-only (gmail.readonly). Calendar access can "
            "create events only after separate confirmation (calendar.events)."
        )
    if client_file is None:
        raw = _input("Google OAuth desktop client JSON path (blank to cancel): ", input_fn).strip()
        if _cancelled(raw):
            raise KeyboardInterrupt
        client_file = raw or None
    if client_file is None:
        raise ValueError("Google OAuth client file is required")

    source = Path(client_file).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"OAuth client file not found: {source}")
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data.get("installed"), dict):
        raise ValueError("OAuth client file must be a desktop-type 'installed' client")

    destination = oauth_client_path()
    _atomic_copy(source, destination)
    try:
        destination.chmod(0o600)
    except (AttributeError, OSError):
        pass

    config = load_config()
    outcomes: dict[str, dict[str, str]] = {}
    selected = [service for service, enabled in (("gmail", gmail), ("calendar", calendar)) if enabled]
    for service in selected:
        try:
            if authorize_fn is None:
                if service == "gmail":
                    from job_agent.tracking.gmail_client import GmailClient

                    GmailClient()._build_service()
                else:
                    from job_agent.tracking.calendar_proposals import GoogleCalendarClient

                    GoogleCalendarClient()._build_service()
            else:
                authorize_fn(service)
        except (OSError, ValueError, RuntimeError) as exc:
            outcomes[service] = {"status": "failed", "error": str(exc)}
        else:
            outcomes[service] = {"status": "authorized"}

    previous_google = config.get("google", {})
    config["google"] = {
        "gmail": (
            outcomes["gmail"]["status"] == "authorized"
            if gmail
            else bool(previous_google.get("gmail", False))
        ),
        "calendar": (
            outcomes["calendar"]["status"] == "authorized"
            if calendar
            else bool(previous_google.get("calendar", False))
        ),
    }
    save_config(config)
    return outcomes


def run_setup(
    section: str | None = None,
    *,
    input_fn: InputFn | None = None,
) -> dict:
    section = (section or "all").casefold()
    if section not in {"all", "profile", "google", "websites"}:
        raise ValueError("Section must be profile, google, websites, or all")
    if section == "all":
        profile = setup_profile(input_fn=input_fn)
        google = setup_google(input_fn=input_fn)
        websites = setup_websites(input_fn=input_fn)
        return {"profile": profile, "google": google, "websites": websites}
    if section == "profile":
        return {"profile": setup_profile(input_fn=input_fn)}
    if section == "google":
        return {"google": setup_google(input_fn=input_fn)}
    return {"websites": setup_websites(input_fn=input_fn)}
