"""Inventory a trusted, locally built PyInstaller candidate without executing it."""

import argparse
import hashlib
import json
import re
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inventory(archive, notice):
    modules = sorted(archive.open_embedded_archive("PYZ.pyz").toc)
    groups = {name: {} for name in ("native", "fonts", "notices", "webCode")}
    for name, entry in sorted(archive.toc.items()):
        lower = name.lower()
        if entry[-1] == "b":
            group = "native"
        elif lower.endswith((".woff", ".woff2", ".ttf", ".otf")):
            group = "fonts"
        elif re.search(r"licen[cs]e|copyright|notice|copying", lower.rsplit("/", 1)[-1]):
            group = "notices"
        elif name.startswith("web/") and lower.endswith((".js", ".css")):
            group = "webCode"
        else:
            continue
        groups[group][name] = digest(archive.extract(name))
    if groups["notices"].get("web/assets/pele-license.txt") != digest(notice):
        raise ValueError("Missing or modified Pele/Lucide notice in binary")
    if not modules or not groups["native"] or not groups["webCode"]:
        raise ValueError("Unexpected candidate structure")
    return {"pythonModules": modules, **groups}


def inspect(candidate, notice):
    from PyInstaller.archive.readers import CArchiveReader

    binary = candidate / "codex-rc-linux-amd64"
    evidence = json.loads((candidate / "evidence.json").read_bytes())
    with binary.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != evidence["packageSha256"] or binary.stat().st_size != evidence["packageBytes"]:
        raise ValueError("Binary differs from candidate evidence")
    return {
        "commit": evidence["commit"],
        "packageSha256": actual,
        "previousCommit": evidence["resources"]["previousCommit"],
        "requiresManualReview": True,
        **inventory(CArchiveReader(str(binary)), notice.read_bytes()),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--frontend", choices=("frontend", "rust-frontend"), default="frontend")
    args = parser.parse_args()
    report = inspect(
        args.candidate, Path(__file__).resolve().parents[1] / args.frontend / "public/assets/pele-license.txt"
    )
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")
    print(
        "Review inventory:",
        {name: len(items) for name, items in report.items() if isinstance(items, (dict, list))},
    )
