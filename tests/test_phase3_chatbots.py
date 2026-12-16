import uuid

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.database import SessionLocal


@pytest.fixture
def chatbot_context(monkeypatch):
    suffix = uuid.uuid4().hex[:10]
    usernames = {
        "super": f"p3super_{suffix}",
        "admin": f"p3admin_{suffix}",
        "member": f"p3member_{suffix}",
    }
    password = uuid.uuid4().hex
    client = TestClient(main.app)
    tokens = {}

    async def fake_groq(messages):
        fake_groq.messages = messages
        return "This is a simple test reply."

    fake_groq.messages = []
    monkeypatch.setattr(main, "request_groq_reply", fake_groq)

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
        existing_super = db.query(main.OrganizationMembership).filter(
            main.OrganizationMembership.user_id == super_user.id,
            main.OrganizationMembership.organization_id.is_(None),
            main.OrganizationMembership.role == "super_admin",
        ).first()
        if existing_super is None:
            db.add(
                main.OrganizationMembership(
                    organization_id=None,
                    user_id=super_user.id,
                    role="super_admin",
                )
            )
            db.commit()
    finally:
        db.close()

    super_headers = {"Authorization": f"Bearer {tokens[usernames['super']]}"}
    org = client.post(
        "/organizations",
        headers=super_headers,
        json={"name": f"Phase 3 Org {suffix}", "slug": f"phase3-org-{suffix}"},
    )
    assert org.status_code == 201
    organization_id = org.json()["id"]

    for username, role in (
        (usernames["admin"], "client_admin"),
        (usernames["member"], "client_member"),
    ):
        assert client.post(
            f"/organizations/{organization_id}/members",
            headers=super_headers,
            json={"username": username, "role": role},
        ).status_code == 201

    other_organization_ids = []
    yield {
        "client": client,
        "headers": {
            name: {"Authorization": f"Bearer {tokens[username]}"}
            for name, username in usernames.items()
        },
        "organization_id": organization_id,
        "other_organization_ids": other_organization_ids,
        "fake_groq": fake_groq,
    }

    db = SessionLocal()
    try:
        organization_ids = [organization_id, *other_organization_ids]
        conversations = db.query(main.Conversation).filter(
            main.Conversation.organization_id.in_(organization_ids)
        ).all()
        conversation_ids = [conversation.id for conversation in conversations]
        if conversation_ids:
            db.query(main.ConversationMessage).filter(
                main.ConversationMessage.conversation_id.in_(conversation_ids)
            ).delete(synchronize_session=False)
        db.query(main.Conversation).filter(
            main.Conversation.organization_id.in_(organization_ids)
        ).delete(synchronize_session=False)
        db.query(main.Chatbot).filter(
            main.Chatbot.organization_id.in_(organization_ids)
        ).delete(synchronize_session=False)
        db.query(main.OrganizationMembership).filter(
            main.OrganizationMembership.organization_id.in_(organization_ids)
        ).delete(synchronize_session=False)
        db.query(main.Organization).filter(
            main.Organization.id.in_(organization_ids)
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


def create_chatbot(client, headers, organization_id, suffix):
    response = client.post(
        f"/organizations/{organization_id}/chatbots",
        headers=headers,
        json={
            "name": "Appointment Assistant",
            "slug": f"appointment-{suffix}",
            "description": "Helps patients book appointments.",
            "business_name": "ABC Healthcare",
            "system_instructions": "Explain appointment steps clearly.",
            "personality": "Warm",
            "tone": "Friendly and calm",
            "default_language": "English",
            "welcome_message": "Hello! I can help with appointments.",
            "fallback_message": "I do not have that information.",
            "response_length": "concise",
        },
    )
    assert response.status_code == 201
    return response.json()


def test_create_multiple_chatbots_and_persist_configuration(chatbot_context):
    client = chatbot_context["client"]
    headers = chatbot_context["headers"]["admin"]
    organization_id = chatbot_context["organization_id"]
    suffix = uuid.uuid4().hex[:8]

    first = create_chatbot(client, headers, organization_id, suffix)
    second = client.post(
        f"/organizations/{organization_id}/chatbots",
        headers=headers,
        json={
            "name": "Patient Support",
            "slug": f"support-{suffix}",
            "business_name": "ABC Healthcare",
            "default_language": "Telugu",
        },
    )
    assert second.status_code == 201

    listing = client.get(
        f"/organizations/{organization_id}/chatbots",
        headers=headers,
    )
    assert listing.status_code == 200
    assert {item["id"] for item in listing.json()} == {first["id"], second.json()["id"]}

    updated = client.patch(
        f"/organizations/{organization_id}/chatbots/{first['id']}",
        headers=headers,
        json={
            "tone": "Simple and encouraging",
            "default_language": "Hindi",
            "response_length": "brief",
            "fallback_message": "That information is not available.",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["tone"] == "Simple and encouraging"
    assert updated.json()["default_language"] == "Hindi"
    assert updated.json()["response_length"] == "brief"

    refreshed = client.get(
        f"/organizations/{organization_id}/chatbots/{first['id']}",
        headers=headers,
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["fallback_message"] == "That information is not available."


def test_member_cannot_update_or_archive_chatbot(chatbot_context):
    client = chatbot_context["client"]
    organization_id = chatbot_context["organization_id"]
    chatbot = create_chatbot(
        client,
        chatbot_context["headers"]["admin"],
        organization_id,
        uuid.uuid4().hex[:8],
    )

    assert client.patch(
        f"/organizations/{organization_id}/chatbots/{chatbot['id']}",
        headers=chatbot_context["headers"]["member"],
        json={"name": "Unauthorized"},
    ).status_code == 403
    assert client.post(
        f"/organizations/{organization_id}/chatbots/{chatbot['id']}/archive",
        headers=chatbot_context["headers"]["member"],
    ).status_code == 403


def test_cross_organization_chatbot_access_is_denied(chatbot_context):
    client = chatbot_context["client"]
    organization_id = chatbot_context["organization_id"]
    chatbot = create_chatbot(
        client,
        chatbot_context["headers"]["admin"],
        organization_id,
        uuid.uuid4().hex[:8],
    )

    other_org = client.post(
        "/organizations",
        headers=chatbot_context["headers"]["super"],
        json={"name": "Other Org", "slug": f"other-{uuid.uuid4().hex[:8]}"},
    )
    assert other_org.status_code == 201
    chatbot_context["other_organization_ids"].append(other_org.json()["id"])

    assert client.get(
        f"/organizations/{other_org.json()['id']}/chatbots/{chatbot['id']}",
        headers=chatbot_context["headers"]["super"],
    ).status_code == 404


def test_activate_deactivate_and_archive(chatbot_context):
    client = chatbot_context["client"]
    headers = chatbot_context["headers"]["admin"]
    organization_id = chatbot_context["organization_id"]
    chatbot = create_chatbot(client, headers, organization_id, uuid.uuid4().hex[:8])

    inactive = client.patch(
        f"/organizations/{organization_id}/chatbots/{chatbot['id']}/status",
        headers=headers,
        json={"is_active": False},
    )
    assert inactive.status_code == 200
    assert inactive.json()["is_active"] is False

    blocked = client.post(
        "/conversations",
        headers=headers,
        json={"organization_id": organization_id, "chatbot_id": chatbot["id"]},
    )
    assert blocked.status_code == 409

    active = client.patch(
        f"/organizations/{organization_id}/chatbots/{chatbot['id']}/status",
        headers=headers,
        json={"is_active": True},
    )
    assert active.status_code == 200

    archived = client.post(
        f"/organizations/{organization_id}/chatbots/{chatbot['id']}/archive",
        headers=headers,
    )
    assert archived.status_code == 200
    assert archived.json()["is_archived"] is True
    assert archived.json()["is_active"] is False


def test_chatbot_test_uses_configuration_and_preserves_context(chatbot_context, monkeypatch):
    client = chatbot_context["client"]
    headers = chatbot_context["headers"]["admin"]
    organization_id = chatbot_context["organization_id"]
    chatbot = create_chatbot(client, headers, organization_id, uuid.uuid4().hex[:8])
    url = f"/organizations/{organization_id}/chatbots/{chatbot['id']}/test"

    def fake_rag(organization_id, chatbot_id, question, system_prompt, fallback_message, history):
        from app.rag_service import RagResult

        return RagResult(
            prompt_messages=[
                {"role": "system", "content": system_prompt},
                *history,
            ],
            sources=[],
            has_relevant_knowledge=False,
        )

    monkeypatch.setattr(main, "build_rag_messages", fake_rag)

    first = client.post(url, headers=headers, json={"message": "How can I book an appointment?"})
    assert first.status_code == 200
    assert first.json()["reply"] == "This is a simple test reply."
    assert first.json()["welcome_message"] == "Hello! I can help with appointments."

    prompt = chatbot_context["fake_groq"].messages[0]["content"]
    assert "simple, everyday words" in prompt
    assert "ABC Healthcare" in prompt
    assert "friendly and calm" in prompt
    assert "Use English" in prompt
    assert "I do not have that information." in prompt

    second = client.post(
        url,
        headers=headers,
        json={
            "message": "What did I ask before?",
            "conversation_id": first.json()["conversation_id"],
        },
    )
    assert second.status_code == 200
    assert len(chatbot_context["fake_groq"].messages) >= 3


def test_existing_legacy_chat_still_works(chatbot_context):
    client = chatbot_context["client"]
    headers = chatbot_context["headers"]["admin"]
    chat = client.post(
        "/chat",
        headers=headers,
        json={"message": "Reply with a short answer."},
    )
    assert chat.status_code == 200
    assert isinstance(chat.json()["reply"], str)
    history = client.get("/history", headers=headers)
    assert history.status_code == 200
    assert len(history.json()) == 2
