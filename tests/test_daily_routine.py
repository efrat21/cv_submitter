from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

from job_agent import daily_routine, review
from job_agent.database import JobDatabase
from job_agent.models import CandidateProfile, Job


def test_daily_routine_backfills_only_missing_recommended_letters(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from job_agent import config

    data_dir = tmp_path / "runtime"
    monkeypatch.setenv("JOB_AGENT_DATA_DIR", str(data_dir))
    runtime_config = config.default_config()
    runtime_config["remote"]["cover_letter"] = True
    config.save_config(runtime_config)

    db = JobDatabase(tmp_path / "jobs.db")
    recommended_urls = [
        "https://jobs.example/recommended-1",
        "https://jobs.example/recommended-2",
    ]
    for url in [*recommended_urls, "https://jobs.example/skipped"]:
        db.save_job(
            {
                "url": url,
                "title": "Engineer",
                "company": url.rsplit("/", 1)[-1],
                "description": "Python role",
            }
        )
    for url in recommended_urls:
        db.record_action(url, "RECOMMENDED")
    db.record_action("https://jobs.example/skipped", "NOT_RECOMMENDED")

    existing_letter = tmp_path / "letters" / "recommended-2.md"
    existing_letter.parent.mkdir()
    existing_letter.write_text("Existing letter", encoding="utf-8")
    monkeypatch.setattr(
        daily_routine,
        "letter_path_for",
        lambda job: tmp_path / "letters" / f"{job.company}.md",
    )
    generated_urls = []

    class StubCoverLetterAgent:
        def run(self, *, job, save_path, **kwargs):
            generated_urls.append(job.url)
            path = Path(save_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("Generated letter", encoding="utf-8")
            return "Generated letter"

    monkeypatch.setattr(daily_routine, "CoverLetterAgent", StubCoverLetterAgent)
    args = SimpleNamespace(
        no_cover_letters=False,
        name="Candidate",
        profile="unused-profile.json",
    )
    profile = CandidateProfile(name="Candidate")

    try:
        result = daily_routine.generate_missing_cover_letters(args, db, profile)

        assert result == {"generated": 1, "errors": 0, "skipped": 0}
        assert generated_urls == [recommended_urls[0]]
        assert (tmp_path / "letters" / "recommended-1.md").is_file()

        second_result = daily_routine.generate_missing_cover_letters(args, db, profile)
        assert second_result == {"generated": 0, "errors": 0, "skipped": 0}
        assert generated_urls == [recommended_urls[0]]
    finally:
        db.close()


def test_daily_routine_skips_missing_letters_when_remote_opt_in_is_off(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    from job_agent import config

    data_dir = tmp_path / "runtime"
    monkeypatch.setenv("JOB_AGENT_DATA_DIR", str(data_dir))
    runtime_config = config.default_config()
    runtime_config["remote"]["cover_letter"] = False
    config.save_config(runtime_config)
    db = JobDatabase(tmp_path / "jobs.db")
    db.save_job(
        {
            "url": "https://jobs.example/recommended",
            "title": "Engineer",
            "company": "Example",
            "description": "Python role",
        }
    )
    db.record_action("https://jobs.example/recommended", "RECOMMENDED")
    monkeypatch.setattr(
        daily_routine,
        "letter_path_for",
        lambda _job: tmp_path / "missing-letter.md",
    )

    def fail_if_constructed():
        raise AssertionError("Cover-letter provider should not be initialized")

    monkeypatch.setattr(daily_routine, "CoverLetterAgent", fail_if_constructed)
    args = SimpleNamespace(
        no_cover_letters=False,
        name="Candidate",
        profile="missing-profile.json",
    )
    try:
        result = daily_routine.generate_missing_cover_letters(args, db)

        assert result == {"generated": 0, "errors": 0, "skipped": 1}
        output = capsys.readouterr().out
        assert "remote cover-letter opt-in is off" in output
        assert "generated 0 | errors 0 | skipped 1" in output
    finally:
        db.close()


def test_read_urls_uses_configured_websites_when_daily_file_is_missing(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from job_agent import config

    data_dir = tmp_path / "runtime"
    monkeypatch.setenv("JOB_AGENT_DATA_DIR", str(data_dir))
    config.save_config(
        {
            **config.default_config(),
            "websites": ["https://dev.bg/company/jobs/python/"],
        }
    )
    args = SimpleNamespace(url=[], urls_file=str(tmp_path / "missing-daily-urls.txt"))

    assert daily_routine.read_urls(args) == [
        ("https://dev.bg/company/jobs/python/", None)
    ]


def test_read_urls_merges_and_deduplicates_cli_file_and_config(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from job_agent import config

    data_dir = tmp_path / "runtime"
    monkeypatch.setenv("JOB_AGENT_DATA_DIR", str(data_dir))
    config.save_config(
        {
            **config.default_config(),
            "websites": [
                "https://dev.bg/company/jobs/python/",
                "https://jobs.bg/job/senior-engineer",
            ],
        }
    )
    urls_file = tmp_path / "daily_urls.txt"
    urls_file.write_text(
        "https://dev.bg/company/jobs/python/ | cv.pdf\n",
        encoding="utf-8",
    )
    args = SimpleNamespace(
        url=["https://dev.bg/company/jobs/python/"],
        urls_file=str(urls_file),
    )

    assert daily_routine.read_urls(args) == [
        ("https://dev.bg/company/jobs/python/", None),
        ("https://jobs.bg/job/senior-engineer", None),
    ]


def test_review_falls_back_to_default_cv_when_job_cv_is_missing(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    default_cv = tmp_path / "candidate.pdf"
    default_cv.write_bytes(b"%PDF-1.4")
    missing_job_cv = tmp_path / "old-candidate.pdf"
    job = Job(
        url="https://jobs.example/jobs/101",
        title="Engineer",
        company="Example",
        description="Build software",
    )
    db = JobDatabase(tmp_path / "jobs.db")
    selected_cv_paths: list[str] = []

    async def open_application(args) -> None:
        selected_cv_paths.append(args.cv)

    monkeypatch.setattr(review, "run_browser_application", open_application)
    monkeypatch.setattr("builtins.input", lambda _prompt: "q")
    args = SimpleNamespace(
        name="Candidate",
        email="candidate@example.test",
        cv=str(default_cv),
    )

    try:
        asyncio.run(
            review.review_applications(
                [{"job": job, "letter": None, "cv": str(missing_job_cv)}],
                args,
                db,
            )
        )

        assert selected_cv_paths == [str(default_cv.resolve())]
        assert "Trying the default CV." in capsys.readouterr().out
    finally:
        db.close()
