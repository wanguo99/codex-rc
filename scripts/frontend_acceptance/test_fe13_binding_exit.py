"""The binding diagnostic must not count a missing, failed or unrelated browser exit."""

from copy import deepcopy
import json
import os
import unittest
from unittest.mock import patch

from fe13_binding_exit import CHECKS, classify


class BrowserExit(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, PLAYWRIGHT_BROWSER="firefox"))
        self.report = {
            "engine": "firefox",
            "checks": [
                dict(
                    id=key, input="touch", viewport={"width": 390, "height": 844}, scope="绑定变化时自动退出"
                )
                for key in CHECKS
            ],
        }

    def result(self, *, legacy=False, menu="automatic", narrow=True, code=0, errors=b""):
        return classify(json.dumps(self.report).encode(), errors, code, legacy, menu, narrow)

    def test_menu_and_legacy_are_distinct(self):
        self.assertTrue(self.result()["validated"])
        self.assertFalse(self.result(menu="manual")["validated"])
        self.assertFalse(self.result(legacy=True)["validated"])
        self.report["checks"][0]["scope"] = "已清空原摘要后手动关闭，旧菜单已卸载"
        self.assertTrue(self.result(menu="manual")["validated"])
        self.assertFalse(self.result()["validated"])
        self.report["checks"].pop(0)
        self.assertTrue(self.result(legacy=True)["validated"])
        self.assertFalse(self.result()["validated"])

    def test_wrong_check_or_order(self):
        original = self.report["checks"]
        for checks in ([], original[:-1], list(reversed(original)), original + original[-1:]):
            self.report["checks"] = checks
            self.assertFalse(self.result()["validated"])

    def test_every_check_uses_requested_input_and_viewport(self):
        self.assertFalse(self.result(narrow=False)["validated"])
        for item in self.report["checks"]:
            copy = deepcopy(item)
            item["input"] = "mouse"
            self.assertFalse(self.result()["validated"])
            item.update(copy)
            item["viewport"] = {"width": 390, "height": 845}
            self.assertFalse(self.result()["validated"])
            item.update(copy)
        for item in self.report["checks"]:
            item.update(input="mouse", viewport={"width": 1360, "height": 840})
        self.assertTrue(self.result(narrow=False)["validated"])

    def test_wrong_browser(self):
        for engine in (None, "webkit", "chromium", "other"):
            self.report["engine"] = engine
            self.assertFalse(self.result()["validated"])
        with patch.dict(os.environ, PLAYWRIGHT_BROWSER="other"):
            self.assertFalse(self.result()["validated"])

    def test_failed_shutdown_cannot_pass_even_after_all_checks(self):
        self.assertFalse(self.result(code=1)["validated"])
        self.assertFalse(self.result(errors=b"TimeoutError")["validated"])
        for key in ("failed", "boundary"):
            self.report[key] = "start"
            self.assertFalse(self.result()["validated"])
            del self.report[key]

    def test_redacts_unknown_labels_and_child_output(self):
        self.report.update(engine="opaque", failed="opaque", kind="opaque", line="opaque")
        self.report["checks"][-1]["id"] = "opaque"
        for content in (json.dumps(self.report).encode(), b"opaque", b"", b"null"):
            row = classify(content, b"opaque TimeoutError", 1, False, "automatic", True)
            self.assertFalse(row["validated"])
            self.assertEqual(row["categories"], ["timeout"])
            self.assertNotIn("opaque", json.dumps(row))
