"""Correlate native page depth, triggering event, and HTTP status of each retry."""

import unittest

from supplement_019_scroll_results import classify


def example():
    rows = []
    sequence = [[1, 1, "request", 7, "H080"], [2, 1, "response", 7, 200]]
    for i, trigger in enumerate([1, 9, 9, 1], 1):
        flags = [trigger, 1, int(trigger == 1), int(trigger == 9)]
        row = [13, 10 * i, 600 + i, 10, 0, 0, 1, int(trigger == 9), *flags]
        if i == 4:
            rows.append([1, 39, *row[2:]])
        rows.append(row)
        sequence.extend(
            [[10 * i, 1, "request", i, "H080"], [10 * i + 1, 1, "response", i, 503 if i == 2 else 200]]
        )
    return rows, [[1, 1, 2], [2, 1, 2], [3, 1, 2], [4, 4, 3]], sequence


class Attribution(unittest.TestCase):
    def test_scroll_vs_manual_retry(self):
        rows, pages, traffic = example()
        self.assertEqual(classify(rows, pages, traffic), [1, 2, 3, 4])
        self.assertEqual(classify(rows[:-2], pages[:-1], traffic[:-2]), [1, 2, 3])
        with self.assertRaisesRegex(ValueError, "downward"):
            classify(rows[:-2] + rows[-1:], pages, traffic)
        for field, value in [(8, 9), (9, 0), (10, 0), (3, 121), (7, 1)]:
            rows, pages, traffic = example()
            rows[-1][field] = value
            with self.assertRaises(ValueError):
                classify(rows, pages, traffic)

    def test_extra_input_and_old_cursor_are_not_automatic_new_page_reads(self):
        rows, pages, traffic = example()
        rows.insert(-2, [5, 35, 603, 10, 0, 0, 0, 0, 5, 1, 0, 1])
        with self.assertRaisesRegex(ValueError, "Later input"):
            classify(rows, pages, traffic)
        rows, pages, traffic = example()
        pages[-1] = [4, 1, 2]
        with self.assertRaisesRegex(ValueError, "depth"):
            classify(rows, pages, traffic)

    def test_wrong_status_missing_or_unsafe_trace(self):
        rows, pages, traffic = example()
        for broken in (traffic[:-1], traffic[:5] + [[21, 1, "response", 2, 200]] + traffic[6:]):
            with self.assertRaises(ValueError):
                classify(rows, pages, broken)
        rows[-1][1] = "unknown"
        with self.assertRaises(ValueError):
            classify(rows, pages, traffic)
