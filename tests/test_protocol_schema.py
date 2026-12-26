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


def optional_ref(name):
    return {"anyOf": [{"$ref": "#/definitions/" + name}, {"type": "null"}]}


def page_params():
    page = {
        "itemsView": optional_ref("Items"),
        "sortDirection": optional_ref("Direction"),
        "limit": {"type": ["integer", "null"]},
    }
    return {
        "properties": {
            "excludeTurns": {"type": "boolean"},
            "initialTurnsPage": optional_ref("Turns"),
            "deferImages": {"type": "boolean"},
            **page,
        },
        "definitions": {
            "Turns": {"properties": page},
            "Items": {"oneOf": [{"enum": ["notLoaded"]}, {"enum": ["full"]}]},
            "Direction": {"enum": ["asc", "desc"]},
        },
    }


class ProtocolSchemaTests(unittest.TestCase):
    def test_initial_and_fallback_pages_require_descending_turn_metadata(self):
        verify = protocol["verify_history_params"]
        for method in ("thread/resume", "thread/turns/list"):
            with self.subTest(method=method):
                params = page_params()
                verify(params, method)
                params["definitions"]["Items"]["oneOf"].pop(0)
                with self.assertRaisesRegex(SystemExit, "itemsView"):
                    verify(params, method)
                params = page_params()
                params["definitions"]["Direction"]["enum"] = ["asc"]
                with self.assertRaisesRegex(SystemExit, "sortDirection"):
                    verify(params, method)
        params = page_params()
        params["properties"]["initialTurnsPage"] = optional_ref("Missing")
        with self.assertRaisesRegex(SystemExit, "thread/resume"):
            verify(params, "thread/resume")
        params = page_params()
        params["properties"]["limit"] = {"type": "integer", "maximum": 1}
        with self.assertRaisesRegex(SystemExit, "limit"):
            verify(params, "thread/turns/list")

    def test_turn_responses_use_the_declared_page_and_turn_references(self):
        verify = protocol["verify_turn_page"]
        page = {
            "data": {"type": "array", "items": {"$ref": "#/definitions/Turn"}},
            "nextCursor": {"type": ["string", "null"]},
        }
        schema = {
            "properties": {"initialTurnsPage": optional_ref("Turns"), **page},
            "definitions": {
                "Turns": {"properties": page},
                "Turn": {"properties": {"id": {}, "items": {}, "status": {}}},
            },
        }
        for method in ("thread/resume", "thread/turns/list"):
            verify(schema, method)
        page["data"]["items"]["$ref"] = "external.json#/definitions/Turn"
        for method in ("thread/resume", "thread/turns/list"):
            with self.subTest(method=method), self.assertRaisesRegex(SystemExit, "turn page"):
                verify(schema, method)

    def test_deferred_images_must_be_boolean_for_both_list_and_read(self):
        verify = protocol["verify_history_params"]
        for method in ("thread/items/list", "thread/items/read"):
            with self.subTest(method=method):
                params = page_params()
                verify(params, method)
                params["properties"]["deferImages"] = {"type": "object"}
                with self.assertRaisesRegex(SystemExit, "deferImages"):
                    verify(params, method)
                del params["properties"]["deferImages"]
                with self.assertRaisesRegex(SystemExit, "deferImages"):
                    verify(params, method)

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
