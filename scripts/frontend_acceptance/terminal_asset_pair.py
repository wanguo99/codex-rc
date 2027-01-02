"""Exercise preconnected terminal handshakes while the local terminal chunk is held or fails."""

import os

from terminal_probe import BrowserTerminal, run_probe


class Asset(BrowserTerminal):
    def finish_checks(self):
        mode = os.environ.get("FE9_ASSET", "held")
        assert mode in ("held", "expired", "failed")
        n = int(mode != "failed")
        assert len(self.links) == len(self.sinks) == len(self.spaces) == n
        assert self.requests == [(0, False)] * n and not self.slots and not self.ended
        assert not any(s.count for s in self.sinks)


if __name__ == "__main__":
    run_probe(Asset, "terminal_asset_pair.mjs", __doc__)
