"""Unit tests for sustainability goals and progress tracking APIs."""

from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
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


class FakeDeleteResult:
    def __init__(self, deleted_count: int):
        self.deleted_count = deleted_count


class FakeUpdateResult:
    def __init__(self, matched_count: int, modified_count: int):
        self.matched_count = matched_count
        self.modified_count = modified_count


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

    async def update_one(self, query: Dict[str, Any], update: Dict[str, Any]) -> FakeUpdateResult:
        for doc in self.docs:
            if _matches_query(doc, query):
                if "$set" in update:
                    doc.update(deepcopy(update["$set"]))
                return FakeUpdateResult(1, 1)
        return FakeUpdateResult(0, 0)

    async def delete_one(self, query: Dict[str, Any]) -> FakeDeleteResult:
        for index, doc in enumerate(self.docs):
            if _matches_query(doc, query):
                del self.docs[index]
                return FakeDeleteResult(1)
        return FakeDeleteResult(0)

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


def teardown_function():
    app.dependency_overrides.clear()


def test_goals_endpoints_require_authentication():
    client, _ = _make_client()
    fake_id = str(ObjectId())
    today = date.today().isoformat()
    later = (date.today() + timedelta(days=14)).isoformat()

    assert (
        client.post(
            "/api/goals",
            json={
                "title": "Save power",
                "category": "electricity_reduction",
                "target_value": 5,
                "unit": "kWh/day",
                "start_date": today,
                "deadline": later,
            },
        ).status_code
        == 401
    )
    assert client.get("/api/goals").status_code == 401
    assert client.get(f"/api/goals/{fake_id}").status_code == 401
    assert (
        client.put(f"/api/goals/{fake_id}", json={"title": "Updated"}).status_code == 401
    )
    assert client.delete(f"/api/goals/{fake_id}").status_code == 401
    assert (
        client.patch(
            f"/api/goals/{fake_id}/progress", json={"current_progress": 2}
        ).status_code
        == 401
    )


