"""Offline checks for the 001/007 A terminal probe. No service, network, SSH or terminal."""

import asyncio
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from batch import ROOT, git
import terminal_states as lab
import terminal_states_probe as probe


def raw(data):
    return (json.dumps(data, sort_keys=True) + "\n").encode()


def samples():
    return {name: dict(status="ok", counts=lab.expected(name)) for name in lab.CASES}


class TerminalStates(unittest.TestCase):
    def test_published_python_status_samples_keep_their_scope(self):
        cases, counts = lab.parse(raw(samples()), 0)
        for number in ("001", "007"):
            folder = ROOT / "docs/acceptance" / number
            evidence = json.loads((folder / "terminal-states.json").read_bytes())
            matrix = json.loads((folder / "matrix.json").read_bytes())
            self.assertEqual(evidence["number"], number)
            self.assertEqual(evidence["batch"], matrix["batch"])
            self.assertEqual(evidence["pins"], {k: v["commit"] for k, v in matrix["branches"].items()})
            self.assertEqual(evidence["run"], matrix["groups"]["A"]["run"])
            self.assertEqual(evidence["pythonTree"], matrix["sources"]["backend"]["tree"])
            self.assertEqual(evidence["terminalSha256"], lab.TERMINAL_SHA)
            self.assertEqual(evidence["cases"], cases)
            self.assertEqual(evidence["counts"], counts)
            self.assertEqual(
                evidence["tools"], {p.name: lab.digest(p) for p in (Path(lab.__file__), Path(probe.__file__))}
            )
            self.assertEqual(evidence["clock"], "synthetic-monotonic")
            self.assertFalse(evidence["realElapsedIdle"] or evidence["browser"])
            self.assertEqual(evidence["transport"], "in-memory-substitute")
            self.assertEqual(
                (evidence["group"], evidence["scope"], evidence["exit"]), ("A", "python-source-asgi", 0)
            )

    def test_pinned_source_and_missing_protocol_rows(self):
        source = git(ROOT, "show", f"{lab.MAIN}:{lab.TERMINAL}")
        self.assertEqual(sha256(source).hexdigest(), lab.TERMINAL_SHA)
        self.assertEqual(set(unittest.defaultTestLoader.getTestCaseNames(probe.States)), lab.CASES.keys())
        file = ROOT / "docs/comparison/001/protocols/websocket.tsv"
        with file.open() as stream:
            rows = {int(r["序号"]): r for r in csv.DictReader(stream, delimiter="\t")}
        self.assertEqual({v[0] for v in lab.CASES.values()}, {46, 51, 52, 53, 56, 62, 63})
        cases, counts = lab.parse(raw(samples()), 0)
        self.assertEqual(counts, {"ok": 7})
        for row in cases.values():
            definition = rows[row["row"]]
            self.assertEqual(definition["通道"], "terminal")
            self.assertEqual(definition["操作"], row["operation"])
            self.assertEqual(definition["消息"], "空闲超时错误" if row["row"] == 62 else row["label"])
        self.assertEqual(cases["test_notice"]["counts"]["warningAt"], [1740])
        self.assertEqual(cases["test_timeout"]["counts"]["timeoutAt"], [1800])
        self.assertEqual(cases["test_capacity"]["counts"]["released"], 33)

    def test_cannot_substitute_other_assembly_or_group(self):
        for number in ("001", "007"):
            path = ROOT / "docs/acceptance" / number
            matrix = json.loads((path / "matrix.json").read_bytes())
            version = json.loads((path / "versions.json").read_bytes())
            freeze = json.loads((path / "freeze.json").read_bytes())
            with (
                patch.object(lab, "context", return_value=(version, matrix["sources"], freeze)) as get,
                patch.object(lab, "checked_group", return_value=(None, matrix["groups"]["A"])) as build,
            ):
                pins, proof = lab.inputs(number, path)
                self.assertEqual(pins["main"], lab.MAIN)
                self.assertEqual(proof, matrix)
                self.assertEqual(build.call_args.args[-1], "A")
                build.return_value = None, matrix["groups"]["B"]
                with self.assertRaisesRegex(ValueError, "program"):
                    lab.inputs(number, path)
                get.return_value = version | dict(batch="other"), matrix["sources"], freeze
                with self.assertRaisesRegex(ValueError, "assembly"):
                    lab.inputs(number, path)
        with self.assertRaises(ValueError):
            lab.inputs("006", ROOT)

    def test_reject_unknown_or_incomplete_observations(self):
        base = samples()
        timeout = base["test_timeout"]["counts"]
        for replacement in (
            dict(status="ok"),
            dict(status="ok", counts=timeout | dict(timeoutAt=[1799])),
            dict(status="ok", counts=timeout | dict(warningAt=[1740, 1741])),
            dict(status="ok", counts=timeout | dict(errors=True)),
            dict(status="ok", counts=timeout | dict(released=1)),
            dict(status="failure", text="hidden"),
            dict(status="skip"),
        ):
            with self.assertRaises(ValueError):
                lab.parse(raw(base | {"test_timeout": replacement}), 0)
        with self.assertRaises(ValueError):
            lab.parse(raw(base), 1)
        with self.assertRaises(ValueError):
            lab.parse(raw(base) + b"noise", 0)
        with self.assertRaises(ValueError):
            lab.parse(raw({k: v for k, v in base.items() if k != "test_notice"}), 0)
        red = base | {"test_host": dict(status="error"), "test_notice": dict(status="failure")}
        rows, counts = lab.parse(raw(red), 1)
        self.assertEqual(counts, {"ok": 5, "failure": 1, "error": 1})
        self.assertNotIn("counts", rows["test_notice"])

    def test_isolation_and_bounded_execution(self):
        source = Path("/example")
        with patch.object(lab.subprocess, "run") as run:
            lab.sandbox(source)
        cmd, options = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual(cmd[:4], ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"])
        self.assertNotIn("--bind", cmd)
        self.assertIn(source, cmd)
        self.assertEqual(cmd[-1], "terminal_states_probe.py")
        self.assertEqual(options["timeout"], 45)
        self.assertEqual(options["stdin"], subprocess.DEVNULL)
        self.assertEqual(options["stderr"], subprocess.DEVNULL)
        self.assertEqual(options["env"]["HOME"], "/r")
        self.assertEqual(options["env"]["PYTHONPATH"], "backend")


class Substitutes(unittest.IsolatedAsyncioTestCase):
    async def test_manual_clock_and_stream_only(self):
        clock = probe.Clock()
        clock.schedule = [1739, 1740, 1799, 1800]
        for instant in list(clock.schedule):
            await clock.sleep(1)
            self.assertEqual(clock.now, instant)
        parked = clock.create_task(clock.sleep(1))
        await asyncio.wait_for(clock.parked.wait(), 1)
        self.assertFalse(parked.done())
        parked.cancel()
        await asyncio.gather(parked, return_exceptions=True)
        stream = probe.Transport(broken=True)
        process = await stream.create_process(None, term_size=(80, 24))
        with self.assertRaises(OSError):
            await process.stdout.read(32768)
        self.assertFalse(hasattr(process, "stdin"))

    async def test_synthetic_asgi_messages_only(self):
        async def stub(scope, receive, send):
            self.assertEqual(scope["type"], "websocket")
            self.assertEqual(scope["path"], "/api/v2/terminal")
            self.assertEqual(await receive(), {"type": "websocket.connect"})
            await send({"type": "websocket.accept", "subprotocol": probe.PROTOCOL})
            initial = json.loads((await receive())["text"])
            self.assertTrue(initial["defaultDirectory"])
            self.assertNotIn("slot", initial)
            await send({"type": "websocket.send", "text": '{"type":"ready"}'})
            self.assertEqual(json.loads((await receive())["text"]), {"type": "close"})
            await send({"type": "websocket.close", "code": 1000})

        peer = probe.Channel(stub, probe.Clock(), probe.Obj(device_id="d"), 1, "open")
        self.assertEqual(await peer.finish(close=True), [{"type": "ready"}])


if __name__ == "__main__":
    unittest.main()
