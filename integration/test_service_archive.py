"""Only the 2,283-task Rust archive belongs to C or D. Keep diagnostic runs out of totals."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import rust_archive as archive
from archive_results import publish
from rust_archive import binding, FRONT
from rust_archive_results import files, validate_snapshot, verified_labels
from rust_archive_worker import COUNT
from batch import BE, FE, ROOT, git, read_pins


class RustArchive(unittest.TestCase):
    def test_reviewed_pairs_do_not_authorize_mixed_commits(self):
        old, current = (read_pins(ROOT / f"integration/batches/{n}.json") for n in ("001", "007"))
        for group in "CD":
            self.assertIsNone(archive.reviewed_sources(old, group))
            published = archive.reviewed_sources(current, group)
            self.assertEqual(published["batch"], "0758f07e88b04e8ab9c79280b0d73ac0")
            for branch in current:
                with self.subTest(group=group, branch=branch), self.assertRaises(ValueError):
                    archive.reviewed_sources(current | {branch: "0" * 40}, group)
            for mixed in (
                old | {FE: current[FE]},
                current | {BE: old[BE]},
                old | {FE: current[FE], BE: current[BE]},
            ):
                with self.assertRaises(ValueError):
                    archive.reviewed_sources(mixed, group)
        for n in ("005", "006"):
            with self.assertRaises(ValueError):
                archive.reviewed_sources(read_pins(ROOT / f"integration/batches/{n}.json"), "D")
        with patch.object(archive, "MATRIX_007", "0" * 64), self.assertRaises(ValueError):
            archive.reviewed_sources(current, "C")

    def test_same_archives_and_distinct_007_builds(self):
        current = read_pins(ROOT / "integration/batches/007.json")
        published = archive.reviewed_sources(current, "C")
        folder = ROOT / "docs/acceptance/007"
        version = json.loads((folder / "versions.json").read_bytes())
        freeze = json.loads((folder / "freeze.json").read_bytes())
        ctx = (version, published["sources"], freeze)
        replay = "scripts/frontend_acceptance/fe13_replay.py"
        paths = [f"docs/progress/frontend-fe10-{part}.jsonl" for part in archive.FE10_FILES]
        tasks = set()
        with TemporaryDirectory() as tmp:
            checkout = Path(tmp).resolve()
            for name in [*paths, replay]:
                data = git(ROOT, "show", f"{current[FE]}:{name}")
                self.assertEqual(data, git(ROOT, "show", f"{FRONT}:{name}"))
                target = checkout / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                if name == replay:
                    continue
                for row in map(json.loads, data.splitlines()):
                    if row["record"] == "pair" and row["backend"] == "rust":
                        for variant in row["variants"]:
                            tasks.update((row["entry"], row["id"], e) for e in variant["engines"])
            self.assertEqual(
                (len({e for e, _, _ in tasks}), len({n for _, n, _ in tasks}), len(tasks)), (302, 761, COUNT)
            )
            for group in "CD":
                proof = published["groups"][group]
                archive.verify_007(checkout, ctx, published, group, proof)
                for field in ("run", "binarySha256", "frontendSha256"):
                    with (
                        self.subTest(group=group, field=field),
                        self.assertRaisesRegex(ValueError, "assembly"),
                    ):
                        archive.verify_007(checkout, ctx, published, group, proof | {field: "different"})
            for item in (paths[0], replay):
                file = checkout / item
                content = file.read_bytes()
                file.write_bytes(content + b"\n")
                with self.assertRaisesRegex(ValueError, "FE10 archive"):
                    archive.verify_007(checkout, ctx, published, group, proof)
                file.write_bytes(content)
            with (
                patch.object(archive, "WORKER_007", "0" * 64),
                self.assertRaisesRegex(ValueError, "FE10 archive"),
            ):
                archive.verify_007(checkout, ctx, published, group, proof)

    def test_mixed_sources_wrong_order_and_short_sets(self):
        tasks = {f"job-{n}-rust-firefox": n for n in range(COUNT)}
        cfg = dict(group="C", binary="a" * 64)
        assets = {"publicFiles": 105}
        data = dict(config=cfg, assets=assets, jobs=list(tasks), workers=2)
        verify = lambda v: validate_snapshot(v, cfg, assets, tasks, True)
        self.assertEqual(len(verify(data)), COUNT)
        for bad in (
            dict(config={**cfg, "group": "D"}),
            dict(assets={}),
            dict(workers=0),
            dict(jobs=data["jobs"][1:]),
            dict(jobs=data["jobs"][::-1]),
            dict(jobs=data["jobs"] * 2),
        ):
            with self.assertRaises(ValueError):
                verify(data | bad)
        for wrong in ("A", "C", "D"):
            with self.assertRaisesRegex(ValueError, "Review changed"):
                binding(None, None, {BE: "moved", FE: FRONT}, wrong)

    def test_classification_drops_unnamed_checks_and_catches_new_types(self):
        good = dict(kind="native", w="W04-002", flags=["controlled-text"])
        self.assertEqual(
            verified_labels([good, good, dict(kind="assertion")]),
            {"native": ["W04-002"], "controlled-text": ["W04-002"]},
        )
        for part in (dict(kind="guessed"), dict(w="subject"), dict(flags=["arbitrary"])):
            with self.assertRaises(ValueError):
                verified_labels([good | part])

    def test_link_or_partial_never_establishes_success(self):
        with TemporaryDirectory() as d:
            tmp = Path(d).resolve()
            a = tmp / "source"
            a.touch()
            b = tmp / "linked"
            b.symlink_to(a)
            for p in (a, b):
                with self.assertRaises(ValueError):
                    files(p, "a" * 64)
            items = [dict(job="test", status="failed")]
            history = {"test": items}
            with self.assertRaisesRegex(ValueError, "Full first"):
                publish(
                    tmp / "full",
                    "C",
                    {},
                    dict(requireAll=True, exit=1),
                    [dict(received=1)],
                    items,
                    history,
                    ["test"],
                    False,
                )
            with redirect_stdout(StringIO()):
                publish(
                    tmp / "partial",
                    "D",
                    {},
                    dict(requireAll=False, exit=1),
                    [dict(received=1)],
                    items,
                    history,
                    ["test"],
                    True,
                )
            result = json.loads((tmp / "partial/summary.json").read_bytes())
            self.assertEqual((result["expected"], result["present"], result["archiveExit"]), (2283, 1, 1))


if __name__ == "__main__":
    unittest.main()
