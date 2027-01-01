"""A service write or an earlier control response does not finish another read."""

from unittest import TestCase
from quota_control_touch_results import controls


class Controls(TestCase):
    initial = [[0, 1, "request", 1, "H096"], [1, 1, "response", 1, 200], [2, 1, "request", 2, "H086"]]

    def test_no_synthetic_failure_or_completion(self):
        ack, rows = controls(
            self.initial + [[3, 1, "request", 3, "H086"], [4, 1, "response", 3, 200], [5, 1, "failed", 3]]
        )
        self.assertEqual(ack, 1)
        self.assertEqual(
            rows, [dict(request=2, start=2), dict(request=3, start=3, headers=4, status=200, failed=5)]
        )

    def test_mixed_input(self):
        for extra in ([3, 2, "request", 3, "H086"], [3, 1, "request", 3, "H096"], [3, 1, "response", 3, 200]):
            self.assertRaises(ValueError, controls, self.initial + [extra])
