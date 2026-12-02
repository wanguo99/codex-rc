"""Public response contracts; upstream fields are projected before reaching the API."""

from pydantic import BaseModel, ConfigDict
from typing import Any


class Preview(BaseModel):
    role: str
    preview: str


class ThreadSummary(BaseModel):
    id: str
    title: str
    cwd: str
    source: str
    model: str | None = None
    reasoningEffort: str | None = None
    modelProvider: str | None = None
    serviceTier: str | None = None
    gitBranch: str | None = None
    actualModel: str | None = None
    tokenUsage: dict[str, Any] | None = None
    contextRemainingPercent: int | None = None
    updatedAt: int | float
    lastInputAt: float | None = None
    recencyAt: float | None = None
    lastMessage: Preview | None = None
    lastAgentVersion: str | None = None
    status: str | None = None
    flags: list[str]
    pendingCount: int
    needsAttention: bool
    pendingUncertain: bool = False
    attached: bool
    attachNote: str
    activeTurnId: str | None = None
    canSend: bool


class StateResponse(BaseModel):
    connected: bool
    epoch: str
    revision: int
    usageRevision: int = 0
    preferencesRevision: int = 0
    restricted: bool
    threads: list[ThreadSummary]


class ItemView(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    type: str
    clientId: str | None = None
    startedAtMs: int | None = None
    completedAtMs: int | None = None


class TurnView(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    items: list[ItemView]
    actualModel: str | None = None
    cachedActivityCount: int | None = None


class ThreadDetail(ThreadSummary):
    turns: list[TurnView]
    pending: list[dict[str, Any]]
    historyCursor: str | None = None
    historyTruncated: bool = False


class TranscriptPage(BaseModel):
    turns: list[TurnView]
    nextCursor: str | None = None


class HistoryMatch(BaseModel):
    turnId: str
    itemId: str
    role: str
    excerpt: str
    startedAtMs: int | None = None
    completedAtMs: int | None = None


class HistorySearchPage(BaseModel):
    matches: list[HistoryMatch]
    scanned: int
    partialCount: int
    limitReached: bool = False
    nextCursor: str | None = None


class ActivityPage(BaseModel):
    items: list[ItemView]
    nextCursor: str | None = None


class ErrorResponse(BaseModel):
    detail: str
    code: str
    requestId: str


class SavedPage(BaseModel):
    threads: list[ThreadSummary]
    nextCursor: str | None = None


class OperationResponse(BaseModel):
    accepted: bool
    operationId: str
    state: str
    updatedAt: float | None = None
    resourceId: str | None = None
