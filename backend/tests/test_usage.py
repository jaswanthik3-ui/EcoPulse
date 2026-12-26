"""Unit tests for authenticated daily usage tracking and history APIs."""

from copy import deepcopy
from typing import Any, Dict, List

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


class FakeAggregateCursor:
    def __init__(self, results: List[Dict[str, Any]]):
        self._results = results

    async def to_list(self, length: int = None):
        if length is None:
            return deepcopy(self._results)
        return deepcopy(self._results[:length])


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

    async def update_one(self, query: Dict[str, Any], update: Dict[str, Any]):
        for doc in self.docs:
            if _matches_query(doc, query):
                if "$set" in update:
                    doc.update(deepcopy(update["$set"]))
                return type("UpdateRes", (), {"matched_count": 1, "modified_count": 1})()
        return type("UpdateRes", (), {"matched_count": 0, "modified_count": 0})()

    async def delete_one(self, query: Dict[str, Any]):
        for idx, doc in enumerate(self.docs):
            if _matches_query(doc, query):
                del self.docs[idx]
                return type("DeleteRes", (), {"deleted_count": 1})()
        return type("DeleteRes", (), {"deleted_count": 0})()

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
            "total_plastic_kg": sum(doc.get("plastic_kg", 0.0) for doc in matched),
            "total_food_waste_kg": sum(doc.get("food_waste_kg", 0.0) for doc in matched),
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


def test_usage_endpoints_require_authentication():
    client, _ = _make_client()

    assert client.get("/api/usage").status_code == 401
    assert (
        client.post(
            "/api/usage",
            json={"electricity": 10, "water": 100, "fuel": 2, "fuel_type": "petrol"},
        ).status_code
        == 401
    )
    assert client.get(f"/api/usage/{ObjectId()}").status_code == 401


def test_create_and_retrieve_usage_record_scoped_to_user():
    client, _ = _make_client()
    alice, alice_headers = _register_and_headers(client, "Alice", "alice@example.com")
    _, bob_headers = _register_and_headers(client, "Bob", "bob@example.com")

    create_response = client.post(
        "/api/usage",
        headers=alice_headers,
        json={
            "electricity": 10,
            "water": 100,
            "fuel": 2,
            "fuel_type": "petrol",
            "date": "2026-12-20",
        },
    )
    assert create_response.status_code == 201
    created = create_response.json()
    assert created["id"]
    assert created["user_id"] == alice["id"]
    assert created["date"] == "2026-12-20"
    assert created["fuel_type"] == "petrol"
    assert created["emissions"] == {
        "electricity_emissions": 7.16,
        "water_emissions": 0.03,
        "fuel_emissions": 4.62,
        "total_emissions": 11.81,
        "unit": "kg CO2e",
    }

    # Owner can retrieve
    get_one = client.get(f"/api/usage/{created['id']}", headers=alice_headers)
    assert get_one.status_code == 200
    assert get_one.json()["id"] == created["id"]

    # Another user cannot retrieve Alice's record
    bob_get = client.get(f"/api/usage/{created['id']}", headers=bob_headers)
    assert bob_get.status_code == 404


