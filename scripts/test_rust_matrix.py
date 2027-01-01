"""Matrix integrity checks. These generate no endpoint or runtime evidence."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import rust_matrix
from rust_baseline import INITIAL, LATEST, LEGACY, LEGACY_PRODUCT, MAIN, PROOF, REFRESH, RULES, RULES_PROOF


class MatrixTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)

    def put(self, name, *samples, digest="a" * 64):
        path = self.root / name
        path.write_text(
            json.dumps(
                dict(
                    format=rust_matrix.FORMAT,
                    inventory=rust_matrix.CATALOG,
                    script=f"test_rust_{name}.py",
                    binarySha256=digest,
                    observations=samples,
                )
            )
        )
        return path

    def test_reviewed_v2_operations_match_capture_catalog(self):
        from test_rust_v2_contract import catalog

        self.assertEqual(dict(rust_matrix.http_contract().values()), catalog())

    def test_017_and_019_proofs_and_mixed_parent_are_not_current_inputs(self):
        proof = json.loads(rust_matrix.PROOF.read_bytes())
        previous = json.loads(PROOF.read_bytes())["sources"][MAIN]
        old = json.loads(RULES_PROOF.read_bytes())["sources"][RULES]
        web = "docs/product-inventory/contracts/web.jsonl"
        self.assertEqual(
            [p for p in rust_matrix.SOURCE_DIGESTS if old["sha256"][p] != previous["sha256"][p]],
            [web],
        )
        self.assertEqual(
            [p for p, digest in rust_matrix.SOURCE_DIGESTS.items() if previous["sha256"][p] != digest],
            ["docs/api-v2.json", web, "docs/product-inventory/features/F24.jsonl"],
        )
        mixed = self.root / "mixed.json"
        proof["sources"][MAIN] = previous
        mixed.write_text(json.dumps(proof))
        for path in (RULES_PROOF, PROOF, mixed):
            with (
                patch.object(rust_matrix, "PROOF", path),
                self.assertRaisesRegex(rust_matrix.Invalid, "wrong_catalog"),
            ):
                rust_matrix.http_contract()

    def test_only_in_process_reference_responses_are_recognized(self):
        import asyncio

        import httpx
        from codex_rc.server import web
        from fastapi import FastAPI

        async def exercise():
            with patch.object(web, "create_app", FastAPI), rust_matrix.reference_responses() as seen:
                for app, expected in ((web.create_app(), True), (FastAPI(), False)):
                    async with httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=app), base_url="https://127.0.0.1:6202"
                    ) as client:
                        response = await client.get("/missing")
                        self.assertEqual(response.status_code, 404)
                        self.assertEqual(response in seen, expected)

        asyncio.run(exercise())

    def test_no_credit_for_placeholder_failure_or_unattributed_response(self):
        checked = self.put(
            "sample",
            ("H023", "rust", "checked", 200),
            ("H023", "python", "checked", 200),
            ("H023", "rust", "rejected", 403),
            ("H026", "rust", "placeholder", 201),
            ("H026", "python", "checked", 201),
            ("H020", "mixed", "checked", 200),
            ("H020", "rust", "error", 503),
        )
        report = rust_matrix.report([checked])
        self.assertEqual(report["staticOnly"]["counts"], dict(F=154, H=45, P=2, W=402))
        self.assertEqual(report["http"]["checkedOnBoth"], ["H023"])
        rust = report["http"]["coverage"]["rust"]
        self.assertEqual(rust["checked"], ["H023"])
        self.assertEqual(rust["observedWithoutCheck"], ["H020", "H026"])
        self.assertEqual(len(rust["unobserved"]), 42)

    def test_evidence_is_filtered_by_phase_and_build(self):
        first = self.put(
            "first",
            ("H031", "rust", "checked", 201),
            ("H031", "python", "checked", 201),
            ("H031", "mixed", "checked", 201),
        )
        other = self.put("unrelated", ("H023", "rust", "checked", 200))
        report = rust_matrix.report([first, other], "P1")
        self.assertEqual(report["staticOnly"]["counts"], dict(F=136, H=25, P=0, W=173))
        self.assertEqual(report["http"]["checkedOnBoth"], ["H031"])
        self.assertEqual(report["withoutP1Observations"], ["test_rust_unrelated.py"])
        self.assertNotIn("H023", report["http"]["evidence"])
        for phase in rust_matrix.PHASES:
            result = rust_matrix.report([other], phase)
            self.assertEqual(len(result["staticOnly"]["features"]), rust_matrix.PHASES[phase][0])
        with self.assertRaises(ValueError):
            rust_matrix.report([first], "unknown")

    def test_capture_and_queue_must_belong_to_the_current_baseline(self):
        first = self.put("first", ("H023", "rust", "checked", 200))
        second = self.put("second", ("H023", "python", "checked", 200))
        # Use the raw P0 tasks to exercise the reader independently of Git history.
        queue = {
            key: task | dict(productCommit=LATEST, inventoryCommit=LATEST)
            for key, task in rust_matrix.read("gaps/tasks.jsonl").items()
        }
        with patch.object(rust_matrix, "scenarios", return_value=(queue, {}, {})):
            result = rust_matrix.report([first, second])
            self.assertEqual(result["inventory"], LATEST)
            self.assertEqual(result["http"]["checkedOnBoth"], ["H023"])
            for key, old in (
                ("productCommit", LEGACY_PRODUCT),
                ("inventoryCommit", LEGACY),
                ("productCommit", MAIN),
                ("inventoryCommit", MAIN),
            ):
                with patch.dict(next(iter(queue.values())), {key: old}):
                    with self.assertRaisesRegex(rust_matrix.Invalid, "wrong_catalog"):
                        rust_matrix.report([first, second])
            raw = second.read_bytes()
            current = json.loads(raw)
            for change, reason in (
                ({"inventory": MAIN}, "wrong_catalog"),
                ({"inventory": RULES}, "wrong_catalog"),
                ({"inventory": REFRESH}, "wrong_catalog"),
                ({"inventory": INITIAL}, "wrong_catalog"),
                ({"inventory": LEGACY}, "wrong_catalog"),
                ({"inventory": LEGACY_PRODUCT}, "wrong_catalog"),
                ({"source": LEGACY}, "invalid_capture"),
                ({"observations": current["observations"] * 2}, "duplicate_observation"),
                ({"observations": [["H023", "python", "checked", 201]]}, "invalid_observation"),
            ):
                with self.subTest(change=change), self.assertRaisesRegex(rust_matrix.Invalid, reason):
                    second.write_text(json.dumps(current | change))
                    rust_matrix.report([first, second])
            second.write_bytes(b'{"inventory":"' + LEGACY.encode() + b'",' + raw[1:])
            with self.assertRaisesRegex(rust_matrix.Invalid, "duplicate_json_key"):
                rust_matrix.report([first, second])
            second.unlink()
            second.symlink_to(first)
            with self.assertRaisesRegex(rust_matrix.Invalid, "not_regular_file"):
                rust_matrix.report([second])
            with self.assertRaisesRegex(rust_matrix.Invalid, "missing_captures"):
                rust_matrix.report([])

    def test_duplicate_scripts_and_mixed_builds_fail(self):
        first = self.put("first")
        other = self.put("second", digest="b" * 64)
        for capture in first, other:
            with self.assertRaises(ValueError):
                rust_matrix.report([first, capture])

    def test_invalid_wire_status_is_not_success(self):
        with self.assertRaises(ValueError):
            rust_matrix.report([self.put("wrong", ("H023", "rust", "checked", 403))])
