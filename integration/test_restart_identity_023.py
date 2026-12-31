"""Verify H054 against the recorded pre-restart identity, independently of state."""

from copy import deepcopy
import unittest

from restart_identity_023 import validate_identity


class Identity(unittest.TestCase):
    def setUp(self):
        self.body = dict(
            batchId="synthetic-batch",
            targetId="synthetic-target",
            epoch="test-epoch",
            action="archive",
            items=[
                dict(operationId="test-operation-" + n, threadId="test-thread-" + n, state="confirmed")
                for n in "12"
            ],
        )

    def test_preserve_scope_and_order(self):
        validate_identity(self.body, 200, self.body)
        for key in ("targetId", "epoch", "batchId", "action"):
            with self.subTest(key=key), self.assertRaises(AssertionError):
                validate_identity(self.body, 200, self.body | {key: "unrelated"})
        items = self.body["items"]
        for swap in (items[::-1], items[:1], [items[0]] * 2):
            with self.assertRaises(AssertionError):
                validate_identity(self.body, 200, self.body | dict(items=swap))

    def test_reject_swapped_operation_or_thread(self):
        for key in ("operationId", "threadId"):
            changed = deepcopy(self.body)
            changed["items"][1][key] = changed["items"][0][key]
            with self.assertRaises(AssertionError):
                validate_identity(self.body, 200, changed)

    def test_not_found_cannot_return_nested_ids(self):
        validate_identity(self.body, 404, {"code": "HTTP_404"})
        for leak in (
            {"items": []},
            {"batchId": None},
            "related to test-thread-1",
            "test-operation-2",
            "test-epoch",
        ):
            with self.subTest(leak=leak), self.assertRaises(AssertionError):
                validate_identity(self.body, 404, {"details": [leak]})
