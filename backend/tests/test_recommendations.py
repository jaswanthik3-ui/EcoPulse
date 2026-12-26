"""Unit tests for AI-powered sustainability recommendations APIs and service."""

from copy import deepcopy
import json
from typing import Any, Dict, List
from unittest.mock import AsyncMock, patch

from bson import ObjectId
from fastapi.testclient import TestClient

from app.core.database import (
    RECOMMENDATIONS_COLLECTION_NAME,
    USAGE_COLLECTION_NAME,
    USERS_COLLECTION_NAME,
)
from app.core.security import require_database
from app.main import app
from app.services.recommendation_service import (
    RecommendationConfigError,
    RecommendationRateLimitError,
    RecommendationUpstreamError,
)


def _apply_projection(doc: Dict[str, Any], projection=None) -> Dict[str, Any]:
    copied = deepcopy(doc)
    if not projection:
        return copied
    for field, include in projection.items():
        if include == 0:
            copied.pop(field, None)
    if any(v == 1 for v in projection.values()):
        result = {"_id": copied["_id"]}
        for field, include in projection.items():
            if include == 1 and field in copied:
                result[field] = copied[field]
        return result
    return copied


class FakeInsertResult:
    def __init__(self, inserted_id: ObjectId):
        self.inserted_id = inserted_id


class FakeCursor:
    def __init__(self, docs: List[Dict[str, Any]]):
        self._docs = list(docs)

    def sort(self, keys):
        for field, direction in reversed(keys):
            reverse = direction < 0
            self._docs.sort(key=lambda doc: doc.get(field), reverse=reverse)
        return self

    def limit(self, count: int):
        self._docs = self._docs[:count]
        return self

    async def to_list(self, length: int = None):
        if length is None:
            return deepcopy(self._docs)
        return deepcopy(self._docs[:length])


class FakeAggregateCursor:
    def __init__(self, results: List[Dict[str, Any]]):
        self._results = results

    async def to_list(self, length: int = None):
        if length is None:
            return deepcopy(self._results)
        return deepcopy(self._results[:length])


def _matches_query(doc: Dict[str, Any], query: Dict[str, Any]) -> bool:
    for key, condition in query.items():
        value = doc.get(key)
        if isinstance(condition, dict):
            if "$gte" in condition and value < condition["$gte"]:
                return False
            if "$lte" in condition and value > condition["$lte"]:
                return False
        else:
            if value != condition:
                return False
    return True


class FakeCollection:
    def __init__(self):
        self.docs: List[Dict[str, Any]] = []

    async def insert_one(self, document: Dict[str, Any]) -> FakeInsertResult:
        doc = deepcopy(document)
        doc["_id"] = ObjectId()
        self.docs.append(doc)
        return FakeInsertResult(doc["_id"])

    def find(self, query: Dict[str, Any]) -> FakeCursor:
        matched = [doc for doc in self.docs if _matches_query(doc, query)]
        return FakeCursor(matched)

    async def find_one(self, query: Dict[str, Any], projection=None):
        for doc in self.docs:
            if _matches_query(doc, query):
                return _apply_projection(doc, projection)
        return None

    async def count_documents(self, query: Dict[str, Any]) -> int:
        return sum(1 for doc in self.docs if _matches_query(doc, query))

    def aggregate(self, pipeline: List[Dict[str, Any]]) -> FakeAggregateCursor:
        query = pipeline[0].get("$match", {})
        matched = [doc for doc in self.docs if _matches_query(doc, query)]
        if not matched:
            return FakeAggregateCursor([])
        summary = {
            "_id": None,
            "total_count": len(matched),
            "total_electricity": sum(doc.get("electricity", 0.0) for doc in matched),
            "total_water": sum(doc.get("water", 0.0) for doc in matched),
            "total_fuel": sum(doc.get("fuel", 0.0) for doc in matched),
            "total_emissions": sum(
                (doc.get("emissions") or {}).get("total_emissions", 0.0)
                for doc in matched
            ),
        }
        return FakeAggregateCursor([summary])


class FakeDatabase:
    def __init__(self):
        self.collections = {
            USERS_COLLECTION_NAME: FakeCollection(),
            USAGE_COLLECTION_NAME: FakeCollection(),
            RECOMMENDATIONS_COLLECTION_NAME: FakeCollection(),
        }

    def __getitem__(self, name: str) -> FakeCollection:
        return self.collections.setdefault(name, FakeCollection())


