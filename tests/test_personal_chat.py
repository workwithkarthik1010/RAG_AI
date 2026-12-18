import asyncio
from types import SimpleNamespace

import httpx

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


def test_request_groq_reply_falls_back_after_timeout(monkeypatch):
    candidate_models = []

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "Fallback reply"}}]}

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers, json):
            candidate_models.append(json["model"])
            if len(candidate_models) == 1:
                raise httpx.ReadTimeout("timed out")
            return FakeResponse()

    monkeypatch.setattr(main.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(main, "GROQ_API_KEY", "unit-test-key")

    reply = asyncio.run(
        main.request_groq_reply(
            [{"role": "user", "content": "Hello"}],
            model_name="slow-model",
        )
    )

    assert reply == "Fallback reply"
    assert candidate_models == ["slow-model", "openai/gpt-oss-120b"]


def test_request_groq_reply_falls_back_after_model_not_found(monkeypatch):
    candidate_models = []

    class NotFoundResponse:
        status_code = 404

    class SuccessResponse:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "Fallback reply"}}]}

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers, json):
            candidate_models.append(json["model"])
            if len(candidate_models) == 1:
                return NotFoundResponse()
            return SuccessResponse()

    monkeypatch.setattr(main.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(main, "GROQ_API_KEY", "unit-test-key")

    reply = asyncio.run(
        main.request_groq_reply(
            [{"role": "user", "content": "Hello"}],
            model_name="openai/gpt-oss-120b",
        )
    )

    assert reply == "Fallback reply"
    assert candidate_models == [
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
    ]


def test_normalize_reply_text_removes_mojibake():
    assert main.normalize_reply_text(
        "Mondayâ¯throughâ¯Friday, 9â¯AMâ6â¯PM"
    ) == "Monday\u202fthrough\u202fFriday, 9\u202fAM\u20136\u202fPM"
