"""HTTP v2 DTOs. No secret fields in response models."""

from typing import Literal, Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from ..message_limits import MessageLimits


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginBody(StrictBody):
    username: str = Field(min_length=1, max_length=40)
    password: SecretStr = Field(min_length=1, max_length=256)
    remember: bool = False


class ConfirmIdentityBody(StrictBody):
    password: SecretStr = Field(min_length=1, max_length=256)


class CreateUserBody(StrictBody):
    username: str = Field(min_length=3, max_length=40)
    password: SecretStr = Field(min_length=12, max_length=256)
    platformRole: Literal["admin", "user"] = "user"


class SetPlatformRoleBody(StrictBody):
    platformRole: Literal["admin", "user"]


class SetUserBody(StrictBody):
    enabled: bool


class UserView(BaseModel):
    departed: bool = False
    mustChangePassword: bool = False
    id: str
    username: str
    platformRole: Literal["admin", "user"]
    enabled: bool
    createdAt: float


class UserList(BaseModel):
    items: list[UserView]


class WorkspaceView(BaseModel):
    id: str
    label: str


class WorkspaceList(BaseModel):
    items: list[WorkspaceView]


class MemberView(BaseModel):
    userId: str
    username: str
    role: Literal["owner"]


class MemberList(BaseModel):
    items: list[MemberView]


class SessionUser(BaseModel):
    id: str
    username: str
    platformRole: Literal["admin", "user"]


class SessionView(BaseModel):
    sharedLogin: bool = False
    loginVersion: str | None = None
    accountTickets: bool = False
    accountRecovery: bool = False
    publicRegistration: bool = False
    manageUpdates: bool = False
    canOffboard: bool = False
    rememberDays: int = 30
    initialPasswordPolicy: Literal["manual", "random"] = "manual"
    mustChangePassword: bool = False
    needsConfirmation: bool = False
    authenticated: bool
    user: SessionUser | None = None
    workspace: WorkspaceView | None = None
    deviceId: str | None = None


class TargetView(BaseModel):
    terminalRestricted: bool = False
    connectionState: Literal["offline", "connecting", "online", "failed"] = "offline"
    lastVerifiedAt: float | None = None
    manageable: bool = False
    configRevision: int = 1
    id: str
    label: str
    kind: Literal["ssh"]
    status: Literal["unconfigured", "disabled"]
    role: Literal["owner", "read"]


class TargetList(BaseModel):
    items: list[TargetView]


class DeploymentView(BaseModel):
    # Absent on full-service deployments so existing clients keep their defaults.
    coreSessionsOnly: bool = Field(default=False, exclude_if=lambda value: not value)
    sshTerminal: bool = False
    apiVersion: Literal[2]
    messageLimits: MessageLimits


class HealthView(BaseModel):
    status: str


class EnvironmentBody(StrictBody):
    label: str = Field(min_length=1, max_length=120)
    address: str = Field(min_length=1, max_length=45)
    port: int = Field(ge=1, le=65535)
    linuxUser: str = Field(min_length=1, max_length=64)
    socketPath: str = Field(min_length=2, max_length=107)


class EnvironmentRequestView(EnvironmentBody):
    id: str


class EnvironmentRequestList(BaseModel):
    items: list[EnvironmentRequestView]


class EnrollmentResult(BaseModel):
    requestId: str | None
    approvalId: str | None


class ApprovalView(EnvironmentRequestView):
    hostFingerprint: str
    targetId: str | None
    sshPlatform: Literal["linux", "windows", "macos"] = "linux"


class ApprovalList(BaseModel):
    items: list[ApprovalView]


class ClaimBody(StrictBody):
    approvalId: str = Field(min_length=1, max_length=64)


class PasswordConnect(StrictBody):
    method: Literal["password"]
    remember: bool = False
    password: SecretStr = Field(min_length=1, max_length=1024)
    operationId: UUID


class PrivateKeyConnect(StrictBody):
    method: Literal["private_key"]
    privateKey: SecretStr = Field(min_length=1, max_length=16384)
    passphrase: SecretStr | None = Field(default=None, max_length=1024)
    operationId: UUID


class SSHEnrollment(StrictBody):
    label: str = Field(min_length=1, max_length=120)
    address: str = Field(min_length=1, max_length=45)
    port: int = Field(ge=1, le=65535)
    credential: Annotated[PasswordConnect | PrivateKeyConnect, Field(discriminator="method")]


class SelfEnrollment(SSHEnrollment):
    linuxUser: str = Field(min_length=1, max_length=64)
    confirmationId: UUID | None = None


