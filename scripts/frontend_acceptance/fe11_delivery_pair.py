"""Exercise serial messages from H086 through H096 to a private synthetic native fixture."""

import argparse
import asyncio
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_echo_pair
import delivery_retry_pair
import delivery_scope_pair
import delivery_shortcuts_pair
from receipt_targets_pair import run as run_targets
from single_target import run

SCRIPT = "fe11_delivery_pair.mjs"
RULES = {
    "shortcuts": (delivery_shortcuts_pair.ShortcutDelivery, delivery_shortcuts_pair.CASES),
    "echo": (delivery_echo_pair.Echo, delivery_echo_pair.CASES),
    "retry": (delivery_retry_pair.Rejected, delivery_retry_pair.CASES),
    "scope": (delivery_scope_pair.InputScope, delivery_scope_pair.ORDERS),
}
CASES = tuple(group + "-" + variant for group, (_, variants) in RULES.items() for variant in variants)


def native_result(hosts, digest):
    # Called only after the original fixture has checked exact native arguments,
    # expected method counts, input text, thread, turn, responses and final state.
    ids = [
        frame["params"]["clientUserMessageId"]
        for host in hosts
        for frame in host.frames
        if frame.get("method") in ("turn/start", "turn/steer")
    ]
    return sha256("\n".join(ids).encode()).hexdigest() == digest


async def compare(home, binary, narrow, case):
    group, variant = case.split("-", 1)
    target, _ = RULES[group]
    evidence = home / "delivery.digest"
    captures = []

    def factory(*args):
        owner = target(*args)
        captures.extend(owner.hosts if group == "scope" else [owner])
        return owner

    env = {"RC_FE11_DELIVERY": group, "RC_TASK_SCENARIO": variant, "RC_FE11_NATIVE": str(evidence)}
    output = StringIO()
    try:
        with patch.dict(os.environ, env), redirect_stdout(output):
            if group == "scope":
                await run_targets(home, binary, narrow, variant, factory, SCRIPT)
            else:
                await run(home, binary, narrow, lambda root: factory(root, variant), SCRIPT)
        report = json.loads(output.getvalue())

        def check(ident, valid, scope):
            assert valid, ident
            ref = f"scripts/frontend_acceptance/fe11_delivery_pair.py:{sys._getframe(1).f_lineno}"
            report["serviceChecks"] = [{"id": ident, "check": ref, "scope": scope}]

        check(
            "FE11.delivery.native",
            len(captures) == (2 if group == "scope" else 1) and native_result(captures, evidence.read_text()),
            "原生夹具核对调用方法、顺序、次数、输入和终态，实际接收的操作编号序列与浏览器预期完全一致",
        )
    except Exception:
        if output.getvalue():
            partial = json.loads(output.getvalue())
            partial.setdefault("failed", "native")
            print(json.dumps(partial, ensure_ascii=False))
        raise
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, required=True)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    executable = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with TemporaryDirectory(prefix="fe11-") as directory:
        asyncio.run(compare(Path(directory), executable, args.narrow, args.case))
