import unittest

from reading_review import sample


class Reading(unittest.TestCase):
    def test_original_distance(self):
        frames = [[0, 100, 30, 70]] * 40
        result = sample(dict(atCheck=4, frames=frames), "after", dict(followed=False))
        self.assertEqual(result["after"], frames)
        self.assertEqual(result["atCheck"], 4)
        self.assertFalse(result["reading"]["followed"])

    def test_early(self):
        frames = [[30, 100, 0, 70]] + [[0, 100, 30, 70]] * 40
        result = sample(dict(atCheck=[1, 0, 100, 30, 70], frames=frames), "before", dict(followed=True))
        self.assertEqual(len(result["before"]), 1)
        self.assertEqual(len(result["after"]), 40)

    def test_bad_samples(self):
        frames = [[0, 100, 30, 70]] * 40
        for gap, values in [
            (True, frames),
            (4, frames),
            (0, frames[:-1]),
            (0, [[0, 100, 0, 70]] * 40),
            (0, frames + [frames[0]]),
        ]:
            with self.assertRaises(ValueError):
                sample(dict(atCheck=gap, frames=values), "after", dict(followed=True))
