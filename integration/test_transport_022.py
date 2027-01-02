"""In-memory counterexamples for TLS response loss and durable SFTP publication."""

from copy import deepcopy
import unittest

from transport_022_results import storage, verdict


def example():
    posts = [
        dict(socket=4, size=11, matched=True, status=201, receipt=True),
        dict(socket=4, size=131072, matched=True, status=201, receipt=True),
        dict(socket=3, size=131072, matched=True, status=409, receipt=True),
    ]
    page = dict(
        step="complete",
        browser="158.0.8127.18",
        login=200,
        selected=200,
        distinctLoginVersion=True,
        controls=[200, 200, 200],
        posts=posts,
        xhr=[11, 131072],
        network=[201, 409],
        errors=0,
        blocked=0,
        faults=0,
        progress=True,
        stopped=True,
        draft=True,
        drop=True,
        notice="conflict",
    )
    return dict(page=page, **storage([[[0, 11, 11]], [[0, 1024, 1024], [1024, 130048, 130048]]]))


class Transport(unittest.TestCase):
    def test_repeated_delivery_is_distinct_from_duplicate_xhr(self):
        sample = example()
        self.assertEqual(verdict(sample), "repeat")
        for change in (
            dict(xhr=[11, 131072, 131072]),
            dict(network=[201, 201, 409]),
            dict(drop=False),
            dict(draft=False),
            dict(distinctLoginVersion=False),
            dict(controls=[]),
            dict(faults=1),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verdict(dict(sample, page=sample["page"] | change))
        sample["page"].update(notice="network", network=[201, 0])
        sample["page"]["posts"].pop()
        self.assertEqual(verdict(sample), "not-observed")

    def test_status_and_connection_must_match_the_observed_exchange(self):
        for change in (
            dict(status=201),
            dict(matched=False),
            dict(receipt=False),
            dict(socket=4),
            dict(size=1),
        ):
            row = example()
            row["page"]["posts"][2].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                verdict(row)

    def test_files_and_offsets_are_independent(self):
        row = example()
        for change in (
            dict(opens=3),
            dict(renames=3),
            dict(sameFile=False),
            dict(heldSha256=""),
            dict(exact=1),
            dict(start=1),
            dict(steer=1),
            dict(operations=1),
            dict(partial=1),
            dict(preserved=False),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verdict(row | change)
        for part in (
            [0, 130048, 130048],
            [1024, 130048, 120000],
            [1024, 120000, 120000],
            [True, 130048, 130048],
        ):
            other = deepcopy(row)
            other["writes"][-1][-1] = part
            with self.assertRaises(ValueError):
                verdict(other)
