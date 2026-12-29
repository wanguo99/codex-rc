"""Prepare a Cargo-only extension of the current base image using a minimal context."""

import shutil
import subprocess

from .common import digest, private, require
from .containers import image, run, workspace

TOOLCHAIN = "1.101.0-x86_64-unknown-linux-gnu"
PREPARE = """export PATH="/cache/cargo/bin:$PATH"
if [[ ! -x /cache/cargo/bin/rustup ]]; then
  curl --proto "=https" --fail --location --retry 3 \
    https://static.rust-lang.org/rustup/archive/1.29.4/x86_64-unknown-linux-gnu/rustup-init -o /work/rustup-init
  echo "dd881cd289f588cae10e098b675fe77e2dc66cba7246a2ef2381f33a0f363c13  /work/rustup-init" | sha256sum -c -
  chmod 700 /work/rustup-init
  /work/rustup-init -y --no-modify-path --default-toolchain none
fi
rustup toolchain install "$RUSTUP_TOOLCHAIN" --profile minimal --component rustfmt --component clippy --no-self-update
cargo fetch --manifest-path rust/Cargo.toml --locked"""


def rust_builder(task, tag, inputs, resolve):
    with workspace(task, source=False) as work:
        root = work / "src/rust"
        (root / "src").mkdir(parents=True)
        (root / "src/main.rs").touch()
        ctx = private(work / "context")
        checks = []
        for name in ("Cargo.lock", "Cargo.toml"):
            shutil.copyfile(task.src / task.backend_dir / name, root / name)
            checks.append(f"{digest(root / name)}  rust/{name}\n")
        (ctx / "SHA256SUMS").write_text("".join(checks))
        cache = private(task.downloads / "rust")
        toolchain = cache / "rustup/toolchains" / TOOLCHAIN
        env = {"CARGO_HOME": "/cache/cargo", "RUSTUP_HOME": "/cache/rustup", "RUSTUP_TOOLCHAIN": "1.101.0"}
        mounts = [(cache, "/cache", True)]
        if not task.offline:
            run(
                task,
                work,
                PREPARE,
                label="install",
                mounts=mounts,
                network=True,
                env=env
                | {"CARGO_NET_OFFLINE": "false", "CARGO_NET_RETRY": "5", "CARGO_HTTP_MULTIPLEXING": "false"},
            )
        require(
            toolchain.is_dir() and toolchain.resolve() == toolchain,
            "Missing cached Rust 1.101.0. Prepare online first.",
        )
        run(
            task,
            work,
            'export PATH="/cache/rustup/toolchains/'
            + TOOLCHAIN
            + '/bin:$PATH"\n'
            + """cargo vendor --manifest-path rust/Cargo.toml --versioned-dirs --frozen -q /work/context/vendor
chmod -R a+rX /work/context/vendor""",
            env=env,
            mounts=mounts,
            label="vendor",
        )
        shutil.copytree(toolchain, ctx / "toolchain", symlinks=True)
        shutil.copyfile(task.src / "packaging/builder/rust.Dockerfile", ctx / "Dockerfile")
        (ctx / "config.toml").write_text(
            '[source.crates-io]\nreplace-with = "vendored-sources"\n[source.vendored-sources]\ndirectory = "/opt/rust-vendor"\n'
        )
        subprocess.run(["chmod", "-R", "a+rX", ctx], check=True)
        base = image(task)
        alias = "codex-rc-builder:base-" + base.split(":")[1]
        if not resolve(alias):
            subprocess.run(["docker", "tag", base, alias], check=True)
        require(resolve(alias) == base, "Base image moved")
        subprocess.run(
            [
                "docker",
                "build",
                "--network=none",
                "--platform=linux/amd64",
                "--pull=false",
                "--iidfile",
                work / "id",
                "--build-arg",
                "BASE=" + alias,
                "--build-arg",
                "BASE_ID=" + base,
                "--build-arg",
                "LOCK_ID=" + inputs,
                ctx,
            ],
            check=True,
        )
        identifier = (work / "id").read_text().strip()
        run(
            task,
            work,
            "sha256sum -c /opt/rc-locks\ncargo metadata --manifest-path rust/Cargo.toml --format-version 1 --frozen >/dev/null",
            builder=identifier,
            label="verify-vendor",
        )
        subprocess.run(["docker", "tag", identifier, tag], check=True)
        return identifier
