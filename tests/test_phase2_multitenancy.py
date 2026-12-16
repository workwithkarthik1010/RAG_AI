import uuid

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import (
    app,
    AuthEvent,
    Chatbot,
    ChatMessage,
    Conversation,
    ConversationMessage,
    Organization,
    OrganizationMembership,
    User,
)


@pytest.fixture
def tenant_context():
    suffix = uuid.uuid4().hex[:10]
    usernames = {
        "super": f"p2super_{suffix}",
        "admin_a": f"p2admina_{suffix}",
        "member_a": f"p2membera_{suffix}",
        "admin_b": f"p2adminb_{suffix}",
    }
    password = uuid.uuid4().hex
    client = TestClient(app)
    tokens = {}

    def register(username):
        response = client.post("/register", json={"username": username, "password": password})
        assert response.status_code == 200
        login = client.post("/login", json={"username": username, "password": password})
        assert login.status_code == 200
        tokens[username] = login.json()["access_token"]

    for username in usernames.values():
        register(username)

    db = SessionLocal()
    try:
        super_user = db.query(User).filter(
            User.username == usernames["super"]
        ).first()
        existing = db.query(OrganizationMembership).filter(
            OrganizationMembership.user_id == super_user.id,
            OrganizationMembership.organization_id.is_(None),
            OrganizationMembership.role == "super_admin",
        ).first()
        if existing is None:
            db.add(OrganizationMembership(
                organization_id=None,
                user_id=super_user.id,
                role="super_admin",
            ))
            db.commit()
    finally:
        db.close()

    super_headers = {"Authorization": f"Bearer {tokens[usernames['super']]}"}
    org_a = client.post(
        "/organizations",
        headers=super_headers,
        json={"name": f"Org A {suffix}", "slug": f"org-a-{suffix}", "description": "A"},
    )
    assert org_a.status_code == 201
    org_a_id = org_a.json()["id"]

    org_b = client.post(
        "/organizations",
        headers=super_headers,
        json={"name": f"Org B {suffix}", "slug": f"org-b-{suffix}", "description": "B"},
    )
    assert org_b.status_code == 201
    org_b_id = org_b.json()["id"]

    for username, role in (
        (usernames["admin_a"], "client_admin"),
        (usernames["member_a"], "client_member"),
    ):
        response = client.post(
            f"/organizations/{org_a_id}/members",
            headers=super_headers,
            json={"username": username, "role": role},
        )
        assert response.status_code == 201

    response = client.post(
        f"/organizations/{org_b_id}/members",
        headers=super_headers,
        json={"username": usernames["admin_b"], "role": "client_admin"},
    )
    assert response.status_code == 201

    yield {
        "client": client,
        "headers": {name: {"Authorization": f"Bearer {tokens[username]}"} for name, username in usernames.items()},
        "usernames": usernames,
        "org_a_id": org_a_id,
        "org_b_id": org_b_id,
        "password": password,
    }

    db = SessionLocal()
    try:
        org_ids = [org_a_id, org_b_id]
        conversation_ids = [
            row.id for row in db.query(Conversation).filter(
                Conversation.organization_id.in_(org_ids)
            ).all()
        ]
        if conversation_ids:
            db.query(ConversationMessage).filter(
                ConversationMessage.conversation_id.in_(conversation_ids)
            ).delete(synchronize_session=False)
        db.query(Conversation).filter(
            Conversation.organization_id.in_(org_ids)
        ).delete(synchronize_session=False)
        db.query(Chatbot).filter(
            Chatbot.organization_id.in_(org_ids)
        ).delete(synchronize_session=False)
        db.query(OrganizationMembership).filter(
            OrganizationMembership.organization_id.in_(org_ids)
        ).delete(synchronize_session=False)
        db.query(Organization).filter(
            Organization.id.in_(org_ids)
        ).delete(synchronize_session=False)
        users = db.query(User).filter(
            User.username.in_(list(usernames.values()))
        ).all()
        for user in users:
            db.query(OrganizationMembership).filter(
                OrganizationMembership.user_id == user.id
            ).delete(synchronize_session=False)
            db.query(AuthEvent).filter(
                AuthEvent.user_id == user.id
            ).delete(synchronize_session=False)
            db.query(ChatMessage).filter(
                ChatMessage.user_id == user.id
            ).delete(synchronize_session=False)
        for user in users:
            db.delete(user)
        db.commit()
    finally:
        db.close()


