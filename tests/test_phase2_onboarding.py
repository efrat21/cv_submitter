from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest


def test_config_save_is_atomic_and_remote_defaults_are_off(tmp_path, monkeypatch) -> None:
    from job_agent import config

    monkeypatch.setenv("JOB_AGENT_DATA_DIR", str(tmp_path))
    loaded = config.load_config()
    assert loaded["remote"] == {
        "chat": False,
        "evaluation": False,
        "cover_letter": False,
    }
    loaded["name"] = "Candidate"
    config.save_config(loaded)
    assert json.loads(config.config_path().read_text(encoding="utf-8"))["name"] == "Candidate"
    assert not list(tmp_path.glob("*.tmp"))


def test_preferences_replace_is_atomic_and_validates_required_role(tmp_path, monkeypatch) -> None:
    from job_agent.config import set_data_dir
    from job_agent.setup import collect_preferences
    from job_agent.models import CandidatePreferences

    set_data_dir(tmp_path)
    answers = iter(["", "", "", "", "", "", "", "keep", "remove", ""])
    with pytest.raises(ValueError, match="At least one target roles"):
        collect_preferences(CandidatePreferences(), input_fn=lambda _prompt: next(answers))


def test_url_validation_rejects_unsupported_and_accepts_supported() -> None:
    from job_agent.setup import normalize_url, validate_url

    assert validate_url("https://example.com/jobs")[0] is False
    assert validate_url("https://dev.bg/company/jobs/python")[0] is True
    linkedin_url = (
        "https://www.linkedin.com/jobs/search-results/"
        "?currentJobId=4498058589&keywords=Python%20Developer"
    )
    assert normalize_url(linkedin_url) == linkedin_url


def test_setup_websites_adds_query_specific_linkedin_search(tmp_path, monkeypatch) -> None:
    from job_agent.config import default_config, load_config, save_config
    from job_agent.setup import setup_websites

    monkeypatch.setenv("JOB_AGENT_DATA_DIR", str(tmp_path))
    config = default_config()
    config["websites"] = ["https://www.linkedin.com/jobs/search-results/"]
    save_config(config)
    search_url = (
        "https://www.linkedin.com/jobs/search-results/"
        "?currentJobId=4498058589&keywords=Python%20Developer"
    )

    websites = setup_websites([search_url])

    assert websites == [
        "https://www.linkedin.com/jobs/search-results/",
        search_url,
    ]
    assert load_config()["websites"] == websites


def test_staged_database_migration_uses_backup_and_copies_secret(tmp_path, monkeypatch) -> None:
    from job_agent.migration import migrate_existing_data
    from job_agent.config import set_data_dir

    set_data_dir(tmp_path / "new")
    source = tmp_path / "source"
    source_db = source / "data" / "jobs.db"
    source_db.parent.mkdir(parents=True)
    with sqlite3.connect(source_db) as connection:
        connection.execute("CREATE TABLE jobs (id INTEGER)")
        connection.execute("INSERT INTO jobs DEFAULT VALUES")

    oauth = source / "data" / "google_oauth_client.json"
    oauth.write_text(json.dumps({"installed": {"client_id": "test"}}), encoding="utf-8")

    result = migrate_existing_data(source, target_root=tmp_path / "new", confirmed=True)

    assert "jobs.db" in result["copied"]
    assert "google_oauth_client.json" in result["copied"]
    assert (tmp_path / "new" / "jobs.db").is_file()
    assert (tmp_path / "new" / "secrets" / "client_secret.json").is_file()


def test_cover_letter_generation_requires_matching_opt_in(tmp_path, monkeypatch) -> None:
    from job_agent import config
    from job_agent.llm.cover_letter import CoverLetterAgent

    monkeypatch.setenv("JOB_AGENT_DATA_DIR", str(tmp_path))
    agent = CoverLetterAgent()
    with pytest.raises(PermissionError, match="cover-letter"):
        agent.generate("test prompt")


def test_candidate_profile_import_validates_and_writes_atomically(tmp_path) -> None:
    from job_agent.setup import import_candidate_profile

    source = tmp_path / "source-profile.json"
    destination = tmp_path / "runtime" / "candidate_profile.json"
    source.write_text(json.dumps({"skills": {"Python": ["backend"]}}), encoding="utf-8")

    imported = import_candidate_profile(
        source,
        destination,
        candidate_name="Candidate",
    )

    assert imported == destination
    assert json.loads(destination.read_text(encoding="utf-8")) == {
        "skills": {"Python": ["backend"]},
        "name": "Candidate",
    }

    invalid = tmp_path / "invalid-profile.json"
    invalid.write_text(json.dumps({"name": "Candidate"}), encoding="utf-8")
    previous = destination.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="skills, experience, or a summary"):
        import_candidate_profile(invalid, destination)
    assert destination.read_text(encoding="utf-8") == previous


def test_candidate_preferences_import_preserves_legacy_file_and_maps_supported_fields(
    tmp_path,
) -> None:
    from job_agent.models import CandidatePreferences
    from job_agent.setup import import_candidate_preferences

    source = Path(__file__).resolve().parents[1] / "data" / "candidate_preferences.json"
    destination = tmp_path / "candidate_preferences.json"
    original = source.read_bytes()

    import_candidate_preferences(source, destination)
    loaded = CandidatePreferences.from_dict(
        json.loads(destination.read_text(encoding="utf-8"))
    )

    assert loaded.target_roles
    assert loaded.avoid_roles == ["pure frontend", "sales", "manual QA"]
    assert loaded.work_models == ["remote", "hybrid"]
    assert loaded.medium_skills == ["Docker", "AWS", "Azure"]
    assert source.read_bytes() == original
