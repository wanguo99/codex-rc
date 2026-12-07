"""Bounded, selected-thread text projection and in-order websocket patches."""

from ..session_history import completed_duration
from ..domain import CHAT_ITEM_TYPES, MAX_TEXT, TRANSCRIPT_PAGE_BYTES, has_activity, json_bytes


def subscription_message(raw):
    """Only a single, read-only, explicitly selected scope is accepted."""
    import json

    if not isinstance(raw, str) or len(raw) > 2048:
        raise ValueError("Invalid subscription")
    value = json.loads(raw)
    if not isinstance(value, dict) or set(value) != {"type", "subscription", "scope"}:
        raise ValueError("Invalid subscription")
    revision = value["subscription"]
    if value["type"] != "transcript.subscribe" or type(revision) is not int or not 0 < revision < 2**53:
        raise ValueError("Invalid subscription")
    scope = value["scope"]
    if scope is not None and (
        not isinstance(scope, dict)
        or set(scope) != {"target", "epoch", "threadId"}
        or any(not isinstance(v, str) or not 0 < len(v) <= 512 for v in scope.values())
    ):
        raise ValueError("Invalid subscription")
    return revision, scope


def live_projection(manager, thread_id):
    """Read only already-authorized, attached in-memory messages; never start a turn."""
    state = manager.require(thread_id)
    if not state.attached or not manager.eligible(state.metadata) or state.metadata.get("ephemeral"):
        return []
    if state.metadata.get("status", {}).get("type") == "notLoaded":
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
            if item.get("type") not in CHAT_ITEM_TYPES or not item.get("text"):
                continue
            shown = {
                k: item[k]
                for k in (
                    "id",
                    "type",
                    "status",
                    "text",
                    "clientId",
                    "startedAtMs",
                    "completedAtMs",
                    "truncatedText",
                )
                if k in item
            }
            shown["text"] = shown["text"][:MAX_TEXT]
            size = json_bytes(shown)
            if size > budget:
                remaining = 0
                break
            items.append(shown)
            remaining -= 1
            budget -= size
        if items or native["id"] == state.active_turn:
            turns.append(
                {
                    "id": native["id"],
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
