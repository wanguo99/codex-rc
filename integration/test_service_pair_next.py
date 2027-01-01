"""Static source checks and synthetic receipt controls. Never launch a service."""

import ast
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from batch import BE, FE, ROOT, git
from candidate_controls import bound
import service_pair_next as pair


class Sources(unittest.TestCase):
    def test_pinned_scripts_and_isolated_registration(self):
        pair.review_tree(pair.REVIEWED)
        for name, expected in pair.TOOLS.items():
            self.assertEqual(pair.digest(Path(__file__).with_name(name)), expected)
        source = git(ROOT, "show", pair.REVIEWED + ":scripts/rust_regression.py")
        self.assertEqual(sha256(source).hexdigest(), pair.service.DRIVER)
        values = {n.targets[0].id: n.value for n in ast.parse(source).body if isinstance(n, ast.Assign)}
        registered = ast.literal_eval(values["SUITES"].func.value).split()
        extra = set(pair.SUITES).difference(registered)
        self.assertEqual(extra, {"import_recovery", "first_identity", "quota_scope"})
        self.assertTrue(set(pair.SUITES).isdisjoint(ast.literal_eval(values["SELF_ISOLATED"])))
        self.assertTrue(set(pair.CORE) <= set(pair.SUITES))
        self.assertEqual(len(set(pair.SUITES)), len(pair.SUITES))
        for name in pair.SUITES:
            body = git(ROOT, "show", pair.REVIEWED + f":scripts/test_rust_{name}.py")
            if name in extra:
                self.assertIn(b'add_argument("--dist"', body)
                self.assertIn(b'add_argument("binary"', body)

    def test_changed_helper_or_inventory_is_rejected(self):
        with patch.object(pair, "git", return_value=b"changed helper"):
            with self.assertRaisesRegex(ValueError, "changed Rust fixtures"):
                pair.review_tree(pair.REVIEWED)
        tree = git(ROOT, "ls-tree", "-rz", pair.REVIEWED, "--", "scripts")
        with patch.object(pair, "git", side_effect=[tree, b"new inventory"]):
            with self.assertRaisesRegex(ValueError, "changed Rust contract"):
                pair.review_tree(pair.REVIEWED)

    def test_independent_pins_and_suite_constraints(self):
        # This historical batch lacks the reviewed Rust runner tree.
        pins = ROOT / "integration/batches/024.json"
        with self.assertRaises(ValueError):
            pair.reviewed(pins, "0" * 64, pair.CORE)
        with self.assertRaises(ValueError):
            pair.reviewed(pins, pair.digest(pins), pair.CORE)
        for suites in ((), ("startup", "startup"), ("soak",), ("update_polling",), ("release_rollback",)):
            with self.assertRaisesRegex(ValueError, "suite list"):
                pair.reviewed(pins, pair.digest(pins), suites)
        with self.assertRaisesRegex(ValueError, "batch pins"):
            pair.reviewed(ROOT / "docs/acceptance/024/matrix.json", "0" * 64, pair.CORE)

    def test_single_worker_and_source_witness(self):
        runner = bound(pair.service.command, REGISTER=pair.REGISTER)
        source = [pair.REVIEWED, pair.INVENTORY, "c" * 64]
        command = runner(
            Path("lab"), Path("target"), Path("cache"), Path("dest"), source, ["startup", "quota_scope"]
        )
        self.assertEqual(command[command.index("--jobs") + 1], "1")
        self.assertEqual(
            command[command.index("--matrix-source") + 1 :],
            source + ["--suite", "startup", "--suite", "quota_scope"],
        )
        (loop,) = [n for n in ast.parse(command[3]).body if isinstance(n, ast.For)]
        self.assertEqual(ast.literal_eval(loop.iter), (*pair.service.EXTRA, "quota_scope"))
        self.assertIn("driver.main()", command[3])

    def test_unexpected_stage_rejected_before_execution(self):
        with patch.object(pair, "tracked", return_value=(("scripts/unexpected", ("missing", False)),)):
            with self.assertRaisesRegex(ValueError, "staged fixture"):
                pair.verify_stage(ROOT / ".local/nonexistent-service-pair-stage", {BE: pair.REVIEWED})


