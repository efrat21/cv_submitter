# Job Agent: Deployment and Onboarding Plan (Revised)

## 1. Goal and scope

Ship a one-folder Windows build of `job-agent.exe` that a technically capable user can unzip, launch, and configure through a single guided `setup` command, without Python, `uv`, or a repository checkout.

The first release stays console-first, uses the existing `job-agent chat` host and MCP tool boundaries, and does not change the human-controlled behavior of application review, email, or calendar.

**Out of scope for this release:** a graphical interface, an installer, code signing, a public privacy site, a one-file portable exe, and support for job boards beyond the existing adapters.

## 2. Principles

These carry over from the original plan because they are cheap and prevent real damage.

- User data lives outside the install folder, so replacing the folder never touches it.
- Secrets never appear in logs, chat transcripts, config summaries, or exported diagnostics. The app never asks for passwords, client secrets, or tokens in chat.
- Gmail and Calendar scopes are requested separately, only for services the user selects.
- Gemini cover-letter generation is enabled by default and sends the candidate profile and job details to Gemini. The user can disable it in setup. Remote chat and remote evaluation remain off unless explicitly enabled.
- Existing safeguards are unchanged: no automatic application submission, no Gmail mutation, no calendar write without a separate explicit confirmation, no attendees or invitations.
- Failures are never reported as success. A skipped, cancelled, or failed step is shown as such.

## 3. Data and configuration design

### 3.1 Data root

