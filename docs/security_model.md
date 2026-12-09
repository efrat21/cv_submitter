# Security Model

- Cover-letter generation uses Google Gemini. The candidate profile and job
  details are sent to Gemini by default from the daily workflow and MCP tool;
  neither path asks for per-generation confirmation. Use
  `job-agent daily --no-remote-letters` to disable daily cloud letter generation.
- The interactive chat and job-evaluation models remain local Ollama by
  default. Gemini is the only supported remote LLM for chat, evaluation, and
  cover letters. Remote chat/evaluation require their capability-specific
  setup opt-in and `JOB_AGENT_ALLOW_REMOTE_AGENT_DATA=true`; those calls may
  send chat/tool results or candidate/job data to Google.
- Generated cover letters are drafts. Application review and calendar actions
  retain their human confirmation steps, and the system does not submit
  applications.
