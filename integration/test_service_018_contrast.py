"""018 direct contract checks. Wrong archive codes and invalid model IDs remain discrepancies."""

from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

import service_018_contrast as probe


class ContrastTests(unittest.TestCase):
    def test_reviewed_client_counts_whitespace(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "models_probe.py"
            shutil.copyfile(Path(__file__).with_name(path.name), path)
            probe.model_probe(path)
            self.assertIn('if self.variant == "spaces"', path.read_text())
            with self.assertRaises(ValueError):
                probe.model_probe(path)

    def test_separate_routes_and_invalid_names(self):
        for variant in ("empty", "spaces"):
            good = dict(status=200, native=2, items=2, empty=0, spaces=0, displayIds=2)
            record = dict(group="A", variant=variant, models={"H065": good, "H097": good})
            self.assertTrue(probe.catalog_ok(record, "A", variant))
            record["models"]["H097"] = good | dict(items=3) | {variant: 1}
            self.assertFalse(probe.catalog_ok(record, "A", variant))
            record["models"].pop("H065")
            with self.assertRaises(ValueError):
                probe.catalog_ok(record, "A", variant)

    def test_old_damaged_behavior_is_still_a_failure(self):
        rows = []
        for case in probe.integrity.CASES:
            normal = case in ("normal", "restored")
            rows.append(
                dict(
                    case=case,
                    h054=200 if normal else 404,
                    hasItems=normal,
                    h068=200,
                    exactView=normal,
                    nativeArchive=0,
                    nativeResponses=0,
                    tablesUnchanged=True,
                )
            )
        report = dict(cases=rows, exit=0, checkedBackup=True)
        self.assertTrue(probe.archive_ok(report))
        self.assertFalse(probe.archive_ok(report | dict(checkedBackup=False)))
        for delta in (
            dict(h054=200, matchesExpectedRead=True),
            dict(h068=404),
            dict(nativeArchive=1),
            dict(hasItems=True),
        ):
            self.assertFalse(
                probe.archive_ok(
                    report | dict(cases=[row | delta if row["case"] == "damaged" else row for row in rows])
                )
            )


if __name__ == "__main__":
    unittest.main()
