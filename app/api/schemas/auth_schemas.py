from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.domain.access import ASSIGNABLE_PERMISSIONS


def _validate_permissions(permissions: list[str] | None) -> list[str] | None:
    if permissions is None:
        return None
    unknown = set(permissions) - ASSIGNABLE_PERMISSIONS
    if unknown:
        raise ValueError(f"Permissions are not assignable: {', '.join(sorted(unknown))}")
    return sorted(set(permissions))


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=8, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user_id: UUID


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=8, max_length=128)
    real_name: str = Field(min_length=1, max_length=50)
    role: str = Field(pattern="^(doc|nurse)$")
    permissions: list[str] | None = None

    _permissions_are_assignable = field_validator("permissions")(_validate_permissions)


class UserResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    username: str
    real_name: str
    role: str
    is_active: bool
    permissions: list[str] = Field(default_factory=list)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class UserStatusRequest(BaseModel):
    is_active: bool


class UserPermissionsUpdateRequest(BaseModel):
    permissions: list[str]

    _permissions_are_assignable = field_validator("permissions")(_validate_permissions)


class PermissionCatalogResponse(BaseModel):
    permissions: list[str]
    role_defaults: dict[str, list[str]]


class UserPreferencesResponse(BaseModel):
    model_config = {"from_attributes": True}

    language: str
    theme: str
    table_density: str
    page_size: int


class UserPreferencesUpdateRequest(BaseModel):
    language: str | None = Field(default=None, pattern="^(zh-CN|en-US|ja-JP)$")
    theme: str | None = Field(default=None, pattern="^(light|dark)$")
    table_density: str | None = Field(default=None, pattern="^(small|middle|large)$")
    page_size: int | None = Field(default=None, ge=10, le=100)
