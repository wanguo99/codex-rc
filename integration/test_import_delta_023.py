"""Check that the late test commit adds no product source and preserves the fifth-attempt failure."""

from hashlib import sha256
from pathlib import Path
import unittest

from batch import BE, ROOT, git
from decision_service_results import load
from import_023_results import PUBLIC as MATRIX
import import_delta_023 as delta
import import_delta_023_results as report
from scripts.build.common import digest


class Delta(unittest.TestCase):
    def test_extract_one_reviewed_script(self):
        pins, ids = delta.scope()
        self.assertEqual(len(ids), 114)
        source = git(ROOT, "show", pins[BE] + ":" + delta.base.FILE)
        script = delta.extract(source)
        self.assertEqual(script.encode(), git(ROOT, "show", delta.TEST_COMMIT + ":" + delta.base.FILE))
        self.assertEqual(sha256(script.encode()).hexdigest(), delta.FIXTURE)
        with self.assertRaises(ValueError):
            delta.extract(source + b"\n")
        with self.assertRaises(ValueError):
            delta.REGISTER("pending_check")
        for name in delta.OTHER:
            self.assertNotEqual(
                git(ROOT, "show", pins[BE] + ":" + name), git(ROOT, "show", delta.TEST_COMMIT + ":" + name)
            )

    def test_actual_boundary(self):
        pins, _ = delta.scope()
        script = git(ROOT, "show", delta.TEST_COMMIT + ":" + delta.base.FILE).decode()
        status = git(ROOT, "show", pins[BE] + ":" + delta.WAIT[0]).decode()
        timeout = git(ROOT, "show", pins[BE] + ":" + delta.WAIT[1]).decode()
        self.assertIn('status["state"] == expected', status)
        self.assertIn("return await eventually(read)", status)
        self.assertIn("async def eventually(check, seconds=5)", timeout)
        self.assertIn("time.time() - 300", script)
        self.assertIn("len(host.auth) == len(host.paths) == count - 1", script)
        self.assertIn("tuple(row) == (count, count)", script)
        self.assertIn("checkpoint(state, False)", script)
        branch = script.split('check(len(host.auth) == 3, "GET after restart")', 1)[1]
        branch = branch.split('second = await settled(fresh, base, "online")', 1)[0]
        self.assertEqual(branch.count("ordinary_window(cert.parent, base, host, 4)"), 2)
        self.assertIn('failed = await settled(fresh, base, "failed")', branch)
        self.assertIn('failed["errorCode"] == "codex_verification" and not failed["connectionEpoch"]', branch)

    def test_same_candidate_separate_receipts(self):
        pins, _, d, prior = report.history()
        data = load(MATRIX.with_name("import-delta.json"))
        self.assertEqual(data["pins"], pins)
        self.assertEqual(data["batch"], delta.base.BATCH)
        self.assertEqual(data["matrix"], digest(MATRIX))
        self.assertEqual(data["prior"], digest(report.PRIOR))
        self.assertTrue(data["partial"])
        self.assertEqual(data["group"], "D")
        self.assertEqual(data["parent"], pins[BE])
        self.assertEqual(data["testCommit"], delta.TEST_COMMIT)
        self.assertEqual(data["importedFile"], delta.base.FILE)
        self.assertEqual(data["retained"], sorted((*delta.OTHER, *delta.WAIT)))
        self.assertEqual(data["fixture"], delta.FIXTURE)
        self.assertEqual(data["verifier"], delta.base.VERIFIER)
        self.assertEqual(
            (data["run"], data["binary"], data["web"]),
            (d["run"], d["binarySha256"], d["frontendSha256"]),
        )
        rows = data["rows"]
        self.assertEqual([row["mode"] for row in rows], list(delta.PRIOR))
        self.assertEqual(len({row["attempt"] for row in rows + list(prior.values())}), 6)
        self.assertEqual(prior["exhausted"]["exit"], 1)
        for row in rows:
            case = row["mode"]
            self.assertEqual(row["case"], case)
            self.assertEqual(row["previous"], prior[delta.PRIOR[case]])
            self.assertEqual(row["fixture"], delta.FIXTURE)
            self.assertEqual(row["verifier"], delta.base.VERIFIER)
            self.assertEqual(row["entry"], digest(Path(delta.__file__)))
            self.assertEqual(row["runner"], digest(Path(delta.base.__file__)))
            self.assertEqual(row["selector"], sha256(delta.REGISTER(case).encode()).hexdigest())
            self.assertTrue(row["diagnostic"])
            self.assertEqual(row["exit"], 0)
            result = row["service"]
            self.assertEqual(result["exit"], 0)
            self.assertEqual(result["cases"], [case])
            self.assertEqual(result["samples"], len(result["statuses"]))
            self.assertIn(["H079", "rust", "checked", 200], result["statuses"])
            self.assertIn(["H075", "rust", "checked", 202], result["statuses"])
            self.assertNotIn("failure", result)
