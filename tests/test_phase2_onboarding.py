from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest


def test_config_save_is_atomic_with_capability_specific_remote_defaults(
    tmp_path,
    monkeypatch,
) -> None:
    from job_agent import config

    monkeypatch.setenv("JOB_AGENT_DATA_DIR", str(tmp_path))
    loaded = config.load_config()
    assert loaded["remote"] == {
        "chat": False,
        "evaluation": False,
        "cover_letter": True,
    }
    loaded["name"] = "Candidate"
    config.save_config(loaded)
    assert json.loads(config.config_path().read_text(encoding="utf-8"))["name"] == "Candidate"
    assert not list(tmp_path.glob("*.tmp"))
    assert loaded["providers"]["cover_letter"] == "gemini"


def test_setup_cover_letter_setting_defaults_on_but_can_be_disabled() -> None:
    from job_agent.config import default_config
    from job_agent.setup import _configure_remote_cover_letters

    config = default_config()
    assert _configure_remote_cover_letters(config, input_fn=lambda _prompt: "") is True
    assert config["remote"]["cover_letter"] is True

    assert (
        _configure_remote_cover_letters(config, input_fn=lambda _prompt: "no")
        is False
    )
    assert config["remote"]["cover_letter"] is False
    assert _configure_remote_cover_letters(config, input_fn=lambda _prompt: "") is False


def test_llm_capability_choices_are_independent() -> None:
    from job_agent.config import default_config
    from job_agent.setup import _configure_llm_capabilities

    config = default_config()
    answers = iter(["gemini", "ollama"])
    result = _configure_llm_capabilities(
        config,
        input_fn=lambda _prompt: next(answers),
    )

    assert result["chat"] is True
    assert config["providers"]["chat"] == "gemini"
    assert config["remote"]["chat"] is True
    assert result["evaluation"] is False
    assert config["providers"]["evaluation"] == "ollama"
    assert config["providers"]["cover_letter"] == "gemini"


def test_setup_downgrades_unsupported_saved_providers_to_off() -> None:
    from job_agent.setup import _configure_llm_capabilities

    config = {
        "remote": {"chat": True, "evaluation": True},
        "providers": {
            "chat": "openai-compatible",
            "evaluation": "openai-compatible",
        },
    }
    answers = iter(["", ""])

    result = _configure_llm_capabilities(
        config,
        input_fn=lambda _prompt: next(answers),
    )

    assert result["chat_provider"] == "off"
    assert config["providers"]["chat"] == "off"
    assert config["remote"]["chat"] is False
    assert result["evaluation_provider"] == "off"
    assert config["providers"]["evaluation"] == "off"
    assert config["remote"]["evaluation"] is False


def test_gemini_evaluation_uses_shared_remote_model_and_opt_in(
    tmp_path,
    monkeypatch,
) -> None:
    import warnings
    from types import SimpleNamespace

    from job_agent import config
    from job_agent.llm.decision_agent import GeminiDecisionAgent

    monkeypatch.setenv("JOB_AGENT_DATA_DIR", str(tmp_path))
    runtime_config = config.default_config()
    runtime_config["remote"]["evaluation"] = True
    config.save_config(runtime_config)
    monkeypatch.delenv("JOB_AGENT_ALLOW_REMOTE_AGENT_DATA", raising=False)

    class Models:
        def __init__(self):
            self.request = None

        def generate_content(self, **kwargs):
            self.request = kwargs
            return SimpleNamespace(text='{"decision":"SKIP"}')

    models = Models()
    client = SimpleNamespace(models=models)
    with pytest.raises(PermissionError, match="Remote Gemini use is disabled"):
        GeminiDecisionAgent(client=client)

    monkeypatch.setenv("JOB_AGENT_ALLOW_REMOTE_AGENT_DATA", "true")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-shared")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        agent = GeminiDecisionAgent(client=client)
        result = agent._chat(
            [
                {"role": "system", "content": "Return JSON."},
                {"role": "user", "content": "Evaluate the job."},
            ]
        )

    assert result == '{"decision":"SKIP"}'
    assert models.request["model"] == "gemini-shared"
    assert models.request["config"].response_mime_type == "application/json"
    assert models.request["config"].response_schema


