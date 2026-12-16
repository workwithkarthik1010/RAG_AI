import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

import app.main as main
from app.database import SessionLocal


def make_https_request(host: str, path: str = "/"):
    return Request({
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "https",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", host.encode("ascii"))],
        "client": ("127.0.0.1", 12345),
        "server": (host, 443),
    })


def test_public_integration_uses_frontend_and_api_origins(monkeypatch):
    monkeypatch.setattr(main, "APP_ENV", "production")
    monkeypatch.setenv("PUBLIC_APP_BASE_URL", "https://dashboard.example.com")
    monkeypatch.setenv("PUBLIC_API_BASE_URL", "https://api.example.com")

    integration = main.public_integration_data(
        make_https_request("api.example.com"),
        SimpleNamespace(public_id="public-chatbot-id"),
    )

    assert integration["public_url"] == "https://dashboard.example.com/chat/public-chatbot-id"
    assert integration["widget_url"] == "https://api.example.com/static/widget.js"
    assert integration["api_base_url"] == "https://api.example.com/api/public"
    assert "https://api.example.com/static/widget.js" in integration["embed_code"]


def test_configured_frontend_origin_is_allowed_for_public_api(monkeypatch):
    monkeypatch.setattr(main, "frontend_origins", ["https://dashboard.example.com"])

    allowed = main.request_origin_is_allowed(
        None,
        make_https_request("api.example.com", "/api/public/chatbots/public-id"),
        "https://dashboard.example.com",
    )

    assert allowed is True


@pytest.fixture
def public_context():
    suffix = uuid.uuid4().hex[:10]
    usernames = {
        "super": f"p7super_{suffix}",
        "admin_a": f"p7admina_{suffix}",
        "member_a": f"p7membera_{suffix}",
        "admin_b": f"p7adminb_{suffix}",
    }
    password = uuid.uuid4().hex
    client = TestClient(main.app)
    tokens = {}

    for username in usernames.values():
        assert client.post(
            "/register",
            json={"username": username, "password": password},
        ).status_code == 200
        login = client.post("/login", json={"username": username, "password": password})
        assert login.status_code == 200
        tokens[username] = login.json()["access_token"]

    db = SessionLocal()
    try:
        super_user = db.query(main.User).filter(
            main.User.username == usernames["super"]
        ).first()
        if db.query(main.OrganizationMembership).filter(
            main.OrganizationMembership.user_id == super_user.id,
            main.OrganizationMembership.organization_id.is_(None),
            main.OrganizationMembership.role == "super_admin",
        ).first() is None:
            db.add(main.OrganizationMembership(
                user_id=super_user.id,
                organization_id=None,
                role="super_admin",
            ))
            db.commit()
    finally:
        db.close()

    headers = {
        name: {"Authorization": f"Bearer {tokens[username]}"}
        for name, username in usernames.items()
    }
    org_a = client.post(
        "/organizations",
        headers=headers["super"],
        json={"name": f"Public Org A {suffix}", "slug": f"public-a-{suffix}"},
    )
    org_b = client.post(
        "/organizations",
        headers=headers["super"],
        json={"name": f"Public Org B {suffix}", "slug": f"public-b-{suffix}"},
    )
    assert org_a.status_code == 201
    assert org_b.status_code == 201
    org_a_id = org_a.json()["id"]
    org_b_id = org_b.json()["id"]

    for username, role in (
        (usernames["admin_a"], "client_admin"),
        (usernames["member_a"], "client_member"),
    ):
        assert client.post(
            f"/organizations/{org_a_id}/members",
            headers=headers["super"],
            json={"username": username, "role": role},
        ).status_code == 201
    assert client.post(
        f"/organizations/{org_b_id}/members",
        headers=headers["super"],
        json={"username": usernames["admin_b"], "role": "client_admin"},
    ).status_code == 201

    chatbot_a = client.post(
        f"/organizations/{org_a_id}/chatbots",
        headers=headers["admin_a"],
        json={
            "name": "Public Bot A",
            "slug": f"public-bot-a-{suffix}",
            "business_name": "Public Company A",
            "welcome_message": "Welcome to Public Company A.",
        },
    )
    chatbot_b = client.post(
        f"/organizations/{org_b_id}/chatbots",
        headers=headers["super"],
        json={
            "name": "Public Bot B",
            "slug": f"public-bot-b-{suffix}",
            "business_name": "Public Company B",
        },
    )
    assert chatbot_a.status_code == 201
    assert chatbot_b.status_code == 201

    yield {
        "client": client,
        "headers": headers,
        "usernames": usernames,
        "org_a_id": org_a_id,
        "org_b_id": org_b_id,
        "chatbot_a_id": chatbot_a.json()["id"],
        "chatbot_b_id": chatbot_b.json()["id"],
    }

    db = SessionLocal()
    try:
        org_ids = [org_a_id, org_b_id]
        sessions = db.query(main.PublicChatSession).filter(
            main.PublicChatSession.organization_id.in_(org_ids)
        ).all()
        for session in sessions:
            db.delete(session)
        db.flush()
        conversations = db.query(main.Conversation).filter(
            main.Conversation.organization_id.in_(org_ids)
        ).all()
        conversation_ids = [conversation.id for conversation in conversations]
        if conversation_ids:
            db.query(main.ConversationMessage).filter(
                main.ConversationMessage.conversation_id.in_(conversation_ids)
            ).delete(synchronize_session=False)
        db.query(main.Conversation).filter(
            main.Conversation.organization_id.in_(org_ids)
        ).delete(synchronize_session=False)
        db.query(main.KnowledgeChunk).filter(
            main.KnowledgeChunk.organization_id.in_(org_ids)
        ).delete(synchronize_session=False)
        db.query(main.KnowledgeSource).filter(
            main.KnowledgeSource.organization_id.in_(org_ids)
        ).delete(synchronize_session=False)
        db.query(main.ChatbotDomain).filter(
            main.ChatbotDomain.organization_id.in_(org_ids)
        ).delete(synchronize_session=False)
        db.query(main.Chatbot).filter(
            main.Chatbot.organization_id.in_(org_ids)
        ).delete(synchronize_session=False)
        db.query(main.OrganizationMembership).filter(
            main.OrganizationMembership.organization_id.in_(org_ids)
        ).delete(synchronize_session=False)
        db.query(main.Organization).filter(
            main.Organization.id.in_(org_ids)
        ).delete(synchronize_session=False)
        users = db.query(main.User).filter(
            main.User.username.in_(list(usernames.values()))
        ).all()
        for user in users:
            db.query(main.OrganizationMembership).filter(
                main.OrganizationMembership.user_id == user.id
            ).delete(synchronize_session=False)
            db.query(main.AuthEvent).filter(
                main.AuthEvent.user_id == user.id
            ).delete(synchronize_session=False)
            db.query(main.ChatMessage).filter(
                main.ChatMessage.user_id == user.id
            ).delete(synchronize_session=False)
        for user in users:
            db.delete(user)
        db.commit()
    finally:
        db.close()


