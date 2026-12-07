"""Static checks for the owner-configured AI provider endpoint."""

from urllib.parse import urlsplit


def is_provider_endpoint(base_url: str) -> bool:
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
