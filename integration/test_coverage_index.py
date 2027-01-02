"""Structural regressions, independent of how many rows a later main release has."""

import unittest

from coverage_index import cell, exact, index, latest, protocols, refs, terminals


class CoverageTests(unittest.TestCase):
    def test_replacement_dag_and_bad_links(self):
        rows = {
            "a": {"life": "已替换", "successors": ["b", "c"]},
            "b": {"life": "已替换", "successors": ["c", "d"]},
            "c": {},
            "d": {},
        }
        self.assertEqual(terminals("a", rows), {"c", "d"})
        with self.assertRaises(ValueError):
            terminals("missing", rows)
        rows["b"]["successors"].append("a")
        with self.assertRaises(ValueError):
            terminals("a", rows)

    def test_identifier_and_evidence_types(self):
        with self.assertRaises(ValueError):
            index([{"id": "W01-001"}] * 2, "UI")
        with self.assertRaises(ValueError):
            exact({"w1", "w2"}, {"w1", "w3"}, "unknown")
        self.assertEqual(latest({"updates": [1, 2], "implementation": 0}), 2)
        self.assertEqual(latest({"updates": [], "implementation": 1}), 1)
        self.assertEqual(
            refs({"conditions": ["V1"], "assertions": ["V2"]}), ["conditions:V1", "assertions:V2"]
        )
        self.assertEqual(cell("@name"), "'@name")
        self.assertEqual(refs({"delta": {"evidence": "regression"}}), ["delta:regression"])
        self.assertEqual(cell([]), "—")

    def test_openapi_and_ws_are_independently_complete(self):
        api = {"paths": {"/p": {"post": {}}}}
        web = {"H001": {"transport": ["POST /p"]}, "E01": {"transport": ["WEBSOCKET /api/v2/events"]}}
        base = dict(owners=["F"], alsoDeclaredBy=[], messages=[])
        ops = {"H001": base, "E01": base | dict(messages=["live"])}
        ws = [
            {
                "通道": "events",
                "功能编号": "F",
                "消息或控制": "live",
                "方向": "服务端",
                "行为与约束": "update",
            }
        ]
        self.assertEqual(protocols(api, web, ops, ws, {"F": 1})[0], 1)
        for missing in ([], ws * 2, [ws[0] | {"通道": "terminal"}]):
            with self.assertRaises(ValueError):
                protocols(api, web, ops, missing, {"F": 1})
        api["paths"]["/p"] = {"put": {}}
        with self.assertRaises(ValueError):
            protocols(api, web, ops, ws, {"F": 1})


if __name__ == "__main__":
    unittest.main()
