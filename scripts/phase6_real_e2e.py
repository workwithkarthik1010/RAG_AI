import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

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
        raise RuntimeError("GROQ_API_KEY is required for the real Phase 6 end-to-end test")

    suffix = uuid.uuid4().hex[:10]
    username = f"phase6_e2e_{suffix}"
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
                name=f"Phase 6 E2E {suffix}",
                slug=f"phase6-e2e-{suffix}",
                description="Temporary real RAG end-to-end test",
            )
            db.add(organization)
            db.flush()
            organization_id = organization.id
            db.add(
                main.OrganizationMembership(
                    organization_id=organization.id,
                    user_id=user_id,
                    role="client_admin",
                )
            )
            db.commit()
        finally:
            db.close()

        chatbot = client.post(
            f"/organizations/{organization_id}/chatbots",
            headers=headers,
            json={
                "name": "Phase 6 E2E Assistant",
                "slug": f"phase6-e2e-bot-{suffix}",
                "business_name": "Northwind Clinic",
                "default_language": "English",
                "fallback_message": "That information is not available in the knowledge base.",
            },
        )
        chatbot.raise_for_status()
        chatbot_id = chatbot.json()["id"]

        uploaded = client.post(
            f"/organizations/{organization_id}/chatbots/{chatbot_id}/knowledge/upload",
            headers=headers,
            files={
                "file": (
                    "clinic-hours.txt",
                    b"Northwind Clinic opens at 9:15 AM and closes at 5:30 PM on weekdays.",
                    "text/plain",
                )
            },
        )
        uploaded.raise_for_status()
        if uploaded.json()["embedding"]["completed"] != 1:
            raise RuntimeError("The real E2E document did not produce one completed embedding")

        answer = client.post(
            f"/organizations/{organization_id}/chatbots/{chatbot_id}/test",
            headers=headers,
            json={"message": "What time does Northwind Clinic open?"},
        )
        answer.raise_for_status()
        result = answer.json()
        if "9:15" not in result["reply"]:
            raise RuntimeError("The real Groq response did not use the uploaded knowledge")
        if not result["sources"]:
            raise RuntimeError("The real E2E response did not include source references")

        print(
            "Real Phase 6 E2E passed: "
            f"embedding=384, reply={result['reply']!r}, "
            f"sources={result['sources']}"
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
