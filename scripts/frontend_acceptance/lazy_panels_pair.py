"""Exercise lazy settings and tutorial panels with a disposable paired reader."""

from single_target import run_single
from transcript_pair import ReaderTarget


class PanelTarget(ReaderTarget):
    preview = False


if __name__ == "__main__":
    run_single(PanelTarget, "lazy_panels_pair.mjs", __doc__)
