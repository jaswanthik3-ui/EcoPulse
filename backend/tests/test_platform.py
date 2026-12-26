"""Tests for unified SaaS platform APIs (score, predictions, anomalies, datasets, notifications, achievements, knowledge, settings, CSV export)."""

from copy import deepcopy
from datetime import date, timedelta
from typing import Any, Dict, List

from bson import ObjectId
from fastapi.testclient import TestClient

from app.core.database import (
    ANOMALY_ACKS_COLLECTION_NAME,
    DATASET_IMPORTS_COLLECTION_NAME,
    GOALS_COLLECTION_NAME,
    NOTIFICATION_READS_COLLECTION_NAME,
    RECOMMENDATIONS_COLLECTION_NAME,
    REPORT_HISTORY_COLLECTION_NAME,
    USAGE_COLLECTION_NAME,
    USERS_COLLECTION_NAME,
)
from app.core.security import require_database
from app.main import app


class FakeRes:
    def __init__(self, inserted_id=None, deleted_count=0):
        self.inserted_id = inserted_id
        self.deleted_count = deleted_count


class FakeCursor:
    def __init__(self, docs):
        self._docs = list(docs)

    def sort(self, keys):
        for field, direction in reversed(keys):
            self._docs.sort(key=lambda d: d.get(field) or "", reverse=direction < 0)
        return self

    def limit(self, count):
        self._docs = self._docs[:count]
        return self

    async def to_list(self, length=None):
        return deepcopy(self._docs[:length] if length is not None else self._docs)


class FakeAggCursor:
    def __init__(self, results):
        self._results = results

    async def to_list(self, length=None):
        return deepcopy(self._results[:length] if length is not None else self._results)


def _match(doc: Dict[str, Any], query: Dict[str, Any]) -> bool:
    for k, cond in query.items():
        val = doc.get(k)
        if isinstance(cond, dict):
            if "$gte" in cond and val < cond["$gte"]:
                return False
            if "$lte" in cond and val > cond["$lte"]:
                return False
        elif val != cond:
            return False
    return True


class FakeCollection:
    def __init__(self):
        self.docs: List[Dict[str, Any]] = []

    async def insert_one(self, doc: Dict[str, Any]):
        copied = deepcopy(doc)
        copied["_id"] = ObjectId()
        self.docs.append(copied)
        return FakeRes(inserted_id=copied["_id"])

    async def insert_many(self, docs: List[Dict[str, Any]]):
        for d in docs:
            await self.insert_one(d)

    def find(self, query: Dict[str, Any], projection=None):
        matched = [d for d in self.docs if _match(d, query)]
        return FakeCursor(matched)

    async def find_one(self, query: Dict[str, Any], projection=None, sort=None):
        for d in self.docs:
            if _match(d, query):
                c = deepcopy(d)
                if projection:
                    for k, v in projection.items():
                        if v == 0:
                            c.pop(k, None)
                return c
        return None

    async def update_one(self, query: Dict[str, Any], update: Dict[str, Any], upsert=False):
        for d in self.docs:
            if _match(d, query):
                if "$set" in update:
                    d.update(deepcopy(update["$set"]))
                return FakeRes()
        if upsert:
            new_doc = deepcopy(query)
            if "$setOnInsert" in update:
                new_doc.update(deepcopy(update["$setOnInsert"]))
            if "$set" in update:
                new_doc.update(deepcopy(update["$set"]))
            await self.insert_one(new_doc)
        return FakeRes()

    async def count_documents(self, query: Dict[str, Any]) -> int:
        return sum(1 for d in self.docs if _match(d, query))

    def aggregate(self, pipeline):
        q = pipeline[0].get("$match", {})
        matched = [d for d in self.docs if _match(d, q)]
        if not matched:
            return FakeAggCursor([])
        return FakeAggCursor(
            [
                {
                    "_id": None,
                    "total_count": len(matched),
                    "total_electricity": sum(d.get("electricity", 0.0) for d in matched),
                    "total_water": sum(d.get("water", 0.0) for d in matched),
                    "total_fuel": sum(d.get("fuel", 0.0) for d in matched),
                    "total_emissions": sum((d.get("emissions") or {}).get("total_emissions", 0.0) for d in matched),
                }
            ]
        )


class FakeDB:
    def __init__(self):
        self.cols = {
            name: FakeCollection()
            for name in (
                USERS_COLLECTION_NAME,
                USAGE_COLLECTION_NAME,
                GOALS_COLLECTION_NAME,
                RECOMMENDATIONS_COLLECTION_NAME,
                DATASET_IMPORTS_COLLECTION_NAME,
                REPORT_HISTORY_COLLECTION_NAME,
                ANOMALY_ACKS_COLLECTION_NAME,
                NOTIFICATION_READS_COLLECTION_NAME,
            )
        }

    def __getitem__(self, name):
        return self.cols.setdefault(name, FakeCollection())


