from __future__ import annotations

import asyncio

from playwright.async_api import async_playwright

from job_agent.config import default_config, default_cv_upload_path, save_config
from job_agent.devbg.application import (
    FIELD_PATTERNS,
    application_form_visible,
    build_parser,
    safe_fill,
    upload_cv,
)


def test_safe_fill_and_cv_upload_work_in_embedded_application_form(tmp_path) -> None:
    async def run() -> None:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(
                """
                <iframe title="application" srcdoc="
                  <form>
                    <label for='applicant-name'>Full name</label>
                    <input id='applicant-name'>
                    <label for='email'>Email address</label>
                    <input id='email' type='email'>
                    <label for='phone'>Phone number</label>
                    <input id='phone' type='tel'>
                    <label for='cover-letter'>Message</label>
                    <textarea id='cover-letter'></textarea>
                    <input id='resume' type='file' name='resume' accept='.pdf'>
                  </form>
                "></iframe>
                """
            )

            assert await application_form_visible(page, timeout=1000)
            filled: list[str] = []
            await safe_fill(
                page,
                "name",
                FIELD_PATTERNS["name"],
                "Test Candidate",
                filled,
            )
            await safe_fill(
                page,
                "email",
                FIELD_PATTERNS["email"],
                "candidate@example.test",
                filled,
            )
            await safe_fill(
                page,
                "phone",
                FIELD_PATTERNS["phone"],
                "+359 88 123 4567",
                filled,
            )
            await safe_fill(
                page,
                "cover letter",
                FIELD_PATTERNS["cover_letter"],
                "Draft message",
                filled,
            )

            frame = page.frame_locator("iframe")
            assert await frame.locator("#applicant-name").input_value() == "Test Candidate"
            assert await frame.locator("#email").input_value() == "candidate@example.test"
            assert await frame.locator("#phone").input_value() == "+359 88 123 4567"
            assert await frame.locator("#cover-letter").input_value() == "Draft message"
            assert filled == ["name", "email", "phone", "cover letter"]

            cv_path = tmp_path / "candidate.pdf"
            cv_path.write_bytes(b"%PDF-1.4")
            assert await upload_cv(page, cv_path)
            uploaded_file = await frame.locator("#resume").evaluate(
                "(input) => ({name: input.files[0]?.name, size: input.files[0]?.size})"
            )
            assert uploaded_file == {"name": "candidate.pdf", "size": 8}
            await browser.close()

    asyncio.run(run())


def test_configured_cv_path_is_used_by_default(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("JOB_AGENT_DATA_DIR", str(tmp_path))
    configured_cv = tmp_path / "candidate.pdf"
    runtime_config = default_config()
    runtime_config["cv_upload_path"] = str(configured_cv)
    save_config(runtime_config)

    assert default_cv_upload_path() == configured_cv
    args = build_parser().parse_args(
        [
            "--url",
            "https://example.test/job",
            "--name",
            "Candidate",
            "--email",
            "candidate@example.test",
        ]
    )
    assert args.cv == str(configured_cv)
