"""Preserve the first timeout, native counts and the distinction between DOM and gate timing."""

from copy import deepcopy
import json
import unittest

import catalog_touch as lab


def report():
    return json.loads((lab.PUBLIC / "catalog-touch.json").read_bytes())


def archive(batch, name):
    file = lab.PUBLIC.parent / batch / (name + ".jsonl")
    return [
        r
        for line in file.read_text().splitlines()
        if (r := json.loads(line))["case"] == "catalog-round" and r["view"] == "touch" and r["group"] == "D"
    ]


class Touch(unittest.TestCase):
    def test_keep_timeout_and_independent_reread(self):
        for batch, names, failures, repeats in (
            (
                "001",
                ("extended-touch", "extended-other"),
                {"chromium", "firefox"},
                ("touch-reread-D", "extended-firefox-recheck"),
            ),
            ("006", ("core",), {"chromium"}, ("catalog-retry",)),
        ):
            rows = [r for n in names for r in archive(batch, n)]
            self.assertCountEqual([r["engine"] for r in rows], ("chromium", "firefox", "webkit"))
            for r in rows:
                self.assertTrue(r["assets"])
                self.assertEqual(r["passed"], r["engine"] not in failures)
                if not r["passed"]:
                    self.assertEqual(
                        (r["exit"], r["failure"], r["reason"], r["line"], r["checks"]),
                        (1, "FE4.batch.cold", "timeout", 143, lab.DONE[:1]),
                    )
            others = [r for n in repeats for r in archive(batch, n)]
            self.assertEqual(len(others), 4 if batch == "001" else 1)
            for r in others:
                self.assertTrue(r["passed"])
                self.assertEqual(r["checks"], lab.DONE)
                self.assertEqual(r["run"], rows[0]["run"])

    def test_source_and_trial_bounds(self):
        d = report()
        pins = lab.read_pins(lab.ROOT / "integration/batches/006.json")
        public = json.loads((lab.PUBLIC / "increment.json").read_bytes())
        self.assertEqual(
            (d["batch"], d["group"], d["case"], d["view"]), (public["batch"], "D", "catalog-round", "touch")
        )
        self.assertEqual((d["fe"], d["main"], d["rust"]), (pins[lab.FE], pins["main"], pins[lab.BE]))
        self.assertEqual(d["playwright"], "1.65.0")
        self.assertEqual(d["lock"], "b3a3a66c6fb7ebc66e94da8c53206f93501e657d2579002ac05a1eaf503488e7")
        self.assertEqual(
            d["program"],
            {k: public["groups"]["D"][k] for k in ("run", "binarySha256", "frontendSha256", "frontendFiles")},
        )
        self.assertEqual(d["scripts"], lab.PINS)
        self.assertEqual(
            d["measured"],
            {
                lab.PROBE: "5e8ba35275b844f436b332794b4c0d9d8a66ac9b83e592668444287bd0c1fa3e",
                lab.NATIVE: "faac67d74a1a038c69ce3026b217fef79ae0d3e2ead7002ef531889deca16700",
            },
        )
        self.assertEqual(len(d["results"]), 6)
        self.assertEqual([(r["index"], r["engine"]) for r in d["results"]], list(enumerate(lab.SCHEDULE, 1)))
        for name in lab.PINS:
            with self.assertRaises(ValueError):
                lab.instrument(name, b"different source")

    def test_visible_changes_do_not_rewrite_gate_counts(self):
        traces = []
        for r in report()["results"]:
            self.assertTrue(r["assets"] and r["passed"])
            self.assertEqual((r["exit"], r["browser"], r["checks"]), (0, lab.ENGINES[r["engine"]], lab.DONE))
            observed = lab.verified(r["observed"], r["native"], True)
            for i, t in enumerate(observed["ui"]["traces"]):
                states = t["values"]
                self.assertTrue(all(s["connected"] and s["same"] and s["button"] for s in states))
                self.assertTrue(all(s["checked"] == s["count"] for s in states))
                self.assertTrue(all(s["action"] == observed["stages"][i]["action"] for s in states))
                self.assertEqual(states[0]["count"], 2)
                self.assertFalse(states[0]["disabled"])
                self.assertTrue(
                    all(
                        s["disabled"] and s["clearDisabled"] and s["comboDisabled"] and s["exitDisabled"]
                        for s in states
                        if s["busy"]
                    )
                )
                self.assertTrue(any(s["pending"] == 2 and s["busy"] for s in states))
                self.assertEqual(states[-1]["confirmed"], 2)
                pending = [s["count"] for s in states if s["pending"] == 2]
                if i == 0:
                    traces.append(pending)
                else:
                    self.assertEqual(pending, [2])
        self.assertEqual(traces, [[2, 0], [2, 0], [2, 1, 0], [2, 0], [2], [2]])

    def test_reject_inconsistent_totals_unexpected_fields_and_missing_controls(self):
        r = report()["results"][0]
        for path, value in (
            (("native", "archive"), 3),
            (("native", "archived"), 1),
            (("observed", "writes"), 1),
            (("observed", "stages", 0, "replies"), 1),
            (("observed", "stages", 1, "held"), 1),
            (("observed", "stages", 1, "writes"), 0),
            (("observed", "stages", 0, "checks", "confirm"), False),
            (("observed", "stages", 0, "checks", "clear"), 1),
            (("observed", "ui", "traces", 0, "overflow"), True),
            (("observed", "ui", "traces", 0, "values", 0, "action"), "private"),
            (("observed", "ui", "traces", 0, "values", 0, "title"), "private"),
        ):
            probe = deepcopy(r)
            target = probe
            for k in path[:-1]:
                target = target[k]
            target[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                lab.verified(probe["observed"], probe["native"], True)

    def test_allow_separate_after_timeout_counts_without_claiming_success(self):
        # Parser-only example. No historical failure gets these synthetic values.
        r = report()["results"][0]
        data = r["observed"]
        data.update(held=1, fallback=1, writes=1, stages=data["stages"][:1])
        data["stages"][0].update(waitingMs=10001, checks=dict(close=True, combo=True))
        view = data["ui"]
        view["traces"] = view["traces"][:1]
        trace = view["traces"][0]
        trace["values"] = trace["values"][:4]
        view["final"] = dict(trace["values"][-1], visible=True, excluded=False, labelOverride=False)
        native = dict(archive=2, unarchive=0, archived=2, saved=0, version=1)
        self.assertEqual(lab.verified(data, native, False), data)
        with self.assertRaises(ValueError):
            lab.verified(data, native, True)


if __name__ == "__main__":
    unittest.main()
