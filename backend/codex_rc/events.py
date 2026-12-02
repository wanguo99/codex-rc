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
