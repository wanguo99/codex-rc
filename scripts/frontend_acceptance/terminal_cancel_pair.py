"""Hold disconnected-pane inspections until the browser cancels each read."""

from terminal_inspect_pair import Inspect
from terminal_probe import run_probe


class Cancel(Inspect):
    late = False
    stages = ("hide", "blocked", "close")
    phases = tuple(word for stage in stages for word in (stage, "started", "done"))


if __name__ == "__main__":
    run_probe(Cancel, "terminal_cancel_pair.mjs", __doc__)
