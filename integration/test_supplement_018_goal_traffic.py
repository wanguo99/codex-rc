"""A network response after a timeout and an unrelated request cannot prove the active step."""

import unittest

import supplement_018_goal_traffic as trace


def fixture(routes):
    events = []
    for seq, route in enumerate(routes, 1):
        events.append([seq, 1, "request", seq, route])
        events.append([seq, 1, "response", seq, 202 if route == "H075" else 200])
    return events


class GoalTraffic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gets = trace.get_routes()

    def test_wrong_order_repeated_reconnect_and_hidden_writes_fail(self):
        case = trace.identity.CASE
        source = list(trace.READS) + trace.ORDER[case]
        for routes in (
            source[1:],
            source[:-1],
            source + ["H075"],
            source + ["H089"],
            source + ["H096"],
            source + ["unclassified"],
            source[::-1],
        ):
            self.assertFalse(trace.inspect(case, fixture(routes), self.gets)["complete"])
        result = trace.inspect(case, fixture(source + ["H074", "H103"]), self.gets)
        self.assertTrue(result["complete"])
        self.assertEqual(result["readMarks"], [1, 1])

    def test_response_header_does_not_clear_a_late_body_failure(self):
        case = "scope-preview"
        events = fixture([*trace.READS, *trace.ORDER[case]])
        self.assertTrue(trace.inspect(case, events, self.gets)["complete"])
        self.assertFalse(trace.inspect(case, events[:-1], self.gets)["complete"])
        seq = events[-1][3]
        events.append([seq, 1, "failed", seq])
        result = trace.inspect(case, events, self.gets)
        self.assertFalse(result["complete"])
        self.assertEqual(result["incomplete"], [[seq, "H088", 200, "failed"]])
        with self.assertRaises(ValueError):
            trace.inspect(case, [*events, [seq, 1, "response", seq, 200]], self.gets)

    def test_reconnect_window_only_records_requests_after_acknowledgement(self):
        events = fixture(["H080", "H075", "H073", "H080", "H108", "H080"])
        requested = {seq: key for _, _, e, seq, key in events if e == "request"}
        (window,) = trace.reconnect_window(events, requested)
        self.assertEqual(window["ms"], 3)
        self.assertEqual([row[1] for row in window["reads"]], [3, 3, 4, 4])
        events[3][-1] = 409
        self.assertEqual(trace.reconnect_window(events, requested), [])

    def test_unrelated_interrupted_read_stays_unverified(self):
        case = "scope-revoke"
        events = fixture([*trace.READS, *trace.ORDER[case], "H070"])
        seq = events[-1][3]
        events.extend([[seq, 1, "failed", seq], [seq + 1, 1, "request", seq + 1, "H080"]])
        result = trace.inspect(case, events, self.gets)
        self.assertTrue(result["complete"])
        self.assertEqual(
            result["incomplete"], [[seq, "H070", 200, "failed"], [seq + 1, "H080", 0, "pending"]]
        )
