"""Synthetic App Server schema fragments. No CLI, accounts or threads required."""

import runpy
import unittest
from pathlib import Path

protocol = runpy.run_path(Path(__file__).resolve().parents[1] / "scripts/verify-protocol.py")


def item_page(name):
    return {
        "properties": {"data": {"type": "array", "items": {"$ref": "#/definitions/" + name}}},
        "definitions": {
            name: {
                "properties": {
                    "turnId": {"type": "string"},
                    "item": {"$ref": "#/definitions/ThreadItem"},
                    "startedAtMs": {"type": ["integer", "null"]},
                    "completedAtMs": {"type": ["integer", "null"]},
                }
            }
        },
    }


class ProtocolSchemaTests(unittest.TestCase):
    def test_old_and_new_list_entry_names(self):
        for name in ("ThreadItemEntry", "ThreadListEntry"):
            with self.subTest(name=name):
                protocol["verify_item_page"](item_page(name))

    def test_unused_legacy_definition_does_not_hide_missing_current_fields(self):
        for field in ("item", "turnId", "startedAtMs", "completedAtMs"):
            with self.subTest(field=field):
                page = item_page("ThreadListEntry")
                page["definitions"].update(item_page("ThreadItemEntry")["definitions"])
                del page["definitions"]["ThreadListEntry"]["properties"][field]
                with self.assertRaisesRegex(SystemExit, "thread/items/list"):
                    protocol["verify_item_page"](page)

    def test_missing_external_or_unresolved_entry_is_incompatible(self):
        for ref in (None, "other.json#/definitions/ThreadListEntry", "#/definitions/Unknown"):
            with self.subTest(ref=ref):
                page = item_page("ThreadListEntry")
                page["properties"]["data"]["items"] = {"$ref": ref} if ref else {}
                with self.assertRaisesRegex(SystemExit, "thread/items/list"):
                    protocol["verify_item_page"](page)
