"""Offline controls for the second 010 B failure and its independent Chromium runs."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import browser_shutdown as bs
from historical_collectors import original_digest

CHROMIUM = [
    "chromium PASS HTTPS simultaneous login, reload and logout [ 409, 200 ]",
    "chromium terminal click to ready (ms) 17",
    "chromium PASS HTTPS WSS SSH PTY echo, reopen and server logout",
]


def tap(n):
    return "\n".join(f"ok {i} - private" for i in range(1, n + 1)) + (
        f"\n# tests {n}\n# pass {n}\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
    )


class Shutdown(unittest.TestCase):
    def test_unchanged_task_sequence(self):
        text = "\nRan 5 tests in 1s\n\nOK\nRan 9 tests in 1s\n\nOK\n"
        for task in bs.NPM + ["test:" + k for k in bs.TAPS]:
            text += "> codex-rc-web@0.0.5 " + task + "\n"
            if task in bs.EARLY:
                text += tap(bs.EARLY[task])
            if task == "test:matrix":
                text += "Ran 33 tests in 1s\n\nOK\nRan 152 tests in 2s\n\nOK\n"
        text += "Ran 1 test in 1s\n\nOK\n" + CHROMIUM[0]
        self.assertEqual(bs.prefix(text)["pairLegacy"], 1)
        for part in ("test:fe13", "test:recovery", "Ran 1 test", "Ran 9 tests", "Ran 152 tests", "ok 1 - "):
            with self.subTest(part=part), self.assertRaises(ValueError):
                bs.prefix(text.replace(part, "", 1))

    def test_tap_footer_must_match_all_cases(self):
        text = tap(375)
        self.assertEqual(bs.passing(text, 375)["pass"], 375)
        for altered in (
            text.replace("ok 319", "ok 318"),
            text.replace("ok 319", "not ok 319"),
            text.replace("pass 375", "pass 374").replace("skipped 0", "skipped 1"),
            text + text,
        ):
            with self.assertRaises(ValueError):
                bs.passing(altered, 375)

    def test_node_messages_alone_are_not_a_clean_exit(self):
        self.assertEqual(bs.chromium(CHROMIUM)["loginCodes"], [409, 200])
        for lines in (
            CHROMIUM[:2],
            CHROMIUM + ["ERROR"],
            CHROMIUM[::-1],
            [CHROMIUM[0].replace("409", "200"), *CHROMIUM[1:]],
        ):
            with self.assertRaises(ValueError):
                bs.chromium(lines)
        with self.assertRaises(ValueError):
            bs.failure("\n".join(CHROMIUM))

    def test_no_cross_run_or_other_group(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            log = root / "sample"
            log.write_text("\n".join(CHROMIUM))
            for group, run, batch in (
                ("A", bs.RUN, "current"),
                ("B", "first", "current"),
                ("B", bs.RUN, "other"),
                ("B", bs.RUN, "current"),
            ):
                with self.assertRaises(ValueError):
                    bs.failed_web(root, dict(run=run), group, batch, log=log, expected="current")

    def test_independent_zero_exit_controls(self):
        pub = dict(batch="matrix", groups={"B": dict(run="candidate", frontendSha256="web")})
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for n in (1, 2):
                folder = root / f"trial-{n}"
                folder.mkdir()
                log = folder / "shared.log"
                log.write_text("\n".join(CHROMIUM))
                row = dict(
                    trial=n,
                    run="candidate",
                    matrix="matrix",
                    web="web",
                    packages=bs.SERVER,
                    exit=0,
                    files={},
                    sha256=bs.digest(log),
                    started=f"2026-01-01T00:0{n}:00+00:00",
                    finished=f"2026-01-01T00:0{n}:01+00:00",
                )
                receipt = folder / "receipt.json"
                receipt.write_text(json.dumps(row))
            result = bs.controls(root, pub, {})
            self.assertEqual(len(result["trials"]), 2)
            self.assertNotIn("PASS HTTPS", json.dumps(result))
            for change in (
                dict(trial=1),
                dict(started="2026-01-01T00:01:00+00:00"),
                dict(exit=1),
                dict(web="old"),
                dict(run="first"),
                dict(matrix="other"),
                dict(sha256="changed"),
            ):
                receipt.write_text(json.dumps(row | change))
                with self.subTest(change=change), self.assertRaises(ValueError):
                    bs.controls(root, pub, {})

    def test_published_attempts_remain_distinct(self):
        first = bs.checked(bs.FIRST)
        second = bs.checked(bs.SECOND)
        matrix = bs.checked(bs.PUBLIC / "matrix.json")
        self.assertEqual(second["collector"], original_digest("browser_shutdown.py"))
        for tool, digest in second["tools"].items():
            self.assertEqual(digest, original_digest(tool))
        for tool, digest in bs.TOOLS.items():
            self.assertEqual(digest, bs.digest(Path(bs.__file__).with_name(tool)))
        self.assertEqual(second["matrixSha256"], bs.digest(bs.PUBLIC / "matrix.json"))
        self.assertEqual(second["matrix"], matrix["batch"])
        self.assertEqual(second["sources"], bs.checked(bs.ROOT / "integration/batches/010.json"))
        self.assertEqual(second["first"]["sha256"], bs.digest(bs.FIRST))
        self.assertEqual(first["suites"]["frontend"]["tap"]["fe13"]["failedTests"], [319])
        for field in ("binarySha256", "frontendSha256", "frontendFiles", "profile"):
            self.assertEqual(second[field], matrix["groups"]["B"][field])
        self.assertEqual(len({first["run"], second["run"], matrix["groups"]["B"]["run"]}), 3)
        self.assertEqual((second["run"], second["batch"]), (bs.RUN, bs.BATCH))
        front = second["suites"]["frontend"]
        self.assertEqual(front["logSha256"], bs.LOG_SHA)
        self.assertEqual((front["status"], front["exit"]), ("failed", 1))
        self.assertEqual(front["notRun"], bs.NOT_RUN)
        self.assertEqual({k: v["pass"] for k, v in front["tap"].items()}, bs.TAPS)
        self.assertEqual(front["prefix"]["inlineTap"], bs.EARLY)
        self.assertEqual(front["sharedLogin"]["pythonAfterServe"], "not-run")
        self.assertEqual(second["suites"]["backend"], dict(status="not-run"))
        self.assertEqual([r["pythonAfterServe"] for r in second["controls"]["trials"]], ["passed"] * 2)


if __name__ == "__main__":
    unittest.main()
