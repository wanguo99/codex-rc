"""INT-061: keep the original W23-014 browser checks and record both exit paths.

This standalone entry accepts no target, browser script, server or account input.
The Python fixture owns both the temporary HTTPS origin and the in-memory terminal.
"""

import argparse
import asyncio
from collections import Counter
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ERRORS = {
    "uncaught": b"triggerUncaughtException",
    "unhandled": b"UnhandledPromiseRejection",
    "timeout": b"TimeoutError",
    "routeFetch": b"route.fetch:",
    "routeFulfill": b"route.fulfill:",
    "targetClosed": b"TargetClosedError",
    "bindingFrame": b"binding_pair.mjs:",
    "cancelled": b"NS_BINDING_ABORTED",
    "reset": b"ECONNRESET",
}
MENU = "FE13.binding.menu"
CHECKS = [MENU, "W23-014", "FE3.account.scope"]


class Channels:
    """Count terminal WSS accepts/returns. Never retain payload, headers or close reasons."""

    def __init__(self, app, stats):
        self.app = app
        self.stats = stats

    async def __call__(self, scope, receive, send):
        if scope["type"] != "websocket" or scope["path"] != "/api/v2/terminal":
            return await self.app(scope, receive, send)

        peer = None

        async def watch():
            nonlocal peer
            message = await receive()
            if message["type"] == "websocket.disconnect":
                peer = message.get("code")
            return message

        async def count(message):
            if message["type"] == "websocket.close":
                self.stats["closeRequested" if message.get("code", 1000) == 1000 else "otherClose"] += 1
            await send(message)
            if message["type"] == "websocket.accept":
                self.stats["accepted"] += 1

        self.stats["started"] += 1
        index = self.stats["started"]
        await self.app(scope, watch, count)
        self.stats["returned"] += 1
        # Socket.close() can arrive before the server finalizer. If the bridge
        # returned on a control frame, ASGI still has the disconnect notification.
        if peer is None:
            try:
                await asyncio.wait_for(watch(), 2)
            except TimeoutError:
                pass
        self.stats[f"disconnect{index}"] = peer if peer in (1000, 1001, 1005, 1006) else -1


def classify(output, errors, code, legacy, expect, narrow):
    tags = [key for key, token in ERRORS.items() if token in errors]
    row = dict(nodeExit=code, output=bool(output), stderr=bool(errors), categories=tags)
    try:
        parsed = json.loads(output)
        engine = parsed.get("engine")
        row["engine"] = engine if engine in ("firefox", "chromium", "webkit") else "other"
        checks = parsed["checks"]
        viewport = {"width": 390, "height": 844} if narrow else {"width": 1360, "height": 840}
        input_kind = "touch" if narrow else "mouse"
        row["device"] = bool(checks) and all(
            item.get("viewport") == viewport and item.get("input") == input_kind for item in checks
        )
        ids = [item["id"] for item in checks]
        row["checks"] = [label if label in CHECKS else "other" for label in ids]
        stage = parsed.get("failed")
        if stage:
            row["failure"] = stage if stage in (*CHECKS, "login", "start") else "other"
            row["line"] = parsed.get("line") if type(parsed.get("line")) is int else None
            row["kind"] = (
                parsed.get("kind") if parsed.get("kind") in ("timeout", "assertion", "exception") else "other"
            )
        if not legacy:
            text = next(item["scope"] for item in checks if item["id"] == MENU)
            if text.startswith("绑定变化时自动退出"):
                row["menu"] = "automatic"
            elif text.startswith("已清空原摘要后手动关闭"):
                row["menu"] = "manual"
        row["validated"] = (
            code == 0
            and not errors
            and "failed" not in parsed
            and "boundary" not in parsed
            and row["engine"] != "other"
            and engine == (os.environ.get("PLAYWRIGHT_BROWSER") or "chromium")
            and row["device"]
            and ids == (CHECKS[1:] if legacy else CHECKS)
            and (legacy or row.get("menu") == expect)
        )
    except (KeyError, StopIteration, TypeError, ValueError, AttributeError):
        row["validated"] = False
    return row


async def observe(home, args):
    from codex_rc.server.web import create_app
    from runtime_pair import HERE, verify_dist
    import single_target
    from terminal_binding_pair import Binding
    import terminal_probe

    class ObservedBinding(Binding):
        verified = False
        checked = False

        def verify(self, mode):
            self.checked = True
            super().verify(mode)
            self.verified = True

    script = "terminal_binding_pair.mjs" if args.legacy else "fe13_binding_pair.mjs"
    host = ObservedBinding(home / "alpha", True)
    channels = Counter()
    report = {"legacy": args.legacy, "narrow": args.narrow, "channels": channels}
    failures = report["failures"] = []

    def observed_app(config):
        app = create_app(config)
        app.add_middleware(Channels, stats=channels)
        return app

    async def child(mode, port, cert, password, script, *, narrow):
        try:
            await run(mode, port, cert, password, script, narrow)
        except Exception:
            failures.append("launcher")

    async def run(mode, port, cert, password, script, narrow):
        assert mode == "python" and script in {"fe13_binding_pair.mjs", "terminal_binding_pair.mjs"}
        report["assets"] = await verify_dist(f"https://127.0.0.1:{port}", cert)
        node = await asyncio.create_subprocess_exec(
            "node",
            HERE / script,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            payload = json.dumps(dict(mode=mode, port=port, password=password, narrow=narrow)).encode()
            out, err = await asyncio.wait_for(node.communicate(payload), 120)
            result = report["browser"] = classify(out, err, node.returncode, args.legacy, args.menu, narrow)
            if result["nodeExit"] or not result["validated"]:
                failures.append("browser")
            if result["stderr"]:
                failures.append("stderr")
        except TimeoutError:
            failures.append("timeout")
        except Exception:
            failures.append("child")
        finally:
            if node.returncode is None:
                node.kill()
                await node.wait()
                failures.append("forcedExit")
            report["nodeExit"] = node.returncode
        # Defer every failure until single_target has also run the unmodified host verifier.

    try:
        with (
            patch.dict(os.environ, FE9_BINDING="config"),
            patch.object(single_target, "probe", child),
            patch.object(terminal_probe, "create_app", observed_app),
        ):
            await terminal_probe.exercise(home, lambda *_: host, script, args, None)
    except Exception:
        failures.append("postCheck" if host.checked and not host.verified else "fixture")
    report["service"] = dict(
        checked=host.checked,
        verified=host.verified,
        links=len(host.links),
        closed=sum(link.closed for link in host.links),
        sinks=len(host.sinks),
        bytes=sum(s.total for s in host.sinks),
        fresh=host.steps.count("fresh"),
        distinct=bool(
            getattr(host, "previous", None) and host.slots.get(1) and host.slots[1] != host.previous
        ),
    )
    if "browser" not in report:
        failures.append("missingReport")
    if not host.verified:
        failures.append("service")
    if (
        any(channels[key] != 2 for key in ("started", "accepted", "returned", "closeRequested"))
        or channels["otherClose"]
        or any(channels[f"disconnect{i}"] not in (1000, 1001, 1005) for i in (1, 2))
    ):
        failures.append("channels")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--menu", choices=["automatic", "manual"], default="automatic")
    parser.add_argument(
        "--legacy", action="store_true", help="Observe the frozen manual-click baseline separately"
    )
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    args.simulation = True
    with TemporaryDirectory(prefix="t03-") as tmp:
        report = asyncio.run(observe(Path(tmp), args))
    print(json.dumps(report, separators=(",", ":")), flush=True)
    return int(bool(report["failures"]))


if __name__ == "__main__":
    raise SystemExit(main())
