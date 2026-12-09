from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import warnings
from types import SimpleNamespace

import pytest

from job_agent import agent_host
from job_agent.agent_host import (
    GeminiProvider,
    MCPToolBridge,
    ModelReply,
    ToolCall,
    ToolResultTooLargeError,
    chat_turn,
)
from job_agent.database import JobDatabase
from job_agent.evaluation_harness import run_regression_evaluation
from job_agent.cli.host import _parser


PROFILE = {"name": "Test", "skills": {"Python": ["Built Python services"]}}
PREFERENCES = {"target_roles": ["Engineer"], "work_models": ["Remote"]}


class FakeProvider:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.tool_results = []

    def complete(self, messages, tools):
        assert tools
        return next(self.replies)

    def append_tool_turn(self, messages, reply, results):
        self.tool_results.extend(results)
        messages.extend(
            {"role": "tool", "content": result} for result in results
        )


class FakeBridge:
    def __init__(self, calls=None):
        self.bindings = {"jobs_db__db_stats": ("jobs_db", "db_stats", {})}
        self.calls = []
        self.tool_calls = calls or []

    def model_tools(self):
        return [{"type": "function"}]

    async def call(self, name, arguments):
        self.calls.append((name, arguments))
        return '{"total_jobs": 3}'


def test_chat_uses_only_tool_bridge_and_retains_conversation_once() -> None:
    bridge = FakeBridge()
    provider = FakeProvider(
        [
            ModelReply(
                "",
                [ToolCall("jobs_db__db_stats", {}, "call-1")],
                {},
            ),
            ModelReply("There are 3 jobs.", [], {}),
        ]
    )
    history = [{"role": "user", "content": "previous"}]

    answer = asyncio.run(
        chat_turn(
            "How many jobs?",
            history=history,
            provider=provider,
            bridge=bridge,
        )
    )

    assert answer == "There are 3 jobs."
    assert bridge.calls == [("jobs_db__db_stats", {})]
    assert provider.tool_results == ['{"total_jobs": 3}']
    assert [message["role"] for message in history] == [
        "user",
        "user",
        "tool",
        "assistant",
    ]


