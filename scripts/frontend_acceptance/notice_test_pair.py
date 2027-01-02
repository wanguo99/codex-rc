"""Check H041 on a temporary Python origin. Every provider attempt ends in a recorder."""

import argparse
import asyncio
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from codex_rc.server import notifications
from runtime_pair import python_pair


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    if not __debug__:
        raise SystemExit("Use Python assertions")
    # The keyboard and response-fault variants run before the touch device.
    planned = [201] * 6 + [410, 200, 201, 404, 200]
    sent = []
    prepared = []
    original = notifications.web_request

    def prepare(key, subscription, payload):
        prepared.append(
            (
                payload.get("device"),
                payload.get("ticket") == "" and payload.get("body") == notifications.MESSAGES["test"],
            )
        )
        return original(key, subscription, payload)

    def intercept(url, headers, body):
        status = planned[len(sent)] if len(sent) < len(planned) else 503
        if status == 200:
            value = json.loads(body)
            valid = (
                url == "https://api.day.app/push"
                and set(value) == {"device_key", "title", "body"}
                and value["body"] == notifications.MESSAGES["test"]
            )
        else:
            valid = (
                url.startswith("https://web.push.apple.com/fixture-")
                and headers.get("Content-Encoding") == "aes128gcm"
                and bool(body)
            )
        sent.append(status if valid else 0)
        return status

    with (
        tempfile.TemporaryDirectory(prefix="fe-test-") as directory,
        patch.object(notifications, "post", intercept),
        patch.object(notifications, "web_request", prepare),
    ):
        asyncio.run(python_pair(Path(directory), "notice_test_pair.mjs"))
    assert sent == planned and len(prepared) == 9 and all(device and ok for device, ok in prepared)
    first, second = prepared[0], prepared[-1]
    assert first != second and prepared == [first] * 7 + [second] * 2


if __name__ == "__main__":
    main()
