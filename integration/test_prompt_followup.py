"""Offline contracts for the additional 007 prompt saves. No service or browser."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import prompt_followup as lab


def sample(i, **diff):
    return (
        dict(
            list=True,
            editors=0,
            order=True,
            methods=lab.REQUESTS[i].copy(),
            beforeSave=2 + i,
            beforeSubmit=1 + 2 * i,
        )
        | diff
    )


def source(filename, line):
    return json.loads((lab.ARCHIVE / filename).read_bytes().splitlines()[line - 1])


def passing():
    data = lab.metadata()
    rows = data["observations"] = []
    for filename, initial, business in (("draft-loss.jsonl", 13, 19), ("draft-repeat.jsonl", 3, 4)):
        rows.append(source(filename, initial))
        row = source(filename, business)
        row["checks"] = lab.EXPECTED.copy()
        row["followups"] = lab.inspect(row, [sample(1), sample(2)])
        rows.append(row)
    return data


class Followup(unittest.TestCase):
    def test_uninstrumented_failure_and_retest_are_not_new_diagnostics(self):
        original = source("draft-loss.jsonl", 43)
        again = source("draft-repeat.jsonl", 4)
        self.assertEqual((original["run"], original["batch"]), (again["run"], again["batch"]))
        self.assertEqual(original["checks"], lab.PREFIX + [lab.CHECK + "1"])
        self.assertEqual(original["failure"], lab.CHECK + "2")
        self.assertFalse(original["passed"])
        self.assertTrue(again["passed"])
        for row in (original, again):
            with self.assertRaises(ValueError):
                lab.inspect(row, [])

    def test_both_saves_retain_each_predicate_and_exact_order(self):
        data = passing()
        lab.verify(data)
        for row in data["observations"][1::2]:
            self.assertEqual([(d["get"], d["put"]) for d in row["followups"]], [(2, 2), (4, 2)])
        for index in (1, 2):
            for wrong in (
                dict(list=False),
                dict(editors=1),
                dict(methods=lab.REQUESTS[index] + ["GET"], order=False),
                dict(methods=list(reversed(lab.REQUESTS[index])), order=False),
            ):
                evidence = deepcopy(data)
                failed = evidence["observations"][-1]
                stage = lab.CHECK + str(index)
                failed.update(
                    exit=1,
                    passed=False,
                    reason="assertion",
                    failure=stage,
                    checks=lab.EXPECTED[: lab.EXPECTED.index(stage)],
                )
                observations = [sample(i) for i in range(1, index)] + [sample(index, **wrong)]
                failed["followups"] = lab.inspect(failed, observations)
                lab.verify(evidence)
                self.assertEqual(failed["followups"][-1]["editorAfterShortCircuit"], "list" in wrong)
                with self.assertRaises(ValueError):
                    lab.inspect(failed, [sample(i) for i in range(1, index + 1)])

    def test_no_extra_fields_wrong_versions_or_missing_native_and_client_outcomes(self):
        data = passing()
        for wrong in (
            dict(run="other"),
            dict(group="C"),
            dict(view="touch"),
            dict(engine="webkit"),
            dict(extra="unexpected"),
            dict(checks=lab.EXPECTED[:-1]),
            dict(exit=1),
        ):
            altered = deepcopy(data)
            altered["observations"][-1].update(wrong)
            with self.assertRaises(ValueError):
                lab.verify(altered)
        for wrong in (
            dict(get=3),
            dict(put=True),
            dict(beforeSave=-1),
            dict(beforeSubmit=9),
            dict(device=1),
            dict(methods=["unexpected"]),
            dict(editors=False),
            dict(extra="unexpected"),
            dict(order=False),
        ):
            altered = deepcopy(data)
            altered["observations"][-1]["followups"][1].update(wrong)
            with self.assertRaises(ValueError):
                lab.verify(altered)
        data["observations"].pop(2)
        with self.assertRaises(ValueError):
            lab.verify(data)

    def test_private_copy_keeps_server_and_original_assertions(self):
        with TemporaryDirectory() as tmp:
            src = Path(tmp)
            script = src / lab.SCRIPT
            script.parent.mkdir(parents=True)
            code = lab.git(lab.ROOT, "show", lab.paired.read_pins(lab.PINS)[lab.paired.FE] + ":" + lab.SCRIPT)
            script.write_bytes(code)
            self.assertEqual(lab.install(src), lab.metadata()["diagnostic"])
            text = script.read_text()
            self.assertIn("await route.fetch({ maxRetries: 0, maxRedirects: 0, timeout: 9000 })", text)
            self.assertIn("await route.fulfill({response: reply})", text)
            self.assertIn("assert.deepEqual(await result.json(), { revision: index + 1, items })", text)
            self.assertIn("list && !editors && order,", text)
            self.assertEqual(
                text.count("await activate(submit)"), code.decode().count("await activate(submit)")
            )
            self.assertLess(text.index("const beforeSave"), text.index("new Event('online')"))
            self.assertLess(text.index("new Event('online')"), text.index("const beforeSubmit"))
            self.assertNotIn("waitForTimeout", text)
            with self.assertRaises(ValueError):
                lab.install(src)

    def test_only_selected_checks_and_aggregate_counts_leave_the_private_copy(self):
        row = source("draft-repeat.jsonl", 4)
        row["checks"] = lab.EXPECTED.copy()
        proof = dict(run=row.pop("run"), frontendFiles=3)
        batch = row.pop("batch")
        with TemporaryDirectory() as tmp:
            target = Path(tmp)
            values = dict(
                backend="rust", engine="chromium", browserVersion=row["browser"], publicFiles=3, checks=[]
            )
            for key in row["checks"]:
                scope = sample(int(key[-1])) if key.startswith(lab.TRACE) else "not-exported"
                values["checks"].append(
                    dict(id=key, scope=scope, input="mouse", viewport=dict(width=1360, height=840))
                )
            raw = target / "D-prompt-server-chromium-desktop.out"
            raw.write_text(json.dumps(values))
            with (
                patch.object(lab.paired, "probe", return_value=row),
                patch.object(lab.rollup, "tls_files", return_value={"publicFiles": 3}),
            ):
                clean = lab.observe(None, None, target, "D", target, proof, "prompt-server", batch)
            self.assertNotIn("not-exported", json.dumps(clean))
            self.assertEqual(clean["followups"][1]["methods"], lab.REQUESTS[2])


if __name__ == "__main__":
    unittest.main()
