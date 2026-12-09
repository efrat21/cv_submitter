from pathlib import Path

from job_agent.config import resolve_data_dir, set_data_dir


def test_data_dir_precedence(tmp_path, monkeypatch) -> None:
    env_dir = tmp_path / "env"
    local_app_data = tmp_path / "local-app"
    monkeypatch.setenv("JOB_AGENT_DATA_DIR", str(env_dir))
    monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))

    assert resolve_data_dir(tmp_path / "explicit") == (tmp_path / "explicit").resolve()
    assert resolve_data_dir() == env_dir.resolve()

    monkeypatch.delenv("JOB_AGENT_DATA_DIR")
    assert resolve_data_dir() == (local_app_data / "JobAgent").resolve()


def test_set_data_dir_updates_database_and_creates_root(tmp_path) -> None:
    data_dir = set_data_dir(tmp_path / "runtime")

    assert data_dir == (tmp_path / "runtime").resolve()
    assert data_dir.is_dir()

    from job_agent import config

    assert config.DATA_DIR == data_dir
    assert config.DEFAULT_DB_PATH == data_dir / "jobs.db"


def test_runtime_hosts_do_not_use_repository_cwd() -> None:
    source = Path(__file__).resolve().parents[1] / "src" / "job_agent"
    core_files = (
        source / "agent_host.py",
        source / "config.py",
        source / "cli" / "host.py",
        source / "mcp_server.py",
        source / "mcp_servers" / "host.py",
        source / "mcp_servers" / "tracking_host.py",
        source / "mcp_servers" / "settings.py",
    )
    forbidden_literals = (
        '"data/jobs.db"',
        'cwd=BASE_DIR',
    )
    for path in core_files:
        text = path.read_text(encoding="utf-8")
        for needle in forbidden_literals:
            assert needle not in text, f"{needle} remains in {path}"


def test_runtime_source_has_no_repository_relative_data_paths() -> None:
    source = Path(__file__).resolve().parents[1] / "src" / "job_agent"
    forbidden_literals = (
        '"data/',
        "default=\"data/",
        "sqlite3.connect(\"data/",
    )
    for path in source.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for needle in forbidden_literals:
            assert needle not in text, f"{needle} remains in {path}"


def test_cli_exposes_all_frozen_mcp_dispatchers() -> None:
    from job_agent.cli.host import _parser

    parser = _parser()
    help_text = parser.format_help()

    assert "mcp-jobs" in help_text
    assert "mcp-workflow" in help_text
    assert "mcp-tracking" in help_text
    assert "mcp-settings" in help_text
