"""Package a read-only frozen frontend with a git-archived Rust service.

Writes only under --output, the private cargo cache and --target-dir.
A previously built --output is never replaced, even when compilation fails.
"""

from pathlib import Path
from hashlib import sha256, sha1
import argparse, json, os, shutil, subprocess
from extra import install


def check(ok, message):
    if not ok:
        raise ValueError(message)


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))


def revision(repo, wanted):
    found = git(repo, "rev-parse", "--verify", wanted + "^{commit}").decode().strip()
    check(found == wanted, "Use an exact commit hash")
    return found


def archive(repo, sha, work, *folders):
    subprocess.run(["tar", "-x", "-C", str(work)], input=git(repo, "archive", sha, *folders), check=True)


def blob(data):
    return sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def source_tree(repo, sha, home, folder):
    tracked = {}
    for entry in git(repo, "ls-tree", "-rz", sha, folder).split(b"\0"):
        if not entry:
            continue
        attrs, name = entry.split(b"\t", 1)
        path = home / name.decode()
        check(
            path.is_file()
            and not path.is_symlink()
            and blob(path.read_bytes()) == attrs.split()[-1].decode(),
            str(name) + " differs from commit",
        )
        tracked[name.decode()] = attrs.split()[-1].decode()
    check(tracked, "Missing tracked source")
    return tracked


def manifest(root):
    return {
        p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def static_files(records):
    result = {}
    raw = sha256()
    encoded = sha256()
    count = 0
    copies = {"br": 0, "gzip": 0}
    for name, digest in sorted(records.items()):
        if name.endswith((".br", ".gz")):
            continue
        if name not in {"index.html", "sw.js", "manifest.webmanifest"} and not name.startswith(
            ("assets/", "icons/")
        ):
            continue
        raw.update(name.encode() + b"\0" + bytes.fromhex(digest))
        count += 1
        for key, suffix in [("br", ".br"), ("gzip", ".gz")]:
            path = name + suffix
            if path in records:
                encoded.update(path.encode() + b"\0" + bytes.fromhex(records[path]))
                copies[key] += 1
    check(
        "index.html" in records and count > 2 and len(records) == sum(copies.values()) + count,
        "Unexpected private or unmatched resource",
    )
    result.update(
        publicFiles=count,
        manifestSha256=raw.hexdigest(),
        compressedFiles=copies,
        compressedSha256=encoded.hexdigest(),
    )
    return result


def verify(repo, source, home, group, frontend, rust, harness, dep):
    frontend_blobs = source_tree(repo, frontend, source, "frontend")
    rust_blobs = source_tree(repo, rust, home, "rust")
    for tracked in ("scripts", "backend", "tests"):
        source_tree(repo, harness, home, tracked)
    original = source / "frontend/dist"
    local = home / "frontend/dist"
    records = manifest(original)
    check(records == manifest(local), "Candidate static tree changed")
    binary = home / (group + "-rust")
    data = binary.read_bytes()
    inputs = {
        name for name in dep.read_text().splitlines()[0].split(":", 1)[1].split() if "/frontend/dist/" in name
    }
    check(
        inputs == {str((local / path).resolve()) for path in records},
        "Embedded dependency list differs from the static tree",
    )
    for key in records:
        check((local / key).read_bytes() in data, "Missing embedded resource " + key)
    proof = {
        "group": group,
        "frontend": frontend,
        "frontendBlobs": len(frontend_blobs),
        "rust": rust,
        "rustBlobs": len(rust_blobs),
        "harness": harness,
        "binary": sha256(data).hexdigest(),
        "index": records["index.html"],
        "embedded": len(records),
        **static_files(records),
    }
    path = home / "logs/provenance.json"
    path.write_text(json.dumps(proof, indent=2) + "\n")
    (home / "logs/assets.json").write_text(json.dumps(records, indent=2) + "\n")
    print(json.dumps(proof), flush=True)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    for key in ["repo", "source", "target-dir", "output"]:
        args.add_argument("--" + key, type=Path, required=True)
    for key in ["frontend", "rust", "harness"]:
        args.add_argument("--" + key, required=True)
    args.add_argument("--group", choices=["C", "D"], required=True)
    args.add_argument("--jobs", default=12, type=int)
    args.add_argument("--modules", type=Path, help="Installed Playwright harness from the matching lockfile")
    a = args.parse_args()
    repo, source, dest, cache = [t.resolve() for t in (a.repo, a.source, a.output, a.target_dir)]
    check("CARGO_HOME" in os.environ, "Set CARGO_HOME to a private offline dependency cache")
    check(cache != dest and dest not in (repo, source), "Separate source and work directories required")
    for version in [a.frontend, a.rust, a.harness]:
        revision(repo, version)
    source_tree(repo, a.frontend, source, "frontend")
    dest.mkdir(parents=True, exist_ok=False, mode=0o700)
    for folder in ["logs", "tmp"]:
        (dest / folder).mkdir()
    archive(repo, a.rust, dest, "rust")
    archive(
        repo,
        a.harness,
        dest,
        "backend",
        "scripts",
        "tests",
        "frontend/tests",
        "frontend/src",
        "frontend/package.json",
        "frontend/package-lock.json",
    )
    frontend = dest / "frontend"
    modules = (a.modules or repo / "frontend/node_modules").resolve()
    check(
        (frontend / "package-lock.json").read_bytes() == (modules.parent / "package-lock.json").read_bytes(),
        "Use the locked Playwright harness",
    )
    shutil.copytree(modules, frontend / "node_modules", symlinks=True)
    shutil.copytree(source / "frontend/dist", frontend / "dist")
    (dest / ".venv").symlink_to(repo / ".venv", target_is_directory=True)
    install(dest)
    (dest / "rust/src/main.rs").touch()
    with (dest / "logs/build.log").open("x") as stream:
        subprocess.run(
            [
                "cargo",
                "build",
                "--manifest-path",
                "rust/Cargo.toml",
                "--release",
                "--locked",
                "--offline",
                "--jobs",
                str(a.jobs),
            ],
            cwd=dest,
            env=dict(os.environ, CARGO_TARGET_DIR=str(cache), TMPDIR=str(dest / "tmp")),
            stdout=stream,
            stderr=subprocess.STDOUT,
            check=True,
        )
    shutil.copy2(cache / "release/codex-rc", dest / (a.group + "-rust"))
    verify(repo, source, dest, a.group, a.frontend, a.rust, a.harness, cache / "release/codex-rc.d")


if __name__ == "__main__":
    os.umask(0o077)
    main()
