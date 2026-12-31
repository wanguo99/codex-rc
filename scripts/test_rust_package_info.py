"""F24-058. Verify a packaged Rust executable without runtime state or adjacent assets."""

import argparse
from contextlib import chdir
from hashlib import sha256
from pathlib import Path
import re

from rust_build_source import matrix_option, matrix_package
from test_rust_key_status import check, command, isolated


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--previous-assets", type=Path)
    matrix_option(parser)
    args = parser.parse_args()
    if args.matrix_source and args.previous_assets:
        parser.error("matrix builds do not carry previous assets")
    binary = args.binary.resolve(strict=True)
    dist = args.dist.resolve(strict=True)
    expected = matrix_package(binary, dist, args.matrix_source) if args.matrix_source else None
    repo = Path(__file__).resolve().parents[1]
    with isolated() as root, chdir(root):
        decoy = root / "frontend/dist"
        decoy.mkdir(mode=0o700, parents=True)
        (decoy / "index.html").write_text("wrong build")
        initial = set(root.rglob("*"))
        info = command(binary, "--package-info")
        check(info["version"] == "0.0.4" and info["webVersion"] == "0.0.5", "versions")
        if expected is None:
            check(info["commit"] == info["rustCommit"] == info["webCommit"], "source")
        else:
            check(info == expected, "matrix package report differs from the attested report")
        check(re.fullmatch("[0-9a-f]{40}", info["commit"]), "full commit")
        check(info["schemaVersion"] == 25 and info["apiVersion"] == 2, "schema")
        check(info["buildProfile"] in ("build", "package", "update"), "candidate profile")
        check(re.fullmatch(r"\d+\.\d+\.\d+(?:\.\d+)?", info["sqliteVersion"]), "sqlite")
        for field, file in (
            ("exampleSha256", "examples/rust-rc.toml"),
            ("updateKeySha256", "scripts/github-release.pub"),
        ):
            check(info[field] == digest(repo / file), field)
        files = {p.relative_to(dist).as_posix(): p for p in dist.rglob("*") if p.is_file()}
        if args.previous_assets:
            previous = args.previous_assets.resolve(strict=True)
            for old in (previous / "assets").rglob("*"):
                if old.is_file():
                    files.setdefault(old.relative_to(previous).as_posix(), old)
        tree = sha256()
        for path, file in sorted(files.items()):
            tree.update(path.encode() + b"\0" + bytes.fromhex(digest(file)))
        check(info["frontendFiles"] == len(files), ("asset count", info["frontendFiles"], len(files)))
        check(info["frontendSha256"] == tree.hexdigest(), "independent asset digest")
        for extra in [
            ["-c", "absent.toml"],
            ["--data-dir", root / "state"],
            ["--check"],
            ["doctor"],
            ["--list-stubs"],
        ]:
            command(binary, "--package-info", *extra, ok=False)
        check(set(root.rglob("*")) == initial, "inspection changed runtime state")
        print("PASS package-info", info["buildProfile"], info["commit"], len(files), tree.hexdigest())


if __name__ == "__main__":
    main()
