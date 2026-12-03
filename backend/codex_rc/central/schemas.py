"""Central HTTP v2 DTOs. No secret fields in response models."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginBody(StrictBody):
    username: str = Field(min_length=1, max_length=40)
    password: SecretStr = Field(min_length=1, max_length=256)
    remember: bool = False


class CreateUserBody(StrictBody):
    username: str = Field(min_length=3, max_length=40)
    password: SecretStr = Field(min_length=12, max_length=256)


class SetUserBody(StrictBody):
    enabled: bool


class UserView(BaseModel):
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
    authenticated: bool
    user: SessionUser | None = None
    workspace: WorkspaceView | None = None
    deviceId: str | None = None


class DeviceView(BaseModel):
    id: str
    createdAt: float
    active: bool


class DevicesView(BaseModel):
    currentDeviceId: str
    items: list[DeviceView]


class TargetView(BaseModel):
    id: str
    label: str
    kind: Literal["local", "ssh"]
    status: Literal["unconfigured", "disabled"]
    role: Literal["owner", "read"]


class TargetList(BaseModel):
    items: list[TargetView]


class DeploymentView(BaseModel):
    mode: Literal["local", "central"]
    apiVersion: Literal[1, 2]
    stage: str


class HealthView(BaseModel):
    status: str
    mode: Literal["central"]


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


class ApprovalList(BaseModel):
    items: list[ApprovalView]


class ClaimBody(StrictBody):
    approvalId: str = Field(min_length=1, max_length=64)
