"""F24-154. Select the Linux package's previous frontend source commit.

Pass the workflow's --event, full --ref and vars.CODEX_RC_PREVIOUS_COMMIT as
--baseline. Only an explicit workflow_dispatch or a local empty ref may use
the historical default. The checkout owner checks ancestry before export.

The public 0.0.6 pin selects the 0.0.5 reissue. The 0.0.5 pins select the
schema-25 rc.1 source. These Web source pins neither attest
a Rust executable nor authorize an online migration from 0.0.4. Private update
builds continue to use the independently verified PREVIOUS_EXE report.
"""

import argparse
import re

DEFAULT = "7be4d14fe02e481562cd72bd9f836e92c7154103"
RC1 = "91a7096a5f8d24a3277621ad53b84c1f2bfaa533"
BASELINES = {
    "refs/tags/v0.0.6": "389eb62cfdd31603feb6a85b0cfb4e10a73ed65f",
    "refs/tags/v0.0.5": RC1,
    "refs/tags/v0.0.5-rc.2": RC1,
    "refs/tags/v0.0.5-rc.1": "0ea9d680365c88439c49e35cc67c8d64a1d4d94a",
    "refs/tags/v0.0.4": "b0c3e1af0b735ddb3ab37605679c3490c3f4076c",
    "refs/tags/v0.0.4-rc.2": "75e3843e4dfb28e7cb22cdf7732208c7aa53f349",
    "refs/tags/v0.0.4-rc.1": "47a994c75ec0d1456bc063e0d9c381783cc7e3a3",
    "refs/tags/v0.0.3": DEFAULT,
}
SHA = re.compile("[0-9a-f]{40}")
EVENTS = ("push", "workflow_dispatch")
TAG = re.compile(r"refs/tags/v[0-9]+\.[0-9]+\.[0-9]+(?:-rc(?:\.[0-9]+)?)?")


def select_previous_commit(
    ref: str, commit: str, baseline: str | None = None, *, event: str | None = None
) -> str:
    """Match the entire ref literally. An unused fallback cannot override or block a pin."""
    if not isinstance(ref, str) or not isinstance(commit, str) or not SHA.fullmatch(commit):
        raise ValueError("Expected a workflow ref and a full lowercase candidate commit")
    if event is not None:
        branch = event == "workflow_dispatch" and ref.startswith("refs/heads/") and ref != "refs/heads/"
        if event not in EVENTS or not (branch or TAG.fullmatch(ref)):
            raise ValueError("Expected a version tag push or a manual branch or version tag candidate")
    previous = BASELINES.get(ref)
    if previous is None:
        previous = baseline
        if baseline is None or baseline == "":
            if ref and event != "workflow_dispatch":
                raise ValueError("Unpinned workflow ref requires CODEX_RC_PREVIOUS_COMMIT")
            previous = DEFAULT
    if not isinstance(previous, str) or not SHA.fullmatch(previous) or previous == commit:
        raise ValueError("Expected a distinct full lowercase frontend predecessor commit")
    return previous


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            parser.error(f"Repeated option {option_string}")
        setattr(namespace, self.dest, values)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.register("action", None, Once)
    parser.add_argument("--event", choices=EVENTS, help="Explicit workflow event, omitted for local builds")
    parser.add_argument(
        "--ref", required=True, help="Full workflow ref, or an empty string for a local build"
    )
    parser.add_argument("--commit", required=True, help="Candidate source SHA")
    parser.add_argument("--baseline", help="Fallback for unpinned refs only")
    args = parser.parse_args()
    try:
        previous = select_previous_commit(args.ref, args.commit, args.baseline, event=args.event)
    except ValueError as exc:
        parser.exit(1, f"Frontend baseline rejected. {exc}\n")
    print(previous)


if __name__ == "__main__":
    main()