def _make_auth_client():
    db = FakeDB()
    app.dependency_overrides[require_database] = lambda: db
    client = TestClient(app)
    res = client.post(
        "/api/auth/register",
        json={"name": "Maya Eco", "email": "maya@example.com", "password": "StrongPassword123!"},
    )
    assert res.status_code == 201
    token = res.json()["access_token"]
    return client, {"Authorization": f"Bearer {token}"}


def teardown_function():
    app.dependency_overrides.clear()


def test_platform_endpoints_require_auth():
    db = FakeDB()
    app.dependency_overrides[require_database] = lambda: db
    client = TestClient(app)
    for ep in ("/api/score", "/api/predictions", "/api/anomalies", "/api/datasets", "/api/notifications", "/api/achievements", "/api/knowledge", "/api/settings/preferences", "/api/reports/history"):
        assert client.get(ep).status_code == 401


def test_dataset_import_predictions_anomalies_and_score():
    client, headers = _make_auth_client()
    today = date.today()

    # Insufficient data initially for predictions
    empty_pred = client.get("/api/predictions?horizon=7", headers=headers)
    assert empty_pred.status_code == 200
    assert empty_pred.json()["sufficient_data"] is False

    # Import CSV rows including one invalid row and one spike
    rows = [
        {"date": (today - timedelta(days=4)).isoformat(), "electricity": 10, "water": 100, "fuel": 1, "fuel_type": "petrol"},
        {"date": (today - timedelta(days=3)).isoformat(), "electricity": 11, "water": 105, "fuel": 1, "fuel_type": "petrol"},
        {"date": (today - timedelta(days=2)).isoformat(), "electricity": 10, "water": 100, "fuel": 1, "fuel_type": "petrol"},
        {"date": (today - timedelta(days=1)).isoformat(), "electricity": 35, "water": 110, "fuel": 1, "fuel_type": "petrol"},
        {"date": "bad-date", "electricity": 5, "water": 10, "fuel": 0, "fuel_type": "petrol"},
    ]
    imp = client.post(
        "/api/datasets/import",
        headers=headers,
        json={"dataset_name": "Dec Utility Test", "rows": rows},
    )
    assert imp.status_code == 201
    body = imp.json()
    assert body["valid_records"] == 4
    assert body["invalid_records"] == 1
    assert body["completeness_pct"] == 80.0
    assert body["analysis"] is not None
    assert body["analysis"]["total_emissions_kg"] > 0
    assert body["analysis"]["electricity_emissions_kg"] > 0
    assert body["analysis"]["classification_status"] == "INSUFFICIENT BENCHMARK DATA"
    assert len(body["analysis"]["top_5_highest_days"]) == 4

    # Duplicate import protection returns 409 Conflict
    dup = client.post(
        "/api/datasets/import",
        headers=headers,
        json={"dataset_name": "Dec Utility Dup", "rows": rows},
    )
    assert dup.status_code == 409

    # Individual analysis endpoint returns persisted report by dataset ID
    ds_id = body["id"]
    an_res = client.get(f"/api/datasets/{ds_id}/analysis", headers=headers)
    assert an_res.status_code == 200
    assert an_res.json()["analysis"]["total_emissions_kg"] == body["analysis"]["total_emissions_kg"]

    # Export Excel & PDF for this specific dataset
    xls = client.get(f"/api/datasets/{ds_id}/export-excel", headers=headers)
    pdf = client.get(f"/api/datasets/{ds_id}/export-pdf", headers=headers)
    assert xls.status_code == 200 and len(xls.content) > 2000
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")

    # Score computed from real records
    sc = client.get("/api/score", headers=headers)
    assert sc.status_code == 200
    assert 0 <= sc.json()["score"] <= 100

    # Predictions now have sufficient data
    pred = client.get("/api/predictions?horizon=7", headers=headers)
    assert pred.status_code == 200
    assert pred.json()["sufficient_data"] is True
    assert len(pred.json()["forecast"]) == 7

    # Anomaly detected for electricity spike
    anoms = client.get("/api/anomalies", headers=headers).json()["anomalies"]
    assert any(a["resource"] == "electricity" for a in anoms)
    aid = anoms[0]["id"]
    ack = client.post(f"/api/anomalies/{aid}/acknowledge", headers=headers)
    assert ack.status_code == 200

    # Achievements, Knowledge, Notifications, Preferences, CSV export
    assert client.get("/api/achievements", headers=headers).status_code == 200
    kn = client.get("/api/knowledge", headers=headers)
    assert kn.status_code == 200 and len(kn.json()["articles"]) >= 6
    assert client.get("/api/notifications", headers=headers).status_code == 200

    prefs = client.put(
        "/api/settings/preferences",
        headers=headers,
        json={"name": "Maya Green", "preferred_fuel_type": "diesel", "daily_carbon_target": 12.5},
    )
    assert prefs.status_code == 200 and prefs.json()["preferred_fuel_type"] == "diesel"

    csv_res = client.post("/api/reports/export-csv", headers=headers, json={"range": "30d"})
    assert csv_res.status_code == 200 and "text/csv" in csv_res.headers["content-type"]
    assert "electricity_kwh" in csv_res.text
