"""Unit tests for Sustainability Analytics APIs and deterministic calculations."""

from copy import deepcopy
from datetime import date, timedelta
import json
from typing import Any, Dict, List
from unittest.mock import AsyncMock, patch

from bson import ObjectId
from fastapi.testclient import TestClient

from app.core.database import USAGE_COLLECTION_NAME, USERS_COLLECTION_NAME
from app.core.security import require_database
from app.main import app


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
        }

    def __getitem__(self, name: str) -> FakeCollection:
        return self.collections.setdefault(name, FakeCollection())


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


def teardown_function():
    app.dependency_overrides.clear()


def test_analytics_requires_authentication():
    client, _ = _make_client()
    assert client.get("/api/analytics").status_code == 401
    assert client.post("/api/analytics/ai-insights", json={"range": "30d"}).status_code == 401


def test_analytics_deterministic_calculations_and_period_comparison():
    client, _ = _make_client()
    _, alice_headers = _register_and_headers(client, "Alice", "alice@example.com")

    # Current window: 2026-12-10 to 2026-12-16 (7 days)
    # Previous window: 2026-12-03 to 2026-12-09 (7 days)
    # Previous entry: 20 kWh petrol (0 fuel, 0 water) -> 20 * 0.716 = 14.32 kg CO2e
    client.post(
        "/api/usage",
        headers=alice_headers,
        json={
            "electricity": 20,
            "water": 0,
            "fuel": 0,
            "fuel_type": "petrol",
            "date": "2026-12-05",
        },
    )
    # Current entry 1: 10 kWh, 100 L water, 1 L petrol -> 7.16 + 0.03 + 2.31 = 9.50
    client.post(
        "/api/usage",
        headers=alice_headers,
        json={
            "electricity": 10,
            "water": 100,
            "fuel": 1,
            "fuel_type": "petrol",
            "date": "2026-12-10",
        },
    )
    # Current entry 2 (same day + later day): 0 kWh, 0 L water, 0.5 L diesel -> 1.34
    client.post(
        "/api/usage",
        headers=alice_headers,
        json={
            "electricity": 0,
            "water": 0,
            "fuel": 0.5,
            "fuel_type": "diesel",
            "date": "2026-12-15",
        },
    )

    res = client.get(
        "/api/analytics",
        headers=alice_headers,
        params={
            "range": "custom",
            "start_date": "2026-12-10",
            "end_date": "2026-12-16",
        },
    )
    assert res.status_code == 200
    body = res.json()

    assert body["range_key"] == "custom"
    assert body["period_days"] == 7
    kpis = body["kpis"]
    assert kpis["record_count"] == 2
    assert kpis["active_days"] == 2
    assert kpis["total_electricity"] == 10.0
    assert kpis["total_water"] == 100.0
    assert kpis["total_fuel"] == 1.5
    assert kpis["total_carbon_footprint"] == 10.84
    assert kpis["average_daily_emissions"] == 5.42
    # Reduction vs previous 14.32: (14.32 - 10.84) / 14.32 * 100 = 24.3%
    assert kpis["carbon_reduction_percentage"] == 24.3

    assert [d["date"] for d in body["daily_trend"]] == ["2026-12-10", "2026-12-15"]
    assert len(body["weekly_comparison"]) == 2
    assert len(body["monthly_comparison"]) == 1
    assert body["monthly_comparison"][0]["month_key"] == "2026-12"

    insights = body["insights"]
    assert insights["highest_emission_source"] == "electricity"
    assert insights["highest_consumption_day"]["date"] == "2026-12-10"
    assert insights["period_comparison"]["previous_total_emissions"] == 14.32
    assert insights["period_comparison"]["change_percentage"] == -24.3
    assert len(insights["resource_trends"]) == 3


