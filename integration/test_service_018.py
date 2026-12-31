"""Validate the 018 choices and unchanged service program without a running candidate."""

import ast
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from batch import BE, ROOT, git
import service_018 as probe


def assigned(tree, key):
    return next(n.value for n in tree.body if isinstance(n, ast.Assign) and n.targets[0].id == key)


class ServiceTests(unittest.TestCase):
    def test_catalog_and_explicit_additions(self):
        pins, ids = probe.reviewed(probe.SUITES)
        self.assertEqual(len(ids), 114)
        driver = ast.parse(git(ROOT, "show", pins[BE] + ":scripts/rust_regression.py"))
        registered = ast.literal_eval(assigned(driver, "SUITES").func.value).split()
        unisolated = ast.literal_eval(assigned(driver, "SELF_ISOLATED"))
        self.assertFalse(set(probe.SUITES).intersection(unisolated))
        self.assertEqual(set(probe.SUITES) - set(registered), set(probe.EXTRA))
        for name in probe.SUITES:
            data = git(ROOT, "show", pins[BE] + ":scripts/test_rust_" + name + ".py")
            if name in probe.EXTRA:
                self.assertIn(b'add_argument("--dist"', data)
                self.assertIn(b'add_argument("binary"', data)
        for suites in ((), ("not_registered",), ("late", "late"), ("soak",)):
            with self.assertRaises(ValueError):
                probe.reviewed(suites)

    def test_original_runner_and_matrix_source(self):
        source = ["0" * 40, "1" * 40, "2" * 64]
        cmd = probe.command(Path("lab"), Path("target"), Path("browsers"), Path("out"), source, probe.EXTRA)
        compile(cmd[3], "<registration>", "exec")
        compile(probe.VERIFY, "<verify>", "exec")
        self.assertIn("driver.main()", cmd[3])
        self.assertIn("driver.SUITES.append(name)", cmd[3])
        self.assertEqual(
            cmd[cmd.index("--matrix-source") + 1 :],
            source + ["--suite", "first_identity", "--suite", "import_recovery"],
        )

    def test_interruption_cannot_count_a_partial_log_as_success(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            (root / "captures").mkdir()
            (root / "captures/late.log").write_text("private")
            probe.interrupted(root, ["late", "first_identity"], "KeyboardInterrupt")
            raw = (root / "interrupted.json").read_text()
            self.assertNotIn("private", raw)
            data = json.loads(raw)["unverified"]
            self.assertEqual(data["first_identity"], {})
            self.assertEqual(data["late"].keys(), {"log"})

    def test_reject_other_binary_inventory_or_failed_capture(self):
        pins, ids = probe.reviewed(["late"])
        with TemporaryDirectory() as d:
            root = Path(d)
            logs = root / "captures"
            logs.mkdir()
            (logs / "late.log").write_text("")
            binary = "a" * 64
            log = root / "result.log"
            log.write_text(f"Candidate {binary}\n1/1 late exit=0 seconds=1.0\n")
            data = dict(
                format="rust-contract-v1",
                script="test_rust_late.py",
                inventory=probe.INVENTORY,
                binarySha256=binary,
                observations=[["H001", "python", "checked", 200]],
            )

            def receive(item):
                (logs / "late.json").write_text(json.dumps(item))
                return probe.attempt(logs, log, binary, ids, ["late"], probe.INVENTORY)

            self.assertEqual(receive(data)[0]["late"]["samples"], 1)
            for change in (
                dict(binarySha256="b" * 64),
                dict(inventory=pins["main"]),
                dict(observations=data["observations"] * 2),
            ):
                with self.assertRaises(ValueError):
                    receive(data | change)
            log.write_text(f"Candidate {binary}\n1/1 late exit=1 seconds=1.0\nFailed suites: late\n")
            with self.assertRaises(ValueError):
                receive(data)


if __name__ == "__main__":
    unittest.main()
