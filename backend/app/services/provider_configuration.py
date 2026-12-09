"""Static checks for the owner-configured AI provider endpoint."""

import os
from urllib.parse import urlsplit


AI_RELAY_URL = "http://ai-egress:8091/v1"
OPENROUTER_URL = "https://openrouter.ai/api/v1"


def is_openrouter_endpoint(base_url: str) -> bool:
    return base_url == OPENROUTER_URL or _is_private_relay(base_url)


def _is_private_relay(base_url: str) -> bool:
    return base_url == AI_RELAY_URL and os.environ.get("LLM_RELAY_ENABLED") == "1"


def is_provider_endpoint(base_url: str) -> bool:
    if _is_private_relay(base_url):
        return True
    if any(character.isspace() or ord(character) < 32 for character in base_url):
        return False
    if any(character in base_url for character in "\\?#"):
        return False
    try:
        parsed = urlsplit(base_url)
        return (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and (parsed.port is None or parsed.port > 0)
        )
    except ValueError:
        return False
