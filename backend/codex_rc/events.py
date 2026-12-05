"""Versioned, coalesced summary deltas; snapshots on generation changes."""

from __future__ import annotations


def state_event(previous: dict | None, current: dict) -> dict:
    common = {"schemaVersion": 1, "epoch": current["epoch"], "revision": current["revision"]}
    if (
        previous is None
        or previous["epoch"] != current["epoch"]
        or previous["revision"] > current["revision"]
    ):
        return {**common, "type": "state.snapshot", "data": current}
    before = {t["id"]: t for t in previous["threads"]}
    after = {t["id"]: t for t in current["threads"]}
    return {
        **common,
        "type": "state.delta",
        "baseRevision": previous["revision"],
        "data": {
            "threads": [t for ident, t in after.items() if before.get(ident) != t],
            "removed": [ident for ident in before if ident not in after],
            "connected": current["connected"],
            "restricted": current["restricted"],
            "usageRevision": current.get("usageRevision", 0),
            "preferencesRevision": current.get("preferencesRevision", 0),
            "catalogRevision": current.get("catalogRevision", 0),
            "order": list(after),
        },
    }


def event_contract(version):
    from typing import Literal
    from pydantic import BaseModel, TypeAdapter
    from .schemas import StateResponse, ThreadSummary

    class Snapshot(BaseModel):
        type: Literal["state.snapshot"]
        schemaVersion: Literal[1]
        epoch: str
        revision: int
        data: StateResponse

    class DeltaData(BaseModel):
        threads: list[ThreadSummary]
        removed: list[str]
        order: list[str]
        connected: bool
        restricted: bool
        usageRevision: int
        preferencesRevision: int
        catalogRevision: int

    class Delta(BaseModel):
        type: Literal["state.delta"]
        schemaVersion: Literal[1]
        epoch: str
        revision: int
        baseRevision: int
        data: DeltaData

    class TargetVersion(BaseModel):
        epoch: str
        revision: int
        catalogRevision: int
        preferencesRevision: int

    class TargetChange(BaseModel):
        type: Literal["targets.changed"]
        schemaVersion: Literal[2] = 2
        targets: dict[str, TargetVersion]

    central = version == "v2"
    model = TypeAdapter(TargetChange if central else Snapshot | Delta)
    result = model.json_schema()
    result.update(
        {
            "title": "Codex RC " + version + " server events",
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "x-path": f"/api/{version}/events",
            "x-authentication": "HTTPS Origin and active session cookie. Rechecked before delivery.",
            "x-subprotocol": (["codex-rc-v2", "device.<authenticated-device-id>"] if central else []),
            "x-reconnect": (
                "On every connection receive the complete map of accessible online targets. Replace the previous map, drop missing targets, and reload an authorized target snapshot on epoch change. A device-bound v2 workbench also attempts bounded restoration of previously verified owner SSH targets with saved credentials and subscribes to verified loaded threads, never unloaded history. Explicit disconnect or verification failure during the current login suppresses restoration. Clients without a subprotocol receive the original unversioned envelope and do not trigger workspace restoration."
                if central
                else "First message and changes of epoch carry a complete snapshot. Apply a delta only to the same epoch and its exact baseRevision. On a gap fetch /api/v1/state or reconnect for a fresh snapshot."
            ),
            "x-close": {
                "1008": "Authentication or origin rejected",
                "1013": "Capacity or request rate limit reached",
            },
        }
    )
    return result
