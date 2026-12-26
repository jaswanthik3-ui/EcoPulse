"""API routes for user registration, login, and profile retrieval."""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import PyMongoError

from bson import ObjectId

from app.core.database import USERS_COLLECTION_NAME
from app.core.security import (
    create_access_token,
    get_current_user,
    require_database,
)
from app.schemas.auth import (
    TokenResponse,
    UserAccountTypeUpdateRequest,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.services.auth_service import authenticate_user, get_user_by_id, register_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    payload: UserRegisterRequest,
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> TokenResponse:
    """Register a new user account and return a JWT access token."""
    try:
        user = await register_user(database=database, payload=payload)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error))
    except PyMongoError as error:
        logger.error("Failed to register user: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to register user due to a database error.",
        )

    access_token = create_access_token(subject=user.id, email=user.email)
    return TokenResponse(access_token=access_token, user=user)


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: UserLoginRequest,
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> TokenResponse:
    """Authenticate an existing user and return a JWT access token."""
    try:
        user = await authenticate_user(
            database=database,
            email=payload.email,
            password=payload.password,
        )
    except PyMongoError as error:
        logger.error("Failed to authenticate user: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to authenticate user due to a database error.",
        )

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = create_access_token(subject=user.id, email=user.email)
    return TokenResponse(access_token=access_token, user=user)


@router.get("/me", response_model=UserResponse)
async def read_current_user(
    current_user: UserResponse = Depends(get_current_user),
) -> UserResponse:
    """Return the authenticated user's profile."""
    return current_user


@router.put("/account-type", response_model=UserResponse)
async def update_account_type(
    payload: UserAccountTypeUpdateRequest,
    current_user: UserResponse = Depends(get_current_user),
    database: AsyncIOMotorDatabase = Depends(require_database),
) -> UserResponse:
    """Allow an authenticated user to set their account type (organization or household)."""
    try:
        oid = ObjectId(current_user.id)
        await database[USERS_COLLECTION_NAME].update_one(
            {"_id": oid},
            {"$set": {"account_type": payload.account_type}},
        )
        updated = await get_user_by_id(database, current_user.id)
    except PyMongoError as error:
        logger.error("Failed to update account type: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to update account type due to a database error.",
        )
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return updated
