#!/usr/bin/env python3
"""Check the target Codex-generated schema without reading any session data."""

import argparse
import json
from pathlib import Path

METHODS = {
    "initialize",
    "thread/loaded/list",
    "thread/list",
    "thread/read",
    "thread/resume",
    "thread/turns/list",
    "thread/items/list",
    "thread/items/read",
    "turn/start",
    "turn/steer",
    "turn/interrupt",
    "thread/name/set",
    "thread/archive",
    "thread/unarchive",
    "thread/delete",
    "thread/settings/update",
    "model/list",
    "permissionProfile/list",
    "account/read",
    "account/rateLimits/read",
    "account/usage/read",
    "thread/start",
    "fs/getMetadata",
    "thread/goal/get",
}
REQUESTS = {
    "item/commandExecution/requestApproval",
    "item/fileChange/requestApproval",
    "item/permissions/requestApproval",
    "item/tool/requestUserInput",
}
NOTIFICATIONS = {
    "thread/status/changed",
    "item/agentMessage/delta",
    "serverRequest/resolved",
    "thread/settings/updated",
    "thread/tokenUsage/updated",
    "account/rateLimits/updated",
    "thread/deleted",
    "thread/archived",
    "thread/unarchived",
    "account/updated",
    "model/rerouted",
    "item/started",
    "item/completed",
}
FIELDS = {
    "AgentMessageDeltaNotification": {"threadId", "turnId", "itemId", "delta"},
    "ThreadStatusChangedNotification": {"threadId", "status"},
    "ServerRequestResolvedNotification": {"threadId", "requestId"},
    "ThreadResumeParams": {"threadId", "excludeTurns", "initialTurnsPage"},
    "ThreadTurnsListParams": {"threadId", "limit", "cursor", "sortDirection", "itemsView"},
    "ThreadSettingsUpdateParams": {"threadId", "model", "effort", "serviceTier", "permissions"},
    "PermissionProfileListParams": {"cwd", "limit", "cursor"},
    "ThreadDeleteParams": {"threadId"},
    "ThreadListParams": {
        "currentAccountOnly",
        "includedThreadIds",
        "archived",
        "ancestorThreadId",
        "attachedToThreadId",
        "cwd",
    },
    "FsGetMetadataParams": {"path"},
    "FsGetMetadataResponse": {"isDirectory", "isFile", "isSymlink"},
    "ThreadItemsReadParams": {"threadId", "turnId", "itemIds"},
    "ThreadItemsListParams": {"threadId", "turnId", "deferOutput", "cursor", "limit", "sortDirection"},
    "ThreadStartParams": {"cwd"},
    "TurnStartParams": {"clientUserMessageId"},
    "TurnSteerParams": {"clientUserMessageId"},
    "ThreadTokenUsageUpdatedNotification": {"threadId", "tokenUsage"},
    "GetAccountRateLimitsResponse": {"rateLimits", "rateLimitsByLimitId"},
    "ItemStartedNotification": {"threadId", "turnId", "item", "startedAtMs"},
    "ItemCompletedNotification": {"threadId", "turnId", "item", "completedAtMs"},
    "ModelReroutedNotification": {"threadId", "turnId", "toModel"},
}


def declared(path):
    schema = json.loads(path.read_text())
    return {m for x in schema["oneOf"] for m in x.get("properties", {}).get("method", {}).get("enum", [])}


def definition(schema, field):
    """Resolve only the CLI's local references, never an unrelated definition."""
    ref = field.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/definitions/"):
        return schema.get("definitions", {}).get(ref.removeprefix("#/definitions/"), {})
    return {}


def optional_definition(schema, field):
    choices = [choice for choice in field.get("anyOf", [field]) if choice.get("type") != "null"]
    return definition(schema, choices[0]) if len(choices) == 1 else {}


def verify_history_params(schema, method):
    fields = schema.get("properties", {})
    if method == "thread/resume":
        if fields.get("excludeTurns", {}).get("type") != "boolean":
            raise SystemExit("Incompatible thread/resume excludeTurns")
        fields = optional_definition(schema, fields.get("initialTurnsPage", {})).get("properties", {})
    if method in {"thread/items/list", "thread/items/read"}:
        if fields.get("deferImages", {}).get("type") != "boolean":
            raise SystemExit(f"Incompatible {method} deferImages")
        if method == "thread/items/read":
            return
    else:
        view = optional_definition(schema, fields.get("itemsView", {}))
        if not any("notLoaded" in option.get("enum", []) for option in view.get("oneOf", [view])):
            raise SystemExit(f"Incompatible {method} metadata-only itemsView")
    direction = optional_definition(schema, fields.get("sortDirection", {}))
    if "desc" not in direction.get("enum", []):
        raise SystemExit(f"Incompatible {method} sortDirection")
    limit = fields.get("limit", {})
    if (
        limit.get("type") not in ("integer", ["integer", "null"], ["null", "integer"])
        or limit.get("minimum", 0) > 1
        or limit.get("maximum", 100)
        < {"thread/resume": 1, "thread/turns/list": 2, "thread/items/list": 16}[method]
    ):
        raise SystemExit(f"Incompatible {method} limit")