def test_off_llm_choices_remain_disabled_in_setup_and_factories(
    tmp_path,
    monkeypatch,
) -> None:
    from job_agent import config as runtime_config
    from job_agent.agent_host import create_model_provider
    from job_agent.llm.decision_agent import create_decision_agent
    from job_agent.setup import _configure_llm_capabilities

    monkeypatch.setenv("JOB_AGENT_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("JOB_AGENT_AGENT_PROVIDER", raising=False)
    config = runtime_config.default_config()
    answers = iter(["off", "off"])
    result = _configure_llm_capabilities(
        config,
        input_fn=lambda _prompt: next(answers),
    )
    runtime_config.save_config(config)

    assert result["chat_provider"] == "off"
    assert result["evaluation_provider"] == "off"
    assert config["providers"]["chat"] == "off"
    assert config["providers"]["evaluation"] == "off"
    with pytest.raises(RuntimeError, match="Chat is disabled"):
        create_model_provider()
    with pytest.raises(RuntimeError, match="Job evaluation is disabled"):
        create_decision_agent()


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
    runtime_config = config.default_config()
    runtime_config["remote"]["cover_letter"] = False
    config.save_config(runtime_config)
    agent = CoverLetterAgent()
    with pytest.raises(PermissionError, match="cover-letter"):
        agent.generate("test prompt")


def test_cover_letter_generation_retries_503_once_but_not_other_api_errors(
    tmp_path,
    monkeypatch,
) -> None:
    from types import SimpleNamespace

    from google.genai.errors import APIError, ServerError

    from job_agent import config
    from job_agent.llm.cover_letter import CoverLetterAgent

    monkeypatch.setenv("JOB_AGENT_DATA_DIR", str(tmp_path))
    config.save_config(config.default_config())
    sleep_calls = []
    monkeypatch.setattr("job_agent.llm.cover_letter.time.sleep", sleep_calls.append)

    class FakeModels:
        def __init__(self, error):
            self.error = error
            self.calls = 0

        def generate_content(self, **_kwargs):
            self.calls += 1
            if self.calls == 1 and self.error:
                raise self.error
            return SimpleNamespace(text='{"full_letter": "Draft letter"}')

    agent = object.__new__(CoverLetterAgent)
    agent.model = "gemini-test"
    agent.temperature = 0.3
    agent.num_ctx = 8192
    models = FakeModels(
        ServerError(503, {"error": {"code": 503, "status": "UNAVAILABLE"}})
    )
    agent.client = SimpleNamespace(models=models)

    assert agent.generate("test prompt") == "Draft letter"
    assert models.calls == 2
    assert sleep_calls == [1]

    non_retryable_agent = object.__new__(CoverLetterAgent)
    non_retryable_agent.model = "gemini-test"
    non_retryable_agent.temperature = 0.3
    non_retryable_agent.num_ctx = 8192
    non_retryable_models = FakeModels(APIError(429, {"error": {"code": 429}}))
    non_retryable_agent.client = SimpleNamespace(models=non_retryable_models)

    with pytest.raises(APIError):
        non_retryable_agent.generate("test prompt")
    assert non_retryable_models.calls == 1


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


def test_cancelled_preferences_leave_existing_file_unchanged(tmp_path, monkeypatch) -> None:
    from job_agent.config import set_data_dir
    from job_agent.setup import collect_preferences
    from job_agent.models import CandidatePreferences

    set_data_dir(tmp_path)
    existing = CandidatePreferences(target_roles=["AI Engineer"])
    with pytest.raises(KeyboardInterrupt):
        collect_preferences(
            existing,
            input_fn=lambda prompt: "cancel",
        )


def test_profile_removal_is_atomic(tmp_path, monkeypatch) -> None:
    from job_agent.config import set_data_dir
    from job_agent.setup import setup_profile

    set_data_dir(tmp_path)
    profile = tmp_path / "candidate_profile.json"
    preferences = tmp_path / "candidate_preferences.json"
    profile.write_text(json.dumps({"skills": {"Python": ["Python"]}}), encoding="utf-8")
    preferences.write_text(
        json.dumps({"target_roles": ["AI Engineer"]}),
        encoding="utf-8",
    )
    answers = iter([
        "Candidate",
        "candidate@example.com",
        "",
        "",
        "",
        "remove",
        "keep",
        "",
    ])
    result = setup_profile(input_fn=lambda _prompt: next(answers))

    assert result["candidate_profile"] == "unavailable"
    assert not profile.exists()
    assert json.loads(preferences.read_text(encoding="utf-8"))["target_roles"] == [
        "AI Engineer"
    ]


def test_setup_google_reports_service_outcomes_without_marking_failed_services(
    tmp_path,
    monkeypatch,
) -> None:
    from job_agent.config import set_data_dir
    from job_agent.setup import setup_google

    set_data_dir(tmp_path)
    client = tmp_path / "desktop.json"
    client.write_text(
        json.dumps({"installed": {"client_id": "test"}}),
        encoding="utf-8",
    )

    def authorize(service: str) -> None:
        if service == "gmail":
            raise RuntimeError("consent cancelled")

    result = setup_google(
        gmail=True,
        calendar=True,
        client_file=client,
        authorize_fn=authorize,
    )

    assert result["gmail"]["status"] == "failed"
    assert result["calendar"]["status"] == "authorized"


def test_setup_google_neither_disables_existing_google_flags(tmp_path, monkeypatch) -> None:
    from job_agent.config import load_config, save_config, set_data_dir
    from job_agent.setup import setup_google

    set_data_dir(tmp_path)
    config = load_config()
    config["google"] = {"gmail": True, "calendar": True}
    save_config(config)

    result = setup_google(input_fn=lambda _prompt: "neither")

    assert result == {
        "gmail": {"status": "skipped"},
        "calendar": {"status": "skipped"},
    }
    assert load_config()["google"] == {"gmail": False, "calendar": False}


def test_newer_config_and_database_schema_are_refused(tmp_path) -> None:
    from job_agent.config import atomic_write_json, load_config
    from job_agent.migration import check_database_schema

    config_file = tmp_path / "config.json"
    atomic_write_json(config_file, {"schema_version": 99})
    with pytest.raises(RuntimeError, match="newer than supported"):
        load_config(config_file)

    db_file = tmp_path / "jobs.db"
    with sqlite3.connect(db_file) as connection:
        connection.execute("PRAGMA user_version = 99")
    with pytest.raises(RuntimeError, match="newer than supported"):
        check_database_schema(db_file)


def test_corrupt_database_migration_does_not_replace_active_data(tmp_path) -> None:
    from job_agent.migration import migrate_existing_data

    target = tmp_path / "target"
    source = tmp_path / "source"
    (source / "data").mkdir(parents=True)
    (source / "data" / "jobs.db").write_bytes(b"not a sqlite database")

    result = migrate_existing_data(
        source,
        target_root=target,
        confirmed=True,
    )

    assert result["copied"] == []
    assert result["failed"]
    assert not (target / "jobs.db").exists()
