"""Versioned, coalesced summary deltas; snapshots on generation changes."""

from __future__ import annotations


def event_contract(version):
    from typing import Literal
    from pydantic import BaseModel, TypeAdapter

    class TargetVersion(BaseModel):
        epoch: str
        revision: int
        catalogRevision: int
        preferencesRevision: int

    class TargetChange(BaseModel):
        type: Literal["targets.changed"]
        schemaVersion: Literal[2] = 2
        targets: dict[str, TargetVersion]

    if version != "v2":
        raise ValueError("Only Central v2 events are supported.")
    model = TypeAdapter(TargetChange)
    result = model.json_schema()
    result.update(
        {
            "title": "Codex RC " + version + " server events",
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "x-path": f"/api/{version}/events",
            "x-authentication": "HTTPS Origin and active session cookie. Rechecked before delivery.",
            "x-subprotocol": ["codex-rc-v2", "device.<authenticated-device-id>"],
            "x-reconnect": (
                "On every connection receive the complete map of accessible online targets. Replace the previous map, drop missing targets, and reload an authorized target snapshot on epoch change. A device-bound v2 workbench also attempts bounded restoration of previously verified owner SSH targets with saved credentials and subscribes to verified loaded threads, never unloaded history. Explicit disconnect or verification failure during the current login suppresses restoration. Clients without a subprotocol receive the original unversioned envelope and do not trigger workspace restoration."
            ),
            "x-close": {
                "1008": "Authentication or origin rejected",
                "1013": "Capacity or request rate limit reached",
            },
        }
    )
    return result