def test_list_usage_history_isolates_users_and_filters_dates():
    client, _ = _make_client()
    _, alice_headers = _register_and_headers(client, "Alice", "alice@example.com")
    _, bob_headers = _register_and_headers(client, "Bob", "bob@example.com")

    client.post(
        "/api/usage",
        headers=alice_headers,
        json={
            "electricity": 10,
            "water": 100,
            "fuel": 2,
            "fuel_type": "petrol",
            "date": "2026-12-18",
        },
    )
    client.post(
        "/api/usage",
        headers=alice_headers,
        json={
            "electricity": 5,
            "water": 50,
            "fuel": 1,
            "fuel_type": "diesel",
            "date": "2026-12-21",
        },
    )
    # Bob's record must not appear in Alice's history or totals
    client.post(
        "/api/usage",
        headers=bob_headers,
        json={
            "electricity": 99,
            "water": 0,
            "fuel": 0,
            "fuel_type": "petrol",
            "date": "2026-12-21",
        },
    )

    response = client.get("/api/usage", headers=alice_headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload["total_count"] == 2
    assert [r["date"] for r in payload["records"]] == ["2026-12-21", "2026-12-18"]
    assert payload["summary"] == {
        "total_electricity": 15.0,
        "total_water": 150.0,
        "total_fuel": 3.0,
        "total_plastic_kg": 0.0,
        "total_food_waste_kg": 0.0,
        "total_emissions": 18.085,
        "unit": "kg CO2e",
    }

    filtered = client.get(
        "/api/usage",
        headers=alice_headers,
        params={"start_date": "2026-12-20", "end_date": "2026-12-22"},
    )
    assert filtered.status_code == 200
    assert filtered.json()["total_count"] == 1
    assert filtered.json()["records"][0]["date"] == "2026-12-21"


def test_usage_validation_and_error_handling():
    client, _ = _make_client()
    _, alice_headers = _register_and_headers(client, "Alice", "alice@example.com")

    assert (
        client.post(
            "/api/usage",
            headers=alice_headers,
            json={"electricity": -1, "water": 10, "fuel": 0, "fuel_type": "petrol"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/usage",
            headers=alice_headers,
            json={"electricity": 10, "water": 10, "fuel": 1, "fuel_type": "coal"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/usage",
            headers=alice_headers,
            json={
                "electricity": 10,
                "water": 10,
                "fuel": 1,
                "date": "not-a-date",
            },
        ).status_code
        == 422
    )
    assert client.get("/api/usage/not-an-id", headers=alice_headers).status_code == 400
    assert client.get(f"/api/usage/{ObjectId()}", headers=alice_headers).status_code == 404
    assert (
        client.get(
            "/api/usage",
            headers=alice_headers,
            params={"start_date": "2026-12-22", "end_date": "2026-12-18"},
        ).status_code
        == 400
    )


def test_usage_returns_503_when_database_disconnected():
    app.dependency_overrides.clear()
    client = TestClient(app)
    response = client.get("/api/usage")
    assert response.status_code == 503


def test_usage_update_delete_plastic_food_waste_and_isolation():
    client, _ = _make_client()
    _, alice_headers = _register_and_headers(client, "Alice", "alice@example.com")
    _, bob_headers = _register_and_headers(client, "Bob", "bob@example.com")

    created = client.post(
        "/api/usage",
        headers=alice_headers,
        json={
            "electricity": 10,
            "water": 100,
            "fuel": 1,
            "fuel_type": "petrol",
            "plastic_kg": 0.25,
            "food_waste_kg": 0.4,
            "notes": "Carried cloth bag",
            "date": "2026-12-23",
        },
    )
    assert created.status_code == 201
    rec = created.json()
    assert rec["plastic_kg"] == 0.25
    assert rec["food_waste_kg"] == 0.4
    assert rec["notes"] == "Carried cloth bag"

    rid = rec["id"]

    # Bob cannot update or delete Alice's record
    assert (
        client.put(f"/api/usage/{rid}", headers=bob_headers, json={"electricity": 99}).status_code
        == 404
    )
    assert client.delete(f"/api/usage/{rid}", headers=bob_headers).status_code == 404

    # Alice updates her record -> emissions recalculate deterministically
    upd = client.put(
        f"/api/usage/{rid}",
        headers=alice_headers,
        json={"electricity": 20, "plastic_kg": 0.1},
    )
    assert upd.status_code == 200
    assert upd.json()["electricity"] == 20.0
    assert upd.json()["plastic_kg"] == 0.1
    assert upd.json()["emissions"]["electricity_emissions"] == 14.32

    # Alice deletes her record
    dele = client.delete(f"/api/usage/{rid}", headers=alice_headers)
    assert dele.status_code == 200
    assert dele.json()["status"] == "deleted"
    assert client.get(f"/api/usage/{rid}", headers=alice_headers).status_code == 404
