"""Deterministic first-run setup and profile preference collection."""

from __future__ import annotations

import json
import shutil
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
    name = _input("Name (required): ", input_fn).strip()
    if _cancelled(name):
        raise KeyboardInterrupt
    if not name:
        raise ValueError("Name is required")

    email = _input("Email (required): ", input_fn).strip()
    if _cancelled(email):
        raise KeyboardInterrupt
    if not validate_email(email):
        raise ValueError("A valid email address is required")

    cover_letters_enabled = _configure_remote_cover_letters(
        config,
        input_fn=input_fn,
    )

    candidate_profile = profile_path()
    profile_source: str | Path | None = None
    if candidate_profile.is_file():
        profile_action = _input(
            "Candidate profile exists: keep/import another/cancel [keep]: ",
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
    else:
        profile_source = _input(
            "Path to an existing candidate_profile.json (blank to continue without evaluation): ",
            input_fn,
        ).strip()
        if _cancelled(profile_source):
            raise KeyboardInterrupt
        if not profile_source:
            profile_source = None

    existing_preferences_path = preferences_path()
    if existing_preferences_path.is_file():
        existing = load_preferences()
    else:
        source = _input(
            "Path to an existing candidate_preferences.json (blank to enter preferences): ",
            input_fn,
        ).strip()
        if _cancelled(source):
            raise KeyboardInterrupt
        if source:
            import_candidate_preferences(source, existing_preferences_path)
            existing = load_preferences()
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

    if cv_path is not None:
        source = Path(cv_path).expanduser()
        if not source.is_file():
            raise FileNotFoundError(f"CV file not found: {source}")
        destination = Path(profile_path()).parent / "cv" / f"candidate{source.suffix.lower()}"
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        config["cv_upload_path"] = str(destination.resolve())

    if profile_source is not None:
        import_candidate_profile(
            profile_source,
            candidate_profile,
            candidate_name=name,
        )

    config["name"] = name
    config["email"] = email
    save_config(config)
    save_preferences(preferences)
    return {
        "name": name,
        "email": email,
        "remote_cover_letters": cover_letters_enabled,
        "candidate_profile": (
            str(candidate_profile) if candidate_profile.is_file() else "unavailable"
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
        raw = _input("Listing URL (blank to finish; remove URL/cancel to cancel): ", input_fn).strip()
        if _cancelled(raw):
            raise KeyboardInterrupt
        if raw:
            urls = [raw]
        else:
            urls = []

    for url in urls:
        if _cancelled(url):
            raise KeyboardInterrupt
        valid, error = validate_url(url)
        if not valid:
            raise ValueError(error)
        normalized = normalize_url(url)
        if normalized not in configured:
            configured.append(normalized)
    config["websites"] = configured
    save_config(config)
    return configured


def setup_google(
    gmail: bool = False,
    calendar: bool = False,
    client_file: str | Path | None = None,
    *,
    input_fn: InputFn | None = None,
) -> dict:
    if client_file is None:
        raw = _input("Google OAuth desktop client JSON path (blank to skip): ", input_fn).strip()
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
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    try:
        destination.chmod(0o600)
    except (AttributeError, OSError):
        pass

    config = load_config()
    config["google"] = {"gmail": gmail, "calendar": calendar}
    save_config(config)
    return config["google"]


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
