from copy import deepcopy
import unittest

from candidate_package import HERE, checked, different, npm_and_python, pair


class CandidatePackage(unittest.TestCase):
    def test_two_clean_runs_have_identical_product_inputs(self):
        a, b = pair()
        self.assertNotEqual(a["run"], b["run"])
        self.assertEqual(a["binarySha256"], b["binarySha256"])
        self.assertEqual(a["portable"], b["portable"])
        with self.assertRaises(ValueError):
            different(a, b | {"other": True})

    def test_do_not_credit_separate_backend_to_the_first_run(self):
        matrix = checked(HERE / "matrix.json")
        evidence = checked(HERE / "engineering-B.json")
        proof = matrix["groups"]["B"]
        self.assertEqual(npm_and_python(evidence, proof, matrix)["backend"], "not-run")
        for path, value in [
            (("separateBackend", "frontendSha256"), "x"),
            (("suites", "backend", "status"), "verified"),
            (("suites", "frontend", "reports", "fe13.tap"), "x"),
            (("separateBackend", "reports", "audit.json"), "x"),
        ]:
            row = deepcopy(evidence)
            obj = row
            for key in path[:-1]:
                obj = obj[key]
            obj[path[-1]] = value
            with self.assertRaises(ValueError):
                npm_and_python(row, proof, matrix)
