"""Gather license texts for human review in the isolated Linux package builder."""

import argparse
import hashlib
import importlib.metadata as metadata
import json
import re
import sys
import sysconfig
from pathlib import Path

NOTICE = re.compile(r"^(?:licen[cs]e|copying|notice|copyright)(?:[._-].*)?$", re.I)


class Review:
    def __init__(self):
        self.components = {}
        self.texts = {}

    def add(self, label, files):
        references = {}
        for file in sorted(files):
            raw = file.read_bytes()
            if not raw.strip():
                continue
            digest = hashlib.sha256(raw).hexdigest()
            self.texts[digest] = raw.decode("utf-8")
            references[digest] = file.name
        self.components[label] = references

    def frontend(self, root, tag):
        root = root.resolve()
        packages = json.loads((root / "package-lock.json").read_bytes())["packages"]
        for name, entry in packages.items():
            if not name or entry.get("dev"):
                continue
            folder = (root / name).resolve()
            if not folder.is_relative_to(root / "node_modules"):
                raise ValueError("Unexpected npm package path")
            if not folder.is_dir() and entry.get("optional"):
                continue
            package = json.loads((folder / "package.json").read_bytes())
            if package["version"] != entry["version"]:
                raise ValueError("Installed frontend version differs from lock")
            self.add(
                f"{tag}/{name}@{entry['version']}",
                (p for p in folder.iterdir() if NOTICE.match(p.name) and p.is_file() and not p.is_symlink()),
            )

    def python(self):
        self.add("CPython " + sys.version.split()[0], [Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"])
        for dist in metadata.distributions():
            root = Path(dist.locate_file("")).resolve()
            files = []
            for entry in dist.files or ():
                if ".dist-info" not in str(entry) or not NOTICE.match(entry.name):
                    continue
                path = Path(dist.locate_file(entry)).resolve()
                if not path.is_relative_to(root):
                    raise ValueError("Unexpected Python package notice path")
                files.append(path)
            if (
                not files
                and dist.metadata["Name"].lower().replace("-", "_") == "http_ece"
                and dist.version == "1.2.1"
            ):
                # The published sdist omits the repository-level license. Verify the exact module first.
                module = root / "http_ece/__init__.py"
                if (
                    hashlib.sha256(module.read_bytes()).hexdigest()
                    == "2ddd0f18e1b0c287fe6bea53be7fbab1d950fe15b7184bb80ffabd98c40433f9"
                ):
                    files.append(Path("packaging/notices/http_ece-1.2.1.LICENSE"))
            self.add(f"python/{dist.metadata['Name']}=={dist.version}", files)

    def report(self, inventory):
        return {
            "commit": inventory["commit"],
            "previousCommit": inventory["previousCommit"],
            "packageSha256": inventory["packageSha256"],
            "requiresManualReview": True,
            "missingTexts": sorted(k for k, v in self.components.items() if not v),
            "components": self.components,
            "textsBySha256": self.texts,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    review = Review()
    review.frontend(Path("frontend"), "current")
    review.frontend(Path("/work/previous/frontend"), "previous")
    review.python()
    for name in (
        "libbz2-1.0",
        "libssl3",
        "libffi8",
        "libgcc-s1",
        "liblzma5",
        "libncursesw6",
        "libreadline8",
        "libstdc++6",
        "libtinfo6",
        "libuuid1",
        "zlib1g",
    ):
        review.add("ubuntu/" + name, (Path("/usr/share/doc") / name).glob("copyright"))
    report = review.report(json.loads((args.output / "component-inventory.json").read_bytes()))
    with (args.output / "notice-review.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, sort_keys=True)
    print(
        "Notice review:", len(review.components), "components,", len(report["missingTexts"]), "missing texts"
    )
