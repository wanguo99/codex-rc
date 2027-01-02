"""Check the shared offline discovery vectors against the original Python implementations.

Run with the isolated unit runner, then cargo test updates::discovery against
the same cases.json. No candidate process, service, real state or network.
"""

import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import Mock, patch

from codex_rc.server import update_state


ROOT = Path(__file__).resolve().parents[1]
CASES = json.loads((ROOT / "rust/src/updates/discovery/cases.json").read_bytes())
WORKER = runpy.run_path(str(ROOT / "scripts/github-update.py"))
GLOBALS = WORKER["releases"].__globals__


class ReleaseVectors(unittest.TestCase):
    def test_version_order_and_periods(self):
        self.assertEqual(CASES["periods"], update_state.PERIODS)
        for parse in (update_state.release_version, WORKER["B"]["version"]):
            versions = CASES["versions"]
            self.assertEqual(sorted(reversed(versions), key=parse), versions)
            for invalid in CASES["invalid"]:
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    parse(invalid)

    def test_atom_confirmation_and_api_fallback(self):
        web = update_state.RELEASE_WEB
        links = "".join(
            f'<entry><link rel="alternate" href="{web}/tag/v{tag}"/></entry>' for tag in CASES["feed"]
        )
        feed = f'<feed xmlns="http://www.w3.org/2005/Atom">{links}</feed>'.encode()
        current = {"version": CASES["current"]}
        version = update_state.release_version
        for source in ("atom", "api"):
            for channel in ("stable", "preview"):
                with self.subTest(source=source, channel=channel):
                    fetch = Mock(side_effect=[(feed, "feed")])
                    head = Mock(return_value=f"{web}/tag/v0.1.0")
                    if source == "api":
                        fetch.side_effect = [TimeoutError(), (CASES["api"], "page-one")]
                    with patch.dict(GLOBALS, fetch=fetch, redirect_location=head):
                        items, pages = WORKER["releases"]({}, channel, current)
                        fetch.assert_any_call(WORKER["ATOM"], 4 * 1024 * 1024, etag=None)
                        self.assertEqual(fetch.call_count, 1 + int(source == "api"))
                        self.assertEqual(head.call_count, int(source == "atom" and channel == "stable"))
                        fetch.side_effect = (
                            [(None, "feed")] if source == "atom" else [TimeoutError(), (None, "page-one")]
                        )
                        again = WORKER["releases"]({"pages": pages}, channel, current)
                        self.assertEqual(again, (items, pages))
                        self.assertEqual(fetch.call_args.kwargs["etag"], pages[0]["etag"])
                    tags = [
                        tag
                        for tag, preview, _ in items
                        if (channel == "preview" or not preview)
                        and version(tag) > version(current["version"])
                    ]
                    self.assertEqual(sorted(tags, key=version, reverse=True), CASES[source + channel.title()])
                    if source == "api":
                        self.assertEqual([tag for tag, _, assets in items if assets], ["0.0.4"])


if __name__ == "__main__":
    unittest.main()