def test_analytics_user_isolation_and_empty_records():
    client, _ = _make_client()
    _, alice_headers = _register_and_headers(client, "Alice", "alice@example.com")
    _, bob_headers = _register_and_headers(client, "Bob", "bob@example.com")

    today_str = date.today().isoformat()
    client.post(
        "/api/usage",
        headers=alice_headers,
        json={
            "electricity": 15,
            "water": 120,
            "fuel": 2,
            "fuel_type": "petrol",
            "date": today_str,
        },
    )

    alice_res = client.get("/api/analytics", headers=alice_headers, params={"range": "7d"})
    assert alice_res.status_code == 200
    assert alice_res.json()["kpis"]["record_count"] == 1

    # Bob has zero records and must see empty analytics
    bob_res = client.get("/api/analytics", headers=bob_headers, params={"range": "7d"})
    assert bob_res.status_code == 200
    bob_body = bob_res.json()
    assert bob_body["kpis"]["record_count"] == 0
    assert bob_body["kpis"]["total_carbon_footprint"] == 0.0
    assert bob_body["kpis"]["carbon_reduction_percentage"] is None
    assert bob_body["daily_trend"] == []
    assert bob_body["insights"]["highest_emission_source"] is None
    assert bob_body["insights"]["highest_consumption_day"] is None


def test_analytics_invalid_date_ranges_and_presets():
    client, _ = _make_client()
    _, headers = _register_and_headers(client, "Alice", "alice@example.com")

    # start_date after end_date
    bad_order = client.get(
        "/api/analytics",
        headers=headers,
        params={
            "range": "custom",
            "start_date": "2026-12-20",
            "end_date": "2026-12-10",
        },
    )
    assert bad_order.status_code == 400

    # custom without end_date
    missing_end = client.get(
        "/api/analytics",
        headers=headers,
        params={"range": "custom", "start_date": "2026-12-10"},
    )
    assert missing_end.status_code == 400

    # presets return expected day counts
    for key, days in (("7d", 7), ("30d", 30), ("90d", 90)):
        r = client.get("/api/analytics", headers=headers, params={"range": key})
        assert r.status_code == 200
        assert r.json()["range_key"] == key
        assert r.json()["period_days"] == days


def test_analytics_ai_insights_endpoint():
    client, _ = _make_client()
    _, headers = _register_and_headers(client, "Alice", "alice@example.com")

    # No records -> 400
    empty_res = client.post(
        "/api/analytics/ai-insights", headers=headers, json={"range": "30d"}
    )
    assert empty_res.status_code == 400

    # Seed record
    client.post(
        "/api/usage",
        headers=headers,
        json={
            "electricity": 10,
            "water": 100,
            "fuel": 1,
            "fuel_type": "petrol",
            "date": (date.today() - timedelta(days=1)).isoformat(),
        },
    )

    # Missing Groq key -> 503
    with patch(
        "app.services.analytics_service.is_groq_api_key_configured",
        return_value=False,
    ):
        no_key_res = client.post(
            "/api/analytics/ai-insights", headers=headers, json={"range": "7d"}
        )
    assert no_key_res.status_code == 503

    # Valid AI explanation response
    mock_json = json.dumps(
        {
            "explanation": "Your recorded footprint is driven primarily by electricity (7.16 kg CO2e).",
            "highlights": ["Electricity accounts for the largest share."],
            "suggestions": ["Shift laundry to off-peak hours."],
        }
    )
    with (
        patch(
            "app.services.analytics_service.is_groq_api_key_configured",
            return_value=True,
        ),
        patch(
            "app.services.analytics_service.call_groq_llm",
            AsyncMock(return_value=(mock_json, "openai/gpt-oss-120b")),
        ),
    ):
        ok_res = client.post(
            "/api/analytics/ai-insights", headers=headers, json={"range": "7d"}
        )
    assert ok_res.status_code == 200
    data = ok_res.json()
    assert data["model"] == "openai/gpt-oss-120b"
    assert "electricity" in data["explanation"].lower()
    assert len(data["highlights"]) == 1
    assert len(data["suggestions"]) == 1


def test_analytics_returns_503_when_database_disconnected():
    app.dependency_overrides.clear()
    client = TestClient(app)
    assert client.get("/api/analytics").status_code == 503
