"""Shared Gemini configuration for remote model calls."""

from __future__ import annotations

import os
import warnings

from dotenv import load_dotenv
from google import genai

DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
load_dotenv()


def configured_gemini_model() -> str:
    return os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)


def create_gemini_client() -> genai.Client:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "Gemini API key is missing. Set GEMINI_API_KEY in the environment or .env file."
        )
    return genai.Client(api_key=api_key)


def require_remote_gemini_opt_in(capability: str, data_description: str) -> None:
    if os.environ.get("JOB_AGENT_ALLOW_REMOTE_AGENT_DATA", "").casefold() not in {
        "1",
        "true",
        "yes",
    }:
        raise PermissionError(
            "Remote Gemini use is disabled. Set "
            "JOB_AGENT_ALLOW_REMOTE_AGENT_DATA=true only after reviewing "
            f"that {data_description} may leave this machine."
        )
    warnings.warn(
        (
            f"Remote Gemini {capability} enabled: {data_description} "
            "may leave this machine."
        ),
        stacklevel=2,
    )
