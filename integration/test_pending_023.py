"""INT-069 input identity, negative controls and separate browser/source totals."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from batch import FE, read_pins
import pending_023 as lab
from test_pending_022 import tap


class Pending023(unittest.TestCase):
    def test_wait_is_the_only_adjustment(self):
        old = lab.surfaces.scripts()
        for name, script in lab.probes().items():
            kind, status = name.split("-")
            if status == "503":
                self.assertEqual(script.count(lab.NEW.encode()), 1)
                self.assertEqual(script.replace(lab.NEW.encode(), lab.OLD.encode()), old[kind])
            else:
                self.assertEqual(script, old[kind])
        self.assertEqual(
            [case for _, case, engine, _ in lab.inputs(None) if engine == "node"], ["poll", "state"]
        )

    def test_source_and_gap_claims_remain_on_their_own_batch(self):
        directory = lab.ROOT / "docs/acceptance/023"
        result = json.loads((directory / "pending.json").read_bytes(), object_pairs_hook=lab.unique)
        self.assertEqual(result["batch"], lab.BATCH)
        self.assertEqual(result["pins"], read_pins(lab.PINS))
        self.assertEqual(result["versions"], lab.digest(directory / "versions.json"))
        self.assertEqual(result["runner"], lab.digest(Path(lab.__file__)))
        self.assertIs(result["serviceStarted"], False)
        self.assertEqual(list(result["groups"]), ["B"])
        self.assertEqual(result["groups"]["B"]["run"], "20261231T233709Z-ba27142b520e453f843c97244c093ec5")
        old = json.loads((directory.parent / "021/pending.json").read_bytes())
        self.assertNotEqual(old["attempt"], result["attempt"])
        self.assertNotEqual(old["groups"]["B"]["frontendSha256"], result["groups"]["B"]["frontendSha256"])
        scripts = lab.probes()
        for row, key in zip(result["rows"], lab.inputs(None), strict=True):
            self.assertEqual(tuple(row[k] for k in lab.FIELDS), key)
            name = row["case"]
            if name in lab.FILES:
                content = lab.git(
                    lab.ROOT, "show", result["pins"][FE] + ":rust-frontend/tests/" + lab.FILES[name]
                )
            else:
                content = scripts[name]
                for item in row["observations"]:
                    detail = item["detail"].copy()
                    if name.startswith("question-"):
                        detail["command"] = detail.pop("prompt")
                        detail["reason"] = detail.pop("firstChoice")
                    self.assertEqual(item["conforms"], lab.prior.decision.verdict(item, detail))
            self.assertEqual(row["script"], sha256(content).hexdigest())

    def test_old_visible_card_and_automatic_reply_do_not_pass(self):
        old = json.loads((lab.ROOT / "docs/acceptance/022/pending.json").read_text())
        before = next(
            row
            for attempt in old["attempts"]
            if attempt["group"] == "B"
            for row in attempt["rows"]
            if row["case"] == "503"
        )
        self.assertEqual(lab.parse("approval-503", tap(before), 0)["state"], "difference")
        latest = json.loads((lab.ROOT / "docs/acceptance/023/pending.json").read_text())
        after = next(row for row in latest["rows"] if row["case"] == "approval-503")
        after["case"] = "503"
        for row in after["observations"]:
            self.assertIs(row.pop("sameSequence"), True)
        self.assertEqual(lab.parse("approval-503", tap(after), 0)["state"], "passed")
        for change in (dict(actions=1), dict(errors=1), dict(westDraft=False), dict(draftRestored=False)):
            wrong = deepcopy(after)
            wrong["observations"][0].update(change)
            self.assertNotEqual(lab.parse("approval-503", tap(wrong), 0)["state"], "passed")
        after["observations"][0]["reads"].append([5, 200])
        self.assertEqual(lab.parse("approval-503", tap(after), 0)["state"], "review")
        after["observations"][0]["reads"].append([5, 503])
        with self.assertRaises(ValueError):
            lab.parse("approval-503", tap(after), 0)

    def test_scoped_domain_tests_need_both_titles(self):
        first, second = lab.SUITES["poll"]
        body = "\n".join(
            [
                f"ok 1 - {first}",
                f"ok 2 - {second}",
                "1..2",
                "# tests 2",
                "# pass 2",
                "# fail 0",
                "# cancelled 0",
                "# skipped 0",
                "# todo 0",
            ]
        )
        self.assertEqual(lab.parse("poll", body, 0)["state"], "passed")
        for bad in (
            body.replace(first, second),
            body.replace("1..2", "1..1"),
            body.replace("# pass 2", "# pass 1").replace("# skipped 0", "# skipped 1"),
        ):
            with self.assertRaises(ValueError):
                lab.parse("poll", bad, 0)
        with self.assertRaises(ValueError):
            lab.parse("state", body, 0)

    def test_late_detail_must_cross_a_new_read_without_writes(self):
        event = dict(
            outcome="withdrawn",
            inline=True,
            ms=92,
            lagReads=1,
            detailReads=["lag", "current"],
            writes=0,
            reappeared=False,
        )

        def text(*items):
            return "\n".join("# " + json.dumps(e) for e in items)

        dock = event | dict(inline=False)
        self.assertEqual(lab.chronology(text(event, dock)), [event, dock])
        for delta in (
            dict(inline=False),
            dict(writes=1),
            dict(reappeared=True),
            dict(detailReads=["lag"]),
            dict(private=True),
            dict(ms=False),
        ):
            with self.assertRaises(ValueError):
                lab.chronology(text(event | delta, dock))
