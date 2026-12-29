"""Resolve and pin the Linux images used by the current invocation."""

import os
import platform
import re
import subprocess
import sys

from .artifacts import receipt
from .common import Task, digest, key, locked, main, require, write
from .containers import image, run, workspace


def resolve(name):
    result = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{.Id}}", name], capture_output=True, text=True
    )
    if result.returncode:
        return None
    identifier = result.stdout.strip()
    require(re.fullmatch(r"sha256:[a-f0-9]{64}", identifier), "Unexpected Docker image ID")
    return identifier


def prepare_base(task):
    require(
        os.getuid() != 0 and platform.system() == "Linux" and platform.machine() == "x86_64",
        "Build as an ordinary Linux x86_64 user",
    )
    files = ("packaging/builder/Dockerfile", "scripts/build-portable-sqlite.py", "scripts/build-image.sh")
    inputs = key({p: digest(task.src / p) for p in files})
    selected = os.environ.get("RC_BUILDER_IMAGE")
    tag = selected or "codex-rc-builder:build-" + inputs[:24]
    with locked(task.cache / "images"):
        identifier = resolve(tag)
        if not identifier and not selected and not task.offline:
            subprocess.run(
                ["bash", "scripts/build-image.sh"],
                check=True,
                env=os.environ
                | {
                    "RC_IMAGE_TAG": tag,
                    "RC_DOWNLOADS": str(task.downloads.parent),
                    "TMPDIR": str(task.build),
                },
            )
            identifier = resolve(tag)
    require(
        identifier,
        f"Missing base image {tag}. Prepare it online or set RC_BUILDER_IMAGE to a verified image ID.",
    )
    with workspace(task, source=False) as work:
        run(
            task,
            work,
            """python -c 'import sqlite3, sys; assert sqlite3.sqlite_version == "3.54.1" and sys.version_info[:3] == (3,13,5)'
test "$(node -v)" = v22.23.5
npm --version""",
            builder=identifier,
            label="tools",
        )
    return identifier, inputs


def prepare_backend(task):
    if not task.rust:
        return image(task), task.data["locks"]["requirements.lock"]
    from .rust_image import rust_builder

    inputs = key(
        image(task),
        digest(task.src / "packaging/builder/rust.Dockerfile"),
        digest(task.src / "scripts/build/rust_image.py"),
        *(task.data["locks"][task.backend + "/" + name] for name in ("Cargo.toml", "Cargo.lock")),
    )
    selected = os.environ.get("RUST_BUILDER_IMAGE")
    tag = selected or "codex-rc-rust-builder:build-" + inputs[:24]
    with locked(task.cache / "images"):
        identifier = resolve(tag)
        if not identifier and not selected:
            identifier = rust_builder(task, tag, inputs, resolve)
    require(identifier, "Missing selected Rust builder")
    # Only Cargo belongs to this builder. The selected Web is checked separately.
    with workspace(task, source=False) as work:
        run(
            task,
            work,
            """test "$(rustc --version | cut -d' ' -f2)" = 1.101.0
for file in Cargo.toml Cargo.lock; do
    grep -F "  rust/$file" /opt/rc-locks | sha256sum -c -
done
cargo metadata --frozen --manifest-path rust/Cargo.toml --format-version 1 >/dev/null""",
            mounts=[(task.src / task.backend_dir, "/work/src/rust", False)],
            builder=identifier,
            label="cargo-locks",
        )
    return identifier, inputs


def prepare():
    task = Task().load()
    with receipt(task) as details:
        selected, inputs = {"base": prepare_base, "backend": prepare_backend}[sys.argv[1]](task)
        details.update(image=selected, inputs=inputs)
        write(task.build / "image.json", task.record(**details))
        print(f"{task.name}: {selected}")


if __name__ == "__main__":
    main(prepare)
