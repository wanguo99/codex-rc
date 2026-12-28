"""Matrix integrity checks. These generate no endpoint or runtime evidence."""

import json
from pathlib import Path
import tempfile
import unittest

import rust_matrix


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

    def test_only_in_process_reference_responses_are_recognized(self):
        import asyncio
        from unittest.mock import patch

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

    def test_duplicate_scripts_and_mixed_builds_fail(self):
        first = self.put("first")
        other = self.put("second", digest="b" * 64)
        for capture in first, other:
            with self.assertRaises(ValueError):
                rust_matrix.report([first, capture])

    def test_invalid_wire_status_is_not_success(self):
        with self.assertRaises(ValueError):
            rust_matrix.report([self.put("wrong", ("H023", "rust", "checked", 403))])
