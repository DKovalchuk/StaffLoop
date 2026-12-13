"""Pydantic schemas for the admin agent-token API (SPEC/04)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

AgentScope = Literal[
    "employee",
    "manager",
    "director",
    "hr",
    "interviewer",
    "candidate_token",
    "accountant",
    "task_owner",
]


class AgentTokenIssueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    name: str = Field(min_length=1, max_length=100)
    scopes: list[AgentScope] = Field(min_length=1, max_length=8)
    ttl_hours: int = Field(ge=1, le=24)

    @model_validator(mode="after")
    def _unique_scopes(self) -> AgentTokenIssueRequest:
        if len(set(self.scopes)) != len(self.scopes):
            raise ValueError("scopes must be unique")
        return self


class AgentTokenViewSchema(BaseModel):
    id: UUID
    user_id: UUID
    name: str
    token_prefix: str
    scopes: list[AgentScope]
    status: Literal["active", "revoked", "expired"]
    expires_at: datetime
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None
    version: int


class AgentTokenIssueResponse(BaseModel):
    token: str
    token_type: Literal["Bearer"] = "Bearer"
    token_view: AgentTokenViewSchema


class AgentTokenList(BaseModel):
    items: list[AgentTokenViewSchema]


class AgentTokenRevokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=0)
    reason: str | None = Field(default=None, max_length=500)
