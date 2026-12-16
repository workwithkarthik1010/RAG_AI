import os
import sys
import uuid
from pathlib import Path
from urllib.parse import urlparse

from dotenv import dotenv_values

repository_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repository_root))

def _is_https_origin(value: str) -> bool:
    try:
        parsed = urlparse(value)
        return (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and parsed.hostname.lower() not in {"localhost", "127.0.0.1", "::1"}
            and not parsed.username
            and not parsed.password
            and (parsed.port is None or 1 <= parsed.port <= 65535)
            and parsed.path in {"", "/"}
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        return False


def _require_test_environment() -> None:
    required = (
        "APP_ENV",
        "DATABASE_PROVIDER",
        "SUPABASE_DB_HOST",
        "SUPABASE_DB_PORT",
        "SUPABASE_DB_NAME",
        "SUPABASE_DB_USER",
        "SUPABASE_DB_PASSWORD",
        "SUPABASE_DB_SSLMODE",
        "SECRET_KEY",
        "E2E_TEST_GROQ_API_KEY",
        "E2E_TEST_CONFIRMATION",
        "PUBLIC_APP_BASE_URL",
        "PUBLIC_API_BASE_URL",
        "FRONTEND_ORIGINS",
        "E2E_TEST_WIDGET_ORIGIN",
    )
    missing = [name for name in required if not os.environ.get(name, "").strip()]
    if missing:
        raise RuntimeError(
            "Real E2E requires explicit non-production settings: " + ", ".join(missing)
        )
    if os.environ["APP_ENV"].strip().lower() != "test":
        raise RuntimeError("Real E2E is allowed only with APP_ENV=test")
    if os.environ["DATABASE_PROVIDER"].strip().lower() != "supabase":
        raise RuntimeError("Real E2E must use a separate Supabase test project")
    if os.environ["E2E_TEST_CONFIRMATION"] != "I_ACKNOWLEDGE_TEST_DATA_WRITES":
        raise RuntimeError("Real E2E requires explicit confirmation of test-only data writes")
    if len(os.environ["SECRET_KEY"].encode("utf-8")) < 32:
        raise RuntimeError("The test SECRET_KEY must contain at least 32 bytes")

    for name in ("PUBLIC_APP_BASE_URL", "PUBLIC_API_BASE_URL", "E2E_TEST_WIDGET_ORIGIN"):
        if not _is_https_origin(os.environ[name].strip()):
            raise RuntimeError(f"{name} must be a non-local HTTPS origin")

    frontend_origin = os.environ["PUBLIC_APP_BASE_URL"].strip().rstrip("/").lower()
    configured_origins = {
        origin.strip().rstrip("/").lower()
        for origin in os.environ["FRONTEND_ORIGINS"].split(",")
        if origin.strip()
    }
    if frontend_origin not in configured_origins:
        raise RuntimeError("FRONTEND_ORIGINS must include the test Vercel origin")

    local_configs = (
        dotenv_values(repository_root / ".env"),
        dotenv_values(repository_root / ".env.local"),
    )
    test_database_host = os.environ["SUPABASE_DB_HOST"].strip().lower()
    if any(
        (config.get("SUPABASE_DB_HOST") or "").strip().lower() == test_database_host
        for config in local_configs
    ):
        raise RuntimeError(
            "The E2E database host matches a local dotenv file; use a separate Supabase project"
        )
    if any(
        config.get("SUPABASE_DB_PASSWORD")
        and os.environ["SUPABASE_DB_PASSWORD"] == config["SUPABASE_DB_PASSWORD"]
        for config in local_configs
    ):
        raise RuntimeError("The E2E database password must not reuse a password in local dotenv files")
    if any(
        config.get("GROQ_API_KEY")
        and os.environ["E2E_TEST_GROQ_API_KEY"] == config["GROQ_API_KEY"]
        for config in local_configs
    ):
        raise RuntimeError("The E2E Groq key must not reuse a key stored in local dotenv files")
    if any(
        config.get("SECRET_KEY") and os.environ["SECRET_KEY"] == config["SECRET_KEY"]
        for config in local_configs
    ):
        raise RuntimeError("The E2E SECRET_KEY must not reuse a key stored in local dotenv files")

    os.environ["GROQ_API_KEY"] = os.environ["E2E_TEST_GROQ_API_KEY"]


_require_test_environment()

from fastapi.testclient import TestClient

import app.main as main
from app.database import SessionLocal


def cleanup(db, user_id: int, organization_id: int) -> None:
    storage_paths = [
        row[0]
        for row in db.query(main.KnowledgeSource.storage_path).filter(
            main.KnowledgeSource.organization_id == organization_id,
            main.KnowledgeSource.storage_path.is_not(None),
        ).all()
    ]
    sessions = db.query(main.PublicChatSession).filter(
        main.PublicChatSession.organization_id == organization_id
    ).all()
    for session in sessions:
        db.delete(session)
    db.flush()
    conversations = db.query(main.Conversation).filter(
        main.Conversation.organization_id == organization_id
    ).all()
    for conversation in conversations:
        db.delete(conversation)
    db.flush()
    db.query(main.KnowledgeChunk).filter(
        main.KnowledgeChunk.organization_id == organization_id
    ).delete(synchronize_session=False)
    db.query(main.KnowledgeSource).filter(
        main.KnowledgeSource.organization_id == organization_id
    ).delete(synchronize_session=False)
    db.query(main.ChatbotDomain).filter(
        main.ChatbotDomain.organization_id == organization_id
    ).delete(synchronize_session=False)
    db.query(main.Chatbot).filter(
        main.Chatbot.organization_id == organization_id
    ).delete(synchronize_session=False)
    db.query(main.OrganizationMembership).filter(
        main.OrganizationMembership.organization_id == organization_id
    ).delete(synchronize_session=False)
    db.query(main.Organization).filter(
        main.Organization.id == organization_id
    ).delete(synchronize_session=False)
    db.query(main.AuthEvent).filter(main.AuthEvent.user_id == user_id).delete(
        synchronize_session=False
    )
    db.query(main.ChatMessage).filter(main.ChatMessage.user_id == user_id).delete(
        synchronize_session=False
    )
    db.query(main.OrganizationMembership).filter(
        main.OrganizationMembership.user_id == user_id
    ).delete(synchronize_session=False)
    user = db.query(main.User).filter(main.User.id == user_id).first()
    if user is not None:
        db.delete(user)
    db.commit()
    for storage_path in storage_paths:
        Path(storage_path).unlink(missing_ok=True)


def run_real_e2e() -> None:
    if not main.GROQ_API_KEY:
        raise RuntimeError("E2E_TEST_GROQ_API_KEY is required for the real Phase 7 end-to-end test")

    suffix = uuid.uuid4().hex[:10]
    username = f"phase7_e2e_{suffix}"
    password = uuid.uuid4().hex
    client = TestClient(main.app)
    organization_id = None
    user_id = None

    try:
        registered = client.post(
            "/register",
            json={"username": username, "password": password},
        )
        registered.raise_for_status()
        user_id = registered.json()["user_id"]
        login = client.post("/login", json={"username": username, "password": password})
        login.raise_for_status()
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        db = SessionLocal()
        try:
            organization = main.Organization(
                name=f"Phase 7 E2E {suffix}",
                slug=f"phase7-e2e-{suffix}",
            )
            db.add(organization)
            db.flush()
            organization_id = organization.id
            db.add(main.OrganizationMembership(
                organization_id=organization.id,
                user_id=user_id,
                role="client_admin",
            ))
            db.commit()
        finally:
            db.close()

        chatbot = client.post(
            f"/organizations/{organization_id}/chatbots",
            headers=headers,
            json={
                "name": "Phase 7 Public Assistant",
                "slug": f"phase7-e2e-bot-{suffix}",
                "business_name": "Phase 7 Clinic",
                "welcome_message": "Welcome to Phase 7 Clinic.",
            },
        )
        chatbot.raise_for_status()
        chatbot_id = chatbot.json()["id"]

        uploaded = client.post(
            f"/organizations/{organization_id}/chatbots/{chatbot_id}/knowledge/upload",
            headers=headers,
            files={
                "file": (
                    "public-hours.txt",
                    b"Phase 7 Clinic opens at 10:20 AM and closes at 4:40 PM.",
                    "text/plain",
                )
            },
        )
        uploaded.raise_for_status()
        if uploaded.json()["embedding"]["completed"] != 1:
            raise RuntimeError("The real E2E knowledge did not produce one embedding")

        published = client.post(
            f"/organizations/{organization_id}/chatbots/{chatbot_id}/publish",
            headers=headers,
        )
        published.raise_for_status()
        public_id = published.json()["public_chatbot_id"]

        widget_origin = os.environ["E2E_TEST_WIDGET_ORIGIN"].strip().rstrip("/")
        widget_domain = urlparse(widget_origin).hostname
        domain = client.post(
            f"/organizations/{organization_id}/chatbots/{chatbot_id}/domains",
            headers=headers,
            json={"domain": widget_domain},
        )
        domain.raise_for_status()

        expected_public_url = (
            f"{os.environ['PUBLIC_APP_BASE_URL'].rstrip('/')}/chat/{published['public_chatbot_id']}"
        )
        expected_widget_url = (
            f"{os.environ['PUBLIC_API_BASE_URL'].rstrip('/')}/static/widget.js"
        )
        if published["public_url"] != expected_public_url:
            raise RuntimeError("The public chatbot URL does not use the test Vercel origin")
        if published["widget_url"] != expected_widget_url:
            raise RuntimeError("The widget URL does not use the test Railway origin")

        public_page = client.get(f"/chat/{public_id}")
        public_page.raise_for_status()
        widget = client.get("/static/widget.js")
        widget.raise_for_status()
        if "attachShadow" not in widget.text:
            raise RuntimeError("The public widget did not load its Shadow DOM implementation")

        session = client.post(
            f"/api/public/chatbots/{public_id}/sessions",
            headers={"Origin": widget_origin},
            json={"channel": "widget"},
        )
        session.raise_for_status()
        token = session.json()["session_token"]

        answer = client.post(
            f"/api/public/sessions/{token}/messages",
            headers={"Origin": widget_origin},
            json={"message": "When does Phase 7 Clinic open?"},
        )
        answer.raise_for_status()
        result = answer.json()
        if "10:20" not in result["reply"]:
            raise RuntimeError("The public API response did not use uploaded knowledge")
        if not result["sources"]:
            raise RuntimeError("The public API response did not include source references")

        history = client.get(
            f"/api/public/sessions/{token}/messages",
            headers={"Origin": widget_origin},
        )
        history.raise_for_status()
        if [row["role"] for row in history.json()] != ["user", "assistant"]:
            raise RuntimeError("The public API conversation history was incomplete")

        print(
            "Real Phase 7 E2E passed: "
            f"public_url=/chat/{public_id}, widget=loaded, "
            f"reply={result['reply']!r}, sources={result['sources']}"
        )
    finally:
        if organization_id is not None and user_id is not None:
            db = SessionLocal()
            try:
                cleanup(db, user_id, organization_id)
            finally:
                db.close()
        elif user_id is not None:
            db = SessionLocal()
            try:
                db.query(main.AuthEvent).filter(
                    main.AuthEvent.user_id == user_id
                ).delete(synchronize_session=False)
                db.query(main.OrganizationMembership).filter(
                    main.OrganizationMembership.user_id == user_id
                ).delete(synchronize_session=False)
                user = db.query(main.User).filter(main.User.id == user_id).first()
                if user is not None:
                    db.delete(user)
                db.commit()
            finally:
                db.close()


if __name__ == "__main__":
    run_real_e2e()