def test_goal_crud_progress_auto_completion_and_overdue_status():
    client, _ = _make_client()
    alice, alice_headers = _register_and_headers(client, "Alice", "alice@example.com")

    today = date.today()
    start_str = today.isoformat()
    future_str = (today + timedelta(days=30)).isoformat()
    past_start = (today - timedelta(days=20)).isoformat()
    past_deadline = (today - timedelta(days=2)).isoformat()

    # Create active goal
    create_res = client.post(
        "/api/goals",
        headers=alice_headers,
        json={
            "title": "Reduce electricity usage",
            "description": "Lower AC setpoint and switch to LEDs.",
            "category": "electricity_reduction",
            "target_value": 10,
            "unit": "kWh/day",
            "start_date": start_str,
            "deadline": future_str,
            "current_progress": 2.5,
            "source_recommendation_title": "Switch to LEDs",
        },
    )
    assert create_res.status_code == 201
    goal = create_res.json()
    assert goal["user_id"] == alice["id"]
    assert goal["status"] == "Active"
    assert goal["completion_percentage"] == 25.0
    assert goal["remaining_value"] == 7.5
    assert goal["source_recommendation_title"] == "Switch to LEDs"

    goal_id = goal["id"]

    # Retrieve single goal
    get_res = client.get(f"/api/goals/{goal_id}", headers=alice_headers)
    assert get_res.status_code == 200
    assert get_res.json()["title"] == "Reduce electricity usage"

    # Update progress partially
    prog_res = client.patch(
        f"/api/goals/{goal_id}/progress",
        headers=alice_headers,
        json={"current_progress": 6},
    )
    assert prog_res.status_code == 200
    assert prog_res.json()["completion_percentage"] == 60.0
    assert prog_res.json()["remaining_value"] == 4.0
    assert prog_res.json()["status"] == "Active"

    # Update progress to meet/exceed target -> Completed automatically
    complete_res = client.patch(
        f"/api/goals/{goal_id}/progress",
        headers=alice_headers,
        json={"current_progress": 12},
    )
    assert complete_res.status_code == 200
    assert complete_res.json()["completion_percentage"] == 100.0
    assert complete_res.json()["remaining_value"] == 0.0
    assert complete_res.json()["status"] == "Completed"
    assert complete_res.json()["completed_at"] is not None

    # Edit goal details and raise target so it becomes Active again
    edit_res = client.put(
        f"/api/goals/{goal_id}",
        headers=alice_headers,
        json={
            "title": "Reduce home electricity usage",
            "target_value": 20,
        },
    )
    assert edit_res.status_code == 200
    edited = edit_res.json()
    assert edited["title"] == "Reduce home electricity usage"
    assert edited["completion_percentage"] == 60.0
    assert edited["remaining_value"] == 8.0
    assert edited["status"] == "Active"
    assert edited["completed_at"] is None

    # Create overdue goal
    overdue_res = client.post(
        "/api/goals",
        headers=alice_headers,
        json={
            "title": "Conserve daily water",
            "category": "water_conservation",
            "target_value": 50,
            "unit": "Litres/day",
            "start_date": past_start,
            "deadline": past_deadline,
            "current_progress": 10,
        },
    )
    assert overdue_res.status_code == 201
    assert overdue_res.json()["status"] == "Overdue"
    assert overdue_res.json()["completion_percentage"] == 20.0

    # List goals + verify summary + filtering
    list_res = client.get("/api/goals", headers=alice_headers)
    assert list_res.status_code == 200
    payload = list_res.json()
    assert payload["summary"] == {
        "total_goals": 2,
        "active_goals": 1,
        "completed_goals": 0,
        "overdue_goals": 1,
        "overall_completion_percentage": 40.0,
    }

    filtered_cat = client.get(
        "/api/goals",
        headers=alice_headers,
        params={"category": "water_conservation"},
    )
    assert filtered_cat.status_code == 200
    assert len(filtered_cat.json()["goals"]) == 1
    assert filtered_cat.json()["goals"][0]["title"] == "Conserve daily water"

    filtered_status = client.get(
        "/api/goals", headers=alice_headers, params={"status": "Overdue"}
    )
    assert filtered_status.status_code == 200
    assert len(filtered_status.json()["goals"]) == 1

    # Delete goal
    del_res = client.delete(f"/api/goals/{goal_id}", headers=alice_headers)
    assert del_res.status_code == 200
    assert del_res.json()["status"] == "deleted"
    assert client.get(f"/api/goals/{goal_id}", headers=alice_headers).status_code == 404