def test_oversized_tool_result_is_reported_and_chat_retries(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("JOB_AGENT_DATA_DIR", str(tmp_path))

    class OversizedThenSmallBridge(FakeBridge):
        async def call(self, name, arguments):
            self.calls.append((name, arguments))
            if arguments["limit"] > 25:
                raise ToolResultTooLargeError(
                    "MCP tool jobs_db__list_jobs returned 22,735 characters; "
                    "No result data was passed to the model."
                )
            return "25 compact job records"

    bridge = OversizedThenSmallBridge()
    provider = FakeProvider(
        [
            ModelReply(
                "",
                [
                    ToolCall(
                        "jobs_db__list_jobs",
                        {"limit": 300},
                        "call-oversized",
                    )
                ],
                {},
            ),
            ModelReply(
                "",
                [
                    ToolCall(
                        "jobs_db__list_jobs",
                        {"limit": 25},
                        "call-retry",
                    )
                ],
                {},
            ),
            ModelReply("I used a smaller result.", [], {}),
        ]
    )

    answer = asyncio.run(
        chat_turn(
            "How old are jobs when I apply?",
            history=[],
            provider=provider,
            bridge=bridge,
        )
    )

    assert answer == "I used a smaller result."
    assert [arguments["limit"] for _, arguments in bridge.calls] == [300, 25]
    assert "22,735 characters" in provider.tool_results[0]
    assert "No result data was passed" in provider.tool_results[0]
    assert provider.tool_results[1] == "25 compact job records"


def test_repeated_oversized_results_end_with_clear_chat_error(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("JOB_AGENT_DATA_DIR", str(tmp_path))

    class OversizedBridge(FakeBridge):
        async def call(self, name, arguments):
            raise ToolResultTooLargeError(
                f"MCP tool {name} returned too much data."
            )

    provider = FakeProvider(
        [
            ModelReply(
                "",
                [ToolCall("jobs_db__list_jobs", {"limit": 300}, f"call-{turn}")],
                {},
            )
            for turn in range(agent_host.MAX_TOOL_CALLS_PER_TURN + 1)
        ]
    )
    answer = asyncio.run(
        chat_turn(
            "How old are jobs when I apply?",
            history=[],
            provider=provider,
            bridge=OversizedBridge(),
        )
    )

    assert "couldn't complete this request" in answer
    assert "No oversized result data was passed to the model" in answer


def test_application_timing_stats_aggregate_all_applied_jobs(tmp_path) -> None:
    db = JobDatabase(tmp_path / "jobs.db")
    for url, published, applied in (
        ("https://example.test/1", "2026-01-01", "2026-01-11T12:00:00+00:00"),
        ("https://example.test/2", "2026-01-01", "2026-01-21T12:00:00+00:00"),
        ("https://example.test/3", "", "2026-01-21T12:00:00+00:00"),
        ("https://example.test/4", "2026-01-31", "2026-01-21T12:00:00+00:00"),
    ):
        db.save_job(
            {
                "url": url,
                "title": "Engineer",
                "date_published": published,
            }
        )
        assert db.record_action(url, "APPLIED")
        db.connection.execute(
            "UPDATE jobs SET action_at = ? WHERE url = ?",
            (applied, url),
        )
    db.connection.commit()

    stats = db.get_application_timing_stats()

    assert stats["applied_jobs"] == 4
    assert stats["applications_with_usable_dates"] == 2
    assert stats["applications_excluded"] == 2
    assert stats["average_age_days"] == 15
    assert stats["min_age_days"] == 10
    assert stats["max_age_days"] == 20
    db.close()


def test_mcp_bridge_rejects_non_allowlisted_tool_and_audits_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bridge = MCPToolBridge(["jobs_db", "workflow", "tracking"])
    calls = []

    class Session:
        async def call_tool(self, name, *, arguments):
            calls.append((name, arguments))
            return SimpleNamespace(
                structuredContent={"count": 1},
                content=[],
                isError=False,
            )

    audited = []
    bridge.sessions["jobs_db"] = Session()
    bridge.bindings["jobs_db__db_stats"] = ("jobs_db", "db_stats", {})
    monkeypatch.setattr(agent_host, "_audit_tool_call", lambda *args: audited.append(args))

    async def run():
        with pytest.raises(PermissionError):
            await bridge.call("jobs_db__shell", {})
        return await bridge.call("jobs_db__db_stats", {})

    result = asyncio.run(run())
    assert json.loads(result) == {"count": 1}
    assert calls == [("db_stats", {})]
    assert audited == [
        ("jobs_db__shell", "denied"),
        ("jobs_db__db_stats", "success"),
    ]


def test_cover_letter_mcp_tool_uses_gemini_without_per_job_confirmation(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from job_agent.mcp_servers import host

    db = JobDatabase(tmp_path / "jobs.db")
    monkeypatch.setattr(host, "_open_db", lambda: JobDatabase(db.path))
    monkeypatch.setattr(
        host,
        "build_review_packet",
        lambda job_url, database: {
            "job": {"title": "Engineer", "company": "Example"},
        },
    )
    provider_calls = []
    monkeypatch.setattr(
        host,
        "generate_letter",
        lambda *args, **kwargs: provider_calls.append((args, kwargs))
        or {"generated": True},
    )

    try:
        result = asyncio.run(
            host.generate_cover_letter("https://jobs.example/1")
        )
        assert result == {"generated": True}
        assert len(provider_calls) == 1
        assert db.connection.execute(
            "SELECT actor, approval_required, approved FROM audit_log "
            "WHERE event_type = 'cover_letter.external_transfer_started'"
        ).fetchone() == ("system", 0, 0)
    finally:
        db.close()


def test_chat_trace_keeps_content_out_of_local_run_log(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trace_path = tmp_path / "trace.jsonl"
    monkeypatch.setenv("JOB_AGENT_TRACE_PATH", str(trace_path))
    bridge = FakeBridge()
    provider = FakeProvider([ModelReply("Done.", [], {})])

    answer = asyncio.run(
        chat_turn(
            "Search for role for person@example.test",
            history=[],
            provider=provider,
            bridge=bridge,
            trace_id="run-1",
        )
    )

    trace = trace_path.read_text(encoding="utf-8")
    assert answer == "Done."
    assert "person@example.test" not in trace
    assert '"event": "user.input"' in trace
    assert '"event": "model.completed"' in trace
    assert '"sha256"' in trace


def test_gemini_remote_requires_explicit_data_opt_in(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    from job_agent.config import default_config, save_config, set_data_dir

    set_data_dir(tmp_path)
    runtime_config = default_config()
    runtime_config["remote"]["chat"] = True
    save_config(runtime_config)
    monkeypatch.delenv("JOB_AGENT_ALLOW_REMOTE_AGENT_DATA", raising=False)
    with pytest.raises(PermissionError, match="Remote Gemini use is disabled"):
        GeminiProvider(client=object())

    monkeypatch.setenv("JOB_AGENT_ALLOW_REMOTE_AGENT_DATA", "true")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        provider = GeminiProvider(client=object())
    assert provider.model


def test_gemini_provider_maps_mcp_tool_calls_and_results(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    from google.genai import types

    from job_agent.config import default_config, save_config, set_data_dir

    set_data_dir(tmp_path)
    runtime_config = default_config()
    runtime_config["remote"]["chat"] = True
    save_config(runtime_config)
    monkeypatch.setenv("JOB_AGENT_ALLOW_REMOTE_AGENT_DATA", "true")

    class Models:
        def __init__(self):
            self.requests = []

        def generate_content(self, **kwargs):
            self.requests.append(kwargs)
            if len(self.requests) == 1:
                content = types.Content(
                    role="model",
                    parts=[
                        types.Part(
                            function_call=types.FunctionCall(
                                name="jobs_db__db_stats",
                                args={"limit": 1},
                            )
                        )
                    ],
                )
            else:
                content = types.Content(
                    role="model",
                    parts=[types.Part(text="There is one job.")],
                )
            return SimpleNamespace(candidates=[SimpleNamespace(content=content)])

    models = Models()
    tools = [
        {
            "type": "function",
            "function": {
                "name": "jobs_db__db_stats",
                "description": "Count jobs",
                "parameters": {
                    "type": "object",
                    "properties": {"limit": {"type": "integer"}},
                },
            },
        }
    ]
    messages = [
        {"role": "system", "content": "Use tools."},
        {"role": "user", "content": "Count jobs."},
    ]

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        provider = GeminiProvider(client=SimpleNamespace(models=models))
        tool_reply = provider.complete(messages, tools)
        assert len(tool_reply.tool_calls) == 1
        assert tool_reply.tool_calls[0].name == "jobs_db__db_stats"
        assert tool_reply.tool_calls[0].arguments == {"limit": 1}
        provider.append_tool_turn(messages, tool_reply, ["1"])
        final_reply = provider.complete(messages, tools)

    assert final_reply.content == "There is one job."
    assert models.requests[0]["config"].tools[0].function_declarations[0].name == "jobs_db__db_stats"
    assert messages[-1]["content"].parts[0].function_response.response == {"result": "1"}


def test_ollama_provider_rejects_remote_endpoints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JOB_AGENT_ALLOW_REMOTE_AGENT_DATA", "true")
    with pytest.raises(PermissionError, match="Ollama endpoints must be local"):
        agent_host.OllamaProvider(host="https://models.example")


def test_ollama_decision_agent_rejects_remote_endpoints() -> None:
    from job_agent.llm.decision_agent import DecisionAgent

    with pytest.raises(PermissionError, match="Ollama endpoints must be local"):
        DecisionAgent(host="https://models.example")


def test_daily_mode_generates_remote_letters_by_default_then_syncs_and_digests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prepared = []

    class Bridge:
        def __init__(self, servers):
            assert servers == ["tracking"]

        def connect(self):
            from contextlib import asynccontextmanager

            @asynccontextmanager
            async def context():
                yield self

            return context()

        async def call(self, name, arguments):
            if name == "tracking__sync_application_emails":
                return '{"synced": 2}'
            assert name == "tracking__get_daily_application_digest"
            return "Daily digest"

    monkeypatch.setattr(
        agent_host,
        "_run_job_preparation",
        lambda name, email, **kwargs: prepared.append((name, email, kwargs)),
    )
    monkeypatch.setattr(agent_host, "MCPToolBridge", Bridge)

    result = asyncio.run(agent_host.daily_mode(name="Candidate", email="a@example.test"))
    assert prepared == [("Candidate", "a@example.test", {"generate_remote_letters": True})]
    assert result == {"email_sync": '{"synced": 2}', "digest": "Daily digest"}


def test_daily_job_prep_generates_remote_letters_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commands = []
    monkeypatch.setattr(
        agent_host.subprocess,
        "run",
        lambda command, **kwargs: commands.append(command)
        or SimpleNamespace(returncode=0),
    )

    agent_host._run_job_preparation("Candidate", "person@example.test")
    assert "--no-review" in commands[0]
    assert "--no-cover-letters" not in commands[0]

    agent_host._run_job_preparation(
        "Candidate", "person@example.test", generate_remote_letters=False
    )
    assert "--no-cover-letters" in commands[1]


def test_daily_cli_generates_cloud_letters_by_default_with_opt_out() -> None:
    assert _parser().parse_args(["daily"]).no_remote_letters is False
    assert (
        _parser()
        .parse_args(["daily", "--no-remote-letters"])
        .no_remote_letters
        is True
    )


def test_cli_package_module_is_runnable() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "job_agent.cli", "--help"],
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0
    assert "evaluate-regressions" in result.stdout


def test_mcp_stdio_bridge_connects_to_real_jobs_server(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JOB_AGENT_DB_PATH", str(tmp_path / "jobs.db"))
    monkeypatch.setattr(agent_host, "_audit_tool_call", lambda *_: None)
    bridge = MCPToolBridge(["jobs_db", "workflow", "tracking", "settings"])

    async def run():
        async with bridge.connect():
            assert "jobs_db__db_stats" in bridge.bindings
            assert "workflow__generate_cover_letter" in bridge.bindings
            assert "tracking__confirm_interview_calendar_event" in bridge.bindings
            assert "settings__update_candidate_profile" in bridge.bindings
            assert "settings__add_website" in bridge.bindings
            result = await bridge.call("jobs_db__db_stats", {})
            return json.loads(result)

    result = asyncio.run(run())
    assert result["total_jobs"] == 0


def test_settings_mcp_updates_profile_and_adds_validated_website(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from job_agent.config import atomic_write_json, profile_path, set_data_dir
    from job_agent.mcp_servers import settings

    set_data_dir(tmp_path)
    atomic_write_json(
        profile_path(),
        {"name": "Test", "skills": ["Python"], "custom_note": "preserved"},
    )

    result = settings.update_candidate_profile(
        location="Sofia",
        skills=["Python", "SQL"],
    )
    assert result["updated_fields"] == ["location", "skills"]
    profile = json.loads(profile_path().read_text(encoding="utf-8"))
    assert profile == {
        "name": "Test",
        "location": "Sofia",
        "skills": ["Python", "SQL"],
        "custom_note": "preserved",
    }
    with pytest.raises(ValueError, match="non-negative"):
        settings.update_candidate_profile(years_experience=-1)
    assert json.loads(profile_path().read_text(encoding="utf-8")) == profile

    website = settings.add_website("https://dev.bg/company/jobs/ml-ai-data/")
    assert website["added"] is True
    assert (
        settings.add_website("https://dev.bg/company/jobs/ml-ai-data/")["added"]
        is False
    )
    assert website["websites"] == ["https://dev.bg/company/jobs/ml-ai-data/"]

    with pytest.raises(ValueError, match="HTTPS"):
        settings.add_website("http://dev.bg/company/jobs/")


def test_real_cover_letter_mcp_tool_has_no_confirmation_step() -> None:
    bridge = MCPToolBridge(["workflow"])

    async def run():
        async with bridge.connect():
            binding = bridge.bindings["workflow__generate_cover_letter"][2]
            parameters = binding["function"]["parameters"]["properties"]
            return parameters

    parameters = asyncio.run(run())
    assert "job_url" in parameters
    assert "ctx" not in parameters


def test_regression_harness_excludes_current_row_and_separates_legacy_decisions(
    tmp_path,
) -> None:
    db = JobDatabase(tmp_path / "jobs.db")
    db.save_job(
        {
            "url": "https://jobs.example/applied",
            "title": "Engineer",
            "company": "A",
            "description": "Python work",
            "tags": ["Python"],
        }
    )
    db.record_action("https://jobs.example/applied", "APPLIED")
    db.save_job(
        {
            "url": "https://jobs.example/skipped",
            "title": "Other Engineer",
            "company": "B",
            "description": "Java work",
            "tags": ["Java"],
        }
    )
    db.record_action("https://jobs.example/skipped", "SKIPPED")
    db.save_job(
        {
            "url": "https://jobs.example/legacy",
            "title": "Legacy Role",
            "company": "C",
            "description": "Old decision",
        }
    )
    db.record_action("https://jobs.example/legacy", "NOT_RECOMMENDED")

    class Agent:
        model = "test"

        def __init__(self):
            self.histories = []

        def decide(self, profile, preferences, match, *, history):
            self.histories.append((match.job.url, history))
            return SimpleNamespace(
                decision="APPLY" if "applied" in match.job.url else "SKIP"
            )

    agent = Agent()
    try:
        result = run_regression_evaluation(
            db,
            agent=agent,
            profile_data=PROFILE,
            preferences_data=PREFERENCES,
        )
        assert result["human_reference"]["cases"] == 2
        assert result["human_reference"]["correct"] == 2
        assert result["legacy_agent_consistency"]["cases"] == 1
        assert result["database_modified"] is False
        assert all(
            row.get("url") != evaluated_url
            for evaluated_url, history in agent.histories
            for row in history
        )
        assert db.get_action("https://jobs.example/applied") == "APPLIED"
    finally:
        db.close()
