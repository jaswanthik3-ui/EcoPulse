"""Pydantic schemas for user authentication."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

AccountType = Literal["organization", "household"]


class UserRegisterRequest(BaseModel):
    """Request payload for registering a new user account."""

    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    account_type: AccountType = "household"

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Name cannot be blank.")
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("password")
    @classmethod
    def check_password_bytes(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must not exceed 72 bytes.")
        return value


class UserAccountTypeUpdateRequest(BaseModel):
    """Update the authenticated user's account type (organization or household)."""

    account_type: AccountType


class UserLoginRequest(BaseModel):
    """Request payload for logging in with email and password."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=72)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class UserResponse(BaseModel):
    """Public user profile returned by APIs (never includes password hash)."""

    id: str
    name: str
    email: EmailStr
    account_type: AccountType = "household"
    organization_id: Optional[str] = None
    created_at: datetime


class TokenResponse(BaseModel):
    """JWT access token response paired with the authenticated user profile."""

    access_token: str
    token_type: str = "bearer"
    user: UserResponse
