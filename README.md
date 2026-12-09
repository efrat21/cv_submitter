# DEV.BG Job Agent (`cv_submitter`)

An autonomous, AI-assisted job discovery, fit evaluation, and application screening pipeline designed to match tech jobs on [DEV.BG](https://dev.bg) with a candidate's profile, draft tailored cover letters, and prepare job applications in a supervised browser session.

---

## Key Features

- **Automated Web Scraping:** Playwright-based crawler that extracts Bulgarian and English job listings, cleans site boilerplate, normalizes tech tags, and skips already-processed jobs.
- **Two-Stage Fit Evaluation:**
  - **Stage 1 (Deterministic Rules):** Fast keyword and section-weighted heuristic scoring (`evaluator.py`).
  - **Stage 2 (Local LLM Reasoning via Ollama):** Constrained JSON-schema evaluation with a concise rationale (`decision_agent.py`).
- **Python Safety Guardrails:** Hard programmatic rules (seniority limits, avoided roles, work models, duplicate detection) that enforce conservative `SKIP` outcomes.
- **Continuous Feedback History Loop:** Human skip reasons are stored in SQLite and automatically injected into subsequent evaluation prompts as few-shot guidance.
- **Personalized Cover Letters:** High-impact, evidence-grounded cover letters generated via Google Gemini (`gemini-3.8-flash`) and saved to Markdown.
- **Email and Interview Tracking:** Read-only Gmail sync classifies application updates, matches messages conservatively to applied jobs, and prepares editable interview proposals.
- **Human-Gated Calendar Events:** Interview events are written to Google Calendar only after explicit MCP elicitation; events have no attendees and do not send invitations.
- **Local Daily Digest:** A local CLI/MCP digest summarizes new email, proposals needing review, and upcoming confirmed interviews. It is never emailed.
- **Natural-Language MCP Host:** `job-agent chat` connects the jobs, workflow, and tracking MCP servers. Tool access is allowlisted; application and calendar changes remain behind human confirmations.
- **Scheduled Daily Preparation:** `job-agent daily` prepares jobs without opening the review UI, syncs Gmail, and prints the digest locally. The Windows scheduled task uses this non-interactive path.
- **Decision Regression Harness:** `job-agent evaluate-regressions` compares fresh model decisions with stored human decisions and separately reports consistency with legacy agent rejections. It does not update the database.
- **Human-in-the-Loop Browser Automation:** Playwright launches a visible browser, accepts cookies, dismisses popups, opens application forms, prefills details, and uploads the CV—leaving final submission safely to human review.
- **Real-Time Analytics Dashboard:** ASCII terminal dashboard displaying conversion rates, application statuses, and top target companies.

---

## Quick Links

- **[ONBOARDING.md](ONBOARDING.md)** — Architecture, data model, and implementation details.
- **[Project Structure](project%20structure.md)** — Directory layout and component map.
- **[Chat Model Benchmark](docs/chat_model_benchmark.md)** — Historical local Ollama and Colibri chat-agent trial results.

---

## Quickstart

### 1. Prerequisites
- **Python 3.11+**
- **[uv](https://docs.astral.sh/uv/)** package manager
- **[Ollama](https://ollama.com/)** with `qwen2.5:7b` (or chosen model):
  ```bash
  ollama pull qwen2.5:7b
  ```
- **Google Gemini API Key** in `.env`:
  ```env
  GEMINI_API_KEY="your-gemini-api-key"
  ```

### 2. Install Environment & Playwright
```bash
# Sync virtual environment & locked dependencies
uv sync

# Install Chromium browser binaries
uv run playwright install chromium
```

### 3. Configure your profile
Run the setup wizard before starting the workflow:

```bash
uv run job-agent setup profile
```

The wizard collects your contact details and job preferences, and lets you
import a `candidate_profile.json` or provide a CV (`.txt`, `.pdf`, or `.docx`)
to create a profile. Evaluation requires a profile and preferences. The CV is
copied into the application's data directory for browser upload. By default,
that directory is `%LOCALAPPDATA%\JobAgent` on Windows and `~/.job-agent` on
other platforms; override it with `--data-dir` or `JOB_AGENT_DATA_DIR`.

### 4. Run the Unified Batch Orchestrator
Launch the end-to-end interactive agent pipeline (Discovery -> Fit Assessment -> Cover Letters -> Browser Review -> Dashboard):

```bash
uv run python src/job_agent/main.py --batch-size 5 --name "Your Full Name" --email "your.email@example.com" --url "https://dev.bg/company/jobs/ml-ai-data/" --model qwen2.5:7b
```

The command uses the CV configured during setup. To use a different file for
this run, add `--cv "path/to/your-cv.pdf"`.

### 5. MCP Jobs DB Server (read-only foundation)
The deterministic job store is now exposed as an MCP server for orchestration clients while keeping the legacy CLI flow intact.

```bash
uv run job-agent-mcp
```

The server exposes read-only tools such as `db_stats`,
`get_application_timing_stats`, `list_jobs`, `get_job`,
`get_feedback_history`, and `get_recent_audit` over stdio transport.

This is an MCP backend, not an interactive command: when run by itself, it
waits quietly for an MCP client on stdin/stdout. To use the assistant, run
`uv run job-agent chat`; it starts the jobs, workflow, and tracking servers
automatically. Use `job-agent-mcp` directly only when configuring another MCP
client to launch it.

### 6. MCP Evaluation and Review Server
The workflow server provides evaluation, cover-letter drafts, review packets, and human-confirmed feedback. It is separate from the read-only jobs database server:

```bash
uv run job-agent-workflow-mcp
```

It exposes `evaluate_job_fit`, `generate_cover_letter`, `get_application_review`, `review_application`, and `get_decision_feedback` over stdio. It uses the existing `data/jobs.db`; `JOB_AGENT_DB_PATH` can point both workflow and tracking servers at the same existing database. Evaluation saves an agent recommendation without changing the human `APPLIED`/`SKIPPED` action and skips jobs already evaluated or applied to. `review_application` asks for explicit human confirmation; this server never submits applications. Cover-letter generation sends the candidate profile and job details to the configured Gemini provider.

The workflow uses `jobs.db`, `candidate_profile.json`, and
`candidate_preferences.json` in the configured application data directory. Run
`uv run job-agent setup profile` to create or import the candidate files. A
local Ollama service is used by default for evaluation; `GEMINI_API_KEY` is
required for remote cover-letter generation. Set `JOB_AGENT_DB_PATH`,
`JOB_AGENT_PROFILE_PATH`, `JOB_AGENT_PREFERENCES_PATH`, or `OLLAMA_MODEL` to
override the corresponding defaults.

### 7. Email and Calendar Tracking
To authorize email and calendar access:

1. Open [Google Cloud Console](https://console.cloud.google.com/) and sign in
   with the Google account you want the application to access.
2. Create a project or select an existing project.
3. Open **APIs & Services > Library**, search for **Gmail API** and/or
   **Google Calendar API**, and enable the APIs you need.
4. Open **APIs & Services > OAuth consent screen** and configure the consent
   screen. For personal use, choose **External** if required and add your
   Google account as a test user.
5. Open **APIs & Services > Credentials**, then create an OAuth client ID:
   choose **Desktop app** as the application type.
6. Download the generated client JSON file. This file identifies the OAuth
   desktop application; it is not your Gmail password and is separate from
   the authorization token created later.

Run `uv run job-agent setup google` and provide the downloaded JSON file's
full path when prompted. For example, on Windows the path may look like:

```text
D:\credentials\client_secret_123456.apps.googleusercontent.com.json
```

Setup validates the desktop client, copies it to
`secrets/client_secret.json` under the application data directory, and starts
Google's consent flow for the services you select. Keep the downloaded JSON
private and do not commit it to Git. Gmail requests read-only access; Calendar
access can create events only after separate confirmation. The default token paths are
`secrets/token_gmail.json` and `secrets/token_calendar.json` under that same
data directory.

Set `JOB_AGENT_GOOGLE_OAUTH_CLIENT`, `JOB_AGENT_GMAIL_TOKEN_PATH`, or
`JOB_AGENT_CALENDAR_TOKEN_PATH` only if you need to override those runtime
paths. Grant only the requested scopes.

Start the tracking MCP server:

```bash
uv run job-agent-tracking-mcp
```

Its tools sync/read Gmail, list tracked email and pending interview proposals, request explicit confirmation before creating calendar events, and return a local-only daily digest. Gmail sync does not mark messages read or change labels. Interview events are private, contain no attendees, and send no invitations. Correct extracted date/time/timezone details during confirmation; missing details must be supplied before an event can be created.

Print the daily digest locally:

```bash
uv run job-agent-daily-digest
```

### 8. Agent Host and Scheduling

Start interactive natural-language control (local Ollama by default):

```bash
uv run job-agent chat
```

The host connects the jobs, workflow, tracking, and local settings MCP servers
and exposes an allowlist of their tools. In chat, you can also update candidate
profile fields and add supported job-listing websites to the local configuration.
Job postings and email text returned by tools are treated as untrusted data.
Review and calendar tools retain their in-band confirmation prompts.
Cover-letter generation sends candidate/job data to Gemini without a
per-generation confirmation; review the resulting draft before using it.
Boolean consent prompts can be answered `y`; multi-field review forms accept a
JSON object matching the fields shown in the terminal.

Run the unattended daily preparation and local digest:

```bash
uv run job-agent daily --name "Your Name" --email "you@example.com"
```

This runs the existing routine with `--no-review`, generates cover letters with
Gemini by default, then syncs Gmail and prints the digest. Candidate profile
and job details are sent to Gemini for each generated letter. Pass
`--no-remote-letters` to skip cloud letter generation. The daily workflow does
not submit applications, approve calendar events, or email the digest. It also
generates any missing letters for previously recommended jobs without
re-evaluating them.
For a digest without job preparation or Gmail access, use
`--skip-job-prep --skip-email-sync`.

For interactive job review, use the **Run Job Agent Daily** desktop shortcut.
It runs `run_daily_review.bat` directly and waits for your decision on each
recommended job; the scheduled task remains non-interactive.

Configure chat and job evaluation to use local Ollama (the default) or Gemini;
select Gemini with `uv run job-agent setup profile`.
Gemini uses the same `GEMINI_API_KEY` and `GEMINI_MODEL` as cover-letter
generation. Set the key in `.env` or the environment, never in the repository.
Remote chat and evaluation also require their capability opt-in in setup and
`JOB_AGENT_ALLOW_REMOTE_AGENT_DATA=true`. This allows chat content and MCP
results, potentially including candidate and email data, to be sent to Google.
The daily task does not use the interactive chat provider.

Evaluate stored decisions without changing them:

```bash
uv run job-agent evaluate-regressions
```

The harness uses `APPLIED`/`SKIPPED` as human reference labels, excludes each
case from its own history examples, and reports `NOT_RECOMMENDED` cases
separately as legacy-agent consistency checks.

Register or update the Windows daily task (it runs preparation only; review
remains interactive and cover letters are generated through Gemini by default):

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_daily_task.ps1 -Name "Your Name" -Email "you@example.com"
```

Use `-NoRemoteLetters` to opt out of cloud cover-letter generation in the
scheduled run. Re-run the setup script to update an existing scheduled task.

---

## Workflow & Step Skipping

The orchestrator operates in cyclical batches of 3 steps:
1. **Step 1:** Scrape new jobs from DEV.BG into `data/jobs.db`.
2. **Step 2:** Evaluate job fit with Ollama and generate cover letters with Gemini.
3. **Step 3:** Open visible browser review and prefill application forms.

You can selectively bypass steps using `--skip_step`:
```bash
# Skip scraping and evaluate existing database jobs directly:
uv run python src/job_agent/main.py --skip_step 1 --batch-size 5

# Skip scraping & LLM evaluation (open browser review for pre-evaluated jobs):
uv run python src/job_agent/main.py --skip_step 1 2
```

---

## Standalone Commands

| Task | Command | Description |
| :--- | :--- | :--- |
| **Parse CV** | `uv run python -m job_agent.cv_parser --cv "path/to/your-cv.pdf"` | Extracts skills, sections, and evidence from `.txt`, `.pdf`, or `.docx` files. Use `uv run job-agent setup profile` to save the profile and preferences in the application data directory. |
| **Stage 1 Matcher** | `uv run python -m job_agent.llm.evaluator` | Heuristic rule-based matching against `jobs.db` |
| **Stage 2 Decisions** | `uv run python -m job_agent.llm.run_decisions --model qwen2.5:7b` | Batch Ollama inference writing `decisions.json` and `decisions.csv` |
| **Cover Letters** | `uv run python -m job_agent.llm.cover_letter --candidate-name "Name"` | Generates Markdown cover letters for all `APPLY` jobs |
| **Debug Single Job** | `uv run python -m job_agent.debug_decision <url> --show-prompt` | Inspects scraping, pre-match, history, raw LLM prompt, and guardrails for 1 URL |
| **Analytics Dashboard**| `uv run python -m job_agent.dashboard --recent 10` | Displays application statistics and status breakdown |

---

## Safety & Ethics Principles

- **No Blind Applications:** The system never submits application forms automatically. A human always reviews the filled fields and clicks Submit.
- **No CAPTCHA Bypass:** The agent does not bypass anti-bot, CAPTCHA, or Cloudflare challenges.
- **Evidence-Only Experience:** Cover letters and evaluation rationales are strictly grounded in candidate facts from `candidate_profile.json`.

For in-depth architectural details, refer to **[ONBOARDING.md](ONBOARDING.md)**.

## Board Adapter Layer

The adapter contract and registry are in `src/job_agent/adapters/`.
`DevBgAdapter` delegates to the existing scraper to preserve its behavior;
`JobsBgAdapter` handles Jobs.bg pages; and the generic JSON-LD-first adapter
supports selector recipes, including public LinkedIn job pages. Offline
coverage uses saved HTML fixtures:

```bash
uv run pytest tests/test_adapter_parity.py tests/test_jobsbg_adapter.py tests/test_generic_adapters.py -q
```
