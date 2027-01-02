"""Negative controls for touch probes and browser-only receipts. No services or network."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from batch import FE, ROOT, git, read_pins
import catalog_recheck as catalog
import catalog_recheck_batch as batch
import catalog_recheck_draft as draft
import catalog_recheck_web as web
import catalog_recheck_reconnect as reconnect
import catalog_touch


class CatalogTests(unittest.TestCase):
    def test_temporary_fixture_preserves_batch_permissions_and_final_results(self):
        pin = read_pins(ROOT / "integration/batches/017.json")[FE]
        with TemporaryDirectory() as t:
            root = Path(t)
            folder = root / "scripts/frontend_acceptance"
            folder.mkdir(parents=True)
            names = [
                catalog_touch.PROBE,
                catalog_touch.NATIVE,
                *[record[0] for record in catalog.FIXTURES.values()],
            ]
            for name in names:
                (folder / name).write_bytes(git(ROOT, "show", pin + ":scripts/frontend_acceptance/" + name))
            batch.bind_instance(root, ["clients", *catalog.CASES], "D")
            body = (folder / catalog_touch.PROBE).read_text()
            for marker in (
                " 2 项",
                "await activate(confirm)",
                "await checkHeld(page, restore)",
                "permit(req)",
                "request.items.every(",
                "W10-153.",
                "W10-160.",
                "W10-155.",
                "W10-223",
                "W10-224",
                "beforeRelease(requests,start,batch,batches)",
            ):
                self.assertIn(marker, body)
            self.assertNotIn("await confirm.isDisabled()", body)
            search = (folder / "catalog_search_pair.mjs").read_text()
            for marker in (
                "' '.repeat(152) + 'indexed '",
                "elapsed >= 240",
                "elapsed < 1200",
                "await input.press('Enter')",
            ):
                self.assertIn(marker, search)
            with self.assertRaises(ValueError):
                catalog.install(root, ["clients", "search"], "D")

    def test_two_pending_items_on_same_locked_control(self):
        gate = dict(
            button=True,
            same=True,
            connected=True,
            visible=True,
            busy=True,
            disabled=True,
            comboDisabled=True,
            clearDisabled=True,
            exitDisabled=True,
            excluded=False,
            labelOverride=False,
            action="archive",
            count=0,
            checked=0,
            pending=2,
            confirmed=0,
        )
        stage = dict(heldState=gate, action="archive", counts=[2, 2, 0])
        self.assertTrue(batch.validate(stage))
        self.assertTrue(batch.validate(dict(stage, heldState=dict(gate, count=2, checked=2))))
        for field, value in gate.items():
            with self.subTest(field=field):
                changed = not value if type(value) is bool else "unarchive" if field == "action" else 1
                self.assertFalse(batch.validate(dict(stage, heldState=dict(gate, **{field: changed}))))
        self.assertFalse(batch.validate(dict(stage, counts=[0])))

    def test_draft_rejects_missed_duplicate_or_untrusted_tap(self):
        checks = ["FE6.2.noReplay", "FE3.account.scope", "W15-104.once", "W15-108.saved"]
        for i, label in enumerate(("same", "changed"), start=1):
            prefix = "INT.tap." + label
            checks.extend([prefix + ".target", prefix + ".done.sent.0"])
            checks.extend(
                prefix + ".event." + event for event in ["101", "111", "201", "211", "301", "311"] * i
            )
        row = dict(case="draft", checks=checks)
        self.assertTrue(draft.assess(row, {}))
        for events in ([], ["210"], ["211", "211"]):
            changed = list(checks)
            i = changed.index("INT.tap.same.event.211")
            changed[i : i + 1] = ["INT.tap.same.event." + n for n in events]
            self.assertFalse(draft.assess(dict(row, checks=changed), {}))

    def test_parallel_preference_failure_is_rethrown(self):
        source = reconnect.START + "\n    await click()\n" + reconnect.RESULT
        legacy = reconnect.instrument(source, True, True)
        revised = reconnect.instrument(source, True, False)
        normal = reconnect.instrument(source, False, False)
        self.assertIn(reconnect.START, legacy)
        self.assertIn(reconnect.RESULT, legacy)
        self.assertIn(reconnect.FAULT, legacy)
        self.assertEqual(revised.replace(reconnect.FAULT, ""), normal)
        self.assertIn("if ('error' in result) throw result.error", normal)
        self.assertLess(normal.index("error => ({ error })"), normal.index("await click()"))
        self.assertNotIn("route.abort", normal)
        with self.assertRaises(ValueError):
            reconnect.instrument(source + reconnect.START, False, False)

    def test_picker_requires_each_size_and_successful_removal(self):
        log = "ok 1 - " + web.TEST + "\n# tests 1\n# pass 1\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
        for w, h, n in web.SIZES:
            for step in web.CHOOSER:
                log += f"# INT picker {step} {w} {h} {n}\n"
        self.assertEqual(len(web.attachment_result(log, False, True)["steps"]), 16)
        for marker in ("removed", "visible", "picked", web.TEST):
            with self.assertRaises(ValueError):
                web.attachment_result(log.replace(marker, "missing", 1), False, True)

    def test_theme_requires_response_fresh_preference_and_both_metadata_fields(self):
        sample = dict(
            kind="after",
            us=1,
            media="dark",
            select="system",
            preference="system",
            root="dark",
            scheme="dark",
            tint="dark",
        )
        data = dict(
            complete=True,
            network=[["start", "PUT"], ["200", "PUT"]],
            events=[
                dict(sample, kind=k) for k in ("initial", "media", "select", "after", "frame1", "frame2")
            ],
        )

        def parse(points, trace):
            lines = [web.theme.PASS, web.theme.TAG + json.dumps(trace)]
            lines.extend("INT point " + k + " " + json.dumps(v) for k, v in points.items())
            return web.theme_result("\n".join(lines), "hold", False)

        points = dict(early=dict(sample, preference="dark"), saved=sample, applied=sample)
        self.assertTrue(parse(points, data)["finished"])
        for invalid in (
            dict(points, applied=dict(sample, preference="dark")),
            dict(saved=sample, applied=sample),
            dict(points, saved=dict(sample, private="unexpected")),
        ):
            with self.assertRaises(ValueError):
                parse(invalid, data)
        for field in ("root", "scheme", "tint"):
            changed = deepcopy(data)
            changed["events"][-1][field] = "light"
            with self.assertRaises(ValueError):
                parse(points, changed)
        with self.assertRaises(ValueError):
            parse(points, dict(data, network=[["start", "PUT"]]))


if __name__ == "__main__":
    unittest.main()
