"""Unit tests for the PDF Sustainability Report Generator API."""

from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import re
from typing import Any, Dict, List

from bson import ObjectId
from fastapi.testclient import TestClient

from app.core.database import (
    GOALS_COLLECTION_NAME,
    RECOMMENDATIONS_COLLECTION_NAME,
    USAGE_COLLECTION_NAME,
    USERS_COLLECTION_NAME,
)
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
            RECOMMENDATIONS_COLLECTION_NAME: FakeCollection(),
            GOALS_COLLECTION_NAME: FakeCollection(),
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


def _count_pdf_pages(pdf_bytes: bytes) -> int:
    # Matches ReportLab page dictionary markers without matching /Type /Pages
    return len(re.findall(rb"/Type\s*/Page(?!s)\b", pdf_bytes))


def teardown_function():
    app.dependency_overrides.clear()


def test_reports_endpoint_requires_authentication():
    client, _ = _make_client()
    res = client.post("/api/reports/generate", json={"range": "30d"})
    assert res.status_code == 401


def test_generate_full_pdf_report_with_optional_sections():
    client, fake_db = _make_client()
    alice, alice_headers = _register_and_headers(
        client, "Alice & Co <Test>", "alice@example.com"
    )

    today = date.today()
    # Seed two usage records + prior period record
    client.post(
        "/api/usage",
        headers=alice_headers,
        json={
            "electricity": 15,
            "water": 120,
            "fuel": 2,
            "fuel_type": "petrol",
            "date": (today - timedelta(days=10)).isoformat(),
        },
    )
    client.post(
        "/api/usage",
        headers=alice_headers,
        json={
            "electricity": 12,
            "water": 100,
            "fuel": 1.5,
            "fuel_type": "petrol",
            "date": (today - timedelta(days=2)).isoformat(),
        },
    )
    client.post(
        "/api/usage",
        headers=alice_headers,
        json={
            "electricity": 18,
            "water": 140,
            "fuel": 2.5,
            "fuel_type": "diesel",
            "date": today.isoformat(),
        },
    )

    # Seed AI recommendations snapshot
    fake_db[RECOMMENDATIONS_COLLECTION_NAME].docs.append(
        {
            "_id": ObjectId(),
            "user_id": alice["id"],
            "model": "openai/gpt-oss-120b",
            "summary": "Electricity & fuel drive your recorded emissions.",
            "top_actions": [
                {
                    "title": "Shift AC & lighting",
                    "description": "Raise thermostat by 1-2 C.",
                    "category": "electricity",
                    "priority": "High",
                    "expected_benefit": "Estimated lower kWh demand.",
                    "action_steps": ["Use LEDs", "Raise setpoint"],
                }
            ],
            "recommendations": [
                {
                    "title": "Shift AC & lighting",
                    "description": "Raise thermostat by 1-2 C.",
                    "category": "electricity",
                    "priority": "High",
                    "expected_benefit": "Estimated lower kWh demand.",
                    "action_steps": ["Use LEDs", "Raise setpoint"],
                },
                {
                    "title": "Cut water waste",
                    "description": "Inspect dripping taps.",
                    "category": "water",
                    "priority": "Medium",
                    "expected_benefit": "Potential water savings.",
                    "action_steps": ["Check washers"],
                },
            ],
            "analysis": {"record_count": 2},
            "created_at": datetime.now(timezone.utc),
        }
    )

    # Seed a goal (with XML-special chars to ensure safe escaping)
    client.post(
        "/api/goals",
        headers=alice_headers,
        json={
            "title": "Cut power <10% & save",
            "description": "Daily efficiency target.",
            "category": "electricity_reduction",
            "target_value": 5,
            "unit": "kWh/day",
            "start_date": today.isoformat(),
            "deadline": (today + timedelta(days=30)).isoformat(),
            "current_progress": 2,
        },
    )

    # Full report with charts, recs, and goals -> 8 pages
    full_res = client.post(
        "/api/reports/generate",
        headers=alice_headers,
        json={
            "range": "7d",
            "title": "Semester & Q4 <Eco> Report",
            "description": "Academic project submission & verification.",
            "include_recommendations": True,
            "include_goals": True,
            "include_charts": True,
        },
    )
    assert full_res.status_code == 200
    assert full_res.headers["content-type"] == "application/pdf"
    assert "attachment; filename=" in full_res.headers["content-disposition"]
    assert full_res.headers["x-report-filename"].endswith(".pdf")

    pdf_bytes = full_res.content
    assert pdf_bytes.startswith(b"%PDF-")
    assert b"%%EOF" in pdf_bytes[-128:]
    full_pages = _count_pdf_pages(pdf_bytes)
    assert full_pages == 8

    # Report without optional recs/goals/charts -> fewer pages (no blank optional pages)
    minimal_res = client.post(
        "/api/reports/generate",
        headers=alice_headers,
        json={
            "range": "7d",
            "title": "Minimal Report",
            "include_recommendations": False,
            "include_goals": False,
            "include_charts": False,
        },
    )
    assert minimal_res.status_code == 200
    minimal_bytes = minimal_res.content
    assert minimal_bytes.startswith(b"%PDF-")
    assert _count_pdf_pages(minimal_bytes) == 6
    assert len(minimal_bytes) < len(pdf_bytes)


def test_generate_pdf_for_empty_records_and_user_isolation():
    client, _ = _make_client()
    _, alice_headers = _register_and_headers(client, "Alice", "alice@example.com")
    _, bob_headers = _register_and_headers(client, "Bob", "bob@example.com")

    today = date.today().isoformat()
    client.post(
        "/api/usage",
        headers=alice_headers,
        json={
            "electricity": 25,
            "water": 200,
            "fuel": 4,
            "fuel_type": "petrol",
            "date": today,
        },
    )

    # Bob has NO usage, NO recs, NO goals -> compact 4-page PDF (Cover, Exec Summary, Carbon Breakdown, Action Plan)
    bob_res = client.post(
        "/api/reports/generate",
        headers=bob_headers,
        json={
            "range": "30d",
            "include_recommendations": True,
            "include_goals": True,
            "include_charts": True,
        },
    )
    assert bob_res.status_code == 200
    assert bob_res.headers["content-type"] == "application/pdf"
    bob_bytes = bob_res.content
    assert bob_bytes.startswith(b"%PDF-")
    assert _count_pdf_pages(bob_bytes) == 4


def test_generate_pdf_invalid_date_ranges():
    client, _ = _make_client()
    _, headers = _register_and_headers(client, "Alice", "alice@example.com")

    bad_order = client.post(
        "/api/reports/generate",
        headers=headers,
        json={
            "range": "custom",
            "start_date": "2026-12-24",
            "end_date": "2026-12-10",
        },
    )
    assert bad_order.status_code == 400

    missing_end = client.post(
        "/api/reports/generate",
        headers=headers,
        json={"range": "custom", "start_date": "2026-12-10"},
    )
    assert missing_end.status_code == 400


def test_reports_return_503_when_database_disconnected():
    app.dependency_overrides.clear()
    client = TestClient(app)
    assert client.post("/api/reports/generate", json={"range": "30d"}).status_code == 503
