"""Check the fixed selection scripts and synthetic TAP only. Never start Node or a browser."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import selection_observation as lab


def sample(engine="chromium", failed=()):
    text = ["TAP version 13"]
    for index, name in enumerate(lab.VIEWS.values(), 1):
        title = f"{name} · quick actions and selected chat · {engine}"
        status = "not ok" if index in failed else "ok"
        text.extend([f"# Subtest: {title}", f"{status} {index} - {title}"])
        if index in failed:
            text.extend(
                [
                    "  ---",
                    "  error: private",
                    "  stack: |-",
                    "    at private (file:///private/fe11_catalog_highlight.mjs:156:9)",
                    "  ...",
                ]
            )
    text.extend(
        [
            "1..2",
            "# tests 2",
            "# suites 0",
            f"# pass {2 - len(failed)}",
            f"# fail {len(failed)}",
            "# cancelled 0",
            "# skipped 0",
            "# todo 0",
            "# duration_ms 12.345",
        ]
    )
    return ("\n".join(text) + "\n").encode()


def receipt(data, code=0, engine="chromium", stderr=b""):
    return lab.receipt(engine, subprocess.CompletedProcess([], code, data, stderr))


class Selection(unittest.TestCase):
    def test_published_selection_uses_both_fixed_web_builds(self):
        folder = lab.ROOT / "docs/acceptance/007"
        data = json.loads((folder / "selection.json").read_bytes())
        matrix = json.loads((folder / "matrix.json").read_bytes())
        self.assertEqual(data["batch"], matrix["batch"])
        self.assertEqual(data["pins"], {n: b["commit"] for n, b in matrix["branches"].items()})
        self.assertEqual(data["script"], lab.SCRIPT_SHA)
        self.assertEqual(data["runner"], lab.digest(Path(lab.__file__)))
        self.assertEqual(data["scope"], "browser-mock")
        self.assertIs(data["serviceTested"], False)
        self.assertEqual(data["cases"], lab.VIEWS)
        self.assertEqual(set(data["groups"]), set("AB"))
        for group, records in data["groups"].items():
            proof = matrix["groups"][group]
            self.assertEqual(records["run"], proof["run"])
            self.assertEqual(records["webSha256"], proof["frontendSha256"])
            self.assertEqual([r["engine"] for r in records["results"]], list(lab.ENGINES))
            for row in records["results"]:
                self.assertTrue(row["complete"] and row["passed"] and row["exit"] == 0)
                self.assertEqual(row["views"], {name: {"passed": True} for name in lab.VIEWS})

    def test_exact_script_and_both_group_specific_mock_projections(self):
        pins, _ = lab.frozen("007")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for g, (origin, checksum) in lab.MOCKS.items():
                directory = root / g
                modules = lab.project(directory, g, pins[lab.FE])
                self.assertEqual(len(modules), 7)
                self.assertEqual(lab.key(modules), checksum)
                for path in modules:
                    self.assertEqual(
                        (directory / "frontend" / path).read_bytes(),
                        lab.git(lab.ROOT, "show", f"{pins[lab.FE]}:{origin}/{path}"),
                    )
                self.assertEqual(
                    (directory / lab.SCRIPT).read_bytes(),
                    lab.git(lab.ROOT, "show", f"{pins[lab.FE]}:{lab.SCRIPT}"),
                )
            with patch.object(lab, "git", return_value=b"changed"), self.assertRaises(ValueError):
                lab.project(root / "other", "A", pins[lab.FE])

    def test_mixed_outcomes_are_scoped_to_their_view_without_disclosing_tap(self):
        for engine in lab.ENGINES:
            for failed in ((), (1,), (2,), (1, 2)):
                row = receipt(sample(engine, failed), int(bool(failed)), engine)
                self.assertTrue(row["complete"])
                self.assertIs(row["passed"], not failed)
                for i, view in enumerate(lab.VIEWS, 1):
                    self.assertEqual(row["views"][view]["passed"], i not in failed)
                    self.assertEqual(row["views"][view].get("stackLines", []), [156] if i in failed else [])
                self.assertNotIn("private", json.dumps(row))

    def test_no_pass_for_incomplete_or_inconsistent_process_evidence(self):
        raw = sample()
        for row in (
            receipt(raw, engine="webkit"),
            receipt(raw + raw),
            receipt(raw.replace(b"W08-071", b"W08-072")),
            receipt(raw.replace(b"ok 2", b"ok 1")),
            receipt(raw.replace(b"1..2", b"1..1")),
            receipt(raw.replace(b"# todo 0", b"# todo 1").replace(b"# pass 2", b"# pass 1")),
            receipt(raw.replace(b"# skipped 0", b"# skipped 1").replace(b"# pass 2", b"# pass 1")),
            receipt(sample(failed=(1,)), code=0),
            receipt(raw, code=1),
            receipt(raw, code=124),
            receipt(raw, stderr=b"private"),
            receipt(b"\xff"),
        ):
            self.assertFalse(row["complete"] or row["passed"])
            self.assertNotIn("views", row)
            self.assertNotIn("private", json.dumps(row))

    def test_host_reports_every_engine_and_keeps_initial_failures(self):
        _, published = lab.frozen("007")
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            root = Path(tmp).resolve()
            inputs = {g: (root / (g + "-web"), root / "modules", "1.65.0") for g in "AB"}
            for web, _, _ in inputs.values():
                web.mkdir()
            for sub in ("browsers", "modules"):
                (root / sub).mkdir()
            deployments = {inputs[g][0]: {"sha256": published["groups"][g]["frontendSha256"]} for g in "AB"}
            replies = [
                subprocess.CompletedProcess([], int(bool(failed)), sample(e, failed), b"")
                for g in "AB"
                for e in lab.ENGINES
                for failed in [((2,) if g == "A" and e == "chromium" else ())]
            ]
            original = lab.subprocess.run
            seen = []

            def mock_run(cmd, **kwargs):
                if cmd[0] == "git":
                    return original(cmd, **kwargs)
                self.assertEqual(cmd[:4], ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"])
                self.assertEqual(
                    cmd[-5:], ["node", "--test", "--test-concurrency=1", "--test-reporter=tap", lab.SCRIPT]
                )
                self.assertEqual(kwargs["timeout"], 100)
                seen.append(kwargs["env"]["PLAYWRIGHT_BROWSER"])
                return replies.pop(0)

            output = root / "results"
            with (
                patch.object(lab, "pages", return_value=inputs),
                patch.object(lab, "manifest", side_effect=deployments.__getitem__),
                patch.object(lab.os, "geteuid", return_value=1000),
                patch.object(lab.sys, "platform", "linux"),
                patch.object(lab.subprocess, "run", side_effect=mock_run),
            ):
                status = lab.run(root / "matrix", root / "history", root / "browsers", output, lab.ENGINES)
            self.assertEqual(seen, list(lab.ENGINES) * 2)
            self.assertEqual(status, 1)
            report = json.loads((output / "report.json").read_bytes())
            self.assertFalse(report["serviceTested"])
            self.assertEqual(report["batch"], published["batch"])
            for group in "AB":
                result = report["groups"][group]
                self.assertEqual(result["run"], published["groups"][group]["run"])
                self.assertEqual(len(result["results"]), 3)
                for row in result["results"]:
                    self.assertEqual(row["passed"], (group, row["engine"]) != ("A", "chromium"))
                    self.assertEqual(row, json.loads((output / f"{group}-{row['engine']}.json").read_bytes()))


if __name__ == "__main__":
    unittest.main()
