"""Exercise paired goal diagnostics and evidence rejection without starting product services."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from batch import FE, ROOT, git, read_pins
import target_019_web as ui
import target_019_web_domain as domain
import target_019_web_goal as goal
import target_019_web_receipt as receipt
import target_019_web_results as reports
import target_019_web_scroll as scroll
import target_019_web_077 as extra
import target_019_web_paging as paging
import target_019_web_depth as depth
import target_019_web_takeover as takeover


class ResultTests(unittest.TestCase):
    def test_vite_late_import_probe_keeps_the_test_body(self):
        raw = git(
            ROOT, "show", read_pins(ui.PINS)["main"] + ":frontend/tests/session-list-store.mjs"
        ).decode()
        moved = domain.move_import(raw)
        self.assertEqual(sorted(raw.splitlines()), sorted(moved.splitlines()))
        self.assertLess(moved.index(domain.LATE), moved.index("\ntest("))
        with self.assertRaises(ValueError):
            domain.move_import(moved)
        text = (
            "ok 1 - another\nok 2 - "
            + ui.DOMAIN["session-list-store"][0]
            + "\n# tests 2\n# pass 2\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
        )
        self.assertEqual(domain.full_outcome("session-list-store", text, 0)["pass"], 2)
        with self.assertRaises(ValueError):
            domain.full_outcome("session-list-store", text.replace("INT-003", "unknown"), 0)

    def test_precise_value_and_real_rejection_guards_survive_localization(self):
        pins = read_pins(ui.PINS)
        with TemporaryDirectory() as d:
            root = Path(d)
            scripts = root / "scripts/frontend_acceptance"
            scripts.mkdir(parents=True)
            for name in goal.FIXTURES:
                (scripts / name).write_bytes(
                    git(ROOT, "show", pins[FE] + ":scripts/frontend_acceptance/" + name)
                )
            receipt.prepare(root, ["clients", "goal-receipt"], "A")
            for path in scripts.iterdir():
                if path.suffix == ".mjs":
                    subprocess.run(["node", "--check", path], check=True, timeout=10)
                else:
                    compile(path.read_bytes(), path.name, "exec")
            js = (scripts / "goal_receipt_pair.mjs").read_text()
            for marker in (
                "W19-299",
                "W19-301",
                "W19-581",
                "W19-582",
                "W19-312",
                "ids.length === 6",
                "fresh.revision === prior.revision",
                "fresh.tokensUsed > prior.tokensUsed",
                "value.toLocaleString()",
                "display !== String(fresh.tokensUsed)",
                "await alert.filter({hasText: message}).isVisible()",
            ):
                self.assertIn(marker, js)
            with self.assertRaises(ValueError):
                receipt.localize(js)
            usage = (scripts / "goal_usage_pair.mjs").read_text()
            self.assertIn("last.goal.goal.tokensUsed === 93", usage)
            self.assertIn("blocked.status() === 403", usage)

    def test_rejected_reads_and_locale_require_every_step(self):
        tags = [
            "FE8.goal.resume.rejected",
            "FE8.goal.edit.rejected",
            "W19-299",
            "W19-301",
            "W19-581",
            "W19-582",
            "W19-312",
            "FE8.intents",
        ]
        tags.extend(
            f"INT019.{kind}.{count}.{mode}"
            for count in (3, 5)
            for mode in ("manual", "quiet")
            for kind in ("localized", "rejected")
        )
        row = dict(case="goal-receipt", checks=tags)
        self.assertTrue(receipt.verify("localized", row, {}))
        for n in range(len(tags)):
            self.assertFalse(receipt.verify("localized", row | dict(checks=tags[:n] + tags[n + 1 :]), {}))
        rows = [[1, 1, "request", n, "H089"] for n in range(6)] + [
            [2, 1, "response", n, 200] for n in range(6)
        ]
        reports.check_transport("localized", row["case"], rows)
        with self.assertRaises(ValueError):
            reports.check_transport("localized", row["case"], rows[:-1])

    def test_failure_before_dispatch_is_not_late_failure_after_headers(self):
        first = [
            [1, 1, "request", 1, "H018"],
            [2, 1, "failed", 1],
            [3, 1, "request", 2, "H018"],
            [4, 1, "response", 2, 200],
        ]
        reports.check_transport("network", "registry-recovery", first)
        with self.assertRaises(ValueError):
            reports.check_transport(
                "network", "registry-recovery", [first[0], [1, 1, "response", 1, 200], *first[1:]]
            )
        unrelated = [[5, 1, "request", 3, "H080"], [6, 1, "response", 3, 200]]
        self.assertEqual(reports.sequence(first + unrelated, "registry-recovery"), first)

    def test_nonzero_scroll_must_survive_foreground_timeout(self):
        tags = [
            "FE13.paging.first",
            "FE13.paging.late",
            "FE13.R52.notice",
            "W08-119",
            "W08-120",
            "INT019.scroll.ready",
        ]
        for suffix, valid in [
            ("435.435.12000", True),
            ("435.434.12000", False),
            ("0.0.12000", False),
            ("435.435.2000", False),
        ]:
            row = dict(case="history", checks=[*tags, "INT019.scroll." + suffix])
            self.assertEqual(scroll.verify("scroll", row, {}), valid)
        with TemporaryDirectory() as d:
            root = Path(d)
            scripts = root / "scripts/frontend_acceptance"
            scripts.mkdir(parents=True)
            for file in ("fe13_paging_pair.mjs", "catalog_paging_pair.py"):
                (scripts / file).write_bytes(
                    git(ROOT, "show", read_pins(ui.PINS)[FE] + ":scripts/frontend_acceptance/" + file)
                )
            scroll.prepare(root, ["clients", "history"], "C")
            js = (scripts / "fe13_paging_pair.mjs").read_text()
            self.assertNotIn("Object.defineProperty(document, 'visibilityState'", js)
            for marker in (
                "elapsed >= 11600",
                "elapsed < 16500",
                "rejected.status() === 503",
                "before === after",
                "Input.dispatchTouchEvent",
                "page.mouse.wheel",
                "next().length === 3",
            ):
                self.assertIn(marker, js)

    def test_replaced_cursor_or_extra_page_can_never_pass(self):
        base = [
            "FE13.paging.first",
            "FE13.paging.late",
            "FE13.R52.notice",
            "W08-119",
            "W08-120",
            "INT019.scroll.ready",
            "INT019.scroll.611.611.11998",
            "INT019.end.650.3",
            "INT019.request.1.1",
            "INT019.request.2.1",
            "INT019.request.3.1",
            "INT077.5.928.611.0",
        ]
        for driver, mode in ((depth, "visible"), (extra, "isolated")):
            tags = base + [f"INT019.delivery.{mode}.11998.1.0.1.0.0.611.611"]
            row = dict(case="history", checks=tags)
            self.assertTrue(driver.verify("depth", row, {}))
            for bad in (
                tags + ["INT019.request.4.4"],
                ["INT019.request.2.0" if tag == "INT019.request.2.1" else tag for tag in tags],
                tags[:-1],
            ):
                self.assertFalse(driver.verify("depth", row | dict(checks=bad), {}))
        self.assertFalse(paging.verify("visible", row, {}))

    def test_additional_telemetry_preserves_native_and_page_checks(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            scripts = root / "scripts/frontend_acceptance"
            scripts.mkdir(parents=True)
            for driver in (depth, extra):
                for file in ("fe13_paging_pair.mjs", "catalog_paging_pair.py"):
                    (scripts / file).write_bytes(
                        git(ROOT, "show", read_pins(ui.PINS)[FE] + ":scripts/frontend_acceptance/" + file)
                    )
                driver.prepare(root, ["clients", "history"], "C")
                script = scripts / "fe13_paging_pair.mjs"
                subprocess.run(["node", "--check", script], check=True, timeout=10)
                py = (scripts / "catalog_paging_pair.py").read_text()
                compile(py, "catalog_paging_pair.py", "exec")
                self.assertIn("self.attempts[:3] == self.rejected * 3", py)
                self.assertIn("INT019_NATIVE", py)
                self.assertIn("next().length === 3", script.read_text())
                self.assertIn("W08-120", script.read_text())

    def test_replacement_requires_two_versions_then_two_explicit_retries(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            scripts = root / "scripts/frontend_acceptance"
            scripts.mkdir(parents=True)
            for file in ("fe13_paging_pair.mjs", "catalog_paging_pair.py", "fe13_paging_pair.py"):
                (scripts / file).write_bytes(
                    git(ROOT, "show", read_pins(ui.PINS)[FE] + ":scripts/frontend_acceptance/" + file)
                )
            takeover.prepare(root, ["clients", "history"], "A")
            js = (scripts / "fe13_paging_pair.mjs").read_text()
            subprocess.run(["node", "--check", scripts / "fe13_paging_pair.mjs"], check=True, timeout=10)
            for marker in (
                "refreshed.nextCursor !== first.nextCursor",
                "next().length === 4",
                "next().slice(1).every",
                "previous > 0 && previous < elapsed",
                "firstStart ??= performance.now()",
                "rejected.status() === 503",
                "elapsed < 16500",
            ):
                self.assertIn(marker, js)
            self.assertIn(
                "self.attempts[1:] == self.rejected * 3", (scripts / "catalog_paging_pair.py").read_text()
            )
            self.assertIn("len(self.attempts) == 4", (scripts / "fe13_paging_pair.py").read_text())
            with self.assertRaises(ValueError):
                takeover.prepare(root, ["clients", "history"], "A")

    def test_missing_auth_flag_is_not_rate_limiting(self):
        rows = [[1, 1, "request", n, "H027"] for n in range(4)] + [
            [2, 1, "response", n, 429] for n in range(4)
        ]
        reports.check_transport("rate", "registry-links-unavailable", rows)
        with self.assertRaises(ValueError):
            reports.check_transport("identity", "registry-links", rows)
        with self.assertRaises(ValueError):
            reports.check_transport("rate", "registry-links-unavailable", rows[:-1])


if __name__ == "__main__":
    unittest.main()
