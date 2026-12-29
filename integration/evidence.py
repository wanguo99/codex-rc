"""Bind individual experiments to verified inputs without adding attempts to the strict matrix."""

from pathlib import Path
import shutil
import tempfile

from batch import INT, validate
from prepare_matrix import SOURCES, inputs, layout, describe
from verify_matrix import checked, expect, verify_profile
from scripts.build.artifacts import verify_web
from scripts.build.common import digest, key, require
from scripts.build.snapshot import sources


def context(root, pins):
    """Perform all source checks from verify_matrix; final sign-off still requires all four."""
    validate(pins)
    require(root == root.resolve(), "Expected absolute unlinked checkout")
    version = checked(root / "versions.json")
    expect(version, freeze="refresh")
    expect(version["framework"], commit=pins[INT])
    expect(version, **describe(root, pins=pins))
    files = inputs(root)
    layout(root, version, files)
    freeze = expect(
        checked(root / ".local/matrix/freeze.json"),
        batch=version["batch"],
        versions=digest(root / "versions.json"),
        snapshot=key(files),
    )
    selected = sources(root, root, pins[INT], SOURCES, files)
    return version, selected, freeze


def checked_group(root, source, name):
    record = verify_profile(root, *source, name)
    target = root / "output" / record["profile"] / "target"
    return target, record


def swap_test(left, right):
    """Try the wrong published bytes against the selected group's real manifest, away from both outputs."""
    require(verify_web(left)["sha256"] != verify_web(right)["sha256"], "Need different Web inputs")
    with tempfile.TemporaryDirectory(prefix="rc-swap-") as directory:
        trial = Path(directory).resolve()
        shutil.copyfile(right / "assets-manifest.json", trial / "assets-manifest.json")
        shutil.copytree(left / "dist", trial / "dist")
        try:
            verify_web(trial)
        except ValueError as error:
            if str(error) != "Frontend resource checksum mismatch":
                raise
        else:
            raise ValueError("Swapped Web accepted")


if __name__ == "__main__":
    import argparse
    from batch import read_pins

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pins", type=Path)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("groups", nargs="+", choices=list("ABCD"))
    args = parser.parse_args()
    root = args.matrix.absolute()
    fixed = context(root, read_pins(args.pins))
    outputs = {}
    for label in args.groups:
        dest, record = checked_group(root, fixed, label)
        outputs[label] = dest / "frontend"
        print(label, record["run"], record["binarySha256"], record["frontendFiles"])
    if "A" in outputs:
        for other in ("B", "D"):
            if other in outputs:
                swap_test(outputs["A"], outputs[other])
                print(f"Rejected A assets substituted in {other}")
