import asyncio
from types import SimpleNamespace

import app.main as main


def test_personal_conversation_chat_without_chatbot(monkeypatch):
    conversation = SimpleNamespace(
        id=1,
        organization_id=None,
        chatbot_id=None,
        title="New chat",
        updated_at=None,
    )

    class Query:
        def filter(self, *args, **kwargs):
            return self

        def order_by(self, *args, **kwargs):
            return self

        def limit(self, *args, **kwargs):
            return self

        def all(self):
            return []

    class Database:
        def __init__(self):
            self.added = []

        def query(self, model):
            return Query()

        def add(self, item):
            self.added.append(item)

        def commit(self):
            pass

    database = Database()
    captured_model_names = []

    async def fake_groq_reply(messages, model_name=None):
        captured_model_names.append(model_name)
        return "Test reply"

    monkeypatch.setattr(main, "GROQ_API_KEY", "unit-test-key")
    monkeypatch.setattr(main, "get_owned_conversation", lambda *args: conversation)
    monkeypatch.setattr(main, "request_groq_reply", fake_groq_reply)

    result = asyncio.run(
        main.chat_in_conversation(
            1,
            main.ChatRequest(message="Hello"),
            current_user=SimpleNamespace(username="test-user"),
            db=database,
        )
    )

    assert result["reply"] == "Test reply"
    assert result["conversation_id"] == 1
    assert captured_model_names == [None]
    assert [message.role for message in database.added] == ["user", "assistant"]
