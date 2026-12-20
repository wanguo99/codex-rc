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
    "ThreadTurnsListParams": {"threadId", "limit", "cursor", "sortDirection"},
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


def verify_item_page(schema):
    # Follow the actual response shape. A schema may also contain an unrelated
    # legacy definition with all the expected fields.
    data = schema.get("properties", {}).get("data", {})
    ref = data.get("items", {}).get("$ref")
    prefix = "#/definitions/"
    if data.get("type") != "array" or not isinstance(ref, str) or not ref.startswith(prefix):
        raise SystemExit("Incompatible thread/items/list data reference")
    entry = schema.get("definitions", {}).get(ref.removeprefix(prefix), {})
    if not {"turnId", "item", "startedAtMs", "completedAtMs"} <= entry.get("properties", {}).keys():
        raise SystemExit("Incompatible thread/items/list entry fields")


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
    verify_item_page(json.loads((args.schema / "v2/ThreadItemsListResponse.json").read_text()))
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
