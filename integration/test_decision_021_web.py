"""Missing actions, stale selectors, wrong scope and out-of-order roster controls cannot pass."""

import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

import decision_021_web as lab
import decision_021_web_results as results
from replay import Journal


def fake_tap(case, failed=False):
    names = lab.SUITES[case]
    lines = ["TAP version 13"]
    for i, title in enumerate(names, 1):
        lines.extend(["# Subtest: " + title, ("not " if failed and i == 1 else "") + f"ok {i} - {title}"])
    lines += [
        f"1..{len(names)}",
        f"# tests {len(names)}",
        f"# pass {len(names) - int(failed)}",
        f"# fail {int(failed)}",
        "# skipped 0",
        "# cancelled 0",
        "# todo 0",
    ]
    return "\n".join(lines) + "\n"


def synthetic():
    old = dict(request=3, status=200, held=True, manage=True, restricted=False)
    selected = dict(request=4, status=200, selected=True, manage=False, restricted=False)
    epoch = dict(selected, manage=True)
    series = [
        [dict(epoch, restricted=True)],
        [epoch],
        [selected],
        [],
        [old, selected],
        [selected, old],
        [epoch],
        [old],
    ]
    rows = []
    for i, (title, replies) in enumerate(zip(lab.SUITES["062"], series, strict=True)):
        rows.append("# Subtest: " + title)
        rows.append("# H045 " + json.dumps(replies))
        if i in (6, 7):
            rows.append("# H045 failed request numbers " + str([3 if i == 6 else 4]))
    return "\n".join(rows) + "\n"


class Evidence(unittest.TestCase):
    def test_scopes_and_titles(self):
        keys = lab.inputs(lab.ENGINES, lab.SCRIPTS)
        self.assertEqual(len(keys), 19)
        self.assertEqual(sum(len(lab.SUITES[name]) for _, name, _, phase in keys if phase == "mock"), 66)
        self.assertEqual(sum(len(lab.SUITES[name]) for _, name, _, phase in keys if phase == "domain"), 11)
        for engines, cases in ((["node"], ["040"]), (["chromium"] * 2, ["016"]), (["webkit"], ["042"] * 2)):
            with self.assertRaises(ValueError):
                lab.inputs(engines, cases)
        titles = [x for group in lab.SUITES.values() for x in group]
        for case, names in lab.SUITES.items():
            pattern = lab.command(case)[-2].split("=", 1)[1]
            self.assertEqual([title for title in titles if re.fullmatch(pattern, title)], names)
            self.assertEqual(lab.decode(case, fake_tap(case), 0)["pass"], len(names))

    def test_failed_tap_kept_and_missing_or_repeated_case_rejected(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            path = folder / "016-webkit.log"
            path.write_text(fake_tap("016", True))
            evidence = lab.observation(folder, "016", "webkit", 1)
            self.assertEqual(evidence["state"], "failed")
            self.assertEqual(evidence["failedTests"], [1])
            a, b = lab.SUITES["016"]
            text = fake_tap("016")
            for broken in (
                "",
                text.replace(a, b),
                text.replace("1..2", "1..1"),
                text.replace("ok 1", "not ok 1"),
                text.replace("# skipped 0", "# skipped 1"),
            ):
                path.write_text(broken)
                self.assertEqual(lab.observation(folder, "016", "webkit", 0)["state"], "invalid-report")

    def test_prior_response_and_failed_epoch_read_do_not_substitute(self):
        log = synthetic()
        self.assertEqual(results.roster_order(log)["epoch"], 4)
        for broken in (
            log.replace("numbers [3]", "numbers [4]"),
            log.replace("numbers [4]", "numbers [1]"),
            log.replace('"status": 200', '"status": 404'),
            log.replace("the revocation response", "unknown"),
            log.replace("numbers [3]", "numbers [true]"),
            log.replace("numbers [3]", "numbers [3,3]"),
            log.replace('"restricted": true', '"restricted": false', 1),
            log.replace("# H045 []", "# H045 []\n# H045 malformed"),
        ):
            with self.assertRaises(ValueError):
                results.roster_order(broken)

    def test_unknown_runtime_rejected(self):
        sample = dict(
            node="v22.0.0", playwright="1.2.3", browserManifest={k: ["100", "10.1"] for k in lab.ENGINES}
        )
        self.assertEqual(results.runtime(sample), sample)
        with self.assertRaises(ValueError):
            results.runtime(dict(sample, extra="test"))
        with self.assertRaises(ValueError):
            results.runtime(dict(sample, browserManifest={"chromium": ["10", "10.0"]}))

    def test_interruption_keeps_unstarted_input_separate(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            keys = lab.inputs(["webkit"], ["016", "042"])
            journal = Journal(folder, keys)
            journal.phase = "mock"
            journal.data.update(batch="0123", exception="KeyboardInterrupt")
            journal.emit(keys[0], "started")
            journal.finish(interrupted=True)
            receipt = results.collect(folder, dict(batch="0123"))
            self.assertEqual(receipt["state"], "interrupted")
            self.assertEqual([r["state"] for r in receipt["rows"]], ["interrupted", "not-run"])
            journal.save("finished")
            with self.assertRaises(ValueError):
                results.collect(folder, dict(batch="0123"))

    def test_independent_receipt_validation(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            runtime = dict(
                node="v22.0.0", playwright="1.2.3", browserManifest={k: ["100", "10.1"] for k in lab.ENGINES}
            )
            key = ["B", "040", "node", "domain"]
            binding = dict(batch="0123", serviceStarted=False)
            run = dict(
                **binding, attempt="f" * 32, inputs=[key], runtime=runtime, state="finished", phase="complete"
            )
            meta = folder / "run.json"
            meta.write_text(json.dumps(run))
            log = folder / "040-node.log"
            log.write_text(fake_tap("040"))
            header = dict(zip(results.FIELDS, key, strict=True), attempt=run["attempt"], phase="domain")
            row = dict(**header, **lab.observation(folder, "040", "node", 0))
            ledger = folder / "attempts.jsonl"
            valid = json.dumps(dict(**header, state="started")) + "\n" + json.dumps(row) + "\n"
            ledger.write_text(valid)
            self.assertEqual(results.collect(folder, binding)["rows"], [row])
            for replacement in (dict(batch="9999"), dict(serviceStarted=True)):
                with self.assertRaises(ValueError):
                    results.collect(folder, replacement)
            ledger.write_text(valid + valid)
            with self.assertRaises(ValueError):
                results.collect(folder, binding)
            ledger.write_text(valid)
            log.write_text(fake_tap("040", True))
            with self.assertRaises(ValueError):
                results.collect(folder, binding)
            log.write_text(fake_tap("040"))
            del run["runtime"]
            meta.write_text(json.dumps(run))
            with self.assertRaises(ValueError):
                results.collect(folder, binding)
