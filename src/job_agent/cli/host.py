"""Command-line entry point for the M6 agent host."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

from job_agent.agent_host import daily_mode, interactive_chat
from job_agent.config import DEFAULT_DB_PATH, set_data_dir
from job_agent.database import JobDatabase
from job_agent.evaluation_harness import run_regression_evaluation
from job_agent.llm.decision_agent import create_decision_agent


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="job-agent")
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Use a different runtime data directory",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    chat = commands.add_parser("chat", help="Start interactive natural-language MCP chat")
    chat.add_argument("--data-dir", default=None)
    setup = commands.add_parser("setup", help="Guided setup wizard")
    setup.add_argument("section", nargs="?", choices=("profile", "google", "websites"))
    setup.add_argument("--data-dir", default=None)
    doctor = commands.add_parser("doctor", help="Check installation and data health")
    doctor.add_argument("--data-dir", default=None)
    export_logs = commands.add_parser("export-logs", help="Export redacted diagnostic logs")
    export_logs.add_argument("destination")
    export_logs.add_argument("--data-dir", default=None)
    browser = commands.add_parser("install-browser", help="Install Playwright Chromium")
    browser.add_argument("--data-dir", default=None)

    daily = commands.add_parser(
        "daily", help="Prepare jobs, sync email, and print the local digest"
    )
    daily.add_argument("--data-dir", default=None)
    daily.add_argument(
        "--no-review",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    daily.add_argument("--name", default="")
    daily.add_argument("--email", default="")
    daily.add_argument(
        "--skip-job-prep",
        action="store_true",
        help="Skip legacy discovery/evaluation/letter preparation",
    )
    daily.add_argument(
        "--skip-email-sync",
        action="store_true",
        help="Do not access Gmail; still print the local digest",
    )
    daily.add_argument(
        "--no-remote-letters",
        action="store_true",
        help="Skip cloud cover-letter generation",
    )
    daily.add_argument(
        "--no-cover-letters",
        action="store_true",
        help=argparse.SUPPRESS,
    )

    regression = commands.add_parser(
        "evaluate-regressions",
        help="Evaluate stored human decisions with the configured local model",
    )
    regression.add_argument("--data-dir", default=None)
    regression.add_argument("--db", default=None)
    regression.add_argument("--profile", default=None)
    regression.add_argument("--preferences", default=None)
    regression.add_argument("--model", default=None)
    for name, help_text in (
        ("mcp-jobs", "Run the jobs MCP server"),
        ("mcp-workflow", "Run the workflow MCP server"),
        ("mcp-tracking", "Run the tracking MCP server"),
        ("mcp-settings", "Run the local profile and website settings MCP server"),
    ):
        subcommand = commands.add_parser(name, help=help_text)
        subcommand.add_argument("--data-dir", default=None)
    return parser


def main() -> None:
    args = _parser().parse_args()
    sub_data_dir = getattr(args, "data_dir", None)
    set_data_dir(sub_data_dir or args.data_dir)
    if args.command == "setup":
        from job_agent.setup import run_setup
        try:
            result = run_setup(args.section)
        except KeyboardInterrupt:
            print("Setup cancelled; existing configuration was left unchanged.")
            sys.exit(1)
        except (ValueError, FileNotFoundError, json.JSONDecodeError) as exc:
            print(f"Setup failed: {exc}")
            sys.exit(1)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    if args.command == "doctor":
        from job_agent.diagnostics import run_doctor
        checks, exit_code = run_doctor()
        for check in checks:
            print(f"{check['status']}: {check['name']} - {check['detail']}")
        sys.exit(exit_code)
    if args.command == "export-logs":
        from job_agent.diagnostics import export_logs
        try:
            target = export_logs(args.destination)
        except Exception as exc:
            print(f"Log export failed: {exc}")
            sys.exit(1)
        print(str(target))
        return
    if args.command == "install-browser":
        from job_agent.diagnostics import install_browser
        try:
            result = install_browser()
        except Exception as exc:
            print(f"Browser install failed: {exc}")
            sys.exit(1)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    if args.command == "mcp-jobs":
        from job_agent.mcp_server import main as mcp_main
        mcp_main()
        return
    if args.command == "mcp-workflow":
        from job_agent.mcp_servers.host import main as mcp_main
        mcp_main()
        return
    if args.command == "mcp-tracking":
        from job_agent.mcp_servers.tracking_host import main as mcp_main
        mcp_main()
        return
    if args.command == "mcp-settings":
        from job_agent.mcp_servers.settings import main as mcp_main
        mcp_main()
        return
    if args.command == "chat":
        asyncio.run(interactive_chat())
        return
    if args.command == "daily":
        from job_agent.config import load_config
        remote_letters = bool(load_config().get("remote", {}).get("cover_letter", False))
        result = asyncio.run(
            daily_mode(
                name=args.name,
                email=args.email,
                skip_job_prep=args.skip_job_prep,
                skip_email_sync=args.skip_email_sync,
                generate_remote_letters=remote_letters
                and not (args.no_remote_letters or args.no_cover_letters),
            )
        )
        if args.skip_email_sync:
            print("Email sync skipped.")
        else:
            sync_data = json.loads(result["email_sync"])
            print(f"Email sync completed; {sync_data.get('synced', 0)} messages processed.")
        try:
            digest = json.loads(result["digest"])
        except json.JSONDecodeError:
            print(result["digest"])
        else:
            print(digest.get("text") or json.dumps(digest, ensure_ascii=False, indent=2))
        return

    db = JobDatabase(args.db)
    try:
        agent = create_decision_agent(
            model=args.model or os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")
        )
        report = run_regression_evaluation(
            db,
            agent=agent,
            profile_path=args.profile,
            preferences_path=args.preferences,
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if report["errors"]:
            sys.exit(1)
    finally:
        db.close()


if __name__ == "__main__":
    main()
