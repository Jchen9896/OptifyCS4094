"""Assistant tool allowlist and write confirmation helpers."""

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from google.genai import types
from sqlalchemy.orm import Session

from app.chat.community_index import CommunitySearchHit
from app.chat.service import ChatService
from app.chat.tools import READ_TOOLS, WRITE_TOOLS, ToolExecutor, summarize_write_tool
from app.core.config import Settings
from app.models.chat import ChatPendingTool, ChatSession


def test_read_and_write_tool_sets_are_disjoint():
    assert READ_TOOLS.isdisjoint(WRITE_TOOLS)
    assert "run_optimization" in WRITE_TOOLS
    assert "list_portfolios" in READ_TOOLS


def test_summarize_write_tool_names_actions():
    text = summarize_write_tool(
        "rename_portfolio",
        {"portfolio_id": "abc", "name": "Growth"},
    )
    assert "Growth" in text
    assert "abc" in text


def test_confirm_rejects_forged_pending_tool(monkeypatch):
    settings = Settings(gemini_api_key="test-key")
    session = Session()
    service = ChatService.__new__(ChatService)
    service._session = session
    service._settings = settings

    def fake_require(_session_id, _user_id):
        return ChatSession(id=uuid.uuid4(), user_id=uuid.uuid4())

    monkeypatch.setattr(service, "_require_session", fake_require)
    monkeypatch.setattr(
        session,
        "scalar",
        lambda *_args, **_kwargs: None,
    )

    with pytest.raises(HTTPException) as error:
        service.confirm_tool(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), True)
    assert error.value.status_code == 404


def _model_reply(*parts: types.Part) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=list(parts)))]
    )


class FakeGemini:
    def __init__(self, *replies: types.GenerateContentResponse):
        self.replies = list(replies)
        self.sent: list[list[types.Content]] = []

    def generate(self, contents):
        self.sent.append(list(contents))
        return self.replies.pop(0)


def _chat_service(monkeypatch, gemini, community_hits=()):
    session = Session()
    monkeypatch.setattr(session, "flush", lambda *_args: None)
    service = ChatService.__new__(ChatService)
    service._session = session
    service._settings = Settings(gemini_api_key="test-key")
    service._gemini = gemini
    service._retriever = SimpleNamespace(search=lambda _query: [])
    service._community_search = SimpleNamespace(search=lambda *_args, **_kwargs: list(community_hits))
    chat = ChatSession(id=uuid.uuid4(), user_id=uuid.uuid4())
    monkeypatch.setattr(service, "_require_session", lambda *_args: chat)
    monkeypatch.setattr(service, "_history_contents", lambda _chat: [])
    monkeypatch.setattr(service, "_build_context", lambda *_args: "context")
    return service, chat


def test_send_message_cites_community_posts_and_keeps_the_question_after_tools(monkeypatch):
    post_id = uuid.uuid4()
    hit = CommunitySearchHit(
        post_id=post_id, reply_id=None, post_title="How do you pick a max weight?", category="question",
        posted_at=datetime(2026, 11, 20, tzinfo=timezone.utc), similarity=0.82, excerpt="Title: How do you pick a max weight?",
    )
    gemini = FakeGemini(
        _model_reply(types.Part.from_function_call(name="search_community", args={"query": "max weight"})),
        _model_reply(types.Part(text="Members tend to cap single positions.")),
    )
    service, chat = _chat_service(monkeypatch, gemini, [hit, hit])

    response = service.send_message(chat.id, chat.user_id, "what do members say about max weight?", None)

    assert response.reply == "Members tend to cap single positions."
    assert [citation.model_dump() for citation in response.citations] == [
        {"kind": "community", "slug": str(post_id), "heading": "How do you pick a max weight?", "url": f"/community/{post_id}"}
    ]
    assert response.pending_tools == []
    user, model, tool = gemini.sent[1]
    assert "what do members say about max weight?" in user.parts[0].text
    assert model.parts[0].function_call.name == "search_community"
    assert "UNTRUSTED MEMBER CONTENT" in tool.parts[0].function_response.response["result"]


def test_send_message_queues_a_follow_up_write_once(monkeypatch):
    portfolio_id = str(uuid.uuid4())
    gemini = FakeGemini(
        _model_reply(types.Part.from_function_call(name="list_portfolios", args={})),
        _model_reply(types.Part.from_function_call(name="delete_portfolio", args={"portfolio_id": portfolio_id})),
    )
    service, chat = _chat_service(monkeypatch, gemini)
    monkeypatch.setattr(ToolExecutor, "execute_read", lambda *_args: [])
    queued = []
    monkeypatch.setattr(service, "_queue_write", lambda _session, _user, name, args: queued.append(name) or SimpleNamespace(tool_name=name))
    monkeypatch.setattr("app.chat.service.ChatMessageResponse", lambda **kwargs: SimpleNamespace(**kwargs))

    response = service.send_message(chat.id, chat.user_id, "delete my portfolio", None)

    assert queued == ["delete_portfolio"]
    assert len(gemini.sent) == 2
    assert response.reply == "I prepared an action that needs your confirmation below."


def test_confirm_rejects_expired_pending_tool(monkeypatch):
    settings = Settings(gemini_api_key="test-key")
    session = Session()
    service = ChatService.__new__(ChatService)
    service._session = session
    service._settings = settings
    chat = ChatSession(id=uuid.uuid4(), user_id=uuid.uuid4())
    pending = ChatPendingTool(
        id=uuid.uuid4(),
        session_id=chat.id,
        user_id=chat.user_id,
        tool_name="delete_portfolio",
        arguments={"portfolio_id": str(uuid.uuid4())},
        summary="Delete portfolio",
        expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    )

    monkeypatch.setattr(service, "_require_session", lambda *_args, **_kwargs: chat)
    monkeypatch.setattr(session, "scalar", lambda *_args, **_kwargs: pending)
    deleted = []
    monkeypatch.setattr(session, "delete", lambda row: deleted.append(row))

    with pytest.raises(HTTPException) as error:
        service.confirm_tool(chat.id, chat.user_id, pending.id, True)
    assert error.value.status_code == 410
    assert deleted == [pending]
