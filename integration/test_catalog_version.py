"""Verify historical 001 judgments and 001/007 E04 inputs without launching a browser."""

from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

import catalog_version as lab

FOLDER = lab.ROOT / "docs/acceptance/001"
INITIAL_DRIVER = "5b5d939ecff11fea085370a0f33c642074ffbabdd3e1a69877e57a297d9339cd"
VERIFIED_DRIVER = "3fc5ddc5df4055d6a7552e19826b328fc050aa114396afa25a4b3529aa4389b7"


def sample(name):
    return dict(name=name, stages=lab.expected(name), stage="selection", line=None)


class FrozenPages(unittest.TestCase):
    def test_reviewed_batches_and_fixture_entry(self):
        original, first = lab.frozen("001")
        pins, latest = lab.frozen("007")
        self.assertEqual(first["batch"], lab.BATCH)
        self.assertNotEqual(first["batch"], latest["batch"])
        self.assertEqual(pins["main"], original["main"])
        self.assertNotEqual(pins[lab.FE], original[lab.FE])
        self.assertEqual(lab.digest(Path(lab.__file__).with_suffix(".mjs")), lab.SCRIPT)
        files = {}
        for part in lab.FIXTURES:
            path = f"tests/{part}.mjs"
            files[path] = sha256(lab.git(lab.ROOT, "show", f"{pins['main']}:frontend/{path}")).hexdigest()
        self.assertEqual(lab.key(files), lab.MODULES)
        for group in "AB":
            a, b = first["groups"][group], latest["groups"][group]
            self.assertNotEqual(a["run"], b["run"])
            self.assertEqual(a["frontendSha256"] == b["frontendSha256"], group == "A")
        with self.assertRaises(ValueError):
            lab.frozen("006")
        with mock.patch.object(lab, "read_pins", return_value=original), self.assertRaises(ValueError):
            lab.frozen("007")
        with (
            mock.patch.object(lab, "digest", return_value=lab.MATRICES["001"][1]),
            self.assertRaises(ValueError),
        ):
            lab.frozen("007")

    def test_both_deployments_are_bound_before_any_observation(self):
        pins, matrix = lab.frozen("007")
        _, old = lab.frozen("001")
        folder = FOLDER.parent / "007"
        version = json.loads((folder / "versions.json").read_bytes())
        freeze = json.loads((folder / "freeze.json").read_bytes())
        source = (version, matrix["sources"], freeze)
        with (
            TemporaryDirectory() as tmp,
            mock.patch.object(lab, "context", return_value=source) as context,
            mock.patch.object(lab, "checked_group") as checked,
            mock.patch.object(lab, "manifest") as manifest,
        ):
            root = Path(tmp).resolve()
            history = root / "history"
            builds, deployments, bindings = {}, {}, {}
            for group, frontend in (("A", "frontend"), ("B", "rust-frontend")):
                proof = matrix["groups"][group]
                builds[group] = (root / group, proof)
                home = history / f"history-{group}-{matrix['batch']}"
                binding = dict(
                    group=group,
                    batch=version["batch"],
                    run=proof["run"],
                    sha256=proof["frontendSha256"],
                    commit=pins[lab.FE],
                    main=pins["main"],
                    python=version["sources"]["backend"]["tree"],
                    web=version["sources"][frontend]["tree"],
                )
                path = home / ".local/binding.json"
                path.parent.mkdir(parents=True)
                path.write_text(json.dumps(binding))
                bindings[group] = (path, binding)
                package = home / "frontend/node_modules/playwright/package.json"
                package.parent.mkdir(parents=True)
                package.write_text('{"version":"1.65.0"}')
                lock = lab.git(
                    lab.ROOT, "show", f"{version['sources'][frontend]['commit']}:{frontend}/package-lock.json"
                )
                (home / "frontend/package-lock.json").write_bytes(lock)
                for base in (root / group, home):
                    deployments[base / "frontend/dist"] = {"sha256": proof["frontendSha256"]}
            checked.side_effect = lambda _matrix, _source, group: builds[group]
            manifest.side_effect = deployments.__getitem__

            def pages():
                return lab.pages(root, history, pins, matrix)

            self.assertEqual(list(pages()), ["A", "B"])
            context.return_value = (version, matrix["sources"], freeze | {"versions": old["versions"]})
            with self.assertRaisesRegex(ValueError, "source or snapshot"):
                pages()
            context.return_value = source
            for group in "AB":
                target, proof = builds[group]
                builds[group] = (target, old["groups"][group])
                with self.assertRaisesRegex(ValueError, "Different E04 build"):
                    pages()
                builds[group] = (target, proof)
                path, original = bindings[group]
                for field in original:
                    path.write_text(json.dumps(original | {field: "changed"}))
                    with (
                        self.subTest(group=group, field=field),
                        self.assertRaisesRegex(ValueError, "dependency lab"),
                    ):
                        pages()
                path.write_text(json.dumps(original))
            for path, value in deployments.items():
                deployments[path] = {"sha256": "wrong"}
                with self.assertRaisesRegex(ValueError, "Web deployment"):
                    pages()
                deployments[path] = value


