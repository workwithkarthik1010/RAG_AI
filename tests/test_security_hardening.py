import uuid

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

import app.main as main
import app.security as security
from app.database import SessionLocal
from app.security import atomic_allow, validate_production_security_config


def test_production_security_config_rejects_missing_secrets():
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        validate_production_security_config({
            "APP_ENV": "production",
            "DATABASE_PROVIDER": "local",
            "PUBLIC_APP_BASE_URL": "https://example.com",
        })

    with pytest.raises(RuntimeError, match="SUPABASE_DB_PASSWORD"):
        validate_production_security_config({
            "APP_ENV": "production",
            "SECRET_KEY": "x" * 32,
            "DATABASE_PROVIDER": "supabase",
            "PUBLIC_APP_BASE_URL": "https://example.com",
            "PUBLIC_API_BASE_URL": "https://api.example.com",
            "FRONTEND_ORIGINS": "https://dashboard.example.com",
        })

    with pytest.raises(RuntimeError, match="PUBLIC_APP_BASE_URL"):
        validate_production_security_config({
            "APP_ENV": "production",
            "SECRET_KEY": "x" * 32,
            "DATABASE_PROVIDER": "local",
            "LOCAL_DB_PASSWORD": "configured",
            "PUBLIC_API_BASE_URL": "https://api.example.com",
            "FRONTEND_ORIGINS": "https://dashboard.example.com",
        })

    with pytest.raises(RuntimeError, match="PUBLIC_API_BASE_URL"):
        validate_production_security_config({
            "APP_ENV": "production",
            "SECRET_KEY": "x" * 32,
            "DATABASE_PROVIDER": "local",
            "LOCAL_DB_PASSWORD": "configured",
            "PUBLIC_APP_BASE_URL": "https://dashboard.example.com",
            "FRONTEND_ORIGINS": "https://dashboard.example.com",
        })

    with pytest.raises(RuntimeError, match="FRONTEND_ORIGINS"):
        validate_production_security_config({
            "APP_ENV": "production",
            "SECRET_KEY": "x" * 32,
            "DATABASE_PROVIDER": "local",
            "LOCAL_DB_PASSWORD": "configured",
            "PUBLIC_APP_BASE_URL": "https://dashboard.example.com",
            "PUBLIC_API_BASE_URL": "https://api.example.com",
        })


def test_production_security_config_accepts_complete_configuration():
    validate_production_security_config({
        "APP_ENV": "production",
        "SECRET_KEY": "x" * 32,
        "DATABASE_PROVIDER": "supabase",
        "SUPABASE_DB_HOST": "db.oivsezsjsevgvvynuacz.supabase.co",
        "SUPABASE_DB_PORT": "5432",
        "SUPABASE_DB_NAME": "postgres",
        "SUPABASE_DB_USER": "postgres",
        "SUPABASE_DB_PASSWORD": "configured",
        "SUPABASE_DB_SSLMODE": "require",
        "PUBLIC_APP_BASE_URL": "https://example.com",
        "PUBLIC_API_BASE_URL": "https://api.example.com",
        "FRONTEND_ORIGINS": "https://dashboard.example.com",
    })


def test_production_security_config_rejects_local_database():
    with pytest.raises(RuntimeError, match="DATABASE_PROVIDER must be supabase"):
        validate_production_security_config({
            "APP_ENV": "production",
            "SECRET_KEY": "x" * 32,
            "DATABASE_PROVIDER": "local",
            "LOCAL_DB_PASSWORD": "configured",
            "PUBLIC_APP_BASE_URL": "https://example.com",
            "PUBLIC_API_BASE_URL": "https://api.example.com",
            "FRONTEND_ORIGINS": "https://dashboard.example.com",
        })


