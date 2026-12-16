import hashlib
import ipaddress
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from fastapi import HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.orm import Session


def validate_production_security_config(environ: dict | None = None) -> None:
    environ = os.environ if environ is None else environ
    app_env = environ.get("APP_ENV", "development").strip().lower()
    if app_env not in {"development", "test", "production"}:
        raise RuntimeError("APP_ENV must be development, test, or production")
    if app_env != "production":
        return

    secret_key = environ.get("SECRET_KEY", "")
    if len(secret_key.encode("utf-8")) < 32:
        raise RuntimeError("SECRET_KEY must contain at least 32 bytes when APP_ENV=production")
    for setting in ("PUBLIC_APP_BASE_URL", "PUBLIC_API_BASE_URL"):
        value = environ.get(setting, "").strip()
        if not value:
            raise RuntimeError(f"{setting} is required when APP_ENV=production")
        try:
            parsed = urlparse(value)
            valid_origin = (
                parsed.scheme == "https"
                and bool(parsed.hostname)
                and not parsed.username
                and not parsed.password
                and (parsed.port is None or 1 <= parsed.port <= 65535)
                and parsed.path in {"", "/"}
                and not parsed.query
                and not parsed.fragment
            )
        except ValueError:
            valid_origin = False
        if not valid_origin:
            raise RuntimeError(f"{setting} must be an HTTPS origin")

    frontend_origins = [
        origin.strip().rstrip("/").lower()
        for origin in environ.get("FRONTEND_ORIGINS", "").split(",")
        if origin.strip()
    ]
    if not frontend_origins:
        raise RuntimeError("FRONTEND_ORIGINS is required when APP_ENV=production")
    for origin in frontend_origins:
        try:
            parsed = urlparse(origin)
            valid_origin = (
                parsed.scheme == "https"
                and bool(parsed.hostname)
                and "*" not in parsed.hostname
                and not parsed.username
                and not parsed.password
                and (parsed.port is None or 1 <= parsed.port <= 65535)
                and parsed.path in {"", "/"}
                and not parsed.query
                and not parsed.fragment
            )
        except ValueError:
            valid_origin = False
        if not valid_origin:
            raise RuntimeError("FRONTEND_ORIGINS must contain HTTPS origins separated by commas")

    database_provider = environ.get("DATABASE_PROVIDER", "").strip().lower()
    if database_provider != "supabase":
        raise RuntimeError("DATABASE_PROVIDER must be supabase when APP_ENV=production")

    required_database_settings = (
        "SUPABASE_DB_HOST",
        "SUPABASE_DB_PORT",
        "SUPABASE_DB_NAME",
        "SUPABASE_DB_USER",
        "SUPABASE_DB_PASSWORD",
        "SUPABASE_DB_SSLMODE",
    )
    missing_database_settings = [
        setting
        for setting in required_database_settings
        if not environ.get(setting, "").strip()
    ]
    if missing_database_settings:
        raise RuntimeError(
            "Supabase database settings are required in production: "
            + ", ".join(missing_database_settings)
        )

    database_host = environ["SUPABASE_DB_HOST"].strip()
    database_user = environ["SUPABASE_DB_USER"].strip().lower()
    try:
        parsed_host = urlparse(f"//{database_host}")
        hostname = (parsed_host.hostname or "").rstrip(".").lower()
        valid_host = (
            bool(hostname)
            and parsed_host.username is None
            and parsed_host.password is None
            and parsed_host.port is None
            and parsed_host.path == ""
            and not parsed_host.query
            and not parsed_host.fragment
            and (
                hostname == "db.oivsezsjsevgvvynuacz.supabase.co"
                or (
                    hostname.endswith(".pooler.supabase.com")
                    and database_user.endswith(".oivsezsjsevgvvynuacz")
                )
            )
        )
    except ValueError:
        valid_host = False
    if not valid_host:
        raise RuntimeError(
            "SUPABASE_DB_HOST must identify the configured Supabase project"
        )

    try:
        database_port = int(environ["SUPABASE_DB_PORT"])
    except ValueError as error:
        raise RuntimeError("SUPABASE_DB_PORT must be an integer from 1 to 65535") from error
    if not 1 <= database_port <= 65535:
        raise RuntimeError("SUPABASE_DB_PORT must be an integer from 1 to 65535")

    sslmode = environ["SUPABASE_DB_SSLMODE"].strip().lower()
    if sslmode not in {"require", "verify-ca", "verify-full"}:
        raise RuntimeError(
            "SUPABASE_DB_SSLMODE must require encrypted PostgreSQL connections"
        )


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_trusted_client_ip(request: Request) -> str:
    if request.client is None:
        return "unknown"
    socket_ip = request.client.host
    if os.getenv("TRUSTED_PROXY_MODE", "false").strip().lower() != "true":
        return socket_ip

    trusted = {
        value.strip()
        for value in os.getenv("TRUSTED_PROXY_IPS", "").split(",")
        if value.strip()
    }
    if socket_ip not in trusted:
        return socket_ip

    forwarded = request.headers.get("x-forwarded-for")
    if not forwarded:
        return socket_ip
    candidate = forwarded.split(",", 1)[0].strip()
    try:
        ipaddress.ip_address(candidate)
    except ValueError:
        return socket_ip
    return candidate


def fixed_window_key(prefix: str, identity: str, window_seconds: int) -> tuple[str, datetime]:
    epoch = int(datetime.now(timezone.utc).timestamp())
    window_start = epoch - (epoch % window_seconds)
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    return f"{prefix}:{window_start}:{digest}", utc_now() + timedelta(seconds=window_seconds)


def atomic_allow(
    db: Session,
    prefix: str,
    identity: str,
    limit: int,
    window_seconds: int,
) -> bool:
    key, expires_at = fixed_window_key(prefix, identity, window_seconds)
    db.execute(
        text("DELETE FROM rag_ai_rate_limit_counters WHERE expires_at <= CURRENT_TIMESTAMP")
    )
    row = db.execute(
        text(
            """
            INSERT INTO rag_ai_rate_limit_counters (counter_key, request_count, expires_at)
            VALUES (:key, 1, :expires_at)
            ON CONFLICT (counter_key)
            DO UPDATE SET
                request_count = rag_ai_rate_limit_counters.request_count + 1,
                expires_at = EXCLUDED.expires_at
            WHERE rag_ai_rate_limit_counters.expires_at > CURRENT_TIMESTAMP
            RETURNING request_count
            """
        ),
        {"key": key, "expires_at": expires_at},
    ).scalar_one()
    db.commit()
    return int(row) <= limit


def enforce_login_limit(db: Session, request: Request, username: str) -> None:
    identity = f"{get_trusted_client_ip(request)}:{username.strip().lower()}"
    limit = int(os.getenv("LOGIN_RATE_LIMIT", "20"))
    window = int(os.getenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "60"))
    if not atomic_allow(db, "login", identity, limit, window):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please try again later.",
        )


def enforce_registration_limit(db: Session, request: Request) -> None:
    identity = get_trusted_client_ip(request)
    limit = int(os.getenv("REGISTRATION_RATE_LIMIT", "100"))
    window = int(os.getenv("REGISTRATION_RATE_LIMIT_WINDOW_SECONDS", "60"))
    if not atomic_allow(db, "register", identity, limit, window):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many registration attempts. Please try again later.",
        )
