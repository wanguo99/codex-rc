import json
import unittest

import upload_callers_review as review


class Readers(unittest.TestCase):
    def test_caller_does_not_follow_from_count(self):
        command = [6485, 7515, 4868, 33379, 34977]
        project = [6485, 7515, 4868, 33379, 33850]
        self.assertEqual(review.site(project, "stack"), "readProjectDirectory")
        self.assertEqual(review.site(command, "stack"), "readCommandControl")
        self.assertEqual(review.site([6485, 7515], "network"), "unresolved")
        for frames in (project[:-1], project + [0], [6485, 7515], command[:-1] + [34976]):
            with self.assertRaises(ValueError):
                review.site(frames, "stack")

    def test_tap_and_traffic_require_the_same_sequence(self):
        data = []
        for event in review.lab.CASES:
            between = event == "between"
            row = dict(
                event=event,
                sequence=["GET", "POST offer.txt", "GET"] if between else ["GET"],
                callers=[[6485, 7515]] * (1 + int(between)),
            )
            data.append("# CALLS " + json.dumps(row))
        raw = "\n".join(data)
        self.assertEqual(len(review.observations(raw, {}, "network")), 4)
        for bad in (
            raw.replace("POST offer", "POST second"),
            raw + raw,
            raw.replace("7515", "7516"),
            data[0],
        ):
            with self.assertRaises(ValueError):
                review.observations(bad, {}, "network")
        with self.assertRaises(ValueError):
            review.observations(raw, dict(failedTests=[8]), "network")