@pytest.mark.parametrize(
    ("setting", "value", "message"),
    [
        ("SUPABASE_DB_HOST", "127.0.0.1", "SUPABASE_DB_HOST"),
        ("SUPABASE_DB_HOST", "db.another-project.supabase.co", "SUPABASE_DB_HOST"),
        ("SUPABASE_DB_PORT", "not-a-port", "SUPABASE_DB_PORT"),
        ("SUPABASE_DB_PORT", "65536", "SUPABASE_DB_PORT"),
        ("SUPABASE_DB_SSLMODE", "disable", "SUPABASE_DB_SSLMODE"),
    ],
)
def test_production_security_config_rejects_invalid_supabase_settings(
    setting, value, message
):
    config = {
        "APP_ENV": "production",
        "SECRET_KEY": "x" * 32,
        "DATABASE_PROVIDER": "supabase",
        "SUPABASE_DB_HOST": "db.oivsezsjsevgvvynuacz.supabase.co",
        "SUPABASE_DB_PORT": "5432",
        "SUPABASE_DB_NAME": "postgres",
        "SUPABASE_DB_USER": "postgres",
        "SUPABASE_DB_PASSWORD": "configured",
        "SUPABASE_DB_SSLMODE": "require",
        "PUBLIC_APP_BASE_URL": "https://example.com",
        "PUBLIC_API_BASE_URL": "https://api.example.com",
        "FRONTEND_ORIGINS": "https://dashboard.example.com",
    }
    config[setting] = value
    with pytest.raises(RuntimeError, match=message):
        validate_production_security_config(config)


def test_nonproduction_security_config_keeps_local_development_available():
    validate_production_security_config({
        "APP_ENV": "development",
        "DATABASE_PROVIDER": "local",
    })


def test_cors_middleware_allows_credentials():
    cors_middleware = next(
        middleware
        for middleware in main.app.user_middleware
        if middleware.cls is main.CORSMiddleware
    )

    assert cors_middleware.kwargs["allow_credentials"] is True


def test_conversation_chat_preflight_is_allowlisted(monkeypatch):
    monkeypatch.setattr(main, "frontend_origins", ["https://dashboard.example.com"])
    request = Request({
        "type": "http",
        "method": "OPTIONS",
        "path": "/conversations/177/chat",
        "headers": [(b"origin", b"https://dashboard.example.com")],
    })

    response = main.conversation_chat_preflight(177, request)
    assert response.status_code == 204
    assert response.headers["access-control-allow-origin"] == "https://dashboard.example.com"
    assert response.headers["access-control-allow-credentials"] == "true"


def test_atomic_postgres_rate_limit_is_limit_enforced(monkeypatch):
    key = f"test-{uuid.uuid4().hex}"
    db = SessionLocal()
    try:
        assert atomic_allow(db, "security_test", key, 2, 60) is True
        assert atomic_allow(db, "security_test", key, 2, 60) is True
        assert atomic_allow(db, "security_test", key, 2, 60) is False
    finally:
        db.close()


def test_login_registration_limits_and_jwt_logout_revocation(monkeypatch):
    suffix = uuid.uuid4().hex[:10]
    username = f"security_{suffix}"
    password = uuid.uuid4().hex
    client = TestClient(main.app)
    test_ip = f"test-{suffix}"
    monkeypatch.setattr(main, "get_trusted_client_ip", lambda request: test_ip)
    monkeypatch.setattr(security, "get_trusted_client_ip", lambda request: test_ip)

    monkeypatch.setenv("REGISTRATION_RATE_LIMIT", "1")
    monkeypatch.setenv("REGISTRATION_RATE_LIMIT_WINDOW_SECONDS", "60")
    monkeypatch.setenv("LOGIN_RATE_LIMIT", "2")
    monkeypatch.setenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "60")

    assert client.post(
        "/register",
        json={"username": username, "password": password},
    ).status_code == 200
    assert client.post(
        "/register",
        json={"username": f"security3_{suffix}", "password": password},
    ).status_code == 429

    login = client.post(
        "/login",
        json={"username": username, "password": password},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert client.post(
        "/logout",
        headers=headers,
    ).status_code == 200
    assert client.get(
        "/organizations",
        headers=headers,
    ).status_code == 401

    db = SessionLocal()
    try:
        user = db.query(main.User).filter(main.User.username == username).first()
        if user is not None:
            payload = main.jwt.decode(token, main.SECRET_KEY, algorithms=[main.ALGORITHM])
            jti = payload.get("jti")
            if jti:
                db.query(main.RevokedJwt).filter(
                    main.RevokedJwt.jti == jti
                ).delete(synchronize_session=False)
            db.query(main.OrganizationMembership).filter(
                main.OrganizationMembership.user_id == user.id
            ).delete(synchronize_session=False)
            db.query(main.AuthEvent).filter(
                main.AuthEvent.user_id == user.id
            ).delete(synchronize_session=False)
            db.query(main.ChatMessage).filter(
                main.ChatMessage.user_id == user.id
            ).delete(synchronize_session=False)
            db.delete(user)
        db.commit()
    finally:
        db.close()