def verify_item_page(schema, method="thread/items/list"):
    # Follow the actual response shape. A schema may also contain an unrelated
    # legacy definition with all the expected fields.
    data = schema.get("properties", {}).get("data", {})
    entry = definition(schema, data.get("items", {}))
    if data.get("type") != "array" or not entry:
        raise SystemExit(f"Incompatible {method} data reference")
    if not {"turnId", "item", "startedAtMs", "completedAtMs"} <= entry.get("properties", {}).keys():
        raise SystemExit(f"Incompatible {method} entry fields")


def verify_turn_page(schema, method):
    page = schema
    if method == "thread/resume":
        page = optional_definition(schema, schema.get("properties", {}).get("initialTurnsPage", {}))
    fields = page.get("properties", {})
    data = fields.get("data", {})
    turn = definition(schema, data.get("items", {}))
    if (
        fields.get("nextCursor", {}).get("type") not in (["string", "null"], ["null", "string"])
        or data.get("type") != "array"
        or not {"id", "status", "items"} <= turn.get("properties", {}).keys()
    ):
        raise SystemExit(f"Incompatible {method} turn page")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--schema", type=Path, default=Path(".local/protocol"))
    args = parser.parse_args()
    for file, expected in [
        ("ClientRequest.json", METHODS),
        ("ServerRequest.json", REQUESTS),
        ("ServerNotification.json", NOTIFICATIONS),
    ]:
        missing = expected - declared(args.schema / file)
        if missing:
            raise SystemExit("Incompatible methods: " + ", ".join(sorted(missing)))
    for name, fields in FIELDS.items():
        schema = json.loads((args.schema / "v2" / f"{name}.json").read_text())
        if fields - set(schema.get("properties", {})):
            raise SystemExit("Incompatible schema: " + name)
    thread = json.loads((args.schema / "v2/ThreadReadResponse.json").read_text())["definitions"]["Thread"][
        "properties"
    ]
    if not {"parentThreadId", "attachedToThreadId", "forkedFromId", "status"} <= thread.keys():
        raise SystemExit("Incompatible thread relationship metadata")
    for method, name in [
        ("thread/resume", "ThreadResume"),
        ("thread/turns/list", "ThreadTurnsList"),
        ("thread/items/list", "ThreadItemsList"),
        ("thread/items/read", "ThreadItemsRead"),
    ]:
        verify_history_params(json.loads((args.schema / "v2" / f"{name}Params.json").read_text()), method)
        response = json.loads((args.schema / "v2" / f"{name}Response.json").read_text())
        if method.startswith("thread/items/"):
            verify_item_page(response, method)
        else:
            verify_turn_page(response, method)
    item_list = json.loads((args.schema / "v2/ThreadItemsListParams.json").read_text())
    deferral = item_list["definitions"]["ThreadItemOutputDeferral"]["properties"]
    if {"$ref": "#/definitions/ThreadItemOutputDeferral"} not in item_list["properties"]["deferOutput"].get(
        "anyOf", []
    ) or any(
        deferral.get(field, {}).get("type") != "boolean" for field in ("commandExecution", "mcpToolCall")
    ):
        raise SystemExit("Incompatible thread/items/list output deferral")
    items = json.loads((args.schema / "v2/ItemStartedNotification.json").read_text())["definitions"][
        "ThreadItem"
    ]
    user_item = next(
        (
            item
            for item in items["oneOf"]
            if item.get("properties", {}).get("type", {}).get("enum") == ["userMessage"]
        ),
        {},
    )
    if "clientId" not in user_item.get("properties", {}):
        raise SystemExit("Incompatible userMessage clientId")
    optional = {"thread/fork", "thread/compact/start"} & declared(args.schema / "ClientRequest.json")
    print("Extension methods declared (not runtime-verified): " + ", ".join(sorted(optional)))
    print(
        f"PASS: {len(METHODS)} RPC methods, {len(REQUESTS)} server requests, "
        f"{len(NOTIFICATIONS)} notifications and {len(FIELDS)} field contracts"
    )


if __name__ == "__main__":
    main()
