"""Consistency and failure-mode checks for the inventory tools, using a disposable lab."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tools"))
import book  # noqa: E402
import contracts  # noqa: E402
import ledger  # noqa: E402
import observations  # noqa: E402
import proof  # noqa: E402
import report  # noqa: E402
import snapshot  # noqa: E402


class Inventory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = snapshot.check_area(sys.argv[1])
        cls.root = cls.lab / "original"
        cls.scan = contracts.read(cls.lab / "scan.json")
        cls.links = contracts.mappings(cls.root, cls.scan["catalog"])
        cls.entries = book.records(HERE / "entries.jsonl")
        cls.records = book.records(HERE / "source-ledger.jsonl")
        cls.results = book.records(HERE / "test-evidence.jsonl")
        cls.controls = book.records(HERE / "control-evidence.jsonl")
        cls.summary = proof.verify(cls.root, cls.entries, cls.links, cls.results)

    def test_coordinates(self):
        for text in [
            "frontend/index.html:0",
            "frontend/index.html:6-4",
            "frontend/index.html:999999",
            "frontend/../README.md:1",
            "frontend/index.html:-1",
        ]:
            with self.subTest(ref=text), self.assertRaises(ValueError):
                contracts.validate_ref(self.root, text)

    def test_missing_and_duplicate_entries(self):
        first = self.entries[0]
        for item in [
            dict(first, id=self.entries[1]["id"]),
            dict(first, checks=[]),
            dict(first, sources=[]),
            dict(first, transport=["H999"]),
            dict(first, transport=["H083"]),
        ]:
            with self.assertRaises(ValueError):
                book.prepared(self.root, self.scan, [item, *self.entries[1:]], self.links)
        with self.assertRaisesRegex(ValueError, "Duplicate entry"):
            book.prepared(
                self.root,
                self.scan,
                [first, dict(first, id=self.entries[1]["id"]), *self.entries[2:]],
                self.links,
            )

    def test_bad_range_or_blob(self):
        start = next(i for i, r in enumerate(self.records) if r["record"] == "remove")
        for at, delta in [
            (0, dict(blob="0" * 40)),
            (start, dict(sha256="0" * 64)),
            (start, dict(start=0)),
            (start, dict(bytes=0)),
            (start, dict(group=0)),
        ]:
            with self.assertRaises(ValueError):
                rows = self.records.copy()
                rows[at] = dict(rows[at], **delta)
                ledger.inspect(rows, self.root)
        with self.assertRaises(ValueError):
            ledger.inspect(self.records[:-1], self.root)

    def test_replay_refuses_changed_copy_before_removal(self):
        # No deletion or mutation of the caller's lab. Only create a new scratch folder.
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp).resolve()
            shutil.copytree(self.root / "frontend", local / "original/frontend")
            expendable = local / "remaining/frontend"
            shutil.copytree(local / "original/frontend", expendable)
            file = expendable / "index.html"
            data = file.read_bytes() + b"\n"
            file.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "Changed copy"):
                ledger.replay(local, self.records)
            self.assertEqual(file.read_bytes(), data)
            self.assertEqual(sum(p.is_file() for p in expendable.rglob("*")), 326)
            self.assertFalse((local / "remaining/removed.jsonl").exists())

    def test_competing_bindings(self):
        node = dict(nodes=[[5, 5, "v-on", '@click="task"']])
        key = ("fake", 5, "@click")
        for mappings in [{}, {key: ["W01-002"]}]:
            with self.assertRaises(ValueError):
                ledger.anchors("fake", node, {5: {"W01-001"}}, mappings, False)

    def test_missing_control_or_event(self):
        for data in [
            self.controls[:-1],
            [self.controls[0], dict(self.controls[1], observed={}), *self.controls[2:]],
        ]:
            with self.assertRaises(ValueError):
                observations.validate(self.scan, data)

    def test_changed_suite_or_missing_channel(self):
        for bad in [
            dict(self.results[1], passed=False),
            dict(self.results[1], ok=1000000),
            dict(self.results[1], source="changed"),
        ]:
            with self.assertRaises(ValueError):
                proof.verify(self.root, self.entries, self.links, [self.results[0], bad, *self.results[2:]])
        rows = [
            dict(row, routes=[r for r in row["routes"] if r != "T00"]) if row["record"] == "suite" else row
            for row in self.results
        ]
        with self.assertRaisesRegex(ValueError, "WebSocket"):
            proof.verify(self.root, self.entries, self.links, rows)

    def test_python_handlers_are_not_merged_by_url_group(self):
        # P02 has three different Python implementations.
        keep = []
        for item in self.results:
            if item["record"] == "python":
                handlers = [v for v in item["handlers"] if v[2] != "manifest"]
                if len(handlers) != len(item["handlers"]):
                    routes = [
                        key
                        for key in item["routes"]
                        if key != "P02" or any(v[2] in {"service_worker", "icon"} for v in handlers)
                    ]
                    item = dict(item, handlers=handlers, routes=routes)
            keep.append(item)
        with self.assertRaisesRegex(ValueError, "Missing Python handler"):
            proof.verify(self.root, self.entries, self.links, keep)

    def test_bare_driver_does_not_count_as_an_entry(self):
        for evidence in [dict(runs={"workspace": [12, []]}, observed={}), dict(runs={}, observed={})]:
            with self.assertRaises(ValueError):
                proof.status(dict(id="W00-001", checks=["ref"]), dict(checks={"ref": evidence}))

    def test_cross_platform_temp_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            lab = Path(tmp).resolve()
            (lab / "logs").mkdir()
            path = lab / "coverage/review.ab_c12"
            path.mkdir(parents=True)
            marker = lab / "logs/review.coverage"
            marker.write_text(path.name + "\n")
            self.assertEqual(proof.directory(lab, "review"), path)
            for wrong in ["wrong.ab_c12", "review.abc/sub", "../review.ab_c12", "review."]:
                marker.write_text(wrong)
                with self.assertRaises(ValueError):
                    proof.directory(lab, "review")

    def test_tap_totals_must_include_every_case(self):
        ok = "# tests 2\n# pass 2\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
        proof.verify_tap(ok, "sample", 2)
        for invalid in [
            ok + ok,
            ok.replace("tests 2", "tests 3"),
            ok.replace("todo 0", "todo 1"),
            ok.replace("skipped 0", ""),
        ]:
            with self.assertRaisesRegex(ValueError, "Incomplete TAP"):
                proof.verify_tap(invalid, "sample", 2)

    def test_lost_driver_or_part_of_assertions(self):
        before = dict(
            suites={},
            python={},
            checks={
                "area": dict(
                    runs={"workspace": [1, [[2, 3], [3, 1]]]}, observed={"workspace": [[4, "条件等待行"]]}
                )
            },
        )
        proof.ensure_repeated(before, before)
        for change in [dict(observed={}), dict(runs={"workspace": [1, [[2, 3]]]})]:
            after = dict(suites={}, python={}, checks={"area": dict(before["checks"]["area"], **change)})
            with self.assertRaisesRegex(ValueError, "test line not repeated"):
                proof.ensure_repeated(before, after)

    def test_additional_check_or_declaration_needs_a_reference(self):
        path = next(iter(self.scan["supplements"]))
        for changes in [dict(locations=[[999999, 999999]]), dict(markers=[[999999, ["absent"]]])]:
            cases = self.scan["supplements"].copy()
            cases[path] = dict(cases[path], **changes)
            with self.assertRaisesRegex(ValueError, "Unlinked"):
                proof.supplements(dict(supplements=cases), self.summary)

    def test_unresolved_link_or_repeated_anchor(self):
        for case in ["[缺失](unknown.md)", "[缺失](#tbd)", '<a id="x"></a><a id="x"></a>']:
            with self.assertRaises(ValueError):
                report.check_links({"README.md": "# Test\n" + case})

    def query(self, *args, valid=True):
        result = subprocess.run(
            [sys.executable, "-B", HERE / "tools/query.py", *args, "--json"],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0 if valid else 2, result.stderr)
        if valid:
            return json.loads(result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_query_binding_and_python(self):
        key = self.query("--binding", "@keydown.esc.stop", "--source", "AccountProfile:35")
        self.assertEqual([r["id"] for r in key["entries"]], ["W03-080"])
        self.assertTrue(key["bindings"][0]["observed"])
        scripts = self.query("--python", "server/controls.py:601", "--domain", "W17")
        self.assertTrue(scripts["entries"])
        self.assertTrue(all(r["id"].startswith("W17-") for r in scripts["entries"]))
        self.assertTrue(self.query("--test", "V0001")["entries"])

    def test_query_api_filters(self):
        rows = self.query("--api", "H053", "--direct")
        self.assertTrue(rows["entries"])
        self.assertTrue(all("H053" in r["transport"] for r in rows["entries"]))
        self.assertFalse(self.query("--api", "H083", "--direct")["entries"])
        self.assertEqual(self.query("--api", "H083")["entries"][0]["id"], "W10-230")
        for args in [
            ("--direct",),
            ("--api", "H999"),
            ("--test", "Y000"),
            ("W00-999",),
            ("--source", "RcApp:9-3"),
        ]:
            self.query(*args, valid=False)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python3 -B test_inventory.py LAB")
    unittest.main(argv=[sys.argv[0]], verbosity=2)
