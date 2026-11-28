from __future__ import annotations

from typing import Literal

import re
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .products import ALLOWED_PRODUCTS


SUPPORTED_SCHEMA = 1
SUPPORTED_POLICY_VERSIONS = frozenset({1, 2})

SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)


class StrictPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HeartbeatPayload(StrictPayload):
    schema: int = Field(ge=1)
    telemetry_policy_version: int = Field(ge=1)
    installation_id: uuid.UUID
    product: str
    version: str

    @field_validator("schema")
    @classmethod
    def validate_schema(cls, value: int) -> int:
        if value != SUPPORTED_SCHEMA:
            raise ValueError("unsupported schema")
        return value

    @field_validator("telemetry_policy_version")
    @classmethod
    def validate_policy(cls, value: int) -> int:
        if value not in SUPPORTED_POLICY_VERSIONS:
            raise ValueError("unsupported telemetry policy version")
        return value

    @field_validator("installation_id")
    @classmethod
    def validate_uuid4(cls, value: uuid.UUID) -> uuid.UUID:
        if value.version != 4:
            raise ValueError("installation_id must be UUIDv4")
        return value

    @field_validator("product")
    @classmethod
    def validate_product(cls, value: str) -> str:
        if value not in ALLOWED_PRODUCTS:
            raise ValueError("unsupported product")
        return value

    @field_validator("version")
    @classmethod
    def validate_version(cls, value: str) -> str:
        if SEMVER_RE.fullmatch(value) is None:
            raise ValueError("version must be Semantic Version")
        return value


class DeletePayload(StrictPayload):
    schema: int = Field(ge=1)
    installation_id: uuid.UUID
    product: str

    @field_validator("schema")
    @classmethod
    def validate_schema(cls, value: int) -> int:
        if value != SUPPORTED_SCHEMA:
            raise ValueError("unsupported schema")
        return value

    @field_validator("installation_id")
    @classmethod
    def validate_uuid4(cls, value: uuid.UUID) -> uuid.UUID:
        if value.version != 4:
            raise ValueError("installation_id must be UUIDv4")
        return value

    @field_validator("product")
    @classmethod
    def validate_product(cls, value: str) -> str:
        if value not in ALLOWED_PRODUCTS:
            raise ValueError("unsupported product")
        return value


class HeartbeatV2Payload(StrictPayload):
    schema: Literal[2]
    telemetry_policy_version: Literal[3]
    product: str
    version: str
    generated_id: uuid.UUID
    file_id: uuid.UUID | None

    @field_validator("product")
    @classmethod
    def validate_product(cls, value: str) -> str:
        return HeartbeatPayload.validate_product(value)

    @field_validator("version")
    @classmethod
    def validate_version(cls, value: str) -> str:
        return HeartbeatPayload.validate_version(value)

    @field_validator("generated_id")
    @classmethod
    def validate_generated_id(cls, value: uuid.UUID) -> uuid.UUID:
        if value.version != 8:
            raise ValueError("generated_id must be UUIDv8")
        return value

    @field_validator("file_id")
    @classmethod
    def validate_file_id(cls, value: uuid.UUID | None) -> uuid.UUID | None:
        if value is not None and value.version not in (4, 8):
            raise ValueError("file_id must be UUIDv4 or UUIDv8")
        return value
