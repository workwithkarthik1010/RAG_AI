import hashlib
import re
import secrets
from urllib.parse import urlparse


PUBLIC_SESSION_TOKEN_BYTES = 32
PUBLIC_SESSION_TTL_HOURS = 24
PUBLIC_MESSAGE_MAX_CHARS = 2000
PUBLIC_SESSION_RATE_LIMIT = 10
PUBLIC_MESSAGE_RATE_LIMIT = 20
PUBLIC_RATE_LIMIT_WINDOW_SECONDS = 60
PUBLIC_CHANNELS = {"api", "public_url", "widget"}


def generate_public_chatbot_id() -> str:
    return secrets.token_urlsafe(24)


def generate_public_session_token() -> str:
    return secrets.token_urlsafe(PUBLIC_SESSION_TOKEN_BYTES)


def hash_public_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def normalize_domain(value: str) -> str:
    candidate = (value or "").strip().lower()
    if not candidate:
        raise ValueError("Website domain is required")
    if "://" in candidate or "/" in candidate or "?" in candidate or "#" in candidate:
        raise ValueError("Enter a domain without a protocol or path")
    parsed = urlparse(f"//{candidate}")
    if parsed.username or parsed.password or parsed.port is not None:
        raise ValueError("Enter a domain without credentials or a port")
    domain = parsed.hostname or ""
    if len(domain) > 253 or not re.fullmatch(
        r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",
        domain,
    ):
        raise ValueError("Enter a valid website domain")
    return domain


def origin_hostname(origin: str) -> str | None:
    parsed = urlparse(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    return parsed.hostname.lower()
