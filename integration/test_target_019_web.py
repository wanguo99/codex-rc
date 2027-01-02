"""Check 019 original Web filters, approved controls and reporting before any paired service starts."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from batch import FE, ROOT, git, read_pins
from scripts.build.common import digest
import target_019_web as ui
import target_019_web_controls as controls
import target_019_web_pair as pair


class TargetWebTests(unittest.TestCase):
    def test_node_tap_must_have_complete_reviewed_steps(self):
        self.assertEqual(len(ui.inputs(["firefox", "chromium", "webkit"])), 11)
        self.assertEqual(sum(map(len, ui.WEB.values())), 10)
        for engines in ([], ["invalid"], ["webkit", "webkit"]):
            with self.assertRaises(ValueError):
                ui.inputs(engines)
        for key, expected in ui.SUITES.items():
            n = len(expected)
            text = "".join(f"ok {i} - {name}\n" for i, name in enumerate(expected, 1))
            text += f"# tests {n}\n# pass {n}\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
            self.assertEqual(ui.outcome(key, text, 0)["pass"], n)
            for broken in (
                "",
                text.replace(expected[0], "other"),
                text.replace(expected[0], expected[0] + " # SKIP"),
                text.replace("# skipped 0", "# skipped 1"),
            ):
                with self.assertRaises(ValueError):
                    ui.outcome(key, broken, 0)

    def test_timeout_needs_native_timer_and_postcondition(self):
        row = dict(case="registry-recovery", checks=["W03-152", "W03-152.readback"])
        timer = dict(expected=15000, elapsed=15102)
        report = dict(accountDeadlines=[timer])
        self.assertTrue(pair.verify("deadline", row, report))
        for invalid in (
            [],
            [timer, timer],
            [timer | dict(expected=100)],
            [timer | dict(elapsed=14999)],
            [timer | dict(elapsed=15000.0)],
            [timer | dict(other=True)],
        ):
            self.assertFalse(pair.verify("deadline", row, dict(accountDeadlines=invalid)))
        self.assertFalse(pair.verify("deadline", row | dict(checks=["W03-152"]), report))
        self.assertFalse(pair.verify("network", row, report))

    def test_retry_requires_both_invitation_branches(self):
        checks = ["INT.account.network.network", "INT.account.retry"] * 2
        row = dict(case="registry-invitations", checks=checks)
        self.assertTrue(pair.verify("network", row, {}))
        for invalid in (
            checks[:2],
            checks[1:],
            checks + ["W03-153"],
            ["INT.account.network.approved"] + checks[1:],
        ):
            self.assertFalse(pair.verify("network", row | dict(checks=invalid), {}))

    def test_missing_read_or_identity_marker_is_incomplete(self):
        for case, profile, checks in [
            (
                "history",
                "read",
                ["FE13.paging.first", "FE13.paging.late", "FE13.R52.notice", "W08-119", "W08-120"],
            ),
            (
                "goal-usage",
                "read",
                ["FE8.usage.wait", "FE8.usage.hidden", "W19-700", "W19-700.action", "W19-700.manual"],
            ),
            ("registry-links", "identity", sorted(pair.IDENTITY)),
            ("registry-links-unavailable", "rate", sorted(pair.IDENTITY)),
        ]:
            row = dict(case=case, checks=checks)
            self.assertTrue(pair.verify(profile, row, {}))
            for i in range(len(checks)):
                self.assertFalse(pair.verify(profile, row | dict(checks=checks[:i] + checks[i + 1 :]), {}))

    def test_reviewed_fixtures_and_branch_isolation(self):
        self.assertEqual(digest(ui.PINS), ui.PINS_SHA)
        pins = read_pins(ui.PINS)
        for profile in ("network", "deadline"):
            with TemporaryDirectory() as d:
                src = Path(d)
                root = src / "scripts/frontend_acceptance"
                root.mkdir(parents=True)
                for name in [
                    "fe11_registry_pair.py",
                    "account_delay.mjs",
                    *[stem + ".mjs" for stem in pair.TARGETS],
                ]:
                    (root / name).write_bytes(
                        git(ROOT, "show", pins[FE] + ":scripts/frontend_acceptance/" + name)
                    )
                cases = ["clients", *pair.PROFILES[profile]]
                with self.assertRaises(ValueError):
                    pair.prepare(src, cases, "B")
                pair.prepare(src, cases, "A")
                self.assertEqual(digest(root / "account_delay.mjs"), pair.DELAY)
                self.assertEqual(
                    "RC_FE13_ACCOUNT_WALL_CLOCK" in (root / "fe11_registry_pair.py").read_text(),
                    profile == "deadline",
                )
                for stem in pair.TARGETS:
                    path = root / (stem + ".mjs")
                    subprocess.run(["node", "--check", path], check=True, timeout=10)
                    if profile == "deadline":
                        self.assertIn("/^请求超时，结果待核对$/", path.read_text())
                    elif stem != "recovery_deadline_pair":
                        self.assertIn("text === '网络连接异常，请核对操作结果。'", path.read_text())
                with self.assertRaises(ValueError):
                    pair.prepare(src, cases, "A")

    def test_wall_clock_preserves_poll_and_privacy_guards(self):
        text = git(
            ROOT, "show", read_pins(ui.PINS)["main"] + ":frontend/tests/workspace/account-recovery.mjs"
        ).decode()
        live = controls.wall_clock(text)
        self.assertNotIn("page.clock", live)
        self.assertEqual(live.count("page.waitForTimeout(10500)"), 2)
        for marker in (
            "assert.equal(reads, 2)",
            "assert.equal(reads, 3)",
            "assert.equal(posts, 0)",
            "duration >= 21000",
            "el.inert",
        ):
            self.assertIn(marker, live)
        with self.assertRaises(ValueError):
            controls.wall_clock(live)


if __name__ == "__main__":
    unittest.main()