def chatbot_url(context, organization_id=None, chatbot_id=None):
    organization_id = organization_id or context["org_a_id"]
    chatbot_id = chatbot_id or context["chatbot_a_id"]
    return f"/organizations/{organization_id}/chatbots/{chatbot_id}"


def publish_chatbot(context):
    response = context["client"].post(
        f"{chatbot_url(context)}/publish",
        headers=context["headers"]["admin_a"],
    )
    assert response.status_code == 200
    return response.json()


def test_publish_unpublish_republish_and_authorization(public_context):
    client = public_context["client"]
    headers = public_context["headers"]
    unpublished = client.get(
        f"/api/public/chatbots/not-a-real-id",
    )
    assert unpublished.status_code == 404

    forbidden = client.post(
        f"{chatbot_url(public_context, public_context['org_b_id'], public_context['chatbot_b_id'])}/publish",
        headers=headers["admin_a"],
    )
    assert forbidden.status_code == 403

    member = client.post(
        f"{chatbot_url(public_context)}/publish",
        headers=headers["member_a"],
    )
    assert member.status_code == 403

    published = publish_chatbot(public_context)
    assert published["is_published"] is True
    assert len(published["public_chatbot_id"]) == 32
    assert all(
        character.isalnum() or character in "-_"
        for character in published["public_chatbot_id"]
    )
    assert published["public_url"].endswith(f"/chat/{published['public_chatbot_id']}")
    assert "data-chatbot-id" in published["embed_code"]

    public_id = published["public_chatbot_id"]
    republish = client.post(
        f"{chatbot_url(public_context)}/publish",
        headers=headers["admin_a"],
    )
    assert republish.status_code == 200
    assert republish.json()["public_chatbot_id"] == public_id

    unpublish = client.post(
        f"{chatbot_url(public_context)}/unpublish",
        headers=headers["admin_a"],
    )
    assert unpublish.status_code == 200
    assert unpublish.json()["is_published"] is False
    assert client.get(f"/api/public/chatbots/{public_id}").status_code == 404


