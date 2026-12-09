"""Endpoint checks shared by local model providers."""

from __future__ import annotations

import socket
from urllib.parse import urlparse


def is_local_endpoint(base_url: str) -> bool:
    host = (urlparse(base_url).hostname or "").casefold()
    local_hosts = {"localhost", "127.0.0.1", "::1"}
    try:
        local_hosts.update(
            item[4][0] for item in socket.getaddrinfo("localhost", None)
        )
    except socket.gaierror:
        pass
    return host in local_hosts


def require_local_ollama_endpoint(base_url: str) -> None:
    if not is_local_endpoint(base_url):
        raise PermissionError(
            "Ollama endpoints must be local. Use Gemini for remote model inference."
        )
