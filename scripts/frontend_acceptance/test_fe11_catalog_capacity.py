"""Offline negative controls for the independent ASGI traversal."""

import unittest

from fe11_catalog_capacity import OFFSETS, SIZE, THREADS, aggregate, catalog, transcript

TARGET = "one"
NAME = "synthetic-target-0-0"
EPOCH = "epoch1"


def page(offset=0):
    ids = list(THREADS[offset : offset + SIZE])
    return {
        "targetId": TARGET,
        "epoch": EPOCH,
        "loadedComplete": True,
        "loadedIds": ids,
        "threads": [{"id": tid, "title": f"{NAME} / fixture {i:04}"} for i, tid in enumerate(ids, offset)],
        "nextCursor": f"page-{offset + SIZE}" if offset + SIZE < len(THREADS) else None,
    }


def body(**changes):
    item = {"id": "synthetic-message", "type": "agentMessage", "text": f"{NAME} / {THREADS[0]}"}
    return {
        "targetId": TARGET,
        "epoch": EPOCH,
        "threadId": THREADS[0],
        "turns": [{"id": "synthetic-turn", "items": [item]}],
        "nextCursor": None,
        **changes,
    }


class CatalogCapacity(unittest.TestCase):
    def test_aggregate(self):
        group = {"targetId": TARGET, "label": NAME, "available": True, "page": page()}
        targets = {TARGET: NAME}
        self.assertEqual(aggregate({"items": [group]}, targets), {TARGET: EPOCH})
        for invalid in (
            [],
            [group, group],
            [dict(group, targetId="other")],
            [group, dict(group, targetId="other")],
            [dict(group, available=False)],
            [dict(group, label="other")],
            [dict(group, page=dict(page(), epoch=""))],
        ):
            with self.assertRaises(ValueError):
                aggregate({"items": invalid}, targets)

    def test_exact_pages_and_distinct_cursors(self):
        seen = set()
        self.assertEqual([len(page(i)["threads"]) for i in OFFSETS], [30, 30, 30, 10])
        for i in OFFSETS:
            cursor = catalog(page(i), TARGET, NAME, EPOCH, i, seen)
            self.assertEqual(cursor is None, i == 90)
        self.assertEqual(len(seen), 3)
        for offset, cursor in [(0, None), (0, ""), (30, "page-30"), (90, "unexpected")]:
            with self.assertRaises(ValueError):
                catalog(dict(page(offset), nextCursor=cursor), TARGET, NAME, EPOCH, offset, seen)

    def test_page_rejects_missing_duplicate_extra_stale_and_foreign(self):
        rows = page()["threads"]
        for bad in (
            rows[:-1],
            rows + [page(30)["threads"][0]],
            rows[1:] + rows[1:2],
            list(reversed(rows)),
            rows[1:] + rows[:1],
            page(30)["threads"],
            [dict(rows[0], id="absent"), *rows[1:]],
            [dict(rows[0], title="other"), *rows[1:]],
        ):
            with self.assertRaises(ValueError):
                catalog(dict(page(), threads=bad), TARGET, NAME, EPOCH, 0, set())
        for overrides in (
            {"targetId": "foreign"},
            {"epoch": "stale"},
            {"loadedIds": []},
            {"loadedComplete": False},
            {"loadedIds": [THREADS[0]] * 30},
        ):
            with self.assertRaises(ValueError):
                catalog(dict(page(), **overrides), TARGET, NAME, EPOCH, 0, set())

    def test_scope_and_source(self):
        args = (TARGET, NAME, EPOCH, THREADS[0])
        transcript(body(), *args)
        for bad in (
            body(targetId="other"),
            body(threadId=THREADS[1]),
            body(epoch="stale"),
            body(turns=[]),
            body(turns=body()["turns"] * 2),
            body(nextCursor="unexpected"),
        ):
            with self.assertRaises(ValueError):
                transcript(bad, *args)
        for wrong in (f"other / {THREADS[0]}", f"{NAME} / {THREADS[1]}", NAME, ""):
            wrong_body = body()
            wrong_body["turns"][0]["items"][0]["text"] = wrong
            with self.assertRaisesRegex(ValueError, "message source"):
                transcript(wrong_body, *args)
        double = body()
        double["turns"][0]["items"] *= 2
        with self.assertRaisesRegex(ValueError, "message extent"):
            transcript(double, *args)
