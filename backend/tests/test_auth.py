"""Unit tests for user registration, login, bcrypt hashing, and JWT auth."""

from copy import deepcopy
from datetime import timedelta
from typing import Any, Dict, List

from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo.errors import DuplicateKeyError

from app.core.database import USERS_COLLECTION_NAME
from app.core.security import create_access_token, require_database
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


class FakeUsersCollection:
    def __init__(self):
        self.docs: List[Dict[str, Any]] = []

    async def insert_one(self, document: Dict[str, Any]) -> FakeInsertResult:
        if any(doc.get("email") == document.get("email") for doc in self.docs):
            raise DuplicateKeyError("Duplicate email")
        doc = deepcopy(document)
        doc["_id"] = ObjectId()
        self.docs.append(doc)
        return FakeInsertResult(doc["_id"])

    async def find_one(self, query: Dict[str, Any], projection=None):
        for doc in self.docs:
            if all(doc.get(k) == v for k, v in query.items()):
                return _apply_projection(doc, projection)
        return None


class FakeAuthDatabase:
    def __init__(self):
        self.collections = {USERS_COLLECTION_NAME: FakeUsersCollection()}

    def __getitem__(self, name: str):
        return self.collections.setdefault(name, FakeUsersCollection())


def _make_client():
    fake_db = FakeAuthDatabase()
    app.dependency_overrides[require_database] = lambda: fake_db
    return TestClient(app), fake_db


def teardown_function():
    app.dependency_overrides.clear()


def test_register_hashes_password_and_returns_jwt():
    client, db = _make_client()

    response = client.post(
        "/api/auth/register",
        json={
            "name": "Alice Green",
            "email": "Alice@Example.com",
            "password": "StrongPassword123!",
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["token_type"] == "bearer"
    assert data["access_token"]
    assert data["user"]["name"] == "Alice Green"
    assert data["user"]["email"] == "alice@example.com"
    assert "password" not in data["user"]
    assert "password_hash" not in data["user"]

    stored = db[USERS_COLLECTION_NAME].docs[0]
    assert stored["password_hash"] != "StrongPassword123!"
    assert stored["password_hash"].startswith("$2")


def test_register_duplicate_email_returns_409():
    client, _ = _make_client()
    payload = {
        "name": "Alice",
        "email": "alice@example.com",
        "password": "StrongPassword123!",
    }
    assert client.post("/api/auth/register", json=payload).status_code == 201
    dup = client.post("/api/auth/register", json=payload)
    assert dup.status_code == 409


def test_login_and_me_endpoint():
    client, _ = _make_client()
    reg = client.post(
        "/api/auth/register",
        json={
            "name": "Bob Eco",
            "email": "bob@example.com",
            "password": "MySecretPassword1!",
        },
    )
    user_id = reg.json()["user"]["id"]

    # Wrong password rejected
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "bob@example.com", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    # Valid login succeeds
    ok_login = client.post(
        "/api/auth/login",
        json={"email": "bob@example.com", "password": "MySecretPassword1!"},
    )
    assert ok_login.status_code == 200
    token = ok_login.json()["access_token"]

    # /auth/me requires valid bearer token
    assert client.get("/api/auth/me").status_code == 401
    assert (
        client.get(
            "/api/auth/me",
            headers={"Authorization": "Bearer invalid.token.value"},
        ).status_code
        == 401
    )

    # Expired token rejected
    expired = create_access_token(
        subject=user_id,
        email="bob@example.com",
        expires_delta=timedelta(seconds=-5),
    )
    assert (
        client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {expired}"},
        ).status_code
        == 401
    )

    # Valid token returns user profile without password hash
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["id"] == user_id
    assert me.json()["email"] == "bob@example.com"
    assert "password_hash" not in me.json()


def test_register_validation_errors():
    client, _ = _make_client()

    # Short password
    assert (
        client.post(
            "/api/auth/register",
            json={"name": "A", "email": "a@example.com", "password": "short"},
        ).status_code
        == 422
    )
    # Invalid email
    assert (
        client.post(
            "/api/auth/register",
            json={
                "name": "A",
                "email": "not-an-email",
                "password": "ValidPassword123!",
            },
        ).status_code
        == 422
    )
    # Blank name
    assert (
        client.post(
            "/api/auth/register",
            json={
                "name": "   ",
                "email": "a@example.com",
                "password": "ValidPassword123!",
            },
        ).status_code
        == 422
    )
