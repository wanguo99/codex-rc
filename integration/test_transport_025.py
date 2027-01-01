"""Isolated negative tests for 025 transport evidence. No browser, server or SSH."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from batch import BE, ROOT, git, read_pins
from h108_025 import PINS
import transport_025 as driver
from transport_022_results import storage


def observation(engine, repeat):
    statuses = [201, 201, 409] if repeat else [201, 201]
    posts = [
        dict(socket=i + 1, size=131072 if i else 11, matched=True, status=s, receipt=True)
        for i, s in enumerate(statuses)
    ]
    page = dict(
        browser=driver.ENGINES[engine],
        step="complete",
        errors=0,
        blocked=0,
        faults=0,
        login=200,
        selected=200,
        distinctLoginVersion=True,
        controls=[200],
        posts=posts,
        xhr=[11, 131072],
        network=[201, 409 if repeat else 0],
        progress=True,
        stopped=True,
        draft=True,
        drop=True,
        notice="conflict" if repeat else "network",
    )
    return dict(page=page, **storage([[[0, 11, 11]], [[0, 65536, 65536], [65536, 65536, 65536]]]))


def lines(row):
    return "\n".join(
        [
            "CLIENT 0 0",
            "OBS " + json.dumps(row),
            "INT packaged Rust C schema 25 TLS checked",
            "PASS: 6 v2 HTTP operations validated against the reference route models",
        ]
    )


class Transport(unittest.TestCase):
    def test_inputs(self):
        pins = read_pins(PINS)
        raw = git(ROOT, "show", pins[BE] + ":" + driver.PROJECT)
        self.assertEqual(driver.sha256(raw).hexdigest(), driver.PROJECT_HASH)
        page = Path(driver.__file__).with_name(driver.PAGE).read_text()
        probe = Path(driver.__file__).with_name(driver.PROBE).read_text()
        for g in "CD":
            for e in driver.ENGINES:
                files = driver.scripts(pins, g, e)
                ts = files[driver.PAGE]
                if e == "chromium":
                    self.assertEqual(ts, page)
                self.assertEqual(ts.split("result.browser =")[1], page.split("result.browser =")[1])
                script = files["restart_018_probe.py"]
                compile(script, "probe", "exec")
                self.assertIn('Path("/rc/' + g + '")', script)
                self.assertIn(probe[probe.index("    link = success") : probe.index("if __name__")], script)
                self.assertNotIn("start_python", script)

    def read(self, engine, body, group="C", status=0):
        with TemporaryDirectory() as temp:
            out = Path(temp) / "out"
            err = Path(temp) / "err"
            out.write_text(body)
            err.touch()
            return driver.observe(group, engine, status, out, err)

    def test_retry_does_not_pass_as_single_arrival(self):
        for engine in driver.ENGINES:
            for retry in (True, False):
                data = observation(engine, retry)
                row = self.read(engine, lines(data))
                self.assertEqual(row["result"], "repeat" if retry else "not-observed")
                self.assertEqual(row["observed"], data)

    def test_reject_incomplete_or_wrong_service(self):
        body = lines(observation("chromium", True))
        for sample in (
            body.replace("CLIENT 0", "CLIENT 1"),
            body.replace("schema 25", "schema 24"),
            body.replace("6 v2", "5 v2"),
            body + "\nExtra",
        ):
            with self.assertRaises(ValueError):
                self.read("chromium", sample)
        with self.assertRaises(ValueError):
            self.read("firefox", body)
        with self.assertRaises(ValueError):
            self.read("chromium", body, "D")
        with self.assertRaises(ValueError):
            self.read("chromium", body, status=1)

    def test_calls_receipt_and_storage(self):
        for index in range(3):
            row = observation("webkit", True)
            row["writes"][1][-1][index] += 1
            with self.assertRaises(ValueError):
                self.read("webkit", lines(row))
        for index in range(5):
            row = observation("firefox", True)
            if index == 0:
                row["page"]["posts"][2]["socket"] = 2
            elif index == 1:
                row["page"]["xhr"].append(131072)
            elif index == 2:
                row["page"]["posts"][1]["receipt"] = False
            elif index == 3:
                row["sameFile"] = False
            else:
                row["operations"] = 1
            with self.assertRaises(ValueError):
                self.read("firefox", lines(row))


if __name__ == "__main__":
    unittest.main()
