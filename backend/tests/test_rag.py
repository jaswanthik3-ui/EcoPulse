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
