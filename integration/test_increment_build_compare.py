"""Validate the published metadata and tiny synthetic identity strings without running builds."""

import unittest

from increment_build_compare import DEFAULT, check, check_engineering, identity_bytes, read


class BuildIdentity(unittest.TestCase):
    def test_package_uses_exact_web_version(self):
        report = read(DEFAULT)
        check(report)
        report["packageCommon"]["webVersion"] = "changed"
        with self.assertRaises(ValueError):
            check(report)

    def test_no_combining_compatible_looking_builds(self):
        report = read(DEFAULT)
        report["runs"]["014"]["engineering"]["binarySha256"] = report["runs"]["013"]["engineering"][
            "binarySha256"
        ]
        with self.assertRaises(ValueError):
            check(report)

    def test_first_engineering_only(self):
        report = read(DEFAULT)
        pair = report["runs"]["014"]
        receipt = dict(pair["engineering"], group="D", sameBinary=True, matrix=pair["matrix"]["batch"])
        check_engineering(receipt, "014", report)
        for field, value in (
            ("group", "B"),
            ("sameBinary", False),
            ("snapshot", "0" * 64),
            ("run", pair["matrix"]["run"]),
        ):
            with self.assertRaises(ValueError):
                check_engineering(dict(receipt, **{field: value}), "014", report)

    def test_known_inputs_in_place(self):
        x, y = "a" * 40, "b" + "a" * 39
        a, b = (b"|".join([v.encode()] * 3) for v in (x, y))
        self.assertEqual(identity_bytes(a, b, x, y), {"copies": 3, "bytesEach": 1})
        for invalid in (b.replace(b"|", b"-"), b[1:] + b[:1], b[:-1], a):
            with self.assertRaises(ValueError):
                identity_bytes(a, invalid, x, y)

    def test_section_count_and_manifest_independent(self):
        report = read(DEFAULT)
        report["elf"]["bySection"][".text"] += 1
        with self.assertRaises(ValueError):
            check(report)
        report = read(DEFAULT)
        for run in report["runs"]["013"].values():
            run["digests"]["manifest"] = "0" * 64
        with self.assertRaises(ValueError):
            check(report)


if __name__ == "__main__":
    unittest.main()
