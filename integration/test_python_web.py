import unittest

from python_web import compare


def attempts(*success):
    return [{"status": "observed" if s else "failed"} for s in success]


class Pairing(unittest.TestCase):
    def test_initial_is_not_replaced(self):
        paired = compare(
            {
                "A": {"first": attempts(False, True), "second": attempts(False, False)},
                "B": {"first": attempts(False, False), "second": attempts(True)},
            }
        )
        self.assertEqual(
            paired, {"首轮仅B有观察": 1, "首轮均未取得": 1, "末轮仅A有观察": 1, "末轮仅B有观察": 1}
        )

    def test_different_jobs(self):
        with self.assertRaises(ValueError):
            compare({"A": {"one": attempts(True)}, "B": {"two": attempts(True)}})

    def test_missing_replay(self):
        for sample in [attempts(False), [], [{"status": "skipped"}]]:
            with self.assertRaises(ValueError):
                compare({"A": {"one": attempts(True)}, "B": {"one": sample}})