class Receipt(unittest.TestCase):
    def test_missing_fields_and_preference_reads_are_scoped(self):
        for case, east, west, recovery in (
            ("legacy", 1, 1, False),
            ("mixed", 1, 0, True),
            ("unversioned", 0, 0, False),
            ("current", 0, 0, True),
        ):
            payload = sample(case)
            row = lab.parse(case, 0, json.dumps(payload))
            self.assertTrue(row["passed"])
            phases = row["stages"]
            self.assertIs(phases["selection"]["recovery"], recovery)
            for target, wanted in (("east", [0, east, 1, 0, 1]), ("west", [0, west, 0, 0, 0])):
                self.assertEqual(
                    [phases[k]["counts"].get(target + ".preferences", 0) for k in lab.PHASES[:-1]], wanted
                )
            self.assertEqual(
                [phases[k]["eastPinned"] for k in lab.PHASES[:-1]], [False, bool(east), True, True, False]
            )

    def test_no_ignored_write_or_unexpected_read(self):
        for phase in lab.PHASES[:-1]:
            for key in lab.LABELS:
                obj = sample("mixed")
                counts = obj["stages"][phase]["counts"]
                counts[key] = counts.get(key, 0) + 1
                self.assertFalse(lab.parse("mixed", 0, json.dumps(obj))["passed"])
        for patch in (dict(writes=1), dict(recovery=True)):
            obj = sample("legacy")
            obj["stages"]["selection"].update(patch)
            self.assertFalse(lab.parse("legacy", 0, json.dumps(obj))["passed"])
        self.assertFalse(lab.parse("current", 124, b"")["passed"])

    def test_rejects_wrong_cases_and_unbounded_values(self):
        for patch in (dict(extra="discard"), dict(line=True), dict(stage="unknown"), dict(name="other")):
            with self.assertRaises(ValueError):
                lab.parse("mixed", 0, json.dumps(sample("mixed") | patch))
        for patch in (dict(writes=False), dict(extra=1), dict(targets=-1), dict(targets=101)):
            obj = sample("mixed")
            obj["stages"]["first"]["counts"].update(patch)
            with self.assertRaises(ValueError):
                lab.parse("mixed", 0, json.dumps(obj))

    def test_three_trials_bound_to_published_001_web_assets(self):
        matrix = json.loads((FOLDER / "matrix.json").read_bytes())
        fixtures = json.loads((lab.ROOT / "docs/comparison/001/versions/extra/A-other.json").read_bytes())[
            "fixtures"
        ]
        self.assertEqual(sorted(fixtures), sorted(f"tests/{part}.mjs" for part in lab.FIXTURES))
        driver = Path(lab.__file__)
        committed = lab.git(
            lab.ROOT, "show", "aca9e1dc09b105925a506971a036d31a8f8e26de:integration/catalog_version.py"
        )
        self.assertEqual(sha256(committed).hexdigest(), VERIFIED_DRIVER)
        script = driver.with_suffix(".mjs")
        text = script.read_text()
        # The first script stopped the clock after one second and never advanced
        # beyond the built-in live refresh interval. Verify the exact earlier bytes.
        early = (
            text[: text.index("    // The last full poll")] + text[text.index("    await observe(pinned)") :]
        )
        bundle = json.loads((FOLDER / "catalog-version.json").read_bytes())
        self.assertEqual([e["trial"] for e in bundle], ["first", "controlled", "verified"])
        previous = None
        for trial in bundle:
            name = trial["trial"]
            report = trial["report"]
            self.assertEqual(set(trial), {"trial", "completedUtc", "sha256", "report"})
            stamp = datetime.fromisoformat(trial["completedUtc"])
            self.assertEqual(stamp.utcoffset(), timedelta(0))
            if previous is not None:
                self.assertLess(previous, stamp)
            previous = stamp
            content = (json.dumps(report, indent=2) + "\n").encode()
            self.assertEqual(sha256(content).hexdigest(), trial["sha256"])
            self.assertEqual(report["batch"], lab.BATCH)
            self.assertEqual(lab.BATCH, matrix["batch"])
            self.assertEqual(report["main"], matrix["branches"]["main"]["commit"])
            self.assertEqual(report["frontend"], matrix["branches"][lab.FE]["commit"])
            self.assertEqual(report["engine"], "chromium")
            self.assertEqual(report["fixtures"], fixtures)
            self.assertEqual(report["runner"], VERIFIED_DRIVER if name == "verified" else INITIAL_DRIVER)
            self.assertEqual(
                report["script"],
                sha256(early.encode()).hexdigest() if name == "first" else lab.digest(script),
            )
            self.assertEqual(set(report["groups"]), {"A", "B"})
            for label, group in report["groups"].items():
                self.assertEqual(group["run"], matrix["groups"][label]["run"])
                self.assertEqual(group["webSha256"], matrix["groups"][label]["frontendSha256"])
                self.assertEqual(group["playwright"], "1.65.0")
                self.assertEqual([row["name"] for row in group["cases"]], list(lab.CASES))
                for row in group["cases"]:
                    case = row["name"]
                    if name == "first":
                        payload = sample(case)
                        payload["stages"] = {key: payload["stages"][key] for key in ("first", "poll")}
                        expected = dict(payload, stage="current", line=85, exit=1, passed=False)
                    else:
                        prior_mismatch = name == "controlled" and case in ("mixed", "legacy")
                        expected = dict(sample(case), exit=0, passed=not prior_mismatch)
                    self.assertEqual(json.dumps(row, sort_keys=True), json.dumps(expected, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