def test_goals_strict_user_isolation():
    client, _ = _make_client()
    _, alice_headers = _register_and_headers(client, "Alice", "alice@example.com")
    _, bob_headers = _register_and_headers(client, "Bob", "bob@example.com")

    today = date.today().isoformat()
    later = (date.today() + timedelta(days=10)).isoformat()

    created = client.post(
        "/api/goals",
        headers=alice_headers,
        json={
            "title": "Alice private goal",
            "category": "fuel_reduction",
            "target_value": 5,
            "unit": "Litres/day",
            "start_date": today,
            "deadline": later,
        },
    ).json()
    goal_id = created["id"]

    # Bob cannot list, read, update, patch progress, or delete Alice's goal
    assert client.get("/api/goals", headers=bob_headers).json()["goals"] == []
    assert client.get(f"/api/goals/{goal_id}", headers=bob_headers).status_code == 404
    assert (
        client.put(
            f"/api/goals/{goal_id}",
            headers=bob_headers,
            json={"title": "Hijacked"},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/goals/{goal_id}/progress",
            headers=bob_headers,
            json={"current_progress": 5},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/goals/{goal_id}", headers=bob_headers).status_code == 404

    # Alice's goal remains untouched
    alice_check = client.get(f"/api/goals/{goal_id}", headers=alice_headers).json()
    assert alice_check["title"] == "Alice private goal"
    assert alice_check["current_progress"] == 0.0


def test_goals_include_real_usage_suggestions_and_related_recommendations():
    client, fake_db = _make_client()
    alice, alice_headers = _register_and_headers(client, "Alice", "alice@example.com")

    # Seed actual usage records for Alice
    client.post(
        "/api/usage",
        headers=alice_headers,
        json={"electricity": 20, "water": 100, "fuel": 2, "fuel_type": "petrol"},
    )
    client.post(
        "/api/usage",
        headers=alice_headers,
        json={"electricity": 10, "water": 100, "fuel": 4, "fuel_type": "petrol"},
    )

    # Seed an AI recommendation snapshot for Alice
    fake_db[RECOMMENDATIONS_COLLECTION_NAME].docs.append(
        {
            "_id": ObjectId(),
            "user_id": alice["id"],
            "model": "openai/gpt-oss-120b",
            "summary": "Electricity is your top source.",
            "top_actions": [],
            "recommendations": [
                {
                    "title": "Shift laundry off-peak",
                    "description": "Reduce peak power demand.",
                    "category": "electricity",
                    "priority": "High",
                    "expected_benefit": "Estimated lower kWh usage.",
                    "action_steps": ["Run cold wash cycles."],
                },
                {
                    "title": "Fix slow leaks",
                    "description": "Check bathroom taps.",
                    "category": "water",
                    "priority": "Medium",
                    "expected_benefit": "Potential water savings.",
                    "action_steps": ["Inspect washers."],
                },
            ],
            "analysis": {"record_count": 2},
            "created_at": datetime.now(timezone.utc),
        }
    )

    today = date.today().isoformat()
    later = (date.today() + timedelta(days=15)).isoformat()
    goal_res = client.post(
        "/api/goals",
        headers=alice_headers,
        json={
            "title": "Lower electricity consumption",
            "category": "electricity_reduction",
            "target_value": 2.25,
            "unit": "kWh/day",
            "start_date": today,
            "deadline": later,
        },
    )
    assert goal_res.status_code == 201
    goal = goal_res.json()

    # Related recommendation matches electricity category
    assert len(goal["related_recommendations"]) == 1
    assert goal["related_recommendations"][0]["title"] == "Shift laundry off-peak"

    # Suggested target derived from Alice's real average (15 kWh/day * 15% = 2.25)
    assert goal["suggested_target"] is not None
    assert goal["suggested_target"]["suggested_target"] == 2.25
    assert goal["suggested_target"]["unit"] == "kWh/day"

    list_res = client.get("/api/goals", headers=alice_headers)
    assert list_res.status_code == 200
    suggestion_categories = {
        s["category"] for s in list_res.json()["target_suggestions"]
    }
    assert suggestion_categories == {
        "electricity_reduction",
        "water_conservation",
        "fuel_reduction",
        "carbon_reduction",
    }


def test_goals_validation_errors():
    client, _ = _make_client()
    _, headers = _register_and_headers(client, "Alice", "alice@example.com")
    today = date.today()
    later = today + timedelta(days=10)

    # Deadline before start_date
    assert (
        client.post(
            "/api/goals",
            headers=headers,
            json={
                "title": "Bad dates",
                "category": "waste_reduction",
                "target_value": 5,
                "unit": "kg/week",
                "start_date": later.isoformat(),
                "deadline": today.isoformat(),
            },
        ).status_code
        == 422
    )
    # Zero or negative target
    assert (
        client.post(
            "/api/goals",
            headers=headers,
            json={
                "title": "Bad target",
                "category": "waste_reduction",
                "target_value": 0,
                "unit": "kg/week",
                "start_date": today.isoformat(),
                "deadline": later.isoformat(),
            },
        ).status_code
        == 422
    )
    # Invalid category
    assert (
        client.post(
            "/api/goals",
            headers=headers,
            json={
                "title": "Bad category",
                "category": "invalid_cat",
                "target_value": 5,
                "unit": "units",
                "start_date": today.isoformat(),
                "deadline": later.isoformat(),
            },
        ).status_code
        == 422
    )
    # Negative progress patch
    assert (
        client.patch(
            f"/api/goals/{ObjectId()}/progress",
            headers=headers,
            json={"current_progress": -1},
        ).status_code
        == 422
    )
    # Invalid goal ID format
    assert client.get("/api/goals/not-an-object-id", headers=headers).status_code == 400


def test_goals_return_503_when_database_disconnected():
    app.dependency_overrides.clear()
    client = TestClient(app)
    assert client.get("/api/goals").status_code == 503
