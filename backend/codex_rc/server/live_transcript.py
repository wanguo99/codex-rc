"""Bounded, selected-thread chat and execution projections over WebSocket."""

from uuid import uuid4

from ..session_history import completed_duration
from ..domain import (
    ACTIVITY_ITEM_TYPES,
    TRANSCRIPT_ITEM_TYPES,
    MAX_TEXT,
    TRANSCRIPT_PAGE_BYTES,
    budget_item,
    transcript_item,
    has_activity,
    json_bytes,
)


class TranscriptStream:
    """Version a single socket's bounded text projection without retaining frames."""

    def __init__(self):
        self.stream_id = uuid4().hex
        self.seq = 0

    def advance(self, previous, patch):
        base = self.seq
        if patch is not None:
            self.seq += 1
        version = {"streamId": self.stream_id, "seq": self.seq}
        if not patch or not patch["reset"]:
            # Activity and collaboration changes do not advance the text version.
            return {**version, "baseSeq": base}
        if previous is None:
            reason = "reattach" if base else "initial"
        else:
            # A shared turn alone does not connect distinct slices of a large turn.
            def keys(turns):
                return {(turn["id"], item["id"]) for turn in turns for item in turn["items"]}

            before, after = keys(previous), keys(patch["turns"])
            reason = "gap" if before and after and before.isdisjoint(after) else "window"
        return {**version, "resetReason": reason}


def attached_thread(manager, thread_id):
    state = manager.require(thread_id)
    if not state.attached or not manager.eligible(state.metadata) or state.metadata.get("ephemeral"):
        return None
    if state.metadata.get("status", {}).get("type") == "notLoaded":
        return None
    return state


def activity_projection(state):
    """Project only the current turn, with room reserved in the text frame for this snapshot."""
    if state is None or not state.turns:
        return None
    turn = state.turns.get(state.active_turn) or state.turns[next(reversed(state.turns))]
    items = [item for item in turn["items"] if item["type"] in ACTIVITY_ITEM_TYPES][-8:]
    # Native output deltas mutate cached items in place. Keep the sent snapshot
    # independent so the next comparison sees those changes.
    return {"turnId": turn["id"], "items": [budget_item(dict(item), 40) for item in items]}


def live_projection(state):
    """Read already-authorized, attached in-memory messages; never start a turn."""
    if state is None:
        return []
    turns = []
    remaining = 30
    budget = TRANSCRIPT_PAGE_BYTES - 48 * 1024
    # Preserve the newest chat item at its existing cache limit and include
    # earlier items only while the total frame budget permits.
    for native in reversed(list(state.turns.values())[-2:]):
        items = []
        for item in reversed(native["items"]):
            if remaining <= 0:
                break
            if item.get("type") not in TRANSCRIPT_ITEM_TYPES or not item.get("text"):
                continue
            shown = {
                k: item[k]
                for k in (
                    "id",
                    "type",
                    "status",
                    "text",
                    "clientId",
                    "imageLines",
                    "startedAtMs",
                    "completedAtMs",
                    "truncatedText",
                )
                if k in item
            }
            shown["text"] = shown["text"][:MAX_TEXT]
            shown = transcript_item(shown)
            size = json_bytes(shown)
            if size > budget:
                remaining = 0
                break
            items.append(shown)
            remaining -= 1
            budget -= size
        if items or native["id"] == state.active_turn or native.get("failureMessage"):
            turns.append(
                {
                    "id": native["id"],
                    "retryProgress": state.retry_progress if native["id"] == state.active_turn else None,
                    **({"failureMessage": native["failureMessage"]} if native.get("failureMessage") else {}),
                    "status": native.get("status") or "unknown",
                    "startedAt": native.get("startedAt"),
                    "completedAt": native.get("completedAt"),
                    "durationMs": completed_duration(native),
                    "actualModel": native.get("actualModel"),
                    "hasActivity": has_activity(native),
                    "items": items[::-1],
                }
            )
    return turns[::-1]


def live_patch(previous, current):
    """Send suffixes for growing text; reset only when the bounded tail is replaced."""
    if current == previous:
        return None
    old_ids = [t["id"] for t in previous or []]
    new_ids = [t["id"] for t in current]
    if previous is None or new_ids[: len(old_ids)] != old_ids:
        return {"reset": True, "turns": current}
    old_turns = {t["id"]: t for t in previous}
    changes = []
    for turn in current:
        old = old_turns.get(turn["id"])
        if old is None:
            changes.append(turn)
            continue
        old_items = old["items"]
        new_items = turn["items"]
        if [i["id"] for i in new_items[: len(old_items)]] != [i["id"] for i in old_items]:
            return {"reset": True, "turns": current}
        items = []
        for idx, item in enumerate(new_items):
            prior = old_items[idx] if idx < len(old_items) else None
            if prior == item:
                continue
            if prior is not None and item["text"].startswith(prior["text"]):
                items.append(
                    {
                        **{k: v for k, v in item.items() if k != "text"},
                        "delta": item["text"][len(prior["text"]) :],
                    }
                )
            else:
                items.append(item)
        meta = {k: v for k, v in turn.items() if k != "items"}
        if items or any(old.get(k) != v for k, v in meta.items()):
            changes.append({**meta, "items": items})
    return {"reset": False, "turns": changes}
