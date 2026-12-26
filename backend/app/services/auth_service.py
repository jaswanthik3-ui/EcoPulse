"""User registration, authentication, and lookup service."""

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from bson import ObjectId
from bson.errors import InvalidId
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import DuplicateKeyError

from app.core.database import USERS_COLLECTION_NAME
from app.core.security import hash_password, verify_password
from app.schemas.auth import UserRegisterRequest, UserResponse


def _serialize_user(doc: Dict[str, Any]) -> UserResponse:
    """Convert a MongoDB user document into a public UserResponse."""
    account_type = doc.get("account_type")
    if account_type not in ("organization", "household"):
        account_type = "household"
    return UserResponse(
        id=str(doc["_id"]),
        name=doc["name"],
        email=doc["email"],
        account_type=account_type,
        organization_id=doc.get("organization_id"),
        created_at=doc["created_at"],
    )


async def register_user(
    database: AsyncIOMotorDatabase,
    payload: UserRegisterRequest,
) -> UserResponse:
    """Create a new user account with a bcrypt-hashed password."""
    users = database[USERS_COLLECTION_NAME]
    normalized_email = payload.email.strip().lower()

    existing = await users.find_one({"email": normalized_email}, {"_id": 1})
    if existing is not None:
        raise ValueError("An account with this email already exists.")

    document: Dict[str, Any] = {
        "name": payload.name.strip(),
        "email": normalized_email,
        "password_hash": hash_password(payload.password),
        "account_type": payload.account_type,
        "organization_id": None,
        "created_at": datetime.now(timezone.utc),
    }

    try:
        result = await users.insert_one(document)
    except DuplicateKeyError as exc:
        raise ValueError("An account with this email already exists.") from exc

    document["_id"] = result.inserted_id
    return _serialize_user(document)


async def authenticate_user(
    database: AsyncIOMotorDatabase,
    email: str,
    password: str,
) -> Optional[UserResponse]:
    """Verify email and password, returning the user profile if valid."""
    users = database[USERS_COLLECTION_NAME]
    normalized_email = email.strip().lower()

    doc = await users.find_one({"email": normalized_email})
    if doc is None:
        return None

    password_hash = doc.get("password_hash")
    if not password_hash or not verify_password(password, password_hash):
        return None

    return _serialize_user(doc)


async def get_user_by_id(
    database: AsyncIOMotorDatabase,
    user_id: str,
) -> Optional[UserResponse]:
    """Look up a user by MongoDB ObjectId without returning password_hash."""
    try:
        object_id = ObjectId(user_id)
    except (InvalidId, TypeError):
        return None

    users = database[USERS_COLLECTION_NAME]
    doc = await users.find_one({"_id": object_id}, {"password_hash": 0})
    if doc is None:
        return None
    return _serialize_user(doc)
