"""A partial run cannot supply evidence for unbuilt or changed programs."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import receipt_023 as r


class Receipt(unittest.TestCase):
    def setUp(self):
        self.matrix = r.reader.load(r.DOC / "matrix.json")
        self.context = (r.reader.load(r.DOC / "versions.json"), {}, r.reader.load(r.DOC / "freeze.json"))

    def check(self, groups):
        def group(_, source, name):
            self.assertIs(source, self.context)
            return None, groups[name]

        with patch.object(r, "context", return_value=self.context), patch.object(r, "checked_group", group):
            return r.attest(Path("example"))

    def test_partial_matrix_and_independent_builds(self):
        slots = self.matrix["groups"]
        self.assertEqual(self.check(slots), self.matrix)
        self.assertEqual(set(slots), set("BD"))
        wrong = deepcopy(slots)
        wrong["D"]["run"] = slots["B"]["run"]
        with self.assertRaises(ValueError):
            self.check(wrong)
        self.context[0]["batch"] = "f" * 32
        with self.assertRaises(ValueError):
            self.check(slots)

    def test_lock_and_old_alias(self):
        with self.assertRaises(ValueError):
            r.fixed("021")
        with patch.object(r, "LOCK", "0" * 64), self.assertRaises(ValueError):
            r.fixed("023")
        with self.assertRaises(ValueError):
            r.prepare(Path("unused"), "A", r.fixed("023"))

    def test_observation_cannot_replace_or_coerce_past_result(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "example.json"
            r.output(path, {"hits": 1}, True)
            with self.assertRaises(FileExistsError):
                r.output(path, {"hits": 2}, True)
            with self.assertRaises(ValueError):
                r.output(path, {"hits": True}, False)

    def test_ssh_attests_b_only(self):
        data = r.reader.load(r.DOC / "ssh.json")
        self.assertEqual(data["batch"], self.matrix["batch"])
        self.assertEqual(data["selector"], r.selector("ssh", data["attempt"]))
        self.assertEqual(set(data["groups"]), {"B"})
        for key, value in data["groups"]["B"].items():
            self.assertEqual(value, self.matrix["groups"]["B"][key])
        self.assertEqual(
            [(row["case"], row["view"]) for row in data["rows"]],
            [("details", "desktop"), ("details", "touch"), ("forms", "both")],
        )

    def test_rebuild_all_service_verdicts_without_private_output(self):
        data = r.reader.load(r.DOC / "service.json")
        self.assertEqual(data["selector"], r.selector("service", data["result"]["attempt"]))
        self.assertEqual(data["fixtures"], r.decision_022.fixed("022"))
        probe = r.SimpleNamespace(
            **(vars(r.driver) | dict(fixed=r.fixed, prepare=r.prepare, PINS={"023": (r.LOCK, r.ID, "BD")}))
        )
        verify = r.bound(r.reader.verify, probe=probe)
        self.assertEqual(dict(verify("023", data["result"])), {"difference": 2, "passed": 2})
        data["result"]["rows"][0]["state"] = "passed"
        with self.assertRaises(ValueError):
            verify("023", data["result"])

    def test_old_digest_cannot_identify_a_new_run(self):
        for case, attempt in r.FIRST_ATTEMPTS.items():
            self.assertEqual(r.selector(case, attempt), r.FIRST_SELECTOR)
            self.assertEqual(r.selector(case, "a" * 32), r.digest(Path(r.__file__)))

    def test_wrong_package_stops_before_read_or_export(self):
        args = r.SimpleNamespace(read=True, export=True, matrix=Path("wrong"))
        copy = deepcopy(self.matrix)
        copy["groups"]["D"]["binarySha256"] = "0" * 64
        with (
            patch.object(r, "attest", return_value=copy) as attest,
            patch.object(r.reader, "collect") as read,
        ):
            with self.assertRaisesRegex(ValueError, "Different observations"):
                r.service(args)
            attest.assert_called_once_with(args.matrix)
            read.assert_not_called()
