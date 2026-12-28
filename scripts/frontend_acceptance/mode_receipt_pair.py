"""Check exact-ID recovery with two synthetic local journal entries and no command."""

from epoch_locator_pair import ControlledReader, run_reader
from live_facets_pair import LiveFacets


class ReceiptHint(LiveFacets):
    expected = ("mode", "text")

    def verify(self, mode):
        ControlledReader.verify(self, mode)
        assert self.text == "alpha paired message live" and not self.unexpected
        assert not self.calls("thread/settings/update")


if __name__ == "__main__":
    run_reader(ReceiptHint, "mode_receipt_pair.mjs")