def test_domain_management_and_origin_authorization(public_context):
    client = public_context["client"]
    headers = public_context["headers"]
    published = publish_chatbot(public_context)
    public_id = published["public_chatbot_id"]

    invalid = client.post(
        f"{chatbot_url(public_context)}/domains",
        headers=headers["admin_a"],
        json={"domain": "https://example.com/path"},
    )
    assert invalid.status_code == 422

    added = client.post(
        f"{chatbot_url(public_context)}/domains",
        headers=headers["admin_a"],
        json={"domain": "Example.COM"},
    )
    assert added.status_code == 201
    assert added.json()["domain"] == "example.com"

    denied = client.post(
        f"/api/public/chatbots/{public_id}/sessions",
        headers={"Origin": "https://other.example"},
        json={"channel": "widget"},
    )
    assert denied.status_code == 403

    allowed = client.post(
        f"/api/public/chatbots/{public_id}/sessions",
        headers={"Origin": "https://example.com"},
        json={"channel": "widget"},
    )
    assert allowed.status_code == 201

    removed = client.delete(
        f"{chatbot_url(public_context)}/domains/{added.json()['id']}",
        headers=headers["admin_a"],
    )
    assert removed.status_code == 200

    cross_org = client.delete(
        f"{chatbot_url(public_context, public_context['org_b_id'], public_context['chatbot_b_id'])}/domains/{added.json()['id']}",
        headers=headers["admin_a"],
    )
    assert cross_org.status_code == 403


def test_public_page_widget_and_public_api_rag(public_context, monkeypatch):
    client = public_context["client"]
    headers = public_context["headers"]["admin_a"]
    source = client.post(
        f"{chatbot_url(public_context)}/knowledge/text",
        headers=headers,
        json={
            "name": "Public hours",
            "source_type": "business_info",
            "content": "Public Company A opens at 8 AM and closes at 6 PM.",
        },
    )
    assert source.status_code == 201
    published = publish_chatbot(public_context)
    public_id = published["public_chatbot_id"]

    public_page = client.get(f"/chat/{public_id}")
    assert public_page.status_code == 200
    assert "Public Company A" not in public_page.text
    widget = client.get("/static/widget.js")
    assert widget.status_code == 200
    assert "attachShadow" in widget.text

    metadata = client.get(f"/api/public/chatbots/{public_id}")
    assert metadata.status_code == 200
    assert metadata.json()["name"] == "Public Bot A"
    assert "system_instructions" not in metadata.json()
    assert "organization_id" not in metadata.json()

    session = client.post(
        f"/api/public/chatbots/{public_id}/sessions",
        json={"channel": "api"},
    )
    assert session.status_code == 201
    token = session.json()["session_token"]

    prompts = []

    async def fake_groq(messages):
        prompts.append(messages)
        return "We are open from 8 AM to 6 PM."

    monkeypatch.setattr(main, "request_groq_reply", fake_groq)
    message = client.post(
        f"/api/public/sessions/{token}/messages",
        json={"message": "What are your opening hours?"},
    )
    assert message.status_code == 200
    assert message.json()["reply"] == "We are open from 8 AM to 6 PM."
    assert message.json()["sources"][0]["source_name"] == "Public hours"
    assert "Public Company A opens at 8 AM" in prompts[-1][0]["content"]

    history = client.get(f"/api/public/sessions/{token}/messages")
    assert history.status_code == 200
    assert [row["role"] for row in history.json()] == ["user", "assistant"]

    conversations = client.get(
        f"{chatbot_url(public_context)}/conversations",
        headers=headers,
    )
    assert conversations.status_code == 200
    assert any(row["channel"] == "api" for row in conversations.json())

    ended = client.delete(f"/api/public/sessions/{token}")
    assert ended.status_code == 200
    assert client.get(f"/api/public/sessions/{token}/messages").status_code == 409


def test_public_session_expiration_cross_session_and_rate_limit(public_context, monkeypatch):
    client = public_context["client"]
    published = publish_chatbot(public_context)
    public_id = published["public_chatbot_id"]

    first = client.post(
        f"/api/public/chatbots/{public_id}/sessions",
        json={"channel": "api"},
    )
    second = client.post(
        f"/api/public/chatbots/{public_id}/sessions",
        json={"channel": "api"},
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["session_token"] != second.json()["session_token"]

    db = SessionLocal()
    try:
        session = db.query(main.PublicChatSession).filter(
            main.PublicChatSession.session_token_hash
            == main.hash_public_session_token(first.json()["session_token"])
        ).first()
        session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()
    assert client.get(
        f"/api/public/sessions/{first.json()['session_token']}/messages"
    ).status_code == 410

    monkeypatch.setenv("PUBLIC_MESSAGE_RATE_LIMIT", "1")
    monkeypatch.setenv("PUBLIC_MESSAGE_RATE_LIMIT_WINDOW_SECONDS", "86400")

    async def fake_groq(messages):
        return "Short reply."

    monkeypatch.setattr(main, "request_groq_reply", fake_groq)
    assert client.post(
        f"/api/public/sessions/{second.json()['session_token']}/messages",
        json={"message": "Hello"},
    ).status_code == 200
    assert client.post(
        f"/api/public/sessions/{second.json()['session_token']}/messages",
        json={"message": "Hello again"},
    ).status_code == 429

    assert client.get(
        f"/api/public/sessions/{first.json()['session_token']}/messages"
    ).status_code == 410
