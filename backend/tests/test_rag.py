"""Unit tests for the FAISS + Hugging Face + Groq RAG Sustainability Chatbot."""

import json
from typing import Any, Dict, List
from unittest.mock import AsyncMock, patch

from bson import ObjectId
from fastapi.testclient import TestClient

from app.core.database import USERS_COLLECTION_NAME
from app.core.security import require_database
from app.main import app
from app.rag.retriever import load_knowledge_chunks


class FakeInsertResult:
    def __init__(self, inserted_id: ObjectId):
        self.inserted_id = inserted_id


class FakeUsersCollection:
    def __init__(self):
        self.docs: List[Dict[str, Any]] = []

    async def insert_one(self, document: Dict[str, Any]) -> FakeInsertResult:
        doc = dict(document)
        doc["_id"] = ObjectId()
        self.docs.append(doc)
        return FakeInsertResult(doc["_id"])

    async def find_one(self, query: Dict[str, Any], projection=None):
        for doc in self.docs:
            if all(doc.get(k) == v for k, v in query.items()):
                copy = dict(doc)
                if projection:
                    for k, v in projection.items():
                        if v == 0:
                            copy.pop(k, None)
                return copy
        return None


class FakeDB:
    def __init__(self):
        self.collections = {USERS_COLLECTION_NAME: FakeUsersCollection()}

    def __getitem__(self, name: str):
        return self.collections.setdefault(name, FakeUsersCollection())