- Default: `%LOCALAPPDATA%\JobAgent\`. Override with `--data-dir` or the `JOB_AGENT_DATA_DIR` environment variable.
- All paths resolve from the data root, never from the install directory or the current working directory.

| Item | Location under data root |
| --- | --- |
| Config (name, email, websites, opt-ins) | `config.json` |
| Jobs database (SQLite) | `jobs.db` |
| Google OAuth client file | `secrets/client_secret.json` |
| Google tokens (per service) | `secrets/token_gmail.json`, `secrets/token_calendar.json` |
| Logs | `logs/` |
| Generated letters | `letters/` |
| Playwright browsers | `browsers/` |
| Candidate profile and preferences | candidate\_profile.json, candidate\_preferences.json |
| Imported CV files | cv/ |

The data directory is resolved in this order: `--data-dir`, then `JOB_AGENT_DATA_DIR`, then `%LOCALAPPDATA%\JobAgent`. The same resolver is used by the executable, MCP child processes, migrations, logging, browser setup, and every generated artifact.

### 3.2 Configuration

- `config.json` carries a `schema_version` field. Loading an older version runs a migration that keeps a backup (`config.json.bak`) first.
- Editable preferences (name, email, websites, opt-ins) are separate from credentials and tokens.
- Writes are atomic: write to a temp file, then replace. A crash never leaves a half-written config.
- Configuration fields include separate settings for remote chat, remote evaluation, and remote cover-letter generation. Remote chat is never inferred from a cover-letter setting and the cover-letter setting is never inferred from chat.

### 3.3 Existing website list

- On first run, if `data/daily_urls.txt` exists, offer a one-time import into `config.json` and show what was imported. Never silently overwrite existing entries.
- After import, `config.json` is the source of truth.

### 3.4 Secrets handling

- Credential files are stored under `secrets/` and restricted to the current user where Windows permits.
- Log output and `doctor` redact anything that looks like a token or key.

### 3.5 Migration of existing files

A first run in an existing checkout offers a one-time, user-confirmed copy. Originals are kept; the app never moves or deletes them during migration.

| Existing file | New location | Handling |
| --- | --- | --- |
| `data/jobs.db` | `jobs.db` | Copy, then verify it opens and migrates |
| `data/candidate_profile.json` | `candidate_profile.json` | Copy |
| `data/candidate_preferences.json` | `candidate_preferences.json` | Copy |
| `data/daily_urls.txt` | `config.json` (websites list) | Import, show the result, never overwrite existing entries |
| `data/google_oauth_client.json` | `secrets/client_secret.json` | Copy, restrict permissions |
| `data/gmail_token.json` | `secrets/token_gmail.json` | Copy, restrict permissions |
| `data/calendar_token.json` | `secrets/token_calendar.json` | Copy, restrict permissions |

The path inventory in Phase 1 must confirm this table is complete: every default that is currently relative to the repository or the current working directory needs a row here or a new data-root location.

For migration, copying is a staged operation rather than an in-place upgrade:

1. Resolve and create the target data root only after confirming the parent is writable.
2. Copy existing files to staging names and never modify or delete originals.
3. Open the staged SQLite database, run integrity and migration checks, and keep `jobs.db.bak-<schema>` before replacing the active database.
4. Back up and atomically replace `config.json` with `config.json.bak` before applying a config migration.
5. Verify the copied profile, preferences, OAuth files, tokens, and database with the target executable.
6. Only after verification, place staged files at their final names and report the migration as complete.
7. If any copy or verification fails, leave existing data and originals unchanged and report the failed item; do not present the migration as successful.

SQLite migration metadata must identify the schema version and preserve a pre-migration backup. An older executable must detect a newer schema and refuse to open or modify it; it must explain that the data was created by a newer version and direct the user to restore the previous executable or data backup. An interrupted migration must leave either the pre-migration data or a complete migrated copy, never a partially written database or config.

## 4. The setup wizard

One command, re-runnable at any time: `job-agent setup`. It also runs automatically on first launch of `chat` when no valid config exists, and is reachable from a `/setup` command in chat.

The wizard is deterministic application code, not something the language model has to remember. The chat model gets no shell, filesystem, or browser access through it.

### 4.1 Behavior rules

- Three sections, each independently runnable: `setup profile`, `setup google`, `setup websites`. Running `setup` with no argument walks through all three in order.
- Each section is **idempotent** and **saves atomically when it finishes**. Re-running a section shows the current value and lets the user keep or change it. This provides resume and "update only X" without partial-state machinery.
- Every step shows a one-line "why we ask" (what the value is used for and what data or permission is involved). Optional steps accept `skip` and state which features stay unavailable.
- Cancelling (Ctrl+C or `cancel`) discards the section's unsaved changes and leaves existing config intact.
- Required values are validated before advancing.
- The full wizard ends with one summary that separates **configured**, **skipped**, and **failed** items and asks for confirmation. A single section run just confirms what it changed.

### 4.2 Section: profile

1. Short statement of the privacy model: local storage, read-only Gmail, confirmed calendar writes, applications never auto-submitted.
2. Name: required, non-empty. Used for application drafts and form prefill.
3. Email address: basic format validation. Used for form prefill and as a hint only. The app never infers or silently selects a Google account.
4. **Remote cover letters.** Explain that generation is enabled by default, and that the candidate profile and job details are sent to Gemini. Let the user keep it enabled or turn it off. Remote chat and evaluation remain off unless separately enabled.

5. **Candidate profile and CV.** Evaluation and application drafting need a candidate profile and preferences. Setup asks the user to provide a CV or import an existing `candidate_profile.json`. Candidate preferences are always collected interactively in the setup wizard and saved to `candidate_preferences.json`; the wizard never infers these preferences from a CV or from job history.

   When `candidate_preferences.json` already exists, setup loads it, shows a summary, and offers keep, edit, or replace. In edit mode, each preference section can be changed independently. Cancel or failure leaves the existing file unchanged until the complete section is confirmed and atomically saved.

**Remote defaults.** Gemini cover-letter generation remains enabled by default, matching the existing README and CLI behavior; users can disable it in setup or with the daily command's opt-out flag. Remote chat and evaluation remain off by default, and scheduled tasks must respect the matching settings in `config.json`.

The profile section presents a separate choice for each LLM capability:

- Remote chat provider: off, Ollama, or an OpenAI-compatible endpoint.
- Remote job-evaluation provider: off or an OpenAI-compatible endpoint.
- Remote cover-letter provider: Gemini by default, or off.

The wizard explains the exact profile and job text sent to Gemini and where processing occurs. Remote chat and evaluation providers stay disabled until their separate opt-ins are confirmed. Local Ollama remains opt-in-free because it processes data locally, but setup and doctor report it if it is unavailable.

CV handling:

- The wizard accepts PDF or DOCX where supported by the existing CV parser, copies it to `cv/candidate.<extension>`, and reports the selected path and format.
- If a profile file is imported, the wizard validates it against the existing schema and shows a summary before saving. Invalid files are not silently corrected or replaced.
- The wizard fills `candidate_preferences.json` interactively using this list:
  - Target roles: required as at least one role or phrase, entered one at a time.
  - Locations: optional preferred locations or regions, entered one at a time.
  - Work models: select any of remote, hybrid, onsite, with existing choices shown on re-run.
  - Maximum required years: optional numeric limit; no limit is represented explicitly rather than as `0`.
  - Avoided roles: optional titles or role categories to exclude.
  - Deal-breakers: optional hard constraints, entered one at a time.
  - Strong skills: optional candidate strengths relevant to fit evaluation.
  - Learning skills: optional skills the candidate is developing.
  - Notes: optional free text describing preferences that do not fit the structured fields.
- Every preference prompt shows the current value when editing and allows keep, change, remove, or skip. Invalid types and negative experience limits are rejected before saving.
- The wizard writes preferences in the existing `CandidatePreferences` JSON shape, preserving unknown fields only in the same file if the existing importer explicitly supports them. Otherwise unknown fields are reported rather than silently lost.
- If a CV is used to generate a profile, the generated profile is shown for review and is saved only after confirmation.
- If no CV or existing profile is supplied, setup may finish with candidate evaluation unavailable, but it must clearly label that workflow as incomplete. Candidate preferences may still be saved independently.
- The CV and profile are stored under the data root and are copied or preserved during migration. The original CV is never deleted by migration.

### 4.3 Section: Google (Gmail and Calendar)

1. Choose Gmail, Calendar, both, or neither.
2. Explain each scope before consent:
   - Gmail: `gmail.readonly`, reads recent messages for application tracking. It does not send mail, mark messages read, or change labels.
   - Calendar: `calendar.events`, creates a private interview event only after a separate explicit confirmation. No attendees, no invitations.
3. OAuth client file: explain in plain language that each user supplies a Google OAuth client JSON (see section 7). The wizard accepts a **file path**, validates that it is a desktop-type client file, and copies it into `secrets/`. It never asks for the secret in chat.
4. Launch Google's consent flow in the browser. Report success, cancellation, or error **per service**. A failed or cancelled service is not marked complete; offer retry or skip.
5. Verify with the least invasive check available (a successful token refresh counts as authorized and makes no Gmail or Calendar API call). Setup never syncs email or creates a calendar event as a test.
6. Authorizing one service never requires reauthorizing the other.

### 4.4 Section: websites

1. Accept HTTPS listing URLs one at a time.
2. Validate syntax, hostname, and adapter support. The registry currently supports DEV.BG, Jobs.bg, and LinkedIn. Unsupported hosts are rejected with an explanation. The app does not browse or scrape an unrecognized host.
3. Show the normalized URL and detected site. Allow edit, remove, add another, or skip.
4. Preserve previously configured URLs unless the user explicitly removes them.
5. No preview or test fetch during setup in this release.

### 4.5 Finish

After a full run, offer: search jobs, view the daily workflow, or revisit setup. Do not start a search, Gmail sync, or calendar write without the user's choice.

## 5. Diagnostics commands

- **`job-agent doctor`** prints: app version, data directory and its writability, config validity and schema version, which integrations are authorized (never token contents), OAuth client file present or missing, Chromium present or missing, database status, and log location. It exits non-zero if something required is broken.
- **`job-agent export-logs`** writes a redacted zip of recent logs (no secrets, no email contents) to a path the user chooses.
- **`--data-dir`** on every command, for testing and for users who want data elsewhere.
- Console and logs are forced to UTF-8. DEV.BG and Jobs.bg content is partly Cyrillic.

Each check reports OK, warning, or failure. Exit code is 0 when every check is OK or a warning, and 1 when any check fails.

| Check | Needed for | Missing or broken |
| --- | --- | --- |
| Data directory writable | Everything | Failure |
| `config.json` valid, schema version known | Everything | Failure |
| Database opens and migrates | Everything | Failure |
| Google OAuth client file | Gmail, Calendar | Warning |
| Gmail and Calendar token refresh | Gmail sync, interview events | Warning |
| Chromium installed | Job-site search | Warning |
| Ollama reachable, configured model present | Evaluation and chat, unless a remote provider is opted in | Warning |
| Remote processing opt-in state | Informational | Always OK |

Doctor also reports the selected provider and opt-in state for chat, evaluation, and cover-letter generation without exposing API keys or endpoint credentials. Trace files and MCP logs are included in secret redaction and export-log filtering.

### 5.1 Remote and local LLM usage

Remote processing is capability-specific and applies to every LLM entry point, including interactive chat, one-shot evaluation, regression evaluation, batch daily preparation, MCP tool calls that generate text, and cover-letter generation.

| Usage | Default | Local option | Remote option |
| --- | --- | --- | --- |
| Interactive chat | Off for remote providers | Ollama | OpenAI-compatible endpoint |
| Job fit evaluation | Off for remote providers | Ollama | OpenAI-compatible endpoint |
| Regression evaluation | Off for remote providers | Ollama | OpenAI-compatible endpoint |
| Cover-letter generation | On by default; can be disabled | No remote call; local provider support may be added only in a later release | Gemini |
| MCP text-generation tools | The matching capability's setting | Ollama when the tool supports it | The matching remote provider |

Each remote call must verify the matching capability setting immediately before processing. The user-facing output must name the provider and say whether a profile, CV, job description, email text, or chat history was sent. Provider credentials are read from environment variables or the protected secrets location and are never stored in `config.json` or printed.

An expired or missing remote credential produces a skip or explicit failure for that usage; it must not fall back to an unsuspected local or remote provider. A missing local Ollama service likewise produces a clear failure or skip, never a silent success.

## 6. Packaging and distribution

### 6.1 Approach

- PyInstaller **one-folder** build for Windows x64, built from the locked dependencies. A one-file exe is explicitly not promised: it extracts to a temp directory on every launch, is more often flagged by antivirus, and complicates child-process and browser paths.
- The same executable serves as the MCP server host. Child servers are launched as subcommands (for example `job-agent mcp-gmail`, `job-agent mcp-calendar`) rather than `python -m ...`, which does not exist in a frozen build.
- Resource lookup (migrations, default files) uses the frozen-aware base path, not the repository layout.

* **Entry-point strategy.** One dispatcher maps `chat`, `setup`, `doctor`, and each `mcp-*` subcommand to its module. The same dispatcher runs from source and from the frozen build, so MCP servers behave identically when launched directly and when the chat host starts them as child processes.

### 6.2 Playwright Chromium

- Do not bundle Chromium in the first beta. On first need (or via `job-agent install-browser`), install it into `<data root>/browsers/` by setting `PLAYWRIGHT_BROWSERS_PATH`. `doctor` reports whether it is present.
- Revisit bundling only if the first-run download proves unreliable on the users' networks.

### 6.3 Artifact

- A zip, `job-agent-<version>-win-x64.zip`, plus a `.sha256` checksum file.
- A one-page `README` in the zip covering: unzip location, unblocking the downloaded file, expected SmartScreen warning, first run, the OAuth client file how-to, revoking Google access, deleting local data, and where logs are.
- Users are never told to disable antivirus. If Defender flags the build, report it and submit it as a false positive instead.

### 6.4 Upgrade and rollback

- Upgrade: close the app, replace the folder with the new zip's contents. Data is untouched because it lives in the data root. Config and database migrations run on next launch with backups.
- Rollback: keep the previous zip and restore it. If a migration changed the schema, restore or use the pre-migration backups only with a command or a clearly confirmed prompt.
- Uninstall: delete the folder. To remove data, delete the data root. The README states both.

Upgrade, migration, and rollback acceptance:

- Replacement of the executable folder must not modify or delete the data root.
- Config and database writes must remain atomic and interruption-safe.
- Before migration, the app validates database integrity and required tables; corrupt or unverifiable input is reported and left unchanged.
- Successful migration creates `config.json.bak` and `jobs.db.bak-<schema>` and writes a migration record to logs that contains no secrets or email contents.
- Failed migration leaves originals and existing active files intact and offers a non-destructive retry.
- A newer schema must never be opened or rewritten by an older executable. The older executable reports the schema mismatch and remains read-only.

### 6.5 Local model (Ollama)

The evaluation and chat workflows depend on a separate Ollama service, which the zip does not contain. Users install Ollama themselves from the official site. `setup` and `doctor` detect whether it is reachable and whether the configured model is present, and print the install link and the model pull command if not. The app never installs Ollama silently.

Remote chat and evaluation require their capability-specific opt-ins. Gemini cover-letter generation is enabled by default and can be disabled in setup or with `--no-remote-letters`; setup and the README state that candidate profile and job details are sent to Gemini.

## 7. Google OAuth provisioning

- **Per-user client file (default).** Each user creates their own Google Cloud project, enables the Gmail and Calendar APIs, creates a Desktop OAuth client, downloads the JSON, and points the wizard at it. This avoids embedding a client secret in a distributed executable and avoids Google app verification entirely. A short step-by-step how-to is part of the README.
- **Testing-status caveat.** An external app left in "Testing" issues refresh tokens that expire after 7 days, forcing weekly re-consent. Users should either publish their own project to "In production" (acceptable for a personal-use app with unverified-app warnings) or use the option below.
- **Shared Workspace organization (alternative).** If all users belong to one Google Workspace org, create one project and set the consent screen to "Internal". That removes the weekly expiry and the unverified-app warning, and one client file can be shared through a trusted channel.
- The wizard handles token expiry gracefully: if a refresh fails, it reports that re-authorization is needed for that service only.

## 8. Delivery phases

### Phase 1 – Packaging spike

Prove the riskiest assumptions first, on a clean Windows VM with a non-admin user and no Python, `uv`, or repo.

- Build the one-folder exe from locked dependencies.
- `job-agent chat` launches in a visible console.
- MCP servers start as subcommands of the same exe; stdio transport works; shutdown leaves no orphan processes.
- SQLite initializes and migrates in the data root.
- Playwright runs against a Chromium installed into the data root.
- The OAuth browser callback completes on localhost.
- Bulgarian text displays correctly in console and logs.

* Inventory every remaining path built from the current working directory or from `__file__` (database, profile, preferences, URL file, OAuth files, logs, letters) and replace each with a data-root resolver. Add a test that fails if any remain.
* Launch each MCP server both directly as a subcommand and as a child of the chat host, in source and in the frozen build.

**Exit:** the existing chat runs from the frozen build with no repository-relative paths. Any failure here changes the plan before more work is done.

### Phase 2 – Data paths, wizard, diagnostics

**Implementation status: Complete.** Data-root configuration, setup/profile/preferences,
Google service outcomes, staged migration safeguards, diagnostics, and capability opt-ins
are implemented and covered by focused Phase 2 tests.

- Inventory every read/write path, environment variable, subprocess, and generated artifact; move all to the data root.
- Implement the versioned config, atomic writes, migrations with backup, and the `daily_urls.txt` import.
- Implement `setup` (with `profile`, `google`, `websites` sections), `doctor`, `export-logs`, `install-browser`, and `--data-dir`.
- Unit-test validation, cancellation, idempotent re-runs, per-service OAuth outcomes, and URL rejection.
- Unit-test `--data-dir` precedence, staged migration success/failure, interrupted config and database writes, and schema rollback/mismatch behavior.
- Add tests that every remote LLM entry point checks its own opt-in and that no remote call occurs when its opt-in is absent.
- Unit-test interactive candidate-preference collection: keep, edit, remove, cancel, invalid values, partial re-entry, and atomic replacement of an existing file.

**Exit:** every section can be completed, skipped, cancelled, re-run, and retried with no silent permission grants, no lost website URLs, no lost CV/profile data, no lost preference entries, and no success-shaped failure responses. Migration leaves originals untouched until verification succeeds, and a failed staged migration never activates partial files.

### Phase 3 – Beta with real users

- Build the zip and checksum; write the README and OAuth how-to.
- Install on two or three real users' machines (non-admin where possible).
- Collect feedback on setup friction, OAuth confusion, antivirus behavior, and anything `doctor` could not explain.

* Migration rollback test: open data written before and after a config and database migration with both the old and the new executable.
* Run migration with process interruption, missing target permissions, corrupt source database, and insufficient disk space; confirm no active file is replaced in any failure case.
* Confirm `config.json.bak` and `jobs.db.bak-<schema>` exist after a successful migration and restore successfully in an isolated test.
* Confirm an older build detects a newer `schema_version` and refuses to open or modify it, states the incompatibility, and gives a safe rollback path.

**Exit:** at least two users complete setup and a normal daily workflow unaided, close and reopen the app with settings and data retained, and an upgrade by folder replacement preserves everything.

## 9. Acceptance checklist

- Fresh, partially configured, and existing-user (with `daily_urls.txt`) profiles all behave correctly.
- Cancelled OAuth, revoked tokens, expired refresh tokens, invalid and unsupported URLs, network failure, and interrupted setup produce clear errors and leave existing config intact.
- No application is submitted automatically; no Gmail message is modified; no calendar event is created without explicit confirmation. Remote chat and evaluation data are transferred only when separately enabled; cover-letter profile and job data are sent to Gemini by default, with a clear setup choice and opt-out.
- Remote chat and evaluation opt-ins, plus the independently configurable cover-letter setting, are enforced across chat, CLI, daily, MCP, and regression entry points.
- A remote credential failure skips or fails only the affected usage and does not silently fall back to a provider.
- The wizard accepts an existing profile/preferences pair or imports and reviews a CV-derived profile, and reports evaluation as unavailable until candidate data is complete.
- The profile setup fills `candidate_preferences.json` through deterministic interactive prompts, not through the chat model. Re-running setup preserves existing values, supports field-level editing/removal, validates input, and atomically replaces the file only after confirmation.
- Preference collection is complete only after at least one target role is confirmed and preference data has been validated. It is not inferred from profile or CV facts.
- Every runtime path obeys `--data-dir`, `JOB_AGENT_DATA_DIR`, or `%LOCALAPPDATA%\JobAgent` precedence and writes no runtime data into the install folder or process CWD.
- Existing database, profile, preferences, URL list, OAuth client, tokens, CV, letters, and logs migrate only after user confirmation and successful staged verification.
- Interrupted, corrupt, unwritable, or insufficient-space migrations leave existing active data intact and report failure.
- Successful migration produces the required backups and records the old/new schema versions without secrets or email contents.
- Older executables refuse newer schema versions without modifying them and explain the safe rollback action.
- Secrets do not appear in logs, `doctor` output, or exported log bundles.
- MCP traces, crash traces, and other diagnostic artifacts are redacted and excluded from export bundles if they contain email or secret-bearing content.
- Runs from a non-admin account with no Python or repository tooling present.

## 10. Open decisions

| Decision | Recommendation | Revisit when |
| --- | --- | --- |
| Chromium bundled or installed on first use | Install on first use into the data root | First-run download fails for users |
| OAuth provisioning | Per-user client file; Workspace "Internal" if users share an org | Users find the how-to too hard |
| Unsupported job boards | Reject with a clear message | A new adapter is built |
| Remote cover-letter generation | On by default, with a clear opt-out | Reconsider if users want local-only letters |
| Code signing and installer | Deferred | The user base grows beyond known IT users |
| Ollama dependency | Users install it separately; setup and doctor detect it | Users struggle with the install, or a remote provider becomes the default |
| Remote letter default | Keep Gemini enabled by default; honor setup and scheduled-task opt-outs | Reconsider if users want local-only letters |
| Remote chat provider | Off for remote providers; Ollama is the local default | A tested remote-provider setup is needed |
| Remote evaluation provider | Off for remote providers; Ollama is the local default | A later release compares remote evaluation quality |

## 11. Post-beta optional feature: adapter agent for new websites

**Status:** Not included in the beta release. The declarative adapter format and generic-adapter support are designed in Phase 2 because they affect the registry. The adapter agent itself ships only after the Phase 3 beta unless beta users explicitly request it earlier.

The adapter agent builds support for an unsupported site as a declarative adapter spec, not as code, so the frozen executable never runs generated code. DEV.BG, Jobs.bg, and LinkedIn remain built-in Python adapters. A new site receives a JSON spec of selectors and rules that a fixed generic adapter interprets.

### 11.1 Workflow

1. The user starts it from "Add as a new site" or with `job-agent sites build <url>`. The app states which single page it will fetch and which model receives that page's content: local Ollama by default, a remote provider only with the existing capability opt-in.
2. The app fetches one listing page, plus at most one more page to detect pagination, through the existing browser layer and its safety limits. It honours `robots.txt` and never logs in, submits forms, or handles CAPTCHAs. The snapshot is saved under `adapters/<host>/`.
3. The agent proposes a spec containing the listing item selector, fields (title, company, location, URL, posted date), pagination rule, URL normalization, and request delay.
4. A validator checks the spec against the JSON schema. It may reference only the user's host, carry no scripts or executable fields, and enforce page-count and rate limits.
5. The app previews extraction on the saved snapshot and shows the first 10 jobs. The user confirms the fields or asks the agent to revise, up to three rounds.
6. On approval, the spec is saved to `adapters/<host>/spec.json` and the site's status becomes `custom`. The first live search on it requires separate confirmation. Zero results or a changed page structure marks the site broken and stops, with no silent fallback.

### 11.2 Boundaries

The adapter agent has four tools: fetch the listing page within the locked user host, propose a spec, validate it, and preview extraction. It has no shell, filesystem, or general browser access, and it cannot enable a site. Only the user's confirmation enables it.

The app declines when the page requires login, shows a CAPTCHA or bot challenge, or has no repeatable listing structure. It also reminds the user to check the site's terms before automating access, since the app cannot judge those terms.

### 11.3 Post-beta delivery

- **Post-beta, optional:** adapter discovery and construction are not required for beta acceptance.
- **Phase 2 design only:** define the spec JSON schema, generic-adapter interpretation, snapshot layout, validation rules, registry state transitions, and safety limits.
- **After beta:** implement the agent and user workflow.
- **Before enabling:** preview extraction on the saved snapshot; weak local-model output is not trusted without manual confirmation.
- **Registry behavior:** unsupported hosts remain rejected until a spec is approved and registered. Custom specs may be disabled or marked broken without deleting their snapshot or spec.
