"""Offline checks for the INT-040 supplement, including the historical first failures."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from decision_service_results import load
import rank_read_origin as driver
import rank_read_origin_marker as gate
import rank_read_origin_results as results
from scripts.build.common import digest


class OrderOrigin(unittest.TestCase):
    def setUp(self):
        self.data = load(results.REPORT)

    def test_immutable_history_and_observers(self):
        self.assertEqual(list(self.data), ["018", "019"])
        for number, data in self.data.items():
            proof = load(results.DOC / number / "matrix.json")
            self.assertEqual(proof["batch"], data["batch"])
            self.assertEqual({k: v["commit"] for k, v in proof["branches"].items()}, data["pins"])
            self.assertEqual(
                data["build"], {k: proof["groups"]["C"][k] for k in results.replay_evidence.PROOF}
            )
            self.assertEqual(list(results.SITES[number]), data["sites"])
            self.assertEqual(set(data["runs"]), set(results.PRIOR[number]) | set(results.MODES))
            for slot, rows in data["runs"].items():
                if slot in results.PRIOR[number]:
                    directory = results.DOC / number / results.PRIOR[number][slot]
                    old = load(directory / "runs.json")["attempts"][slot]
                    for key in ("attempt", "journal", "source"):
                        self.assertEqual(rows[key], old[key])
                    for row in map(json.loads, (directory / "paired.jsonl").read_text().splitlines()):
                        if (row["attempt"], row["group"], row["case"], row["view"]) == (
                            old["attempt"],
                            "C",
                            "ranks-reads",
                            "desktop",
                        ):
                            report = rows["engines"][row["engine"]]
                            for key in ("trace", "raw", "failure", "state", "browser"):
                                self.assertEqual(row.get(key), report[key])
                    continue
                first = number == "018" and slot == "natural"
                self.assertIs(rows["outerError"], first)
                now = dict(driver=digest(Path(driver.__file__)), probe=digest(driver.PROBE), mode=slot)
                self.assertEqual(rows["observer"], results.original_observer() if first else now)
                if slot == "marker":
                    self.assertEqual(rows["markerObserver"], gate.marker())
                self.assertEqual(len(rows["pilots"]), len(rows["engines"]))

    def test_reproduced_and_separate(self):
        runs = self.data["018"]["runs"]
        self.assertEqual(runs["ranks-reads"]["engines"]["chromium"]["counts"]["W09-227"], [2, 2])
        self.assertEqual(runs["repeat-rank-reads"]["engines"]["chromium"]["counts"]["W09-227"], [2, 1])
        self.assertEqual(runs["invalid-reads"]["engines"]["firefox"]["counts"]["W09-226"], [2, 2])
        for number, data in self.data.items():
            profiles = data["runs"]
            for engine in driver.ENGINES:
                natural = profiles["natural"]["engines"][engine]
                self.assertEqual(natural["mutations"], 13)
                self.assertEqual(natural["state"], "passed")
                held = profiles["held"]["engines"][engine]
                self.assertEqual(held["failure"], "W09-227" if engine == "chromium" else "W09-226")
                self.assertEqual(held["byKey"][-1][:2], [[0, "save"], [1, "save"]])
                extras = 1 if number == "019" and engine == "firefox" else 2
                self.assertEqual([p[1] for p in held["byKey"][-1][2:]], ["page"] * extras)
                self.assertEqual(results.late(held["traffic"], held["mutations"]), held["afterReadMs"])
            controlled = profiles["marker"]["engines"]["chromium"]
            self.assertEqual(controlled["counts"]["W09-227"], [2, 2] if number == "018" else [1, 1])
            self.assertEqual(controlled["delay"]["arrivals"], [0, 1, 2])
            self.assertEqual(controlled["delay"]["released"], 2)

    def test_no_early_release_or_mislabelled_stack(self):
        data = self.data["019"]["runs"]["marker"]["engines"]["chromium"]
        for patch in (dict(released=0), dict(boundary=2), dict(arrivals=[0]), dict(keys=14)):
            with self.assertRaises(ValueError):
                results.delay(data["delay"] | patch, data)
        traffic = deepcopy(data["traffic"])
        fourth = [r for r in traffic if r[1] == "H080"][-1]
        reply = next(r for r in traffic if r[1:] == ["ok", fourth[2]])
        traffic.remove(reply)
        traffic.insert(traffic.index(fourth) + 1, reply)
        with self.assertRaises(ValueError):
            results.late(traffic, 2)
        frames = [
            ["SessionWorkspace", 2, 360666],
            ["sessionPreferences", 1, 998],
            ["SessionWorkspace", 2, 453426],
        ]
        self.assertEqual(results.classify("018", "chromium", frames), "page")
        for num, stack in (
            ("019", frames),
            ("018", frames[:-1]),
            ("018", frames[:2] + [["sessionPreferences", 1, 2410]]),
        ):
            with self.assertRaises(ValueError):
                results.classify(num, "chromium", stack)

    def test_refuse_lost_key_wrong_cas_or_extra_write(self):
        events = [[0, 1, "request", 1, "H114"], [1, 1, "response", 1, 200]]
        for n in (2, 3, 4):
            events.extend([[2 * n, 1, "request", n, "H073"], [2 * n + 1, 1, "response", n, 200]])
        row = dict(
            state="failed",
            exit=1,
            nodeExit=1,
            reason="assertion",
            failure="W09-226",
            checks=["FE4.receipt.start", "FE4.receipt.wire.W09-226", "INT.ranks.reads.W09-226.2.1.1.1.1"],
        )
        summary = results.windows(row, events)
        with self.assertRaises(ValueError):
            results.windows(row, events + [[10, 1, "request", 5, "H114"]])
        frames = [["SessionWorkspace", 2, 360666], ["sessionPreferences", 1, 998]]
        save = frames + [["sessionPreferences", 1, 2424]]
        page = frames + [["SessionWorkspace", 2, 453426]]
        calls = [["key"], ["write"], ["read", 0, save], ["read", 1, save], ["read", 0, page]]
        sidecar = dict(
            control=False,
            calls=calls,
            reads=[[0, 2], [1, 2], [0, 2]],
            markers=[],
            history=[
                ["write", 1],
                ["read", 1],
                ["finished", 1],
                ["read", 2],
                ["finished", 2],
                ["read", 3],
                ["finished", 3],
            ],
        )
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.origin"

            def collect(patch):
                path.write_text(json.dumps(sidecar | patch))
                return results.capture("018", "chromium", path, events, summary, "natural")

            self.assertEqual(collect({})["byKey"][1][-1], [0, "page"])
            for patch in (
                dict(calls=calls[1:]),
                dict(reads=[[0, 2], [1, 2], [0, 1]]),
                dict(calls=calls[:2] + [calls[3], calls[2], calls[4]]),
            ):
                with self.assertRaises(ValueError):
                    collect(patch)

    def test_split_projection_has_independent_evidence(self):
        active = load(results.SPLIT)
        self.assertEqual(list(active), ["018", "019"])
        for number, profile in active.items():
            self.assertEqual(profile["build"], self.data[number]["build"])
            self.assertEqual(set(profile["runs"]), {"active"})
            run = profile["runs"]["active"]
            self.assertEqual(run["activeObserver"], results.split.signature())
            self.assertNotIn(run["attempt"], {row["attempt"] for row in self.data[number]["runs"].values()})
            self.assertEqual(set(run["engines"]), {"firefox"})
            self.assertEqual(len(run["pilots"]), 1)
            row = run["engines"]["firefox"]
            self.assertEqual(row["afterReadMs"], results.late(row["traffic"], 1, active=True))
            self.assertEqual(row["byKey"][1][:2], [[0, "save"], [1, "save"]])
            without_active = [event for event in row["traffic"] if event[1] != "H052"]
            with self.assertRaises(ValueError):
                results.late(without_active, 1, active=True)
        first = active["018"]["runs"]["active"]["engines"]["firefox"]
        self.assertEqual(first["failure"], "W09-226")
        self.assertEqual(first["counts"]["W09-226"], [3, 2])
        self.assertEqual(first["byKey"][1][2:], [[0, "active"], [1, "page"], [0, "page"]])
        second = active["019"]["runs"]["active"]["engines"]["firefox"]
        self.assertEqual(second["failure"], "W09-226")
        self.assertEqual(second["counts"]["W09-226"], [2, 1])
        self.assertEqual(second["byKey"][1][2:], [[0, "newer"]])
        self.assertEqual(second["afterReadMs"], dict(afterFirst=[4, 5], afterBoth=[-32, -31]))
        frames = [
            ["SessionWorkspace", 2, 358069],
            ["sessionPreferences", 1, 1106],
            ["sessionPreferences", 1, 1762],
        ]
        self.assertEqual(results.classify("019", "firefox", frames), "newer")
        with self.assertRaises(ValueError):
            results.classify("019", "chromium", frames)
