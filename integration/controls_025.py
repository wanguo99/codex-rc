"""025 C/D. Repeat the 024 SSH form and point paging inputs against isolated Rust binaries."""

import argparse
import os
from pathlib import Path
import shutil
import sys

from batch import BE, FE, ROOT, git, require
from h108_025 import inputs
from prepare_matrix import extract
import restart_018
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import ssh_touch_review
import supplement_019_scroll

OLD = "9e2d8e9ebec4aef3cee8b0ac226d046c4efa86be"
PROBE = Path(__file__).with_name("controls_025_probe.py")
FIXTURES = {
    "ssh_forms_pair.mjs": "0b03e97be18270bafad4eb6a1cd352cd7af13ed80c513ba41b120eb297dc8866",
    "ssh_detail.mjs": "bbeca4e306a68d569bd29feae2bf076c8c9b7f33dd6ff4168b008e282a2a5fe5",
    "ssh_touch_review.mjs": "271fbdeb37affbe58f938d833cfce7256b0af3bb0cdc769af94edea041cfdc65",
    "catalog_paging_pair.py": "be306fa84c5f67739f88374cd452444797c59ef16746985eb9aa892f813d24e6",
    "fe13_paging_pair.mjs": "626ecf13ac7f9e6d626fefdd2a36887de9719fa19b66e5a9eaecaed1b92349c7",
    "registry_fixture.mjs": "f51c8f48691c3fce72f4ac4469ed352693cc804c9317b1a6f6b3615b746b84e6",
}
CASES = (("forms", "both"), ("history", "touch"))


def prepare(src, group, pins, target, modules):
    extract(ROOT, pins[FE], src, ("scripts", "tests"))
    extract(ROOT, pins["main"], src, ("backend",))
    extract(ROOT, pins[BE], src / "rust", ("scripts",))
    tree = pins["main"] + ":frontend" if group == "C" else pins[FE] + ":rust-frontend"
    web = src / "frontend"
    extract(ROOT, tree, web)
    require(digest(web / "package-lock.json") == digest(modules / "package-lock.json"), "Wrong dependencies")
    shutil.copytree(
        modules / "node_modules",
        web / "node_modules",
        symlinks=True,
        ignore=shutil.ignore_patterns(".vite", ".vite-temp"),
    )
    shutil.copytree(target / "frontend/dist", web / "dist")
    fixture = src / "scripts/frontend_acceptance"
    shutil.copyfile(PROBE, src / "restart_018_probe.py")
    shutil.copyfile(Path(__file__).with_name("ssh_touch_review.mjs"), fixture / "ssh_touch_review.mjs")
    detail = fixture / "ssh_detail.mjs"
    detail.write_text(ssh_touch_review.modified(detail.read_text(), "observe"))
    page = fixture / "fe13_paging_pair.mjs"
    page.write_bytes(git(ROOT, "show", OLD + ":scripts/frontend_acceptance/fe13_paging_pair.mjs"))
    # 'A' selects the 019 point projection only. Both actual groups run --rust-binary.
    supplement_019_scroll.prepare("point", src, ["clients", "history"], "A")


def check(src, proof):
    require(manifest(src / "frontend/dist")["sha256"] == proof["frontendSha256"], "Wrong Web")
    require(digest(src / "restart_018_probe.py") == digest(PROBE), "Wrong probe")
    for name, expected in FIXTURES.items():
        require(digest(src / "scripts/frontend_acceptance" / name) == expected, "Changed fixture " + name)


def run(args):
    os.umask(0o077)
    root = args.output.absolute()
    matrix = args.matrix.resolve(strict=True)
    require(
        __debug__
        and os.geteuid()
        and sys.prefix != sys.base_prefix
        and root == root.resolve()
        and root.is_relative_to(ROOT / ".local")
        and not root.is_relative_to(matrix)
        and root.parent.stat().st_uid == os.geteuid()
        and not root.parent.stat().st_mode & 0o077
        and Path(os.environ["TMPDIR"]).resolve(strict=True) == root.parent,
        "Use a private directory",
    )
    group = args.group
    pins, target, proof = inputs(matrix, group)
    src = root / "src"
    root.mkdir()
    prepare(src, group, pins, target, args.modules)
    check(src, proof)
    program = target / "backend/codex-rc"
    codes = []
    for case, view in CASES:
        out = root / case
        out.mkdir()
        require(digest(program) == proof["binarySha256"], "Changed program")
        code, _, _ = restart_018.launch(
            src, out, program, Path.home() / ".cache/ms-playwright", (group, case, "chromium", view)
        )
        (out / "status").write_text(str(code))
        codes.append(code)
        print(group, case, code, flush=True)
    check(src, proof)
    require(inputs(matrix, group) == (pins, target, proof), "Changed matrix")
    return int(any(codes))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("group", choices=("C", "D"))
    parser.add_argument("--modules", type=Path, required=True)
    parser.add_argument("--history-only", action="store_true", help="Isolate the point paging input")
    options = parser.parse_args()
    if options.history_only:
        CASES = (("history", "touch"),)
    raise SystemExit(run(options))