class SSHHostCheck(StrictBody):
    address: str = Field(min_length=1, max_length=45)
    port: int = Field(ge=1, le=65535)
    linuxUser: str = Field(min_length=1, max_length=64)


class SSHHostConfirmation(BaseModel):
    sshPlatform: Literal["linux", "windows", "macos", "unknown"] = "linux"
    confirmationId: UUID | None = None
    fingerprint: str | None = None


class WindowsEnrollment(SSHEnrollment):
    confirmationId: UUID | None = None
    windowsUser: str = Field(min_length=1, max_length=64)


class MacosEnrollment(SSHEnrollment):
    confirmationId: UUID | None = None
    macosUser: str = Field(min_length=1, max_length=64)


class EnrollmentPolicy(BaseModel):
    macosAvailable: bool = Field(default=False, exclude_if=lambda value: not value)
    selfService: bool
    canRememberPassword: bool = False
    directOnly: bool = False
    windowsAvailable: bool = False
    firstUseAvailable: bool = False


class SavedPasswordConnect(StrictBody):
    method: Literal["saved_password"]
    revision: UUID
    operationId: UUID


class ReconnectBody(StrictBody):
    operationId: UUID


class DedicatedConnect(StrictBody):
    method: Literal["dedicated"]
    revision: int = Field(ge=1)
    operationId: UUID


class CandidateConnect(StrictBody):
    method: Literal["candidate"]
    candidateId: UUID
    revision: int = Field(ge=2)
    operationId: UUID


ConnectBody = Annotated[
    PasswordConnect | PrivateKeyConnect | SavedPasswordConnect | DedicatedConnect | CandidateConnect,
    Field(discriminator="method"),
]


class RotateBody(StrictBody):
    expectedRevision: int = Field(ge=1)


class DisconnectBody(StrictBody):
    connectionEpoch: str | None = Field(default=None, min_length=1, max_length=128)


class RecoveryBody(StrictBody):
    policy: Literal["legacy", "disabled", "enabled"]
    expectedRevision: int = Field(ge=0, le=2**53 - 1)
    connectionEpoch: str | None = Field(max_length=128)


class ConnectionStatus(BaseModel):
    catalogEmpty: bool | None = None
    progress: Literal["waiting", "checking", "starting"] | None = None
    recoveryPolicy: Literal["legacy", "disabled", "enabled"] = "legacy"
    recoveryRevision: int = 0
    manuallyDisconnected: bool = False
    connectionEpoch: str | None = None
    binding: ApprovalView
    targetId: str
    state: Literal["offline", "connecting", "online", "failed"]
    operationId: str | None
    lastVerifiedAt: float | None
    errorCode: str | None


class CredentialView(BaseModel):
    kind: Literal["dedicated", "public_only"]
    revision: int
    publicKey: str
    fingerprint: str
    hasPrivateKey: bool


class CandidateView(CredentialView):
    id: str


class SavedPasswordView(BaseModel):
    revision: UUID
    updatedAt: float


class CredentialState(BaseModel):
    canRememberPassword: bool = False
    savedPassword: SavedPasswordView | None = None
    candidate: CandidateView | None
    active: CredentialView | None


class RenameTarget(StrictBody):
    label: str = Field(min_length=1, max_length=120)
    expectedRevision: int = Field(ge=1)


class GenerateKey(StrictBody):
    method: Literal["dedicated"] = "dedicated"


class RegisterPublicKey(StrictBody):
    method: Literal["public_only"]
    publicKey: str = Field(min_length=1, max_length=2048)


class ScanDiagnostics(BaseModel):
    epoch: str
    lastSuccessAt: float | None
    stale: bool
    staleSince: float | None
    consecutiveFailures: int = Field(ge=0)
    errorCode: str | None
    nextRetryAt: float | None
    degraded: bool


class OperationDiagnostics(BaseModel):
    used: int = Field(ge=0)
    limit: int = Field(ge=1)
    remaining: int = Field(ge=0)
    submitting: int | None = Field(ge=0)
    awaitingConfirmation: int | None = Field(ge=0)
    unknown: int | None = Field(ge=0)
    oldestUnresolvedSeconds: float | None = Field(ge=0)


class TargetDiagnostics(BaseModel):
    targetId: str
    state: Literal["online", "offline", "connecting", "failed", "unavailable"]
    inFlightReads: int
    readLimit: int = 4
    scan: ScanDiagnostics | None = None
    operations: OperationDiagnostics | None = None


class DiagnosticsView(BaseModel):
    targets: list[TargetDiagnostics]
    activeConnections: int
    connectionLimit: int = 4
    inFlightReads: int
    readLimit: int = 12
    eventStreams: int
    eventStreamLimit: int = 12
    requestLimitPerMinute: int = 1800
