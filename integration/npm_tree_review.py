"""Reconstruct 018 B dependency trees offline, keeping the initial registry rejection intact."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from batch import ROOT, FE, git, read_pins, require
from scripts.build.common import digest, key
from verify_matrix import checked


def tree(folder, scratch):
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name in ("package.json", "package-lock.json"):
            shutil.copyfile(folder / name, work / name)
        shutil.copytree(scratch / ".local/builder/downloads/npm/_cacache", work / "cache/_cacache")
        env = dict(
            HOME=tmp,
            LANG="C.UTF-8",
            TMPDIR=tmp,
            PATH="/usr/bin:/bin",
            npm_config_cache=str(work / "cache"),
            npm_config_offline="true",
            npm_config_ignore_scripts="true",
            npm_config_audit="false",
            npm_config_fund="false",
        )

        def call(*command):
            return subprocess.run(
                command, cwd=tmp, check=True, env=env, capture_output=True, timeout=90
            ).stdout.decode()

        def describe(*extra):
            report = json.loads(call("npm", "ls", "--all", "--json", *extra))
            require(not report.get("problems") and not report.get("error"), "Invalid dependency tree")
            return key(report)

        virtual = describe("--package-lock-only")
        call("npm", "ci")
        actual = describe()
        require(digest(work / "package-lock.json") == digest(folder / "package-lock.json"), "Lock changed")
        return dict(
            node=call("node", "--version").strip(),
            npm=call("npm", "--version").strip(),
            lockTree=virtual,
            installedTree=actual,
        )


def compare(rows):
    first, retry = rows
    for field in (
        "snapshot",
        "versions",
        "locks",
        "baseImage",
        "image",
        "profile",
        "frontendSha256",
        "binarySha256",
    ):
        require(first[field] == retry[field], "Changed input " + field)
    require(
        first["run"] != retry["run"] and first["exit"] == 1 and retry["exit"] == 0,
        "Independent failure and retry required",
    )


def review(root):
    pins = read_pins(ROOT / "integration/batches/018.json")
    items = checked(ROOT / "docs/acceptance/018/engineering.json")["groups"]["B"][1:]
    compare(items)
    results = []
    for trial, row in zip(("registry-B", "registry-B2"), items, strict=True):
        workspace = root / trial
        log = root / (trial + ".log")
        require(digest(log) == row["log"], "Wrong build log")
        if not results:
            require(
                "400 Bad Request - POST https://registry.npmjs.org/-/npm/v1/security/audits/quick"
                in log.read_text()
                and "Invalid package tree" in log.read_text(),
                "Missing registry refusal",
            )
        product = workspace / "output" / row["profile"] / "build/check/src/rust-frontend"
        for file in ("package.json", "package-lock.json"):
            require(
                digest(product / file)
                == sha256(git(ROOT, "show", f"{pins[FE]}:rust-frontend/{file}")).hexdigest(),
                "Different manifest",
            )
        require(
            digest(product / "package-lock.json") == row["locks"]["rust-frontend/package-lock.json"],
            "Wrong lock",
        )
        results.append(dict(run=row["run"], log=row["log"], exit=row["exit"], tree=tree(product, workspace)))
    return dict(
        lock=digest(product / "package-lock.json"),
        matched=results[0]["tree"] == results[1]["tree"],
        runs=results,
    )


def main(root):
    result = review(root.resolve(strict=True))
    print(json.dumps(result, indent=2))
    return 0 if result["matched"] is True else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    raise SystemExit(main(args.root))
