"""Public response contracts; upstream fields are projected before reaching the API."""

from pydantic import BaseModel, ConfigDict, Field, SecretStr
from typing import Any, Literal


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
    permissionProfile: str | None = None
    serviceTier: str | None = None
    gitBranch: str | None = None
    actualModel: str | None = None
    tokenUsage: dict[str, Any] | None = None
    contextRemainingPercent: int | None = None
    updatedAt: int | float
    lastInputAt: float | None = None
    lastMessageAt: float | None = None
    recencyAt: float | None = None
    lastMessage: Preview | None = None
    lastAgentVersion: str | None = None
    status: str | None = None
    flags: list[str]
    pendingCount: int
    pendingKeys: list[str] = Field(default_factory=list)
    needsAttention: bool
    blockingAttention: bool | None = None
    pendingUncertain: bool = False
    attached: bool
    attachNote: str
    activeTurnId: str | None = None
    activeTurnStartedAt: float | None = None
    canSend: bool


class StateResponse(BaseModel):
    connected: bool
    epoch: str
    revision: int
    usageRevision: int = 0
    preferencesRevision: int = 0
    catalogRevision: int = 0
    restricted: bool
    threads: list[ThreadSummary]


class CommandActivity(BaseModel):
    type: Literal["read", "search", "listFiles"]
    text: str = Field(max_length=100)


class ItemView(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    type: str
    clientId: str | None = None
    imageLines: list[int] | None = Field(default=None, max_length=10)
    startedAtMs: int | None = None
    completedAtMs: int | None = None
    activityActions: list[CommandActivity] | None = Field(default=None, max_length=6)


class TurnView(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    items: list[ItemView]
    actualModel: str | None = None
    startedAt: int | None = None
    completedAt: int | None = None
    durationMs: int | None = None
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
    operationId: str | None = None
    detail: str
    code: str
    requestId: str
    phase: Literal["before_dispatch", "unverified"] | None = None
    nextAction: Literal["correct", "reconcile"] | None = None


class MessageTimeResponse(BaseModel):
    lastMessageAt: float | None = None
    lastInputAt: float | None = None


class SavedPage(BaseModel):
    threads: list[ThreadSummary]
    nextCursor: str | None = None


class OperationResponse(BaseModel):
    accepted: bool
    operationId: str
    state: str
    updatedAt: float | None = None
    resourceId: str | None = None


class WorkspaceView(BaseModel):
    id: str
    name: str
    cwd: str


class WorkspaceCatalog(BaseModel):
    items: list[WorkspaceView]
    complete: bool


class ResumeResponse(OperationResponse):
    thread: ThreadSummary


class AcceptedResponse(BaseModel):
    accepted: bool


class AuthResponse(BaseModel):
    authenticated: bool


class PasswordChangeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currentPassword: SecretStr = Field(min_length=1, max_length=512)
    newPassword: SecretStr = Field(min_length=12, max_length=256)
    remember: bool = True


class SessionResponse(AuthResponse):
    username: str | None = None
    authMode: Literal["token", "password", "ssh"] = "token"
    mustChangePassword: bool = False
    authMethod: str | None = None
    linuxUid: int | None = None
    linuxUser: str | None = None
    deviceId: str | None = None
    role: str | None = None
    permissions: list[str] | None = None


class DeviceView(BaseModel):
    authMethod: str = "legacy"
    linuxUid: int | None = None
    linuxUser: str | None = None
    id: str
    label: str
    role: str
    createdAt: float


class DevicesResponse(BaseModel):
    currentDeviceId: str
    items: list[DeviceView]


class PairingResponse(BaseModel):
    code: str
    expiresIn: int


class OperationStatus(BaseModel):
    operationId: str
    state: str
    updatedAt: float
    resourceId: str | None = None


class HealthResponse(BaseModel):
    status: str


class DiagnosticsResponse(BaseModel):
    version: str
    connected: bool
    synchronized: bool
    epoch: str
    revision: int
    threads: int


class CapabilitiesResponse(BaseModel):
    version: str
    protocolTarget: str
    advancedLifecycle: dict[str, bool]
    permissions: list[str]
    connected: bool


class ScanResponse(BaseModel):
    total: int
    added: int
    removed: int
    unreadable: int


class PushStatusResponse(BaseModel):
    available: bool
    publicKey: str | None
    subscribed: bool
    paused: bool
    mutedThreads: list[str]


class ChildView(BaseModel):
    id: str
    parentId: str | None = None
    title: str
    role: str | None = None
    status: str | None = None


class ChildrenResponse(BaseModel):
    items: list[ChildView]
    more: bool


class GoalView(BaseModel):
    objective: str
    status: str | None = None
    tokenBudget: int | None = None
    tokensUsed: int | None = None
    timeUsedSeconds: int | float | None = None


class GoalResponse(BaseModel):
    goal: GoalView | None


class ItemContentResponse(BaseModel):
    images: list[str | None] | None = Field(default=None, max_length=10)
    text: str
    nextOffset: int | None
    totalLength: int


class InteractionsResponse(BaseModel):
    pending: list[dict[str, Any]]
    needsAttention: bool


class PermissionProfileView(BaseModel):
    id: str
    description: str | None = None
    allowed: bool


class PermissionProfilesResponse(BaseModel):
    current: str | None
    items: list[PermissionProfileView]


class SettingsResponse(BaseModel):
    model: str | None
    modelProvider: str | None
    reasoningEffort: str | None
    serviceTier: str | None
    actualModel: str | None


class EffortView(BaseModel):
    reasoningEffort: str
    description: str | None = None


class ServiceTierView(BaseModel):
    id: str
    name: str | None = None
    description: str | None = None


class ModelView(BaseModel):
    id: str | None = None
    model: str
    displayName: str | None = None
    description: str | None = None
    isDefault: bool | None = None
    defaultReasoningEffort: str | None = None
    supportedReasoningEfforts: list[EffortView] | None = None
    serviceTiers: list[ServiceTierView] | None = None
    defaultServiceTier: str | None = None
    inputModalities: list[str] | None = None


class ModelsResponse(BaseModel):
    available: bool
    items: list[ModelView]
    provider: str | None


class AccountResponse(BaseModel):
    type: str | None
    plan: str | None
    updatedAt: int


class QuotaWindow(BaseModel):
    kind: str
    usedPercent: float
    durationMinutes: int | float | None = None
    resetsAt: int | float | None = None


class QuotaLimit(BaseModel):
    id: str
    label: str
    windows: list[QuotaWindow]
    plan: str | None = None
    reached: Any = None


class LimitsResponse(BaseModel):
    available: bool
    items: list[QuotaLimit]
    updatedAt: int


class DailyUsage(BaseModel):
    date: str
    tokens: int | float


class UsageResponse(BaseModel):
    available: bool
    summary: dict[str, int | float]
    daily: list[DailyUsage]
