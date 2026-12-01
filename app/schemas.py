"""Typed request/response models (these drive the Swagger docs)."""
from __future__ import annotations

from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, HttpUrl, field_validator

Lang = Literal["en", "de", "ur", "roman_ur"]


class AskRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500, examples=["used bike in Berlin, max 200 euro"])
    clarification: Optional[str] = Field(None, max_length=300, description="Answer to the engine's clarifying question, if one was asked")
    region: Optional[Literal["DE", "PK"]] = Field(None, description="Override region; otherwise detected")
    city: Optional[str] = Field(None, max_length=80)
    lat: Optional[float] = Field(None, ge=-90, le=90)
    lng: Optional[float] = Field(None, ge=-180, le=180)
    lang: Optional[Lang] = Field(None, description="Override answer language; otherwise the user's own")

    @field_validator("query", "clarification", "city")
    @classmethod
    def strip(cls, v: Optional[str]) -> Optional[str]:
        return v.strip() if isinstance(v, str) else v


class Metrics(BaseModel):
    relevance: float
    price: float
    trust: float
    freshness: float
    distance: float
    completeness: float


class Option(BaseModel):
    rank: int
    title: str
    url: str
    source: str
    price: Optional[float] = None
    currency: Optional[str] = None
    location: Optional[str] = None
    distance_km: Optional[float] = None
    posted: Optional[str] = None
    ships_nationwide: bool = False
    from_open_web: bool = False
    score: int
    metrics: Metrics
    why: str
    steps: list[str] = []
    flags: list[str] = []


class Intent(BaseModel):
    type: str
    item: Optional[str] = None
    budget_amount: Optional[float] = None
    currency: Optional[str] = None
    city: Optional[str] = None
    region: Optional[str] = None
    lang: Optional[str] = None


class AskResponse(BaseModel):
    request_id: str
    query_id: Optional[str] = None
    status: Literal["answer", "clarify", "no_results"]
    lang: str
    region: str
    city: Optional[str] = None
    intent: Optional[Intent] = None
    clarifying_question: Optional[str] = None
    pick: Optional[Option] = None
    alternatives: list[Option] = []
    local_median_price: Optional[float] = None
    compared: int = 0
    sources_checked: dict[str, Any] = {}
    cached: bool = False
    timings_ms: dict[str, int] = {}
    message: Optional[str] = None


class FeedbackRequest(BaseModel):
    query_id: UUID
    rank: Optional[int] = Field(None, ge=1, le=3, description="Which option (1 = pick)")
    kind: Literal["acted", "found_better", "know_better", "wrong", "not_local", "opened"]
    better_url: Optional[HttpUrl] = None
    note: Optional[str] = Field(None, max_length=500)


class FeedbackResponse(BaseModel):
    ok: bool
    suggested_source: Optional[str] = None


class ErrorResponse(BaseModel):
    request_id: str
    error: str
    message: str


class UsernameRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=20, examples=["swift_otter42"])

    @field_validator("username")
    @classmethod
    def strip(cls, v: str) -> str:
        return v.strip()


class PingRequest(BaseModel):
    kind: Literal["app_open", "history_open"] = "app_open"
    app_version: Optional[str] = Field(None, max_length=20)
    platform: Optional[Literal["ios", "android", "web"]] = None


class MeResponse(BaseModel):
    user_id: str
    username: Optional[str] = None
    next_change_at: Optional[str] = None
    is_anonymous: bool = True


class UsernameResult(BaseModel):
    ok: bool
    username: Optional[str] = None
    error: Optional[Literal["format", "looks_like_contact", "not_allowed", "taken", "cooldown", "locked"]] = None
    next_change_at: Optional[str] = None


class AvailabilityResponse(BaseModel):
    available: bool
    reason: Optional[str] = None


class RefineRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    region: Optional[Literal["DE", "PK"]] = None
    city: Optional[str] = Field(None, max_length=80)
    lang: Optional[Lang] = None


class RefineQuestion(BaseModel):
    id: str
    question: str
    options: list[str]


class RefineResponse(BaseModel):
    questions: list[RefineQuestion] = []
