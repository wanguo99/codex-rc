"""Check the isolated FE9 runner without starting any service, browser or terminal."""

from collections import Counter
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import unittest
from unittest.mock import patch

from scripts.frontend_acceptance import terminal_scenarios as suite


class TerminalScenarios(unittest.TestCase):
    def test_inventory(self):
        cases = list(suite.trials())
        self.assertEqual((len(set(cases)), len({t.scenario for t in cases})), (261, 44))
        self.assertEqual(
            Counter((t.backend, t.mode) for t in cases),
            {("python", "off"): 12, ("python", "simulation"): 237, ("rust", "off"): 12},
        )
        self.assertEqual(Counter(t.engine for t in cases), dict.fromkeys(suite.ENGINES, 87))
        hits = Counter(k for t in cases for _, k in t.expected().elements() if k.startswith("W23-"))
        self.assertEqual((len(hits), hits.total(), hits["W23-352"]), (670, 2678, 1))

    def test_unsupported_selections_never_start_a_child(self):
        with patch.object(suite, "execute") as invoke, redirect_stderr(StringIO()):
            for flags in (
                "",
                "--backend rust --scenario detach --viewport all --engine all",
                "--backend python --scenario native --viewport desktop --engine chromium",
            ):
                with self.assertRaises(SystemExit) as error:
                    suite.main(["run", *flags.split()])
                self.assertEqual(error.exception.code, 2)
            invoke.assert_not_called()

    def test_build_cannot_exchange_compressed_variants_between_files(self):
        with TemporaryDirectory() as tmp:
            dist = Path(tmp)
            for name in ("index.html", "sw.js", "index.html.br", "sw.js.gz"):
                (dist / name).write_bytes(b"fixture")
            with self.assertRaises(ValueError):
                suite.build_info(dist)

    def test_reports(self):
        trial = suite.Trial("status.off", "python", "webkit", "narrow")

        def check(key, path):
            script = suite.BASE / path
            lines = (suite.ROOT / script).read_text().splitlines()
            line = next(i + 1 for i, text in enumerate(lines) if text.strip().startswith("check("))
            return dict(
                id=key,
                input="touch",
                check=f"{script}:{line}",
                viewport=dict(width=390, height=844),
                scope="fixture private note",
            )

        data = dict(engine="webkit", backend="python", browserVersion="27.2", manifestSha256="a" * 64)
        build = {"manifestSha256": data["manifestSha256"]}
        item = check("W23-002", "terminal_status_pair.mjs")
        guard = check(suite.GUARD, "registry_fixture.mjs")
        data["checks"] = [item, guard]
        safe = suite.verify(trial, build, data)
        self.assertNotIn("private note", json.dumps(safe))
        for change in (
            dict(engine="chromium"),
            dict(backend="rust"),
            dict(rejected={}),
            dict(boundary={}),
            dict(failed="W23-002"),
            dict(manifestSha256="b" * 64),
            dict(checks=[guard]),
            dict(checks=[item, item]),
            dict(checks=[dict(item, input="mouse"), guard]),
            dict(checks=[dict(item, check=guard["check"]), guard]),
        ):
            with self.subTest(keys=tuple(change)), self.assertRaises(ValueError):
                suite.verify(trial, build, data | change)
        # A browser report may be complete before the in-memory bridge rejects a frame.
        for code, payload in ((1, json.dumps(data).encode()), (0, b"bad output")):
            result = subprocess.CompletedProcess([], code, payload)
            with patch.object(suite.subprocess, "run", return_value=result):
                out = suite.execute(trial, build, None)
            self.assertFalse(out["ok"])
            self.assertNotIn("checks", out)
            self.assertNotIn("bad output", json.dumps(out))
