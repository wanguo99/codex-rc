"""Cargo only sees a private copy of the selected backend and the verified Web."""

import re
import shutil
from contextlib import contextmanager

from . import dependencies
from .artifacts import copy_assets, frontend
from .common import digest, key, locked, read, require
from .containers import image, run, workspace


def put_web(task, work):
    root = work / "src"
    web = root / "frontend"
    if task.frontend != "frontend":
        web.rename(work / "unused-frontend")
        (root / task.frontend).rename(web)
    copy_assets(task, web)
    if task.frontend != "frontend":
        (web / ".vite").mkdir(exist_ok=True)
        shutil.copyfile(frontend(task) / "budget-graph.json", web / ".vite/budget-graph.json")


def stage(task, work):
    root = work / "src"
    if task.backend_dir != "rust":
        (root / task.backend_dir).rename(root / "rust")
    auxiliary = root / "integration/sources/backend"
    if auxiliary.exists():
        for folder in ("scripts", "examples", "docs"):
            if (auxiliary / folder).is_dir():
                shutil.copytree(auxiliary / folder, root / folder, dirs_exist_ok=True)
    require((root / "examples/rust-rc.toml").is_file(), "Missing Rust configuration example")
    put_web(task, work)


def environment(task, mode):
    sources = task.data["sources"]
    return {
        "CODEX_RC_RUST_COMMIT": sources[task.backend]["commit"],
        "CODEX_RC_WEB_COMMIT": sources[task.frontend]["commit"],
        "VITE_CODEX_RC_BUILD": sources[task.frontend]["commit"],
        "CODEX_RC_BUILD_PROFILE": mode,
        "CARGO_HOME": "/work/cargo",
        "CARGO_TARGET_DIR": "/work/target",
    }


@contextmanager
def target(task):
    inputs = task.current(task.output / "build/builder-backend/image.json")
    # Keep the dependency artifacts. Rebuild the root crate, including rust-embed additions/deletions.
    name = key(
        inputs["image"],
        task.data["locks"][task.backend + "/Cargo.lock"],
        task.data["locks"][task.backend + "/Cargo.toml"],
    )
    with locked(task.cache / "cargo" / name) as cache:
        yield [(cache, "/work/target", True)]


def verify(task, work, assets, mode):
    src = work / "src"
    out = work / "result"
    info = read(out / "package-info.json")
    env = environment(task, mode)
    expected = dict(
        commit=env["CODEX_RC_RUST_COMMIT"],
        rustCommit=env["CODEX_RC_RUST_COMMIT"],
        webCommit=env["CODEX_RC_WEB_COMMIT"],
        buildProfile=mode,
        os="linux",
        arch="x86_64",
        apiVersion=2,
        frontendSha256=assets["sha256"],
        frontendFiles=len(assets["files"]),
        webVersion=read(src / "frontend/package.json")["version"],
        exampleSha256=digest(src / "examples/rust-rc.toml"),
        updateKeySha256=digest(src / "scripts/github-release.pub"),
    )
    require(
        all(info.get(k) == v for k, v in expected.items())
        and re.fullmatch(r"\d+\.\d+\.\d+(\.\d+)?", info.get("sqliteVersion", "")),
        "Embedded Rust manifest mismatch",
    )
    inv = read(out / "component-inventory.json")
    sha = digest(out / "codex-rc")
    require(
        inv["packageSha256"] == sha
        and inv["embedded"] == assets["files"]
        and inv["commit"] == info["rustCommit"]
        and inv["webCommit"] == info["webCommit"],
        "Rust inventory mismatch",
    )
    return sha


def compile_service(task, work, mode, previous=False):
    command = """cd rust
cargo clean --frozen --release -p codex-rc
cargo build --release --frozen --message-format=json-render-diagnostics > /work/cargo.jsonl
install -m 755 /work/target/release/codex-rc /work/result/codex-rc
cd ..
/work/result/codex-rc --package-info > /work/result/package-info.json
sha=$(sha256sum /work/result/codex-rc | cut -d' ' -f1)
python -B scripts/build/rust_candidate_inventory.py /work/result/codex-rc /work/result \
 --commit "$CODEX_RC_RUST_COMMIT" --web-commit "$CODEX_RC_WEB_COMMIT" --sha256 "$sha" --cargo-messages /work/cargo.jsonl"""
    env = environment(task, mode)
    if previous:
        env["PRIOR_WEB"] = previous
        command += ' --previous-frontend /work/previous/frontend --previous-commit "$PRIOR_WEB"'
    with target(task) as mounts:
        run(
            task,
            work,
            command,
            builder=image(task, True),
            label="cargo",
            env=env,
            mounts=mounts + [(task.downloads / "npm", "/cache/npm", False)],
        )


def build(task, assets):
    with workspace(task) as work:
        stage(task, work)
        dependencies.npm(task, work)
        compile_service(task, work, "build")
        sha = verify(task, work, assets, "build")
        shutil.copytree(work / "result", task.result, dirs_exist_ok=True)
        return sha
