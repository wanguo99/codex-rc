"""Offline checks of the regeneration runner. No browser, SSH target or application is started."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import regenerate_check as lab
from regenerate_check_pair import verify_dispatch


def trial(number="001", gap=False):
    data = lab.metadata(number)
    rows = data["cases"] = []
    for case in ("clients", *lab.VARIANTS):
        row = dict(
            case=case,
            group="A",
            engine="chromium",
            view="desktop",
            exit=0,
            passed=True,
            assets=True,
            checks=lab.CLIENTS.copy(),
            batch=data["batch"],
            run=data["run"],
            browser="158.0.0.1",
        )
        rows.append(row)
        if case == "clients":
            continue
        label = lab.GAP if gap else lab.WAIT
        row["checks"] = [*lab.START, label, "INT.regen." + case, "FE3.account.scope"]
        row["states"] = [lab.expected_state(k) for k in (*lab.START[:2], label, "INT.regen." + case)]
        row["native"] = {
            "counts": {
                "turn/start": 0,
                "turn/steer": 1,
                "thread/goal/set": 0,
                "thread/goal/clear": 0,
                "thread/settings/update": 0,
                "config/read": 0,
                "config/value/write": 0,
                "update_plan": 0,
            },
            "steers": [0, 0, 0, 1, 1],
        }
        if gap:
            row.update(passed=False, failure=label, reason="gap-reproduced")
    return data


class Regeneration(unittest.TestCase):
    def test_active_turn_regeneration_fails_while_preserving_both_later_outcomes(self):
        for number in ("001", "007"):
            sample = lab.read(lab.ROOT / f"docs/acceptance/{number}/regenerate-check.json")
            lab.verify(sample)
            clients, invalid, replacement = sample["cases"]
            self.assertTrue(clients["passed"])
            for row, end in ((invalid, "invalid"), (replacement, "replacement")):
                self.assertFalse(row["passed"])
                self.assertEqual(row["failure"], lab.GAP)
                self.assertEqual(row["native"]["steers"], [0, 0, 0, 1, 1])
                self.assertEqual([s["hint"] for s in row["states"]], ["none", "none", "ended", end])
                self.assertEqual(row["native"]["counts"]["turn/steer"], 1)
                self.assertEqual(sum(row["native"]["counts"].values()), 1)
                self.assertTrue(all(s["draft"] and not s["toolRequests"] for s in row["states"]))

    def test_select_exact_fixtures_for_both_pins(self):
        for number in lab.MATRICES:
            pins, _ = lab.inputs(number)
            with self.subTest(number=number), TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                folder = root / lab.SCRIPTS
                folder.mkdir(parents=True)
                names = (
                    "fe11_report_pair.mjs fe11_report_pair.py plan_generation_pair.py plan_target.py "
                    "plan_modes_pair.py plan_fixture.mjs reader_fixture.mjs registry_fixture.mjs "
                    "single_target.py runtime_pair.py runtime_pair_targets.py"
                ).split()
                for name in names:
                    contents = lab.git(lab.ROOT, "show", f"{pins[lab.paired.FE]}:{lab.SCRIPTS}/{name}")
                    (folder / name).write_bytes(contents)
                original = folder / "fe11_report_pair.mjs"
                saved = original.read_bytes()
                original.write_bytes(saved + b"\n")
                with self.assertRaises(ValueError):
                    lab.install(root, number)
                original.write_bytes(saved)
                lab.install(root, number)
                self.assertEqual(original.read_bytes(), saved)
                text = (folder / "regenerate_check_pair.mjs").read_text()
                self.assertIn("function prompt(index)", text)
                self.assertIn("重新生成计划，可重新划分阶段", text)
                self.assertNotIn("// FE11_PROMPT", text)
                self.assertLess(text.index("await choose(false)"), text.index("choose(true)"))
                self.assertEqual(text.count("await dialog.accept()"), 1)
                self.assertNotIn("route.fulfill", text)
                with self.assertRaises(FileExistsError):
                    lab.install(root, number)

    def test_active_turn_only_exact_prompt_and_count(self):
        payload = dict(
            clientUserMessageId="00000000-0000-4000-8000-000000000001",
            threadId="active",
            expectedTurnId="turn",
            input=[dict(type="text", text="fixture")],
        )
        verify_dispatch([], "active", "turn", "fixture", 0)
        verify_dispatch([payload], "active", "turn", "fixture", 1)
        for writes in (
            [],
            [payload, payload],
            [payload | {"expectedTurnId": "later"}],
            [payload | {"threadId": "other"}],
            [payload | {"another": True}],
            [payload | {"input": [{"type": "text", "text": "other"}]}],
        ):
            with self.assertRaises(AssertionError):
                verify_dispatch(writes, "active", "turn", "fixture", 1)
        with self.assertRaises(AssertionError):
            verify_dispatch([payload], "active", "turn", "fixture", 0)

    def test_early_end_and_no_result_are_not_success(self):
        for number in lab.MATRICES:
            lab.verify(trial(number))
            data = trial(number, gap=True)
            lab.verify(data)
            data["cases"][1]["passed"] = True
            with self.assertRaises(ValueError):
                lab.verify(data)
        data = trial()
        data["cases"] = data["cases"][:1]
        with self.assertRaises(ValueError):
            lab.verify(data)
        data["cases"][0].update(passed=False, exit=1, checks=[], failure="start", reason="timeout")
        lab.verify(data)

    def test_reject_mixed_batches_and_unexpected_actions(self):
        data = trial()
        for modify in (
            lambda r: r.update(run=lab.metadata("007")["run"]),
            lambda r: r.update(group="B"),
            lambda r: r.update(exit=1),
            lambda r: r.update(assets=False),
            lambda r: r.update(case="replacement"),
            lambda r: r["checks"].pop(1),
            lambda r: r["states"][0].update(toolClosed=False),
            lambda r: r["states"][1].update(messages=1),
            lambda r: r["states"][2].update(hint="ended"),
            lambda r: r["states"][2].update(requestLocked=False),
            lambda r: r["states"][3].update(draft=False),
            lambda r: r["states"][3].update(toolRequests=1),
            lambda r: r["native"]["counts"].update({"config/value/write": 1}),
            lambda r: r["native"]["counts"].update({"turn/start": 1}),
            lambda r: r["native"]["counts"].update({"turn/steer": True}),
            lambda r: r["native"]["steers"].__setitem__(2, 1),
            lambda r: r.pop("native"),
            lambda r: r.update(text="fixture"),
        ):
            changed = deepcopy(data)
            modify(changed["cases"][1])
            with self.assertRaises(ValueError):
                lab.verify(changed)

    def test_raw_browser_and_native_agree(self):
        for gap in (False, True):
            data = trial(gap=gap)
            row = data["cases"][1]
            states = iter(row["states"])
            checks = [
                dict(
                    id=k,
                    viewport={"width": 1360, "height": 840},
                    input="mouse",
                    scope="fixture" if k in (lab.START[2], "FE3.account.scope") else next(states),
                )
                for k in row["checks"]
            ]
            raw = json.dumps(
                dict(
                    checks=checks,
                    browserVersion=row["browser"],
                    engine="chromium",
                    backend="python",
                    publicFiles=3,
                )
            ).encode()
            with TemporaryDirectory() as tmp, patch.object(lab, "launch", return_value=(0, raw)):
                stage = Path(tmp)
                (stage / "native.json").write_text(json.dumps(row["native"]))
                proof = dict(run=data["run"], frontendFiles=3)
                got = lab.observe(None, None, "invalid", data, proof, dict(publicFiles=3), stage)
                lab.verify_row(got, "invalid", data)
                self.assertEqual(got, row)

    def test_namespace_and_clean_environment(self):
        with patch.object(lab.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"")) as run:
            lab.launch(Path("/src"), Path("/browser"), Path("/stage"), "invalid")
            command = run.call_args.args[0]
            self.assertEqual(command[:4], ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"])
            self.assertNotIn("--rust-binary", command)
            self.assertEqual(command[-1], lab.SCRIPTS / "regenerate_check_pair.py")
            self.assertEqual(run.call_args.kwargs["env"]["HOME"], "/r")
            self.assertNotIn("SSH_AUTH_SOCK", run.call_args.kwargs["env"])
            with self.assertRaises(ValueError):
                lab.launch(None, None, None, "other")


if __name__ == "__main__":
    unittest.main()