def _make_auth_client():
    fake_db = FakeDB()
    app.dependency_overrides[require_database] = lambda: fake_db
    client = TestClient(app)
    res = client.post(
        "/api/auth/register",
        json={
            "name": "Alice",
            "email": "alice@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert res.status_code == 201
    token = res.json()["access_token"]
    return client, {"Authorization": f"Bearer {token}"}


def teardown_function():
    app.dependency_overrides.clear()


def test_knowledge_base_documents_load_and_chunk():
    chunks = load_knowledge_chunks()
    assert len(chunks) >= 12
    docs = {c["document"] for c in chunks}
    assert "electricity_efficiency.md" in docs
    assert "water_conservation.md" in docs
    assert "transport_and_fuel.md" in docs
    assert "plastic_and_waste_reduction.md" in docs
    assert "food_waste_reduction.md" in docs
    assert "carbon_accounting_methodology.md" in docs


def test_chat_endpoints_require_authentication():
    fake_db = FakeDB()
    app.dependency_overrides[require_database] = lambda: fake_db
    client = TestClient(app)
    assert client.post("/api/chat/ask", json={"question": "How to save power?"}).status_code == 401
    assert client.get("/api/chat/sources").status_code == 401
    assert client.post("/api/chat/reindex").status_code == 401


def test_chat_grounded_answer_with_citations():
    client, headers = _make_auth_client()

    fake_chunks = [
        {
            "document": "electricity_efficiency.md",
            "section": "Heating and Cooling Optimization",
            "text": "Setting air conditioners to 24-26 degrees Celsius reduces compressor load.",
            "score": 0.72,
        }
    ]
    fake_llm_json = json.dumps(
        {
            "answer": "Set air conditioners to 24-26 degrees Celsius and clean filters monthly (electricity_efficiency.md).",
            "follow_up_questions": ["How do smart power strips help?"],
        }
    )

    with (
        patch(
            "app.services.rag_service.retrieve_relevant_chunks",
            return_value=fake_chunks,
        ),
        patch(
            "app.services.rag_service.is_groq_api_key_configured",
            return_value=True,
        ),
        patch(
            "app.services.rag_service.call_groq_llm",
            AsyncMock(return_value=(fake_llm_json, "openai/gpt-oss-120b")),
        ),
    ):
        res = client.post(
            "/api/chat/ask",
            headers=headers,
            json={"question": "How can I reduce AC electricity usage?"},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["grounded"] is True
    assert body["model"] == "openai/gpt-oss-120b"
    assert len(body["sources"]) == 1
    assert body["sources"][0]["document"] == "electricity_efficiency.md"
    assert body["sources"][0]["score"] == 0.72
    assert len(body["follow_up_questions"]) == 1


def test_chat_outside_knowledge_base_returns_honest_ungrounded_reply():
    client, headers = _make_auth_client()

    low_score_chunks = [
        {
            "document": "water_conservation.md",
            "section": "Overview",
            "text": "Bathrooms account for indoor water consumption.",
            "score": 0.08,
        }
    ]

    with patch(
        "app.services.rag_service.retrieve_relevant_chunks",
        return_value=low_score_chunks,
    ):
        res = client.post(
            "/api/chat/ask",
            headers=headers,
            json={"question": "Who won the 1998 World Cup final?"},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["grounded"] is False
    assert body["sources"] == []
    assert "couldn't find relevant information" in body["answer"].lower()


def test_chat_returns_503_when_groq_key_missing():
    client, headers = _make_auth_client()

    fake_chunks = [
        {
            "document": "water_conservation.md",
            "section": "Leak Detection",
            "text": "Inspect faucet washers and pipes regularly.",
            "score": 0.65,
        }
    ]
    with (
        patch(
            "app.services.rag_service.retrieve_relevant_chunks",
            return_value=fake_chunks,
        ),
        patch(
            "app.services.rag_service.is_groq_api_key_configured",
            return_value=False,
        ),
    ):
        res = client.post(
            "/api/chat/ask",
            headers=headers,
            json={"question": "How do I stop water leaks?"},
        )

    assert res.status_code == 503


def test_chat_sources_endpoint_returns_curated_docs():
    client, headers = _make_auth_client()
    res = client.get("/api/chat/sources", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["total_chunks"] >= 12
    assert "electricity_efficiency.md" in data["documents"]


def test_chat_parses_json_inside_markdown_code_fence():
    client, headers = _make_auth_client()
    fake_chunks = [
        {
            "document": "electricity_efficiency.md",
            "section": "Lighting",
            "text": "Replace incandescent bulbs with LEDs.",
            "score": 0.71,
        }
    ]
    fenced_response = (
        "Here is the grounded JSON:\n```json\n"
        + json.dumps(
            {
                "answer": "Switch to LED lighting to lower electricity demand (electricity_efficiency.md).",
                "follow_up_questions": ["Which appliances draw standby power?"],
            }
        )
        + "\n```"
    )
    with (
        patch("app.services.rag_service.retrieve_relevant_chunks", return_value=fake_chunks),
        patch("app.services.rag_service.is_groq_api_key_configured", return_value=True),
        patch(
            "app.services.rag_service.call_groq_llm",
            AsyncMock(return_value=(fenced_response, "openai/gpt-oss-120b")),
        ),
    ):
        res = client.post(
            "/api/chat/ask",
            headers=headers,
            json={"question": "How do LEDs save electricity?"},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["grounded"] is True
    assert "LED lighting" in body["answer"]
    assert body["follow_up_questions"] == ["Which appliances draw standby power?"]


def test_chat_invalid_model_json_returns_502():
    client, headers = _make_auth_client()
    fake_chunks = [
        {
            "document": "water_conservation.md",
            "section": "Bathroom",
            "text": "Install low-flow aerators.",
            "score": 0.68,
        }
    ]
    with (
        patch("app.services.rag_service.retrieve_relevant_chunks", return_value=fake_chunks),
        patch("app.services.rag_service.is_groq_api_key_configured", return_value=True),
        patch(
            "app.services.rag_service.call_groq_llm",
            AsyncMock(return_value=("This is not valid JSON at all.", "openai/gpt-oss-120b")),
        ),
    ):
        res = client.post(
            "/api/chat/ask",
            headers=headers,
            json={"question": "How do I save water?"},
        )
    assert res.status_code == 502
    assert "invalid json" in res.json()["detail"].lower()


def test_chat_empty_answer_returns_502():
    client, headers = _make_auth_client()
    fake_chunks = [
        {
            "document": "water_conservation.md",
            "section": "Bathroom",
            "text": "Install low-flow aerators.",
            "score": 0.68,
        }
    ]
    with (
        patch("app.services.rag_service.retrieve_relevant_chunks", return_value=fake_chunks),
        patch("app.services.rag_service.is_groq_api_key_configured", return_value=True),
        patch(
            "app.services.rag_service.call_groq_llm",
            AsyncMock(return_value=(json.dumps({"answer": "   "}), "openai/gpt-oss-120b")),
        ),
    ):
        res = client.post(
            "/api/chat/ask",
            headers=headers,
            json={"question": "How do I save water?"},
        )
    assert res.status_code == 502
    assert "empty answer" in res.json()["detail"].lower()


def test_chat_groq_upstream_and_rate_limit_failures():
    from app.services.recommendation_service import (
        RecommendationRateLimitError,
        RecommendationUpstreamError,
    )

    client, headers = _make_auth_client()
    fake_chunks = [
        {
            "document": "transport_and_fuel.md",
            "section": "Driving",
            "text": "Maintain tire pressure to save fuel.",
            "score": 0.66,
        }
    ]
    with (
        patch("app.services.rag_service.retrieve_relevant_chunks", return_value=fake_chunks),
        patch("app.services.rag_service.is_groq_api_key_configured", return_value=True),
        patch(
            "app.services.rag_service.call_groq_llm",
            AsyncMock(side_effect=RecommendationUpstreamError("Unable to reach the Groq AI service.")),
        ),
    ):
        res = client.post(
            "/api/chat/ask",
            headers=headers,
            json={"question": "How can I save fuel?"},
        )
    assert res.status_code == 502

    with (
        patch("app.services.rag_service.retrieve_relevant_chunks", return_value=fake_chunks),
        patch("app.services.rag_service.is_groq_api_key_configured", return_value=True),
        patch(
            "app.services.rag_service.call_groq_llm",
            AsyncMock(side_effect=RecommendationRateLimitError("Rate limit reached.")),
        ),
    ):
        res_429 = client.post(
            "/api/chat/ask",
            headers=headers,
            json={"question": "How can I save fuel?"},
        )
    assert res_429.status_code == 429


def test_call_groq_llm_retries_without_json_format_and_redacts_secrets(monkeypatch, caplog):
    import asyncio
    import logging
    from types import SimpleNamespace
    import groq
    import httpx
    from app.core.config import get_settings
    from app.services.recommendation_service import _sanitize_error_detail, call_groq_llm

    assert "[REDACTED_KEY]" in _sanitize_error_detail("bad key gsk_secret1234567890")
    assert "gsk_secret" not in _sanitize_error_detail("bad key gsk_secret1234567890")
    assert "my.jwt.token" not in _sanitize_error_detail("Authorization: Bearer my.jwt.token")

    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_fake_key_not_real")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")
    get_settings.cache_clear()

    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    response_400 = httpx.Response(400, request=request)
    bad_req_err = groq.BadRequestError(
        message="json_validate_failed for gsk_test_fake_key_not_real",
        response=response_400,
        body={"error": {"code": "json_validate_failed", "message": "Failed to generate JSON"}},
    )

    fenced_ok = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content='```json\n{"answer": "Use LEDs."}\n```'),
                finish_reason="stop",
            )
        ]
    )
    create_mock = AsyncMock(side_effect=[bad_req_err, fenced_ok])

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create_mock)),
        close=AsyncMock(),
    )

    try:
        with (
            caplog.at_level(logging.WARNING),
            patch("app.services.recommendation_service.groq.AsyncGroq", return_value=fake_client),
        ):
            content, model_used = asyncio.run(call_groq_llm("sys", "user"))
    finally:
        get_settings.cache_clear()

    assert model_used == "openai/gpt-oss-120b"
    assert "Use LEDs." in content
    assert create_mock.await_count == 2
    assert "response_format" in create_mock.call_args_list[0].kwargs
    assert "response_format" not in create_mock.call_args_list[1].kwargs
    assert "gsk_test_fake_key_not_real" not in caplog.text
