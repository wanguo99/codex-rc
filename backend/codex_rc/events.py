"""Versioned, coalesced summary deltas; snapshots on generation changes."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from .message_limits import FAILURE_MESSAGE_LIMIT

EVENT_PATH = "/api/v2/events"
Sequence = Annotated[int, Field(gt=0, lt=2**53)]
ScopePart = Annotated[str, Field(min_length=1, max_length=512)]


class ClientFrame(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class TranscriptScope(ClientFrame):
    target: ScopePart
    epoch: ScopePart
    threadId: ScopePart


class TranscriptSubscribe(ClientFrame):
    type: Literal["transcript.subscribe"]
    subscription: Sequence
    scope: TranscriptScope | None
    activity: bool = False
    transcriptRecoveryV1: bool = False


class WorkbenchVisibility(ClientFrame):
    type: Literal["workbench.visibility"]
    visible: bool


class WorkbenchPing(ClientFrame):
    type: Literal["workbench.ping"]
    sequence: Sequence


class WorkbenchPong(BaseModel):
    type: Literal["workbench.pong"]
    schemaVersion: Literal[2]
    sequence: Sequence


class ServiceUpdating(BaseModel):
    type: Literal["service.updating"]
    schemaVersion: Literal[2]


class MutesChanged(BaseModel):
    type: Literal["mutes.changed"]
    schemaVersion: Literal[2]
    revision: Sequence


_CLIENT = TypeAdapter(
    Annotated[TranscriptSubscribe | WorkbenchPing | WorkbenchVisibility, Field(discriminator="type")]
)


def client_message(raw: str) -> TranscriptSubscribe | WorkbenchPing | WorkbenchVisibility:
    """The same bounded, read-only frames are used for validation and export."""
    if not isinstance(raw, str) or len(raw) > 2048:
        raise ValueError("Invalid client frame")
    return _CLIENT.validate_json(raw)


def event_contract(version):
    from .schemas import CommandActivity, TerminalSlot

    class TargetVersion(BaseModel):
        epoch: str
        revision: int
        catalogRevision: int
        preferencesRevision: int

    class TargetChange(BaseModel):
        type: Literal["targets.changed"]
        schemaVersion: Literal[2] = 2
        targets: dict[str, TargetVersion]
        transcriptRecoveryV1: bool = False

    class LiveItem(BaseModel):
        id: str
        type: Literal["userMessage", "agentMessage"]
        text: str | None = None
        delta: str | None = None
        status: str | None = None
        startedAtMs: int | None = None
        completedAtMs: int | None = None
        clientId: str | None = None
        imageLines: list[int] | None = Field(default=None, max_length=10)
        truncatedText: bool | None = None

    class LiveTurn(BaseModel):
        retryProgress: str | None = Field(default=None, pattern=r"^([0-9]{1,5}/[0-9]{1,5})?$")
        failureMessage: str | None = Field(default=None, max_length=FAILURE_MESSAGE_LIMIT)
        id: str
        status: str
        startedAt: int | None
        completedAt: int | None
        durationMs: int | None
        actualModel: str | None
        hasActivity: bool
        items: list[LiveItem] = Field(max_length=30)

    class LiveActivityItem(BaseModel):
        id: str
        type: Literal["commandExecution", "fileChange", "plan", "mcpToolCall"]
        status: str | None = None
        text: str
        output: str | None = None
        exitCode: int | None = None
        durationMs: int | None = None
        startedAtMs: int | None = None
        completedAtMs: int | None = None
        truncatedText: bool | None = None
        truncatedOutput: bool | None = None
        activityActions: list[CommandActivity] | None = Field(default=None, max_length=6)

    class LiveActivity(BaseModel):
        turnId: str
        items: list[LiveActivityItem] = Field(max_length=8)

    class LiveCollaboration(BaseModel):
        mode: Literal["plan", "default"] | None
        revision: str | None = Field(pattern=r"^[0-9a-f]{32}$")

    class LiveTranscript(BaseModel):
        type: Literal["transcript.live"]
        schemaVersion: Literal[2]
        subscription: int
        targetId: str
        epoch: str
        threadId: str
        reset: bool
        turns: list[LiveTurn] = Field(max_length=2)
        streamId: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
        seq: Sequence | None = None
        baseSeq: Sequence | None = None
        resetReason: Literal["initial", "window", "gap", "reattach"] | None = None
        activity: LiveActivity | None = None
        collaboration: LiveCollaboration | None = None

    if version != "v2":
        raise ValueError("Only v2 events are supported.")
    model = TypeAdapter(TargetChange | LiveTranscript | WorkbenchPong | ServiceUpdating | MutesChanged)
    result = model.json_schema()
    client = _CLIENT.json_schema()
    result["$defs"].update(client.pop("$defs", {}))
    result.update(
        {
            "title": "Codex RC " + version + " server events",
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "x-path": EVENT_PATH,
            "x-authentication": "HTTPS Origin, active browser cookie and matching device subprotocol required. Rechecked before delivery. Transcript patches additionally require ownership of the selected target and thread.",
            "x-client-message": client,
            "x-mutes": "mutes.changed is the existing appearance revision notification for the authenticated user and workspace. When the mute list, session shortcuts, full action order, work plan stage order, mobile chat left-swipe destination or visible chat buttons change, read /api/v2/appearance for current settings. The frame contains no settings or session identifiers. No target or transcript subscriptions change.",
            "x-visibility": "workbench.visibility reports this authenticated tab only. A visible tab renews every 20 seconds. Suppress automatic notifications for this device until hidden, disconnected or expired after 45 seconds.",
            "x-foreground": "A device-bound workbench may check a suspended socket with workbench.ping. The authenticated reply workbench.pong echoes only that sequence, without changing the transcript subscription or invoking a native operation. If no matching reply arrives, reconnect and select the current scope again.",
            "x-transcript": "One selected scope per device-bound connection; subscribe with null to clear. Reconnect resends selection and receives a reset snapshot. Later ordered patches carry only changed items; delta appends to an existing item, text replaces it. Opt in with activity:true for bounded snapshots of recent execution items in the current turn. An absent activity field leaves the projection unchanged; null clears it. No native RPC or commands are accepted. Output deltas do not invalidate the catalog.",
            "x-transcript-recovery": (
                "Only after targets.changed advertises transcriptRecoveryV1:true may a client opt in "
                "with transcriptRecoveryV1:true on transcript.subscribe. Each subscription starts a "
                "distinct streamId at seq 1 with a bounded reset. Resets carry resetReason and no "
                "baseSeq. Text patches depend on baseSeq and advance seq by one. Metadata-only "
                "updates keep seq equal to baseSeq. A missing predecessor requires a fresh "
                "subscription. Delivery order never establishes native history continuity. "
                "There is no cross-connection replay."
            ),
            "x-subprotocol": ["codex-rc-v2", "device.<authenticated-device-id>"],
            "x-collaboration": "The selected attached thread reports its collaboration mode and opaque revision on subscription and on change. A mode-only patch has reset=false and no turns. Missing or null collaboration provides no update. Recheck the selected control on a mismatch. A notification never authorizes a write.",
            "x-update": "Before a staged binary switch a device-bound workbench may receive service.updating, followed by shutdown. The event contains no user or version data. Reconnect normally, wait for targets.changed and never replay writes.",
            "x-reconnect": (
                "On every connection receive the complete map of accessible online targets. Replace the previous map, drop missing targets, and reload an authorized target snapshot on epoch change. A device-bound v2 workbench also attempts bounded restoration of previously verified owner SSH targets with saved credentials and subscribes to verified loaded threads, never unloaded history. Explicit disconnect or verification failure during the current login suppresses restoration. Missing or mismatched device subprotocols are rejected."
            ),
            "x-close": {
                "1008": "Authentication or origin rejected",
                "1012": "Service restart. A close code alone does not confirm an update.",
                "1013": "Capacity or request rate limit reached",
            },
        }
    )
    result["x-ssh-terminal"] = {
        "path": "/api/v2/terminal",
        "subprotocols": ["codex-rc-terminal-v1", "device.{deviceId}"],
        "authentication": "Enabled deployments only. Trusted Origin, browser session, matching device, owned live target and thread, pinned SSH host, verified saved credential.",
        "control": {
            "open": [
                "targetId",
                "threadId",
                "epoch",
                "pageId",
                "cols",
                "rows",
                "defaultDirectory?",
                "slot?",
                "instance?",
            ],
            "inspect": ["targetId", "threadId", "epoch", "pageId"],
            "resize": ["cols", "rows"],
            "close": [],
            "end": ["instance"],
        },
        "server": {
            "ready": [
                "user",
                "host",
                "port",
                "cwd",
                "windows",
                "directoryIssue?",
                "persistent?",
                "slot?",
                "instances?",
                "resumed?",
                "inspect?",
            ],
            "error": ["code"],
            "idle": [],
            "status": ["state", "slots?", "confirmedAt?"],
            "inventory": ["slots"],
            "ended": ["confirmedAt?"],
        },
        "inspection": (
            "As the first frame, scoped inspect reads managed slots without opening a PTY, "
            "returns inventory and closes. After ready.inspect is true, inspect carries only "
            "its type and uses the attached scope. Null slots mean a failed refresh. "
            "Keep prior observations. confirmedAt uses Unix milliseconds."
        ),
        "slots": {"type": ["array", "null"], "maxItems": 4, "items": TerminalSlot.model_json_schema()},
        "binary": "PTY bytes after ready only. Input <= 65536 bytes per frame. No input replay. Slot 0 selects an existing managed terminal or creates the first one; slots 1-4 require an exact instance for reattachment. Close detaches; only end terminates a matching managed instance.",
    }
    return result
