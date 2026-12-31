"""Refuse old status mappings, unsafe side effects and mismatched run receipts."""

from contextlib import contextmanager, nullcontext
from copy import deepcopy
from hashlib import sha256
import unittest
from unittest.mock import patch

import decision_service_results as archive
from decision_services import ROOT, conforms, observations


class DecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = archive.load(ROOT / "docs/acceptance/019/decision-services.json")

    @contextmanager
    def archived_fixtures(self, data):
        # Unit tests run without Git objects and the ephemeral matrix. The CLI rebuilds the fixtures.
        def fixtures(folder, group, pins):
            return next(x["fixtures"] for x in data["rows"] if x["group"] == group)

        with (
            patch.object(archive.probe, "fixed", return_value=data["pins"]),
            patch.object(archive.probe, "prepare", fixtures),
            patch.object(archive, "TemporaryDirectory", return_value=nullcontext(ROOT)),
        ):
            yield

    def test_crosscheck_019(self):
        with self.archived_fixtures(self.data):
            self.assertEqual(archive.verify("019", self.data), {"passed": 4, "difference": 4})
            for bad in (
                dict(state="passed"),
                dict(exit=False),
                dict(ms=True),
                dict(run="unknown"),
                dict(binary=self.data["rows"][2]["binary"]),
                dict(trace=["RC restored"]),
                dict(observed=self.data["rows"][0]["observed"] | dict(native=False)),
            ):
                data = deepcopy(self.data)
                data["rows"][0].update(bad)
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    archive.verify("019", data)
            data = deepcopy(self.data)
            data["rows"].pop()
            with self.assertRaises(ValueError):
                archive.verify("019", data)

    def test_crosscheck_021(self):
        data = archive.load(ROOT / "docs/acceptance/021/decision-services.json")
        with self.archived_fixtures(data):
            self.assertEqual(archive.verify("021", data), {"passed": 2, "difference": 2})
            matrix = archive.load(ROOT / "docs/acceptance/021/matrix.json")
            for mutate in (
                lambda m: m["branches"]["main"].update(commit="0" * 40),
                lambda m: m["framework"].update(commit="0" * 40),
                lambda m: m["groups"]["D"].update(profile=m["groups"]["B"]["profile"]),
                lambda m: m["groups"].update(A=m["groups"]["B"]),
            ):
                invalid = deepcopy(matrix)
                mutate(invalid)
                with patch.object(archive, "load", return_value=invalid), self.assertRaises(ValueError):
                    archive.verify("021", data)

    def test_every_marker_is_unique_and_ordered(self):
        for row in self.data["rows"]:
            lines, group, case = row["trace"], row["group"], row["case"]
            for i in range(len(lines)):
                for altered in (
                    lines[:i] + lines[i + 1 :],
                    lines[:i] + lines[i : i + 1] + lines[i:],
                    lines[:i] + lines[i : i + 2][::-1] + lines[i + 2 :]
                    if i + 1 < len(lines)
                    else lines[::-1],
                ):
                    with self.subTest(group=group, case=case, i=i), self.assertRaises(ValueError):
                        archive.checked_trace(altered, group, case)

    def test_private_output_pair_must_match(self):
        row = deepcopy(self.data["rows"][0])
        lines = row.pop("trace")
        raw = ("\n".join(lines) + "\n").encode()
        with (
            patch.object(archive, "load", return_value={"rows": [row]}),
            patch.object(archive.Path, "read_bytes", return_value=raw) as output,
            patch.object(archive, "digest", return_value=row["stderr"]) as diagnostics,
        ):
            self.assertEqual(archive.collect(ROOT)["rows"][0]["trace"], lines)
            output.return_value = raw + b"\n"
            with self.assertRaises(ValueError):
                archive.collect(ROOT)
            output.return_value = raw
            diagnostics.return_value = sha256(b"extra output").hexdigest()
            with self.assertRaises(ValueError):
                archive.collect(ROOT)

    def test_http_refusal_is_recorded_separately_from_business_rejection(self):
        original = self.data["rows"][4]["trace"]
        lines = [
            line.replace("200 1 0", "403 0 0").replace("INT held 503 200", "INT held 503 403")
            for line in original
        ]
        _, observed = archive.checked_trace(lines, "C", "H091")
        self.assertFalse(observed["rejected"])
        self.assertEqual(observed["reply"], 403)
        self.assertFalse(conforms("H091", "C", observed))

    def test_rehashed_transcript_cannot_replace_original_assertions(self):
        with self.archived_fixtures(self.data):
            for index, edits in (
                (0, {"PASS Python": "PASS Rust"}),
                (0, {"INT held 404 200 0": "INT held 503 200 0"}),
                (0, {"RC uncertain 404 HTTP_404": "RC uncertain 404 TARGET_READ_UNAVAILABLE"}),
                (4, {"RC absent 404 HTTP_404": "RC absent 404 HTTP_503"}),
                (4, {"503 TARGET_READ_UNAVAILABLE": "503 HTTP_404"}),
                (4, {"200 1 0": "200 0 0"}),
                (4, {"200 1 0": "200 1 1", "INT held 503 200 0": "INT held 503 200 1"}),
                (
                    5,
                    {
                        "PASS Rust H101 at bound 201 over bound 413": "PASS Rust pending revisions and two-device receipts"
                    },
                ),
                (5, {"INT H101 1 1 503 1 1": "INT H101 1 1 503 1 0"}),
                (5, {"RC disk 503 HTTP_503 1": "RC disk 503 HTTP_503 0"}),
                # The old Python fixture would exit before printing a successful 403.
                (1, {"0 0 503 HTTP_503": "0 0 403 HTTP_403", "INT H101 0 0 503": "INT H101 0 0 403"}),
            ):
                data = deepcopy(self.data)
                row = data["rows"][index]
                raw = "\n".join(row["trace"]) + "\n"
                for old, new in edits.items():
                    self.assertIn(old, raw)
                    raw = raw.replace(old, new)
                obs = observations(raw.encode(), row["group"], row["case"])
                row.update(
                    trace=raw.splitlines(),
                    stdout=sha256(raw.encode()).hexdigest(),
                    observed=obs,
                    state="passed" if conforms(row["case"], row["group"], obs) else "difference",
                )
                with self.subTest(edits=edits), self.assertRaises(ValueError):
                    archive.verify("019", data)

    def test_no_implicit_delivery_or_absence(self):
        ok = self.data["rows"][4]["observed"]
        self.assertTrue(conforms("H091", "C", ok))
        for key, value in dict(
            temporary=404, missing=503, reply=403, rejected=False, native=1, restored=False
        ).items():
            self.assertFalse(conforms("H091", "C", ok | {key: value}))

    def test_only_first_block_then_refusal(self):
        ok = self.data["rows"][7]["observed"]
        self.assertTrue(conforms("H101", "D", ok))
        for bad in (dict(offsetZeroOnly=False), dict(unchanged=False), dict(status=503, code="HTTP_503")):
            self.assertFalse(conforms("H101", "D", ok | dict(revoked=ok["revoked"] | bad)))
        self.assertFalse(conforms("H101", "D", ok | dict(short=ok["revoked"])))
        self.assertFalse(conforms("H101", "D", ok | dict(disk=403, diskCode="HTTP_403")))
        self.assertFalse(conforms("H101", "D", ok | dict(noTurn=False)))
        py = self.data["rows"][1]["observed"]
        self.assertFalse(conforms("H101", "A", py))
        self.assertTrue(conforms("H101", "A", py | dict(revoked=ok["revoked"])))

    def test_markers_are_ordered_and_service_specific(self):
        row = self.data["rows"][7]
        raw = "\n".join(row["trace"]).encode()
        self.assertEqual(observations(raw, "D", "H101"), row["observed"])
        for bad in (
            raw.replace(b"10 v2", b"9 v2"),
            raw.replace(b"INT rust", b"INT packaged"),
            raw.replace(b"RC upload 1 1", b"RC upload 1 0"),
            raw + b"\nRC no-turn",
        ):
            with self.assertRaises(ValueError):
                observations(bad, "D", "H101")

    def test_do_not_accept_duplicate_keys(self):
        with self.assertRaises(ValueError):
            archive.unique([("step", 1), ("step", 2)])
