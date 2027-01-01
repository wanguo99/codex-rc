"""F24-044/059. Dry backup and standalone export with no state side effects."""

import argparse
from contextlib import chdir
from hashlib import sha256
from pathlib import Path
import subprocess

from test_rust_key_status import check, command, isolated


def cli(binary, *args, ok=False):
    p = subprocess.run([binary, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    check((p.returncode == 0) == ok, "unexpected result")
    if not ok:
        check(not p.stdout, "partial output")
    return p.stdout


def exercise(binary, root):
    info = command(binary, "--package-info")
    before = set(root.rglob("*"))
    for arg in ([], ["--database", root / "missing/private.sqlite3"]):
        check(
            cli(binary, "backup", "--dry-run", *arg, ok=True)
            == b"Would create an encrypted private backup. No changes made.\n",
            "preview",
        )
    check(set(root.rglob("*")) == before, "backup preview wrote files")
    public = root / "web"
    option = "--export-public-assets"
    for extra in (
        ["-c", root / "missing"],
        ["--data-dir", root / "profile"],
        ["--check"],
        ["--package-info"],
        ["--list-stubs"],
        ["doctor"],
    ):
        cli(binary, option, public, *extra)
        check(not public.exists(), "mixed arguments created a tree")
    target = root / "other"
    target.mkdir(mode=0o700)
    marker = target / "private-fixture"
    marker.write_bytes(b"unchanged")
    public.symlink_to(target)
    cli(binary, option, public)
    check(public.is_symlink() and [marker] == list(target.iterdir()), "followed symlink")
    public.unlink()
    with chdir(root):
        cli(binary, option, "web", ok=True)
    sources = sorted(p for p in public.rglob("*") if p.is_file())
    check(
        len(sources) == info["frontendFiles"]
        and (public / "index.html").is_file()
        and (public / "sw.js").is_file(),
        "export missing assets",
    )
    digest = sha256()
    for p in sources:
        check(p.stat().st_mode & 0o777 == 0o600 and not p.is_symlink(), "unsafe asset")
        digest.update(p.relative_to(public).as_posix().encode() + b"\0" + sha256(p.read_bytes()).digest())
    check(digest.hexdigest() == info["frontendSha256"], "export digest mismatch")
    prior = {f: (f.stat().st_ino, f.stat().st_mtime_ns) for f in sources}
    cli(binary, option, public)
    check(prior == {f: (f.stat().st_ino, f.stat().st_mtime_ns) for f in sources}, "overwrote previous export")
    check(
        not list(root.glob(".export-*")) and marker.read_bytes() == b"unchanged", "orphan or unrelated change"
    )
    print("PASS dry-run and public assets", len(sources), digest.hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    with isolated() as scratch:
        exercise(parser.parse_args().binary.resolve(strict=True), scratch)