def test_existing_auth_and_unauthorized_requests(tenant_context):
    client = tenant_context["client"]
    assert client.get("/organizations").status_code == 401

    headers = tenant_context["headers"]
    assert client.get("/organizations", headers=headers["super"]).status_code == 200


def test_admin_a_cannot_access_org_b(tenant_context):
    client = tenant_context["client"]
    headers = tenant_context["headers"]
    org_b_id = tenant_context["org_b_id"]

    assert client.get(f"/organizations/{org_b_id}", headers=headers["admin_a"]).status_code == 403
    assert client.patch(
        f"/organizations/{org_b_id}",
        headers=headers["admin_a"],
        json={"name": "Unauthorized"},
    ).status_code == 403


def test_member_a_cannot_manage_org_or_chatbots(tenant_context):
    client = tenant_context["client"]
    headers = tenant_context["headers"]
    org_a_id = tenant_context["org_a_id"]

    assert client.patch(
        f"/organizations/{org_a_id}",
        headers=headers["member_a"],
        json={"name": "Unauthorized"},
    ).status_code == 403
    assert client.post(
        f"/organizations/{org_a_id}/chatbots",
        headers=headers["member_a"],
        json={"name": "Forbidden Bot", "slug": "forbidden-bot"},
    ).status_code == 403


def test_invalid_organization_id(tenant_context):
    client = tenant_context["client"]
    headers = tenant_context["headers"]
    assert client.get("/organizations/2147483647", headers=headers["super"]).status_code == 404


def test_client_admin_can_create_and_view_own_chatbot(tenant_context):
    client = tenant_context["client"]
    headers = tenant_context["headers"]
    org_a_id = tenant_context["org_a_id"]
    suffix = uuid.uuid4().hex[:8]

    created = client.post(
        f"/organizations/{org_a_id}/chatbots",
        headers=headers["admin_a"],
        json={"name": "Phase 2 Bot", "slug": f"phase2-{suffix}", "description": "Test bot"},
    )
    assert created.status_code == 201
    chatbot_id = created.json()["id"]

    viewed = client.get(
        f"/organizations/{org_a_id}/chatbots/{chatbot_id}",
        headers=headers["member_a"],
    )
    assert viewed.status_code == 200

    cross = client.get(
        f"/organizations/{org_a_id}/chatbots/{chatbot_id}",
        headers=headers["admin_b"],
    )
    assert cross.status_code == 403


def test_conversation_is_associated_with_org_and_chatbot(tenant_context):
    client = tenant_context["client"]
    headers = tenant_context["headers"]
    org_a_id = tenant_context["org_a_id"]
    suffix = uuid.uuid4().hex[:8]
    chatbot = client.post(
        f"/organizations/{org_a_id}/chatbots",
        headers=headers["admin_a"],
        json={"name": "Conversation Bot", "slug": f"conversation-{suffix}"},
    )
    assert chatbot.status_code == 201

    conversation = client.post(
        "/conversations",
        headers=headers["member_a"],
        json={"organization_id": org_a_id, "chatbot_id": chatbot.json()["id"]},
    )
    assert conversation.status_code == 200

    db = SessionLocal()
    try:
        row = db.query(Conversation).filter(
            Conversation.id == conversation.json()["id"]
        ).first()
        assert row is not None
        assert row.organization_id == org_a_id
        assert row.chatbot_id == chatbot.json()["id"]
    finally:
        db.close()