SAMPLE_LLM_JSON = json.dumps(
    {
        "summary": "Your electricity usage accounts for the largest share of your recorded emissions, with a recent spike on 2026-12-23.",
        "top_actions": [
            {
                "title": "Reduce peak cooling load",
                "description": "Electricity spiked on 2026-12-23 compared to your baseline average.",
                "category": "electricity",
                "priority": "High",
                "expected_benefit": "Estimated potential reduction in daily kWh and electricity emissions.",
                "action_steps": [
                    "Raise AC thermostat by 1-2 degrees C.",
                    "Turn off unused standby appliances at night.",
                ],
            },
            {
                "title": "Consolidate short vehicle trips",
                "description": "Combining petrol errands lowers unnecessary fuel burn.",
                "category": "fuel",
                "priority": "Medium",
                "expected_benefit": "May help reduce weekly fuel consumption.",
                "action_steps": [
                    "Group errands into one trip.",
                    "Walk or cycle for trips under 2 km.",
                ],
            },
            {
                "title": "Shorten shower duration",
                "description": "Simple water habits help lower daily consumption.",
                "category": "water",
                "priority": "Low",
                "expected_benefit": "Potential reduction in daily water demand.",
                "action_steps": [
                    "Install low-flow aerators.",
                    "Run full loads in washing machines.",
                ],
            },
        ],
        "recommendations": [
            {
                "title": "Reduce peak cooling load",
                "description": "Address the recent spike in electricity consumption.",
                "category": "electricity",
                "priority": "High",
                "expected_benefit": "Estimated lower electricity CO2e over time.",
                "action_steps": ["Raise AC setpoint.", "Switch to LED lighting."],
            },
            {
                "title": "Cut indoor water waste",
                "description": "Monitor daily water usage and check for dripping taps.",
                "category": "water",
                "priority": "Medium",
                "expected_benefit": "Potential water conservation benefit.",
                "action_steps": ["Check faucet washers.", "Turn off taps while brushing."],
            },
            {
                "title": "Consolidate short vehicle trips",
                "description": "Lower petrol usage across weekly commutes.",
                "category": "fuel",
                "priority": "Medium",
                "expected_benefit": "Possible reduction in fuel emissions.",
                "action_steps": ["Carpool when possible.", "Check tyre pressure monthly."],
            },
            {
                "title": "Segregate recyclable waste",
                "description": "Separate dry recyclables and compostable organic waste.",
                "category": "waste",
                "priority": "Low",
                "expected_benefit": "Supports lower landfill waste generation.",
                "action_steps": ["Keep two labeled bins.", "Avoid single-use plastics."],
            },
            {
                "title": "Choose reusable essentials",
                "description": "Adopt low-waste everyday routines.",
                "category": "lifestyle",
                "priority": "Low",
                "expected_benefit": "Encourages lower overall indirect footprint.",
                "action_steps": ["Carry a reusable bottle.", "Bring cloth shopping bags."],
            },
        ],
    }
)


def _make_client():
    fake_db = FakeDatabase()
    app.dependency_overrides[require_database] = lambda: fake_db
    return TestClient(app), fake_db


def _register_and_headers(client: TestClient, name: str, email: str):
    res = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "StrongPassword123!"},
    )
    assert res.status_code == 201
    data = res.json()
    return data["user"], {"Authorization": f"Bearer {data['access_token']}"}


def _seed_usage(client: TestClient, headers: Dict[str, str]):
    # Older lower electricity entry + newer spike entry to trigger high_usage_alerts
    client.post(
        "/api/usage",
        headers=headers,
        json={
            "electricity": 10,
            "water": 100,
            "fuel": 1,
            "fuel_type": "petrol",
            "date": "2026-12-20",
        },
    )
    client.post(
        "/api/usage",
        headers=headers,
        json={
            "electricity": 25,
            "water": 100,
            "fuel": 1,
            "fuel_type": "petrol",
            "date": "2026-12-23",
        },
    )


def teardown_function():
    app.dependency_overrides.clear()


def test_recommendations_require_authentication():
    client, _ = _make_client()

    assert client.post("/api/recommendations/generate").status_code == 401
    assert client.get("/api/recommendations").status_code == 401
    assert client.get("/api/recommendations/latest").status_code == 401


def test_generate_without_usage_records_returns_400():
    client, _ = _make_client()
    _, headers = _register_and_headers(client, "Alice", "alice@example.com")

    response = client.post("/api/recommendations/generate", headers=headers)
    assert response.status_code == 400
    assert "no usage records" in response.json()["detail"].lower()


def test_generate_with_missing_or_placeholder_groq_key_returns_503():
    client, _ = _make_client()
    _, headers = _register_and_headers(client, "Alice", "alice@example.com")
    _seed_usage(client, headers)

    with patch(
        "app.services.recommendation_service.is_groq_api_key_configured",
        return_value=False,
    ):
        response = client.post("/api/recommendations/generate", headers=headers)

    assert response.status_code == 503
    assert "groq api key" in response.json()["detail"].lower()


