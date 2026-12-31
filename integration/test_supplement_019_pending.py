"""W18-711/712 status split, H091 identity, visibility and no-replay checks."""

from copy import deepcopy
from hashlib import sha256
import json
import unittest

from batch import ROOT, read_pins
import supplement_019_pending as probe
import supplement_019_pending_results as report


class PendingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = ROOT / "docs/acceptance/019"
        cls.data = json.loads((base / "pending.json").read_bytes())
        cls.matrix = json.loads((base / "matrix.json").read_bytes())
        cls.first, cls.latest = cls.data["attempts"]

    def test_attestation_and_first_observations(self):
        self.assertEqual(self.data["batch"], self.matrix["batch"])
        self.assertEqual(self.data["pins"], read_pins(probe.web.PINS))
        self.assertEqual(set(self.data["groups"]), {"A", "B"})
        for k, values in self.data["groups"].items():
            self.assertEqual(
                values, {field: self.matrix["groups"][k][field] for field in ("frontendSha256", "run")}
            )
        self.assertEqual((self.first["source"], self.first["journal"]), report.FIRST)
        self.assertNotEqual(self.first["attempt"], self.latest["attempt"])
        scripts = {k: sha256(content).hexdigest() for k, content in probe.scripts().items()}
        for attempt in [self.first, self.latest]:
            self.assertEqual(attempt["state"], "failed")
            self.assertEqual(
                [tuple(row[k] for k in ("group", "case", "engine", "view")) for row in attempt["rows"]],
                probe.inputs(["chromium"]),
            )
            for row in attempt["rows"]:
                self.assertEqual(row["tap"]["tests"], 2)
                if row["case"] == "original":
                    self.assertEqual(row["script"], scripts["original"])
                    self.assertEqual(row.get("lines", []), [50, 50] if row["group"] == "A" else [])
                else:
                    self.assertEqual(
                        row["script"], report.FIRST_CONTROL if attempt == self.first else scripts["control"]
                    )
                    self.assertEqual([v["mobile"] for v in row["observations"]], [False, True])
                    if attempt == self.first and row["case"] == "503":
                        self.assertEqual(row["lines"], [104, 104])
                        self.assertEqual(row["state"], "failed")
        self.assertEqual(self.first["rows"][1]["lines"], [117])

    def test_raw_success_does_not_confirm_withdrawal(self):
        for row in self.latest["rows"]:
            if row["case"] == "original":
                continue
            self.assertEqual(row["exit"], 0)
            residual = row["group"] == "A" and row["case"] == "404"
            self.assertEqual(row["state"], "difference" if residual else "passed")
            for view in row["observations"]:
                self.assertEqual(probe.matches(view), not residual)
                self.assertEqual(view["reads"], [[1, 200], [2, int(row["case"])], [3, 200], [4, 200]])
                self.assertEqual(set(view["pending"]), {200})
                self.assertEqual(view["actions"] + view["errors"], 0)
                self.assertTrue(view["draftRestored"] and view["westDraft"])
                if residual:
                    snap = view["snapshot"]
                    self.assertTrue(snap["historyVisible"] and snap["inputVisible"])
                    self.assertTrue(snap["selected"] and snap["locator"])
                    self.assertFalse(snap["draft"] or snap["ready"] or snap["cards"] or snap["send"])
                    self.assertEqual(snap["inert"], view["mobile"])

    def test_wrong_read_actions_and_stale_success(self):
        for row in self.latest["rows"][-2:]:
            observation = row["observations"][0]
            for change in (
                dict(failed=1),
                dict(recovered=2),
                dict(pending=[404]),
                dict(actions=1),
                dict(draftRestored=False),
                dict(westDraft=False),
                dict(errors=1),
            ):
                self.assertFalse(probe.matches({**observation, **change}))
            for key in ("historyVisible", "inputVisible", "inert", "warning", "draft", "selected", "locator"):
                altered = deepcopy(observation)
                altered["snapshot"][key] = not altered["snapshot"][key]
                self.assertFalse(probe.matches(altered))

    def test_rejects_wrong_selector_and_raw_data(self):
        data = self.latest["rows"][-1]["observations"]
        footer = ["# tests 2", "# pass 2", "# fail 0", "# skipped 0", "# cancelled 0", "# todo 0"]

        def parse(rows):
            text = ["# H091 " + json.dumps(x) for x in rows]
            text.extend(f"ok {i} - {name}" for i, name in enumerate(probe.SUITES["503"], 1))
            return probe.parse("503", "\n".join(text + footer), 0)

        self.assertEqual(parse(data)["state"], "passed")
        for rows in (
            data[:1],
            data[::-1],
            [dict(data[0], content="private"), data[1]],
            [dict(data[0], snapshot={"secret": 2}), data[1]],
        ):
            with self.assertRaises(ValueError):
                parse(rows)
