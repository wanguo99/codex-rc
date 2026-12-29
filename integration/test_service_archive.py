"""Only the 2,283-task Rust archive belongs to C or D. Keep diagnostic runs out of totals."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from archive_results import publish
from rust_archive import binding, FRONT
from rust_archive_results import files, validate_snapshot, verified_labels
from rust_archive_worker import COUNT
from batch import BE, FE


class RustArchive(unittest.TestCase):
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
