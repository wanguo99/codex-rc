"""Freeze one working tree per invocation, without touching its index or branch."""

from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import uuid

from .common import Task, digest, fresh, git, key, main, private, read, require, write

DEVTOOL_VERSION = "0.35.14"
INPUTS = {
    "backend",
    "frontend",
    "rust-backend",
    "rust",
    "rust-frontend",
    "tests",
    "scripts",
    "packaging",
    "configs",
    "docs",
    "examples",
    "integration",
    ".github",
}
SKIP = {
    ".git",
    ".local",
    ".cache",
    ".venv",
    ".vite",
    ".npm",
    ".cargo",
    ".ssh",
    ".pytest_cache",
    "__pycache__",
    "node_modules",
    "dist",
    "target",
    "output",
    ".static-asset-retention.json",
}
PRIVATE = re.compile(
    r"(^\.env($|\.)|^id_(rsa|ed25519)|^\.npmrc$|\.(pem|key|p12|pfx|sqlite3?|db)(-.*)?$)", re.I
)
BASE = re.compile("[0-9a-f]{40}")


def revision(root):
    commit = git(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    require(BASE.fullmatch(commit), "Missing Git HEAD")
    return commit


def entries(root):
    require(not git(root, "ls-files", "-u"), "Resolve index conflicts before building")
    tracked = set(git(root, "ls-files", "--cached", "-z").split(b"\0")[:-1])
    others = git(root, "ls-files", "-o", "--exclude-standard", "-z").split(b"\0")[:-1]
    for raw in sorted(tracked.union(others)):
        p = Path(os.fsdecode(raw))
        if (
            raw not in tracked
            and p.parts[0] not in INPUTS
            and p.as_posix() not in {"versions.json", "devtool", "devtool.sha256"}
        ):
            continue
        if set(p.parts) & SKIP or any(PRIVATE.search(part) for part in p.parts):
            require(raw not in tracked, f"Private or generated path in the index: {p}")
            continue
        source = root / p
        require(source.resolve() == source, f"Refusing linked input: {p}")
        if not source.exists():
            continue
        info = source.stat()
        require(stat.S_ISREG(info.st_mode), f"Not a regular source file: {p}")
        yield p, (info.st_ino, info.st_size, info.st_mode, info.st_mtime_ns, info.st_ctime_ns)


def freeze(root, src, commit):
    """Give build tools Git objects for historical checks, never publisher config or credentials."""
    before = dict(entries(root))
    git(root, "init", "-q", "--template=", str(src))
    git(src, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", str(root), commit)
    git(src, "update-ref", "--no-deref", "HEAD", commit)
    git(src, "read-tree", commit)
    files = {}
    for path, info in before.items():
        out = src / path
        out.parent.mkdir(parents=True, exist_ok=True)
        with (root / path).open("rb") as source, out.open("xb") as dest:
            require(os.fstat(source.fileno()).st_ino == info[0], "Source replaced during snapshot")
            shutil.copyfileobj(source, dest)
        executable = bool(info[2] & stat.S_IXUSR)
        out.chmod(0o755 if executable else 0o644)
        files[path.as_posix()] = [digest(out), executable]
    require(
        before == dict(entries(root)) and revision(root) == commit, "Source changed during snapshot. Retry."
    )
    # The synthetic index represents HEAD, while src contains the actual bytes, including deletions.
    dirty = bool(git(root, "status", "--porcelain", "-z", "--untracked-files=all"))
    dirty |= bool(git(src, "status", "--porcelain", "-z", "--untracked-files=all"))
    dirty |= bool(git(root, "diff", "--cached", "--name-only", "-z", commit))
    return files, dirty


def verify_frozen(src, commit, expected):
    """Check the entire tree copied by workspace(), including new ignored paths."""

    def fail(error):
        raise error

    files = {}
    # The synthetic repository holds history, not source. Check its identity and
    # reject links there too: shutil.copytree would otherwise follow them.
    for folder, directories, names, parent in os.fwalk(src, onerror=fail):
        relative = Path(folder).relative_to(src)
        metadata = relative.parts[:1] == (".git",)
        if not relative.parts:
            require(".git" in directories, "Missing frozen repository")
        if relative.parts == (".git",):
            require("HEAD" in names, "Missing frozen HEAD")
        require(metadata or directories or names, f"Unexpected empty frozen directory: {relative}")
        for name in directories:
            mode = os.stat(name, dir_fd=parent, follow_symlinks=False).st_mode
            require(stat.S_ISDIR(mode), f"Linked frozen directory: {relative / name}")
        for name in names:
            info = os.stat(name, dir_fd=parent, follow_symlinks=False)
            require(stat.S_ISREG(info.st_mode), f"Non-regular frozen file: {relative / name}")
            if metadata:
                continue
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            with os.fdopen(fd, "rb") as source:
                require(os.path.samestat(info, os.fstat(fd)), "Source replaced during verification")
                checksum = hashlib.file_digest(source, "sha256").hexdigest()
            files[(relative / name).as_posix()] = [checksum, bool(info.st_mode & stat.S_IXUSR)]
    require(key(files) == expected, "Frozen source snapshot mismatch")
    require(revision(src) == commit, "Frozen HEAD mismatch")


def sources(root, src, commit, selected, files):
    versions = src / "versions.json"
    records = read(versions)["sources"] if versions.exists() else {}
    result = {}
    for name in selected:
        group = {p[len(name) + 1 :]: v for p, v in files.items() if p.startswith(name + "/")}
        require(group, f"Missing selected source: {name}")
        entry = {"commit": commit, "path": name, "digest": key(group)}
        if versions.exists():
            # A pinned trial may have different upstream revisions for each implementation.
            item = records[name]
            sha, folder = item["commit"], item["path"]
            require(
                BASE.fullmatch(sha)
                and folder
                in {
                    name,
                    "frontend" if name == "rust-frontend" else "rust" if name == "rust-backend" else name,
                },
                f"Invalid source mapping: {name}",
            )
            tree = git(root, "rev-parse", "--verify", f"{sha}:{folder}").decode().strip()
            require(
                tree == item["tree"]
                and git(root, "rev-parse", "--verify", sha + "^{tree}").decode().strip() == item["rootTree"],
                f"Source tree mismatch: {name}",
            )
            actual = {}
            for rel, (_, executable) in group.items():
                data = (src / name / rel).read_bytes()
                oid = hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
                actual[rel] = ("100755" if executable else "100644", oid)
            expected = {}
            for row in git(root, "ls-tree", "-rz", tree).split(b"\0")[:-1]:
                fields, path = row.split(b"\t", 1)
                mode, kind, oid = fields.decode().split()
                require(kind == "blob", "Invalid pinned source member")
                expected[os.fsdecode(path)] = (mode, oid)
            require(actual == expected, f"Changed pinned sources: {name}")
            entry.update(commit=sha, path=folder, tree=tree)
        result[name] = entry
    return result


def capture():
    task = Task()
    require(task.name == "check" and task.root == Path.cwd(), "Invalid check task")
    fresh(task.check)
    commit = revision(task.root)
    files, dirty = freeze(task.root, task.src, commit)
    if task.rust:
        require(
            not ((task.src / "rust").exists() and (task.src / "rust-backend").exists()),
            "Ambiguous Rust sources: keep only the configured backend directory",
        )
        require(
            task.backend_dir != "rust" or not (task.src / "versions.json").exists(),
            "Pinned trials require the rust-backend directory",
        )
    selected = sources(task.root, task.src, commit, [task.frontend, task.backend_dir], files)
    if task.backend_dir != task.backend:
        selected[task.backend] = selected.pop(task.backend_dir)
    # The selected implementations may have independent history. Make exactly
    # their committed ancestry available to offline contract and update checks.
    history = sorted({v["commit"] for v in selected.values()} - {commit})
    if history:
        git(task.src, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", str(task.root), *history)
    locks = [
        "requirements.lock",
        "requirements-package-probe.txt",
        "requirements-dev.txt",
        "requirements-test.txt",
        task.frontend + "/package.json",
        task.frontend + "/package-lock.json",
    ]
    lock_digests = {p: files[p][0] for p in locks}
    if task.rust:
        for name in ("Cargo.toml", "Cargo.lock"):
            lock_digests[f"{task.backend}/{name}"] = files[f"{task.backend_dir}/{name}"][0]
    tool = digest(task.src / "devtool")
    require(
        (task.src / "devtool.sha256").read_text().split() == [tool, "devtool"], "Devtool checksum mismatch"
    )
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    record = dict(
        profile=task.profile,
        backendDirectory=task.backend_dir,
        run=stamp + "-" + uuid.uuid4().hex,
        commit=commit,
        dirty=dirty,
        snapshot=key(files),
        sources=selected,
        locks=lock_digests,
        contracts={p: files["docs/" + p][0] for p in ["api-v2.json", "events-v2.json"]},
        devtool={"version": DEVTOOL_VERSION, "sha256": tool},
    )
    write(task.check / "inputs.json", record)
    reports = private(task.root / ".local/acceptance" / record["run"] / task.profile)
    write(reports / "inputs.json", record)
    print(task.profile, commit, "dirty" if dirty else "clean", record["run"])


if __name__ == "__main__":
    main(capture)
