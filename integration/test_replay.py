"""Fault injection for the paired harness. Never start a product or a real browser."""

from argparse import Namespace
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import replay
import replay_trace


class RunnerTests(unittest.TestCase):
    def test_borrowed_hooks_do_not_hide_the_entry_script(self):
        with patch.object(sys.modules["__main__"], "__file__", __file__, create=True):
            tools = replay.tool_digests([replay_trace.check, replay.selection, None])
        for name in (__file__, replay.__file__, replay_trace.__file__):
            self.assertEqual(tools[Path(name).name], replay.digest(Path(name)))

    def test_external_launcher_is_not_an_integration_tool(self):
        with patch.object(sys.modules["__main__"], "__file__", self.base / "private.py", create=True):
            self.assertNotIn("private.py", replay.tool_digests([]))

    def test_same_name_different_hooks_are_ambiguous(self):
        fake = self.base / "replay.py"
        fake.write_text("")
        with patch.object(replay.inspect, "getfile", return_value=str(fake)):
            with self.assertRaisesRegex(ValueError, "Ambiguous tool source"):
                replay.tool_digests([replay.selection])

    def test_external_hook_path_not_exported(self):
        external = self.base / "private.py"
        external.touch()
        link = self.base / "linked.py"
        link.symlink_to(__file__)
        for path in (external, link):
            with patch.object(replay.inspect, "getfile", return_value=str(path)):
                with self.assertRaisesRegex(ValueError, "^Unverified replay tool$"):
                    replay.tool_digests([replay.selection])

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.args = Namespace(
            groups=["A"],
            cases=["events"],
            views=["desktop"],
            engines=["chromium"],
            matrix=self.base / "matrix",
            output=self.base / "result",
            pins=self.base / "pins",
            browsers=self.base,
            explain=False,
        )
        self.keys = replay.selection(self.args, replay.paired.CASES)
        self.addCleanup(os.umask, os.umask(0o077))

    def test_duplicate_and_empty(self):
        for invalid in (["A", "A"], [], ["AB"]):
            self.args.groups = invalid
            with self.assertRaises(ValueError):
                replay.selection(self.args, replay.paired.CASES)

    def test_short_private_socket_directories_with_long_fixture_paths(self):
        long_base = self.base / ("资料" * 20)
        long_base.mkdir()
        with replay.runtime_temp(long_base) as first, replay.runtime_temp(long_base) as second:
            self.assertNotEqual(first, second)
            self.assertEqual(Path(first).stat().st_mode & 0o777, 0o700)
            self.assertLess(len(os.fsencode(Path(first) / ("t" * 63) / "target.sock")), 108)
        self.assertFalse(Path(first).exists())
        self.assertFalse(Path(second).exists())
        self.assertTrue(long_base.is_dir())

    def test_setup_clues_do_not_copy_private_paths(self):
        for label, cause in (
            ("socketPath", b"OSError: AF_UNIX path too long"),
            ("storageFull", b"OSError: [Errno 28] No space left on device"),
        ):
            self.assertEqual(replay.diagnostics(cause + b": private-input"), {"clues": [label]})

    def test_no_overwrite_even_on_racing_start(self):
        def conflict(_):
            self.args.output.mkdir()
            raise ValueError("first process owns this folder")

        with patch.object(replay.paired, "read_pins", conflict):
            with self.assertRaises(ValueError):
                replay.run(self.args)
        self.assertFalse(list(self.args.output.iterdir()))
        with self.assertRaises(ValueError):
            replay.run(self.args)

    def test_source_failure_marks_every_case_unexecuted(self):
        with patch.object(replay.paired, "read_pins", side_effect=ValueError("private details")):
            with self.assertRaises(ValueError):
                replay.run(self.args)
        run = (self.args.output / "run.json").read_text()
        self.assertNotIn("private details", run)
        self.assertEqual(json.loads(run)["state"], "failed")
        self.assertEqual(self.states(self.args.output), ["not-run", "not-run"])

    def states(self, folder):
        return [json.loads(line)["state"] for line in (folder / "attempts.jsonl").read_text().splitlines()]

    def test_interrupt_and_partial_success(self):
        for interrupted, expected in ((True, "interrupted"), (False, "tool-error")):
            folder = self.base / expected
            folder.mkdir()
            journal = replay.Journal(folder, self.keys)
            journal.emit(self.keys[0], "started")
            journal.finish(interrupted)
            self.assertEqual(self.states(folder), ["started", expected, "not-run"])
            self.assertTrue(journal.failed)
            with self.assertRaises(ValueError):
                journal.emit(self.keys[0], "passed")

    def test_rejected_extra_check_cannot_be_collected_as_pass(self):
        journal = replay.Journal(self.base, self.keys)
        ledger = self.base / "results.jsonl"
        ledger.write_text('{"passed":true}\n')
        journal.emit(self.keys[0], "passed")
        journal.emit(self.keys[1], "extra-check-failed")
        journal.finish()
        self.assertFalse(ledger.exists())
        self.assertTrue((self.base / "base-results.jsonl").exists())
        self.assertEqual(json.loads((self.base / "run.json").read_text())["state"], "failed")

    def test_success_needs_correlated_evidence(self):
        matched = [[0, 1, "request", 1, "H045"], [1, 1, "response", 1, 200]]
        for bad in ([], matched[:1], matched + [[2, 1, "crash"]]):
            with self.assertRaises(ValueError):
                replay_trace.check(bad, successful=True)
        self.assertEqual(replay_trace.check(matched, successful=True), matched)

    def test_exit_and_sigterm(self):
        self.assertEqual(replay.execute([sys.executable, "-c", "raise SystemExit(73)"]).returncode, 73)
        old = signal.getsignal(signal.SIGTERM)
        with self.assertRaises(KeyboardInterrupt), replay.interruptible():
            os.kill(os.getpid(), signal.SIGTERM)
        self.assertEqual(signal.getsignal(signal.SIGTERM), old)

    def test_timeout_and_no_leaked_exception(self):
        info = replay.diagnostics(b'RC_NODE [1,false,["timeout","uncaught"]]\nAssertionError: private')
        self.assertNotIn("private", str(info))
        self.assertEqual(info["clues"], ["timeout", "uncaught"])
        self.assertEqual(info["wrapperClues"], ["assertion"])
        self.assertEqual(replay.diagnostics(b'RC_NODE [0,true,["private"]]'), {"clues": []})

    def test_request_identity_not_url_or_fifo(self):
        rows = [
            [0, 1, "request", 1, "H086"],
            [0, 1, "request", 2, "H086"],
            [1, 1, "socket", 3],
            [3, 1, "response", 2, 401],
            [4, 1, "framereceived", 3],
            [6, 1, "response", 1, 200],
        ]
        self.assertEqual(replay_trace.check(rows), rows)
        for wrong in (
            [7, 2, "failed", 1],
            [7, 1, "response", 1, 200],
            [7, 2, "close", 3],
            [7, 1, "request", 1, "H086"],
            [2, 1, "console"],
            [7, 1, "console", "private"],
            [7, 1, "request", 4, "/api/v2/session"],
        ):
            with self.assertRaises(ValueError):
                replay_trace.check([*rows, wrong])

    def test_cached_source_is_pristine_and_separate(self):
        installs = []

        def fake(folder, target, version, group, matrix, browsers):
            installs.append(group)
            src = folder / "src"
            src.mkdir(parents=True)
            (src / "fixture").write_text("original")
            return src, {"HOME": str(folder / "home")}

        cache = replay.FixtureCache(self.base / "cache", "ABCD")
        version = {"batch": "one", "sources": {n: {"tree": n} for n in ("frontend", "rust-frontend")}}
        with patch.object(replay.paired, "prepare", fake):
            for group in "ABCD":
                folder = self.base / "run" / group
                src, env, reused = cache.prepare(
                    folder, None, version, group, None, None, {"frontendSha256": "same"}
                )
                self.assertEqual(reused, group in "CD")
                self.assertEqual(env["HOME"], str(folder / "home"))
                self.assertEqual((src / "fixture").read_text(), "original")
                (src / "fixture").write_text("changed")
        self.assertEqual(installs, ["A", "B"])

    def test_protocol_trace_is_value_free(self):
        if not shutil.which("node"):
            self.skipTest("Node required")
        (self.base / "replay_routes.mjs").write_text(
            "export const routes = [['H027','GET',['','api','v2','session']]]"
        )
        (self.base / "trace.mjs").write_bytes(Path(replay_trace.__file__).with_suffix(".mjs").read_bytes())
        out = self.base / "events"
        subprocess.run(
            [
                "node",
                "--input-type=module",
                "-e",
                """
          import { watch } from './trace.mjs'
          import { EventEmitter } from 'node:events'
          const p = new EventEmitter(), w = new EventEmitter()
          watch(p, 'https://example.invalid')
          const req = {url: () => 'https://example.invalid/api/v2/session?private', method: () => 'GET'}
          p.emit('request',req)
          p.emit('websocket',w)
          w.emit('framereceived',{payload:'private'})
          p.emit('response',{request:()=>req,status:()=>200})
          p.emit('console',{type:()=> 'error',text:()=> 'private'})
          w.emit('close')
        """,
            ],
            cwd=self.base,
            env={"PATH": os.environ["PATH"], "RC_TRACE_PATH": str(out)},
            check=True,
        )
        self.assertNotIn("private", out.read_text())
        self.assertEqual(len(replay_trace.check(json.loads(out.read_bytes()))), 6)
