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
    "account/read",
    "account/rateLimits/read",
    "account/usage/read",
    "thread/queue/list",
    "thread/queue/add",
    "thread/queue/update",
    "thread/queue/delete",
    "thread/queue/reorder",
    "thread/queue/start",
    "thread/start",
    "thread/goal/get",
}
NOTIFICATIONS = {
    "serverRequest/resolved",
    "thread/settings/updated",
    "thread/tokenUsage/updated",
    "account/rateLimits/updated",
    "thread/queue/changed",
    "thread/deleted",
    "thread/archived",
    "thread/unarchived",
    "account/updated",
    "model/rerouted",
}
FIELDS = {
    "ThreadSettingsUpdateParams": {"threadId", "model", "effort", "serviceTier"},
    "ThreadDeleteParams": {"threadId"},
    "ThreadListParams": {"currentAccountOnly", "includedThreadIds", "archived", "ancestorThreadId"},
    "ThreadItemsReadParams": {"threadId", "turnId", "itemIds"},
    "ThreadQueueAddParams": {"threadId", "clientUserMessageId", "input"},
    "ThreadStartParams": {"cwd"},
    "ThreadTokenUsageUpdatedNotification": {"threadId", "tokenUsage"},
    "GetAccountRateLimitsResponse": {"rateLimits", "rateLimitsByLimitId"},
}


def declared(path):
    schema = json.loads(path.read_text())
    return {m for x in schema["oneOf"] for m in x.get("properties", {}).get("method", {}).get("enum", [])}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--schema", type=Path, default=Path(".local/protocol"))
    args = parser.parse_args()
    for file, expected in [("ClientRequest.json", METHODS), ("ServerNotification.json", NOTIFICATIONS)]:
        missing = expected - declared(args.schema / file)
        if missing:
            raise SystemExit("Incompatible methods: " + ", ".join(sorted(missing)))
    for name, fields in FIELDS.items():
        schema = json.loads((args.schema / "v2" / f"{name}.json").read_text())
        if fields - set(schema.get("properties", {})):
            raise SystemExit("Incompatible schema: " + name)
    print(
        f"PASS: {len(METHODS)} RPC methods, {len(NOTIFICATIONS)} notifications and {len(FIELDS)} field contracts"
    )


if __name__ == "__main__":
    main()
