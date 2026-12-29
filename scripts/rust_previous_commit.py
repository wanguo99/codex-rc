"""F24-154. Select the Linux package's previous frontend source commit.

Pass the full workflow ref and vars.CODEX_RC_PREVIOUS_COMMIT as --ref and
--baseline. For a local package use an empty ref and the PORTABLE_BASELINE
override. The checkout owner must check ancestry before exporting frontend/.

The public 0.0.5 pins identify the schema-25 rc.1 source. They neither attest
a Rust executable nor authorize an online migration from 0.0.4. Private update
builds continue to use the independently verified PREVIOUS_EXE report.
"""

import argparse
import re

DEFAULT = "7be4d14fe02e481562cd72bd9f836e92c7154103"
RC1 = "91a7096a5f8d24a3277621ad53b84c1f2bfaa533"
BASELINES = {
    "refs/tags/v0.0.5": RC1,
    "refs/tags/v0.0.5-rc.2": RC1,
    "refs/tags/v0.0.5-rc.1": "0ea9d680365c88439c49e35cc67c8d64a1d4d94a",
    "refs/tags/v0.0.4": "b0c3e1af0b735ddb3ab37605679c3490c3f4076c",
    "refs/tags/v0.0.4-rc.2": "75e3843e4dfb28e7cb22cdf7732208c7aa53f349",
    "refs/tags/v0.0.4-rc.1": "47a994c75ec0d1456bc063e0d9c381783cc7e3a3",
    "refs/tags/v0.0.3": DEFAULT,
}
SHA = re.compile("[0-9a-f]{40}")


def select_previous_commit(ref: str, commit: str, baseline: str | None = None) -> str:
    """Match the entire ref literally. An unused fallback cannot override or block a pin."""
    if not isinstance(ref, str) or not isinstance(commit, str) or not SHA.fullmatch(commit):
        raise ValueError("Expected a workflow ref and a full lowercase candidate commit")
    previous = BASELINES.get(ref)
    if previous is None:
        previous = DEFAULT if baseline is None or baseline == "" else baseline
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
    parser.add_argument(
        "--ref", required=True, help="Full workflow ref, or an empty string for a local build"
    )
    parser.add_argument("--commit", required=True, help="Candidate source SHA")
    parser.add_argument("--baseline", help="Fallback for unpinned refs only")
    args = parser.parse_args()
    try:
        previous = select_previous_commit(args.ref, args.commit, args.baseline)
    except ValueError as exc:
        parser.exit(1, f"Frontend baseline rejected. {exc}\n")
    print(previous)


if __name__ == "__main__":
    main()
