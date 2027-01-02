"""Cross-check ordinary edits and clean disconnect observations for 006."""

from hashlib import sha256
import json
from pathlib import Path
import unittest

import connection_edits_lab as lab
from prepare_matrix import git
from scripts.build.common import digest


def encoded(record):
    return b"OBSERVED " + json.dumps(record, sort_keys=True).encode() + b"\n"


def example():
    stages = (
        "baseline rename forget twoPages ownerLogout manual peerPage restart restartPage newLogin".split()
    )
    rows = []
    for i, stage in enumerate(stages):
        online = [2, 2, 2, 2, 2, 1, 1, 0, 0, 0][i]
        devices = 2 if i in (0, 1, 2, 3, 9) else 1
        rows.append(
            dict(
                stage=stage,
                online=online,
                devices=devices,
                pongs=devices if i in (3, 6, 8) else 0,
                idleMs=0 if i == 0 else 3400 if i == 5 else 2250,
                manual=i >= 5,
                revisions=[1, 1] if i == 0 else [2, 1],
                saved=[True, i < 2],
                auth=[1, 1],
                extraDials=0,
                directoryReads=devices * online,
            )
        )
    return dict(mode="native", line=0, passed=True, results=rows)


class Observations(unittest.TestCase):
    def test_reject_out_of_order_or_incomplete_readings(self):
        row = example()
        raw = encoded(row)
        self.assertEqual(lab.parse("native", 0, raw), row)
        for bad in (
            b"",
            raw + raw,
            raw.replace(b'{"line":', b'{"line": 0, "line":'),
            encoded(dict(row, results=row["results"][:-1])),
            encoded(dict(row, results=row["results"][::-1])),
            encoded(dict(row, line=123)),
            encoded(dict(row, extra="unexpected")),
        ):
            with self.assertRaises(ValueError):
                lab.parse("native", 0, bad)
        for name, code in (("python", 0), ("native", 1), ("native", 124)):
            with self.assertRaises(ValueError):
                lab.parse(name, code, raw)

    def test_reject_stale_views_reconnects_or_short_windows(self):
        for index, field, value in (
            (0, "online", 1),
            (1, "revisions", [1, 1]),
            (1, "idleMs", 2249),
            (2, "saved", [True, True]),
            (2, "devices", 1),
            (2, "directoryReads", 3),
            (3, "pongs", 1),
            (4, "online", 0),
            (5, "idleMs", 3399),
            (5, "manual", False),
            (6, "manual", 1),
            (6, "extraDials", 1),
            (7, "auth", [1, 2]),
            (8, "online", 1),
            (9, "saved", [False, False]),
            (9, "detail", "unexpected"),
        ):
            row = example()
            row["results"][index][field] = value
            with self.subTest(index=index, field=field), self.assertRaises(ValueError):
                lab.parse("native", 0, encoded(row))

    def test_keep_reauthentication_distinct_and_preserve_failure_location(self):
        row = example()
        row["results"][7]["stage"] = "requiredLogin"
        self.assertEqual(lab.parse("native", 0, encoded(row)), row)
        row.update(line=123, passed=False, results=row["results"][:7])
        self.assertEqual(lab.parse("native", 1, encoded(row)), row)
        with self.assertRaises(ValueError):
            lab.parse("native", 0, encoded(row))
        with self.assertRaises(ValueError):
            lab.parse("native", 1, encoded(dict(row, line=0)))


class Published(unittest.TestCase):
    def test_verified_inputs_steps_and_distinct_controls(self):
        root = Path(__file__).resolve().parents[1]
        directory = root / "docs/acceptance/006"
        matrix = json.loads((directory / "increment.json").read_text())
        evidence = json.loads((directory / "connection-edits.json").read_text())
        _, batch, backend = lab.triggers.INPUTS["006"]
        self.assertEqual(evidence["batch"], batch)
        self.assertEqual(evidence["batch"], matrix["batch"])
        self.assertEqual(evidence["rust"], backend)
        self.assertEqual(evidence["main"], lab.triggers.MAIN)
        self.assertEqual(evidence["helpers"], lab.triggers.REVIEWED)
        self.assertEqual(evidence["probe"], digest(root / "integration" / lab.PROBE))
        self.assertEqual(evidence["fixture"], lab.FIXTURE)
        self.assertEqual(lab.FIXTURE, digest(root / "integration" / lab.triggers.PROBE))
        # Published 006 predates the extra probe digest and the separate 007 freeze.
        previous = git(
            root, "show", "93f80fb958dd0e46bbc8b1af81884b30b8231287:integration/restore_triggers_lab.py"
        )
        self.assertEqual(evidence["policy"], sha256(previous).hexdigest())
        self.assertEqual(
            evidence["policy"], "79370cc1863884347657b0fb62c917502278e984e2226e8b5e9a620a19033128"
        )
        self.assertEqual(lab.POLICY, digest(Path(lab.triggers.__file__)))
        self.assertEqual(evidence["limitsMs"], dict(idle=2250, manual=3400, pong=6000))
        self.assertEqual(
            evidence["programs"],
            {g: {k: matrix["groups"][g][k] for k in ("run", "binarySha256", "frontendSha256")} for g in "CD"},
        )
        self.assertEqual(
            [(r["group"], r["mode"]) for r in evidence["results"]],
            [(g, mode) for g in "CD" for mode in ("python", "native")],
        )
        for report in evidence["results"]:
            group, code, log = report.pop("group"), report.pop("exit"), report.pop("log")
            with self.subTest(group=group, mode=report["mode"]):
                self.assertEqual(code, 0)
                banner = b"PASS: 12 v2 HTTP operations validated against the reference route models\n"
                self.assertEqual(log, sha256(banner + encoded(report)).hexdigest())
                self.assertEqual(lab.parse(report["mode"], code, encoded(report)), report)
                rows = report["results"]
                self.assertEqual(rows[7]["stage"], "restart")
                self.assertEqual(sum(r["directoryReads"] for r in rows), 20)
                self.assertEqual(sum(r["pongs"] for r in rows), 4)


if __name__ == "__main__":
    unittest.main()