class PairEvidence(unittest.TestCase):
    def setUp(self):
        self.versions = dict(branches={"main": {"commit": pair.INVENTORY}}, framework={"commit": "f" * 40})
        self.freeze = dict(batch="a" * 32, versions="b" * 64, snapshot="c" * 64)
        self.source = self.versions, {"backend": {"commit": pair.INVENTORY}}, self.freeze
        self.proofs = {
            g: dict(
                run="run-" + g,
                image="rust",
                baseImage="base",
                cacheKey="cache-" + g,
                binarySha256="binary-" + g,
                frontendSha256="web-" + g,
            )
            for g in "CD"
        }
        self.public = dict(
            **self.freeze, **self.versions, groups=self.proofs, sources=self.source[1], kind="incremental"
        )

    def test_complete_distinct_pair(self):
        pair.match_public(self.public, self.source, self.proofs)
        for field in ("batch", "snapshot", "framework", "branches", "versions", "sources", "kind", "groups"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                pair.match_public(self.public | {field: {}}, self.source, self.proofs)
        for field in ("image", "baseImage", "cacheKey", "binarySha256", "frontendSha256", "run"):
            value = "foreign" if field in ("image", "baseImage") else self.proofs["C"][field]
            proofs = self.proofs | {"D": self.proofs["D"] | {field: value}}
            with self.subTest(field=field), self.assertRaises(ValueError):
                pair.match_public(self.public | dict(groups=proofs), self.source, proofs)

    def test_only_published_pair_with_package_evidence(self):
        args = SimpleNamespace(
            pins=Path("999.json"), pins_sha256="0" * 64, pair="D", suite=list(pair.CORE), matrix=ROOT
        )
        pins = {"main": pair.INVENTORY, BE: pair.REVIEWED, FE: "a" * 40}

        def group(matrix, source, name):
            return Path(name), self.proofs[name]

        with (
            patch.object(pair, "reviewed", return_value=(pins, {"H001"})),
            patch.object(pair, "load", return_value=self.public) as read,
            patch.object(pair, "digest", return_value="1" * 64),
            patch.object(pair, "context", return_value=self.source),
            patch.object(pair, "checked_group", side_effect=group) as checked,
            patch.object(pair.service, "package_info") as metadata,
        ):
            selected = pair.candidate(args)
            self.assertEqual(selected[2], self.proofs["D"])
            self.assertEqual([c.args[2] for c in checked.call_args_list], list("CD"))
            self.assertEqual([c.args[3] for c in metadata.call_args_list], list("CD"))
            for case in (
                {"C": self.proofs["C"]},
                {"A": self.proofs["D"]},
                {"C": self.proofs["D"], "D": self.proofs["C"]},
            ):
                read.return_value = self.public | dict(groups=case)
                with self.assertRaises(ValueError):
                    pair.candidate(args)

    def test_replay_rejects_wrong_group_before_lookup(self):
        with self.assertRaisesRegex(ValueError, "C or D"):
            pair.candidate(SimpleNamespace(pair="A"))

    def test_recompute_failures_without_launching_any_candidate(self):
        args = SimpleNamespace(
            matrix=ROOT,
            output=ROOT / ".local/not-a-run",
            pins_sha256="1" * 64,
            pair="D",
            suite=["startup", "models"],
        )
        pins = {"main": pair.INVENTORY, BE: pair.REVIEWED, FE: "a" * 40}
        ids = {"H065"}
        proof = self.proofs["D"]
        selected = pins, ids, proof, "build", "public"
        plan = dict(
            batch=self.freeze["batch"],
            pair="D",
            run=proof["run"],
            pins=pins,
            inventory=pair.INVENTORY,
            matrixSource=[pair.REVIEWED, pins[FE], "build"],
            binary=proof["binarySha256"],
            web=proof["frontendSha256"],
            runner=pair.service.DRIVER,
            tool="digest",
            suites=args.suite,
        )
        rows = {"startup": {"exit": 1}, "models": {"exit": 0}}
        facts = {"models": [["H065", "rust", "checked", 200]]}
        report = dict(
            plan,
            log="digest",
            exit=1,
            results=pair.service.summarize(ids, args.suite, [("initial", rows, facts)]),
        )
        inputs = {"versions.json": self.freeze, "plan.json": plan, "service.json": report}
        with (
            patch.object(pair, "load", side_effect=lambda path: inputs[path.name]),
            patch.object(pair, "digest", return_value="digest"),
            patch.object(pair, "verify_stage"),
            patch.object(pair.service, "attempt", return_value=(rows, facts)) as attempt,
            patch.object(pair.service, "run", side_effect=AssertionError("No execution")),
        ):
            self.assertEqual(pair.receipt(args, selected)["exit"], 1)
            inputs["service.json"] = report | {"exit": 0}
            with self.assertRaisesRegex(ValueError, "service report"):
                pair.receipt(args, selected)
            inputs["service.json"] = report
            attempt.return_value = {"models": rows["models"]}, facts
            with self.assertRaisesRegex(ValueError, "reordered suites"):
                pair.receipt(args, selected)
            inputs["plan.json"] = plan | {"matrixSource": [pair.REVIEWED, pair.INVENTORY, "build"]}
            with self.assertRaisesRegex(ValueError, "service attempt"):
                pair.receipt(args, selected)


if __name__ == "__main__":
    unittest.main()
