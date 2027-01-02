"""Exercise INT-073 trace guards without browser, network, credentials or private receipts."""

import unittest

import ssh_touch_review as driver
from ssh_touch_review_results import trace


def sample(mode):
    present = dict(
        role=1,
        matched=int(mode != "missing"),
        real=1,
        present=1,
        disabled=False,
        inert=False,
        inside=True,
        hit=True,
    )
    absent = dict(role=0, matched=0, real=0, present=0, disabled=False, inert=False, inside=False, hit=False)
    tapped = int(mode != "missing")
    end = 110 if mode == "observe" else 10000 + 70 + 30 * tapped
    return dict(
        mode=mode,
        before=present,
        after=absent if mode == "observe" else present.copy(),
        actions=dict(pointer=tapped, clicked=tapped, blocked=int(mode == "swallow")),
        step={"observe": "done", "missing": "activate", "swallow": "detach"}[mode],
        begin=70,
        end=end,
        until=end + 1,
        calls=[
            dict(tag=tag, sent=k * 10, received=k * 10 + 5, status=202 if tag == "connect" else 200)
            for k, tag in enumerate(("status", "credentials", "connect", "targets"))
        ],
        **(dict(activated=100) if tapped else {}),
    )


class TouchForm(unittest.TestCase):
    def test_roles(self):
        for mode in driver.CASES:
            row = sample(mode)
            self.assertEqual(trace(row, mode), row)
            with self.assertRaises(ValueError):
                trace(row, "swallow" if mode == "missing" else "missing")
            row["before"]["hit"] = False
            with self.assertRaises(ValueError):
                trace(row, mode)

    def test_refuse_synthetic_pass(self):
        for field, value in (("activated", 70), ("step", "detach"), ("end", 110)):
            row = sample("missing")
            row[field] = value
            with self.assertRaises(ValueError):
                trace(row, "missing")
        row = sample("swallow")
        row["actions"]["clicked"] = True
        with self.assertRaises(ValueError):
            trace(row, "swallow")

    def test_reject_extra_write_or_sensitive_data(self):
        for tag in ("otherWrite", "connect", "targets"):
            row = sample("swallow")
            extra = dict(tag=tag, sent=250, received=300, status=202 if tag == "connect" else 200)
            if tag == "targets":
                extra["headers"] = {}
            row["calls"].append(extra)
            with self.assertRaises(ValueError):
                trace(row, "swallow")
        row = sample("observe")
        row["calls"][-1].update(sent=71, received=74)
        with self.assertRaises(ValueError):
            trace(row, "observe")
        row = sample("observe")
        row["after"]["present"] = 1
        with self.assertRaises(ValueError):
            trace(row, "observe")

    def test_refuse_ambiguous_helper(self):
        with self.assertRaises(ValueError):
            driver.modified(driver.BEFORE * 2, "observe")
        with self.assertRaises(ValueError):
            driver.modified(driver.BEFORE, "extra")
        self.assertIn("observeClose", driver.modified(driver.BEFORE, "observe"))