def test_generate_persist_retrieve_and_isolate_recommendations():
    client, _ = _make_client()
    alice, alice_headers = _register_and_headers(client, "Alice", "alice@example.com")
    _, bob_headers = _register_and_headers(client, "Bob", "bob@example.com")
    _seed_usage(client, alice_headers)

    mock_llm = AsyncMock(return_value=(SAMPLE_LLM_JSON, "openai/gpt-oss-120b"))
    with (
        patch(
            "app.services.recommendation_service.is_groq_api_key_configured",
            return_value=True,
        ),
        patch("app.services.recommendation_service.call_groq_llm", mock_llm),
    ):
        gen_response = client.post(
            "/api/recommendations/generate", headers=alice_headers
        )

    assert gen_response.status_code == 201
    created = gen_response.json()
    assert created["user_id"] == alice["id"]
    assert created["model"] == "openai/gpt-oss-120b"
    assert len(created["top_actions"]) == 3
    assert len(created["recommendations"]) == 5
    categories = {item["category"] for item in created["recommendations"]}
    assert categories == {"electricity", "water", "fuel", "waste", "lifestyle"}

    # Analysis computed from real user usage (spike detected on electricity)
    analysis = created["analysis"]
    assert analysis["record_count"] == 2
    assert analysis["dominant_emission_source"] == "electricity"
    assert len(analysis["high_usage_alerts"]) == 1
    assert analysis["high_usage_alerts"][0]["resource"] == "electricity"

    # Prompt passed to Groq contains actual user values (no hardcoded fake data)
    user_prompt = mock_llm.call_args.args[1]
    assert "2026-12-23" in user_prompt
    assert "25.0" in user_prompt

    # Alice can retrieve latest & history
    latest = client.get("/api/recommendations/latest", headers=alice_headers)
    assert latest.status_code == 200
    assert latest.json()["id"] == created["id"]

    history = client.get("/api/recommendations", headers=alice_headers)
    assert history.status_code == 200
    assert history.json()["total_count"] == 1
    assert history.json()["items"][0]["id"] == created["id"]

    # Bob is strictly isolated from Alice's recommendations
    bob_latest = client.get("/api/recommendations/latest", headers=bob_headers)
    assert bob_latest.status_code == 404
    bob_history = client.get("/api/recommendations", headers=bob_headers)
    assert bob_history.status_code == 200
    assert bob_history.json()["total_count"] == 0
    assert bob_history.json()["items"] == []


def test_generate_handles_rate_limit_config_and_upstream_errors():
    client, _ = _make_client()
    _, headers = _register_and_headers(client, "Alice", "alice@example.com")
    _seed_usage(client, headers)

    with (
        patch(
            "app.services.recommendation_service.is_groq_api_key_configured",
            return_value=True,
        ),
        patch(
            "app.services.recommendation_service.call_groq_llm",
            AsyncMock(
                side_effect=RecommendationRateLimitError("Rate limit exceeded.")
            ),
        ),
    ):
        res_429 = client.post("/api/recommendations/generate", headers=headers)
    assert res_429.status_code == 429

    with (
        patch(
            "app.services.recommendation_service.is_groq_api_key_configured",
            return_value=True,
        ),
        patch(
            "app.services.recommendation_service.call_groq_llm",
            AsyncMock(
                side_effect=RecommendationConfigError("Groq authentication failed.")
            ),
        ),
    ):
        res_503 = client.post("/api/recommendations/generate", headers=headers)
    assert res_503.status_code == 503

    with (
        patch(
            "app.services.recommendation_service.is_groq_api_key_configured",
            return_value=True,
        ),
        patch(
            "app.services.recommendation_service.call_groq_llm",
            AsyncMock(return_value=("not valid json", "openai/gpt-oss-120b")),
        ),
    ):
        res_bad_json = client.post("/api/recommendations/generate", headers=headers)
    assert res_bad_json.status_code == 502

    with (
        patch(
            "app.services.recommendation_service.is_groq_api_key_configured",
            return_value=True,
        ),
        patch(
            "app.services.recommendation_service.call_groq_llm",
            AsyncMock(
                side_effect=RecommendationUpstreamError("Groq API unavailable.")
            ),
        ),
    ):
        res_502 = client.post("/api/recommendations/generate", headers=headers)
    assert res_502.status_code == 502


def test_recommendations_return_503_when_database_disconnected():
    app.dependency_overrides.clear()
    client = TestClient(app)
    assert client.get("/api/recommendations").status_code == 503
