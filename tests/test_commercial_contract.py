"""Pin the small set of intentionally breaking changes to the public v2 write surface."""

import copy
import json
from pathlib import Path
import runpy
import unittest


ROOT = Path(__file__).resolve().parents[1]
COMPAT = runpy.run_path(str(ROOT / "scripts/check-api-compat.py"))


class ReceiptContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        api = json.loads((ROOT / "docs/api-v2.json").read_text())
        cls.before = copy.deepcopy(api)
        cls.after = api
        fields = cls.before["components"]["schemas"]
        for name, field in (("InteractionBody", "contextVersion"), ("BatchBody", "batchId")):
            fields[name]["required"].remove(field)
            del fields[name]["properties"][field]
        fields["BatchResultItem"]["properties"]["state"]["enum"].remove("pending")

    def check(self, current):
        old = copy.deepcopy(self.before)
        return COMPAT["require_receipts"](old, current) + COMPAT["compatible"](old, current)

    def test_reviewed_breaks_only_and_read_only_receipts(self):
        self.assertEqual(self.check(self.after), [])
        receipt = COMPAT["TARGET"] + "/batches/{batch_id}"
        self.assertEqual(self.after["paths"][receipt].keys(), {"get"})

        def result(route, verb):
            return self.after["paths"][route][verb]["responses"]["200"]["content"]["application/json"][
                "schema"
            ]

        self.assertEqual(result(receipt, "get"), result(COMPAT["BATCH"], "post"))
        schema = self.after["components"]["schemas"]
        self.assertTrue(
            {"targetId", "epoch", "batchId", "items", "action"} <= set(schema["BatchResult"]["required"])
        )
        self.assertIn("contextVersion", schema["InteractionItem"]["required"])

    def test_missing_or_extra_requirement_pattern_and_enum_drift_fail(self):
        for name, mutate in [
            ("BatchBody", lambda s: s["required"].append("extra")),
            ("InteractionBody", lambda s: s["required"].remove("contextVersion")),
            ("BatchBody", lambda s: s["properties"]["batchId"].pop("format")),
            ("InteractionBody", lambda s: s["properties"]["contextVersion"].update(pattern=".*")),
            ("BatchResultItem", lambda s: s["properties"]["state"]["enum"].append("unreviewed")),
            ("BatchResultItem", lambda s: s["properties"]["state"]["enum"].remove("pending")),
        ]:
            doc = copy.deepcopy(self.after)
            mutate(doc["components"]["schemas"][name])
            with self.subTest(schema=name):
                self.assertTrue(self.check(doc))
