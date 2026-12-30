"""Offline checks only. Synthetic rows and memory-only two-device responses."""

import asyncio
from contextlib import closing, redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import batch_integrity as batch_lab
import preference_retention as lab
import preference_retention_probe as probe

CASES = (
    ("initial", 0, None, 0, None),
    ("forward", 1, 0, 1, 200),
    ("legacy", 2, 1, 2, 200),
    ("staleLegacy", 1, 1, 2, 409),
    ("staleFull", 1, 1, 2, 409),
    ("null", 2, 2, 2, 422),
    ("invalid", 2, 2, 2, 422),
    ("restartForward", 0, None, 2, None),
    ("reverse", 1, 2, 3, 200),
    ("restartReverse", 0, None, 3, None),
)
OWNER = ("workspace", "subject")


def seed(revision):
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE appearance(workspace,user,data);
        CREATE TABLE session_menus(workspace,user,shortcuts,action_order);
        CREATE TABLE plan_preferences(workspace,user,stage_order);
        CREATE TABLE chat_controls(workspace,user,swipe_left,buttons);
    """)
    raw = dict(
        revision=revision, settings=probe.base("light" if revision == 1 else "dark"), statusFieldsVersion=2
    )
    db.execute("INSERT INTO appearance VALUES(?,?,?)", (*OWNER, json.dumps(raw)))
    db.execute(
        "INSERT INTO session_menus VALUES(?,?,?,?)",
        (*OWNER, json.dumps(probe.ACTIONS), json.dumps(probe.ORDER)),
    )
    db.execute(
        "INSERT INTO plan_preferences VALUES(?,?,?)", (*OWNER, "forward" if revision != 3 else "reverse")
    )
    db.execute("INSERT INTO chat_controls VALUES(?,?,?,?)", (*OWNER, "menu", '["terminal"]'))
    return db


class Preferences(unittest.TestCase):
    def test_scenario(self):
        self.assertEqual(lab.STAGES, tuple(case[0] for case in CASES))
        self.assertEqual(tuple(map(len, probe.STARTS)), (7, 2, 1))
        self.assertEqual(len(set(probe.ORDER)), 12)
        self.assertEqual(len(set(probe.ACTIONS)), 5)
        self.assertTrue(set(probe.ACTIONS) < set(probe.ORDER))
        self.assertEqual(probe.view(1)["settings"] | {"theme": "dark"}, probe.view(2)["settings"])
        self.assertEqual(probe.view(2)["settings"] | {"planStageOrder": "reverse"}, probe.view(3)["settings"])
        for name, writer, submitted, revision, status in CASES:
            self.assertEqual(probe.EXPECT[name], (writer, revision, status))
            body = probe.submission(name)
            if not writer:
                self.assertIsNone(body)
                continue
            self.assertEqual(body["revision"], submitted)
            settings = body["settings"]
            if name in ("legacy", "staleLegacy"):
                self.assertEqual(set(settings), set(probe.view(1)["settings"]) - probe.LAYOUT)
            if name == "staleFull":
                for field in probe.LAYOUT:
                    self.assertNotEqual(settings[field], probe.view(2)["settings"][field])
            if name in ("null", "invalid"):
                self.assertEqual(settings["planStageOrder"], None if name == "null" else "other")
        with self.assertRaises(ValueError):
            probe.submission("unknown")

    def test_separate_rows_exact_owner_revision_and_order(self):
        for revision in (1, 2, 3):
            with closing(seed(revision)) as db:
                expected = probe.view(revision)
                self.assertTrue(probe.stored(db, OWNER, expected))
                self.assertFalse(probe.stored(db, ("other", OWNER[1]), expected))
                self.assertFalse(probe.stored(db, (OWNER[0], "other"), expected))
                self.assertFalse(probe.stored(db, OWNER, expected | dict(revision=True)))
                self.assertFalse(probe.stored(db, OWNER, expected | dict(revision=revision + 1)))
                self.assertEqual(db.total_changes, 4)
        for sql, params in (
            ("UPDATE appearance SET data=?", (json.dumps(dict(**probe.view(2), statusFieldsVersion=2)),)),
            ("UPDATE session_menus SET shortcuts=?", (json.dumps(probe.ACTIONS[::-1]),)),
            ("UPDATE session_menus SET action_order=?", (json.dumps(probe.ORDER[::-1]),)),
            ("UPDATE plan_preferences SET stage_order='reverse'", ()),
            ("UPDATE chat_controls SET buttons='[]'", ()),
            ("UPDATE chat_controls SET swipe_left='plan'", ()),
            ("DELETE FROM plan_preferences", ()),
            ("INSERT INTO session_menus SELECT * FROM session_menus", ()),
        ):
            with self.subTest(sql=sql), closing(seed(2)) as db:
                db.execute(sql, params)
                self.assertFalse(probe.stored(db, OWNER, probe.view(2)))


def response(code, revision):
    return SimpleNamespace(status_code=code, headers={}, json=lambda: probe.view(revision))


def simulate(group):
    stream = StringIO()
    events = []

    class Device:
        def __init__(self, index):
            self.index = index

        async def put(self, path, json):
            events.append((self.index, "PUT", path, json))
            return response(status, revision)

        async def get(self, path):
            events.append((self.index, "GET", path))
            return response(200, revision)

    def observe(state, owner, expected):
        events.append(("snapshot", state, owner, expected))
        return True

    with redirect_stdout(stream), patch.object(probe, "check_disk", observe):
        for name, writer, _, revision, status in CASES:
            events.clear()
            asyncio.run(
                probe.step(group, name, writer, revision, status, (Device(1), Device(2)), OWNER, "memory")
            )
            expected = []
            if writer:
                expected.append((writer, "PUT", "appearance", probe.submission(name)))
            if revision:
                expected.append(("snapshot", "memory", OWNER, probe.view(revision)))
            expected.extend([(1, "GET", "appearance"), (2, "GET", "appearance")])
            assert events == expected
    return ("private detail\n" + stream.getvalue() + probe.END + "\n").encode()


class Reports(unittest.TestCase):
    def test_four_published_services_preserve_every_device_and_storage_check(self):
        folder = batch_lab.ROOT / "docs/acceptance/007"
        report = batch_lab.read(folder / "preference-retention.json")
        matrix = batch_lab.read(folder / "matrix.json")
        self.assertEqual(report["matrix"], lab.digest(folder / "matrix.json"))
        self.assertEqual(report["batch"], matrix["batch"])
        self.assertEqual(report["pins"], {k: v["commit"] for k, v in matrix["branches"].items()})
        for name, sha in report["tools"].items():
            self.assertEqual(lab.digest(batch_lab.ROOT / "integration" / name), sha)
        self.assertEqual(set(report["groups"]), set("ABCD"))
        for group, result in report["groups"].items():
            self.assertTrue(result["passed"])
            self.assertEqual(result["exit"], 0)
            for field in ("run", "binarySha256", "frontendSha256"):
                self.assertEqual(result[field], matrix["groups"][group][field])
            self.assertEqual([row["stage"] for row in result["steps"]], [name for name, *_ in CASES])
            for name, row in zip(lab.STAGES, result["steps"], strict=True):
                self.assertIs(row.pop("matches"), True)
                self.assertTrue(lab.check(group, name, row))

    def test_two_reads_after_each_storage_snapshot_including_refusals(self):
        for name in "ABCD":
            raw = simulate(name)
            report = lab.parse(name, 0, raw)
            self.assertTrue(report["passed"])
            self.assertNotIn("private detail", json.dumps(report))
            self.assertEqual(report["log"], sha256(raw).hexdigest())
            rows = report["steps"]
            self.assertTrue(all(row["matches"] for row in rows))
            self.assertEqual(
                [row["h016"] for row in rows if row["writer"]], [200, 200, 409, 409, 422, 422, 200]
            )
            self.assertEqual(sum(len(row["h015"]) for row in rows), 20)
            self.assertEqual(sum(row["storageExact"] is True for row in rows), 9)
            self.assertEqual(rows[2]["omitted"], sorted(probe.LAYOUT))
            self.assertEqual(rows[5]["omitted"], sorted(probe.LAYOUT - {"planStageOrder"}))

    def test_failed_steps_retained_never_accepted_as_complete(self):
        raw = simulate("D")
        lines = raw.splitlines()
        for index, delta in (
            (2, dict(ackExact=False)),
            (4, dict(h016=422)),
            (4, dict(storageExact=False)),
            (5, dict(viewsExact=[False, True])),
            (6, dict(revisions=[2, 3])),
            (10, dict(h015=[200, 503])),
        ):
            changed = deepcopy(lines)
            item = json.loads(lines[index][len(probe.PREFIX) :]) | delta
            changed[index] = (probe.PREFIX + json.dumps(item)).encode()
            partial = b"\n".join(changed[: index + 1])
            report = lab.parse("D", 1, partial)
            self.assertFalse(report["passed"])
            self.assertEqual(len(report["steps"]), index)
            self.assertFalse(report["steps"][-1]["matches"])
            with self.assertRaises(ValueError):
                lab.parse("D", 0, b"\n".join(changed))
        self.assertFalse(lab.parse("D", 1, raw)["passed"])
        self.assertEqual(lab.parse("D", 124, b"")["steps"], [])

    def test_reject_uncontrolled_fields_malformed_counters_and_misordered_success(self):
        raw = simulate("C")
        lines = raw.splitlines()
        item = json.loads(lines[3][len(probe.PREFIX) :])
        for changes in (
            dict(public="uncontrolled"),
            dict(h016=200.0),
            dict(writer=True),
            dict(submitted=True),
            dict(omitted=[]),
            dict(h015=[200]),
            dict(viewsExact=[True, 1]),
            dict(revisions=[2, 2.0]),
            dict(ackExact=None),
            dict(storageExact=1),
            dict(group="D"),
            dict(stage="forward"),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                lab.check("C", "legacy", item | changes)
        for invalid in (
            raw + raw,
            b"\n".join(lines[:-1]),
            b"\n".join(lines[2:]),
            raw.replace(b'"group": "C"', b'"group":"C","group":"C"'),
        ):
            with self.assertRaises(ValueError):
                lab.parse("C", 0, invalid)


if __name__ == "__main__":
    unittest.main()
