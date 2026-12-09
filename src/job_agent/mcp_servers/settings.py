"""MCP tools for updating the local candidate profile and configured websites."""

from __future__ import annotations

import json
import math
from typing import Any

from mcp.server.fastmcp import FastMCP

from job_agent.config import atomic_write_json, load_config, profile_path, save_config
from job_agent.setup import normalize_url, validate_url

mcp = FastMCP("job-agent-settings")


@mcp.tool()
def update_candidate_profile(
    name: str | None = None,
    location: str | None = None,
    summary: str | None = None,
    years_experience: float | None = None,
    seniority: str | None = None,
    skills: list[str] | None = None,
    experience: list[str] | None = None,
    education: list[str] | None = None,
    languages: list[str] | None = None,
) -> dict[str, Any]:
    """Update explicitly provided fields in the local candidate profile."""
    updates = {
        "name": name,
        "location": location,
        "summary": summary,
        "years_experience": years_experience,
        "seniority": seniority,
        "skills": skills,
        "experience": experience,
        "education": education,
        "languages": languages,
    }
    updates = {key: value for key, value in updates.items() if value is not None}
    if not updates:
        raise ValueError("Provide at least one candidate profile field to update")
    if "years_experience" in updates and (
        not math.isfinite(updates["years_experience"])
        or updates["years_experience"] < 0
    ):
        raise ValueError("years_experience must be a finite non-negative number")

    target = profile_path()
    if not target.is_file():
        raise FileNotFoundError(f"Candidate profile not found: {target}")
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Candidate profile must contain a JSON object")
    raw.update(updates)
    atomic_write_json(target, raw)
    return {"updated_fields": sorted(updates)}


@mcp.tool()
def add_website(url: str) -> dict[str, Any]:
    """Add a supported HTTPS job-listing URL to the local website configuration."""
    valid, error = validate_url(url)
    if not valid:
        raise ValueError(error)
    normalized = normalize_url(url)
    config = load_config()
    websites = config.get("websites")
    if not isinstance(websites, list) or not all(
        isinstance(item, str) for item in websites
    ):
        raise ValueError("config.json websites must be a list of URLs")
    added = normalized not in websites
    if added:
        config["websites"] = [*websites, normalized]
        save_config(config)
    return {"url": normalized, "added": added, "websites": config["websites"]}


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
