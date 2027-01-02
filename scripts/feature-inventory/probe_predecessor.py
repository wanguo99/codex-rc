"""Check F24-161 with real public dist builds in temporary directories, without running an update."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
from shutil import copytree
import subprocess
import tempfile

from common import BASE

INITIAL = "427337c0b49abecf028c422afda2b1af59576fa2"
PREVIOUS = "7fa96714d54d730f1570d2d35424c5fe467e33a7"
PACKAGER = Path("frontend/scripts/prepare-portable-release.mjs")
VERIFIER = Path("scripts/portable-bundle-smoke.py")


def digest(content):
    return sha256(content).hexdigest()


def prepare(previous, current, old_id, new_id):
    subprocess.run(["node", PACKAGER, previous, current, old_id, new_id], check=True, stdout=subprocess.PIPE)
    data = json.loads((current / "portable-release.json").read_text(encoding="utf-8"))
    assert data["previousCommit"] == old_id and data["commit"] == new_id
    assert data["currentIndexSha256"] == digest((current / "index.html").read_bytes())
    assert data["previousIndexSha256"] == digest((previous / "index.html").read_bytes())
    return data


def observe(root, initial, previous, current):
    verify = runpy.run_path(str(VERIFIER))["verify_packaged_predecessor"]
    inputs = [initial, previous, current]
    before = [(p / "index.html").read_bytes() for p in inputs]
    assert all(b"codex-rc-build" not in html for html in before)
    # The retention manifest belongs to the parent of each dist directory.
    first, second, third = [copytree(p, root / str(i) / "dist") for i, p in enumerate(inputs)]
    # Build the candidate from the raw baseline before stamping that baseline as a separate package.
    candidate = prepare(second, third, PREVIOUS, BASE["main"])
    packaged = prepare(first, second, INITIAL, PREVIOUS)
    html = (second / "index.html").read_bytes()
    assert packaged["currentIndexSha256"] != candidate["previousIndexSha256"]
    assert candidate["previousIndexSha256"] == digest(before[1])
    verify(html, packaged, candidate)
    marker = f'<meta name="codex-rc-build" content="{PREVIOUS}">\n'.encode()
    assert html.count(marker) == 1 and html.replace(marker, b"") == before[1]
    rejected = []

    def reject(name, body, old=packaged, new=candidate):
        try:
            verify(body, old, new)
        except AssertionError:
            rejected.append(name)
        else:
            raise AssertionError(f"Unexpected match for {name}")

    reject("old_commit", html, packaged | {"commit": INITIAL})
    reject("old_digest", html, packaged | {"currentIndexSha256": digest(before[1])})
    reject("baseline_digest", html, new=candidate | {"previousIndexSha256": digest(html + b" ")})
    # Recompute the stamped digest so the remaining tests exercise the marker and baseline checks.
    for name, body in {
        "missing": before[1] + b" ",
        "duplicate": html.replace(marker, marker * 2),
        "other_build": html.replace(marker, marker.replace(PREVIOUS.encode(), INITIAL.encode())),
        "other_position": marker + before[1],
        "extra_byte": html + b" ",
    }.items():
        reject(name, body, packaged | {"currentIndexSha256": digest(body)})
    assert before == [(p / "index.html").read_bytes() for p in inputs]
    return {
        "id": "F24-161",
        "chain": [INITIAL, PREVIOUS, BASE["main"]],
        "rawMatch": True,
        "stampedMatch": True,
        "rejected": rejected,
        "unchanged": True,
    }


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("This diagnostic requires Python assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("initial", "previous", "current"):
        parser.add_argument(arg, type=Path, help="Unstaged public frontend dist directory")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(observe(Path(tmp).resolve(), **vars(args)), sort_keys=True))
