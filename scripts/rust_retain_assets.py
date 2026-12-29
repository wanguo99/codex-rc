"""F24-099. Stage one verified predecessor in the disposable offline Rust update job.

After both npm builds, from /work/src:
python -IB scripts/rust_retain_assets.py --previous-commit "$PREVIOUS_COMMIT" --commit "$CODEX_RC_RUST_COMMIT"
Keep /work/t/asset-budgets.json from the original clean build for retries and --verify.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rust_build_source import validate
from rust_candidate_assets import FINGERPRINT, provenance
from rust_linux_candidate import (
    COMMIT,
    ROOT,
    Rejected,
    clean_index,
    directory,
    document,
    offline,
    read,
    require,
    retained,
    sha,
    web_digest,
    workbench,
)

MANIFEST = "portable-release.json"
INDEX = "index.html"
PREPARE = ROOT / "frontend/scripts/prepare-portable-release.mjs"
AUDIT = ROOT / "scripts/rust_candidate_assets.mjs"

# Reuse the stock size threshold and bounded decoders. In particular a Brotli
# stream with trailing data can decode correctly but must not be published.
ENCODINGS = """
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
const { audit, current, older } = JSON.parse(readFileSync(0, 'utf8'))
const { checkCompression } = await import(pathToFileURL(audit))
const currentFiles = new Map(current.map(name => [name, readFileSync(join('next/dist', name))]))
const encoded = checkCompression(currentFiles)
const skipped = []
for (const file of older) {
  const name = file.slice(0, -3)
  const pair = new Map([name, file].map(path => [path, readFileSync(join('previous', path))]))
  try {
    checkCompression(pair, new Set([name]))
  } catch {
    skipped.push(file)
  }
}
console.log(JSON.stringify({ encoded, skipped }))
"""


def hashes(files):
    return {name: sha(body) for name, body in files.items()}


def predecessor(work, previous_commit, previous):
    raw = read(work / "previous/package-info.json", 65536)
    require(raw == read(work / "observed.json", 65536), "Previous executable report changed")
    info = document(raw)
    validate(info, previous_commit, info["buildProfile"])
    require(
        {"frontendSha256", "frontendFiles"} <= info.keys(),
        "Previous package has no verifiable Web digest",
    )
    require(
        info.get("commit", previous_commit) == previous_commit
        and info["coreSessionsOnly"] is True
        and type(info["frontendFiles"]) is int
        and info["frontendFiles"] == len(previous)
        and info["frontendSha256"] == web_digest(hashes(previous)),
        "Rebuilt workbench differs from the previous package",
    )
    if "webVersion" in info:
        manifest = document(read(work / "previous/frontend/package.json"))
        require(manifest["version"] == info["webVersion"], "Previous Web version mismatch")
    origins, _ = retained(previous, previous_commit)
    # rust_candidate_inventory.inspect audits exactly current and previous sources.
    # A verified shared-only stamp is harmless. A third source has no license audit.
    require("retained" not in origins.values(), "Previous build contains inherited assets")
    require(any(FINGERPRINT.fullmatch(name) for name in previous), "Missing previous immutable assets")
    return raw


def clean_files(files, commit, receipt, *, inherited=False):
    history = None
    if inherited and MANIFEST in files:
        from rust_retained_history import generations

        history = [list(g) for g in generations(files, commit)]
    origins, manifest = retained(files, commit, history=history)
    clean = dict(files)
    if manifest is not None:
        del clean[MANIFEST]
        clean[INDEX] = clean_index(clean[INDEX], commit)
        for name, group in origins.items():
            if group == "retained":
                for suffix in ("", ".gz", ".br"):
                    clean.pop(name + suffix, None)
    require(hashes(clean) == receipt["files"], "Clean build receipt mismatch")
    require(any(FINGERPRINT.fullmatch(name) for name in clean), "Missing current immutable assets")
    return clean


def write_files(root, files):
    for name, body in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with path.open("xb") as stream:
            stream.write(body)


def node(root, args, payload=None):
    env = {name: str(root) for name in ("HOME", "TMPDIR", "TEMP", "TMP", "XDG_CACHE_HOME")}
    env["PATH"] = os.environ["PATH"]
    result = subprocess.run(
        ["node", *args],
        cwd=root,
        input=json.dumps(payload).encode() if payload is not None else b"",
        env=env,
        umask=0o077,
        capture_output=True,
        timeout=60,
    )
    require(result.returncode == 0, "Workbench compression or portable retention check failed")
    return document(result.stdout)


def prepare(root, previous, clean, previous_commit, commit, receipt, *, inherited=False):
    # Node writes .static-asset-retention.json next to its dist. Neither the
    # private helper file nor the previous service worker belongs in the build.
    prior = {INDEX: previous[INDEX]}
    if inherited:
        prior[MANIFEST] = previous[MANIFEST]
    for name, body in previous.items():
        if not FINGERPRINT.fullmatch(name):
            continue
        if name in clean:
            require(body == clean[name], "Immutable asset content differs")
        prior[name] = body
        if name.endswith((".js", ".css")) and name not in clean:
            for suffix in (".gz", ".br"):
                if name + suffix in previous:
                    prior[name + suffix] = previous[name + suffix]
    old = root / "previous"
    target = root / "next/dist"
    write_files(old, prior)
    write_files(target, clean)
    variants = [name for name in prior if name.endswith((".gz", ".br"))]
    checked = node(
        root,
        ["--input-type=module", "-e", ENCODINGS],
        {"audit": str(AUDIT), "current": list(clean), "older": variants},
    )
    require(
        type(receipt["encoded"]) is int and checked["encoded"] == receipt["encoded"],
        "Unexpected clean encoding count",
    )
    require(not inherited or not checked["skipped"], "Corrupt signed historical encoding")
    for name in checked["skipped"]:
        require(name in variants, "Unknown previous encoding")
        (old / name).unlink()
        del prior[name]
    if clean == previous:
        # No needless marker or extra generation for a backend-only release.
        return clean, 0
    summary = node(root, [PREPARE, old, target, previous_commit, commit])
    staged = workbench(target)
    if inherited:
        from rust_retained_history import verify_staged

        plan = verify_staged(previous, clean, staged, previous_commit, commit)
        require(
            summary == {"previousCommit": previous_commit, "commit": commit, "retained": len(plan.retained)},
            "Unexpected portable history summary",
        )
        return staged, 0
    require(clean_files(staged, commit, receipt) == clean, "Unexpected current workbench change")
    additions = prior.keys() - clean.keys()
    require(
        summary["previousCommit"] == previous_commit
        and summary["commit"] == commit
        and summary["retained"] == sum(bool(FINGERPRINT.fullmatch(name)) for name in additions)
        and staged.keys() - clean.keys() == additions | {MANIFEST}
        and all(staged.get(name) == body for name, body in prior.items() if name != INDEX),
        "Staged workbench differs from verified assets",
    )
    return staged, len(checked["skipped"])


def publish(dist, clean, staged):
    # Create only new files with no-replace links. The final atomic index switch
    # happens after every other write. Roll back only our own links on failure.
    additions = staged.keys() - clean.keys()
    require(MANIFEST in additions, "Missing portable release manifest")
    with tempfile.TemporaryDirectory(dir=dist, prefix=".retain-") as tmp:
        base = Path(tmp)
        write_files(base, {name: staged[name] for name in additions | {INDEX}})
        created = []
        try:
            for name in [*sorted(additions - {MANIFEST}), MANIFEST]:
                destination = dist / name
                directory(destination.parent)
                os.link(base / name, destination)
                created.append(name)
            require(read(dist / INDEX) == clean[INDEX], "Current index changed during staging")
            os.replace(base / INDEX, dist / INDEX)
        except BaseException:
            for name in reversed(created):
                path = dist / name
                if os.path.lexists(path) and os.path.samestat(path.lstat(), (base / name).lstat()):
                    path.unlink()
            raise


def retain(work, previous_commit, commit, *, verify=False, web_receipt=None, history_sha=None):
    scratch = offline()
    work = directory(work)
    require(work == Path("/work") or work.is_relative_to(scratch), "Expected private build job")
    require(
        COMMIT.fullmatch(commit) and COMMIT.fullmatch(previous_commit) and previous_commit != commit,
        "Expected distinct full source commits",
    )
    dist = directory(work / "src/frontend/dist")
    old = directory(work / "previous/frontend/dist")
    require(
        not dist.samefile(old) and not directory(dist / "assets").samefile(directory(old / "assets")),
        "Aliased workbenches",
    )
    require(not os.path.lexists(dist.parent / ".static-asset-retention.json"), "Stale retention state")
    rebuilt = workbench(old)
    inherited = history_sha is not None

    def check_previous():
        if inherited:
            from rust_previous_export import load_previous

            require(web_receipt is None, "Cannot combine source and signed predecessors")
            return load_previous(work, previous_commit, history_sha)
        if web_receipt is None:
            return predecessor(work, previous_commit, rebuilt)
        # This path supplies only a frontend baseline. It cannot replace
        # the independently pinned old executable in an update job.
        from rust_baseline_source import check_handoff

        require(
            not any(
                os.path.lexists(work / item)
                for item in ("previous/package-info.json", "previous/codex-rc", "observed.json")
            ),
            "Mixed Web baseline and executable predecessor",
        )
        return check_handoff(work / "previous", web_receipt, commit, previous_commit, rebuilt)

    package = check_previous()
    previous = package.files if inherited else rebuilt
    original = read(work / "t/asset-budgets.json")
    receipt = document(original)
    before = workbench(dist)
    clean = clean_files(before, commit, receipt, inherited=inherited)
    with tempfile.TemporaryDirectory(dir=scratch, prefix="retain-") as tmp:
        inputs = (Path(tmp), previous, clean, previous_commit, commit, receipt)
        staged, skipped = prepare(*inputs, inherited=True) if inherited else prepare(*inputs)
    staged_hashes = hashes(staged)
    if inherited:
        from rust_retained_history import plan_history

        recorded = plan_history(previous, clean, previous_commit, commit).origins
    else:
        origins, manifest = retained(staged, commit)
        recorded = provenance(staged_hashes, manifest, commit, hashes(previous), previous_commit)
        require(manifest is None or recorded == origins, "Inconsistent previous asset provenance")
    if web_receipt is None and not inherited:
        unchanged = (
            read(work / "previous/package-info.json", 65536) == package
            and read(work / "observed.json", 65536) == package
        )
    else:
        unchanged = check_previous() == package
    require(
        unchanged
        and read(work / "t/asset-budgets.json") == original
        and workbench(old) == rebuilt
        and workbench(dist) == before,
        "Input changed during retention",
    )
    if verify or MANIFEST in before:
        require(before == staged, "Missing or stale staged release")
    elif before != staged:
        publish(dist, clean, staged)
        require(workbench(dist) == staged, "Published workbench changed")
    return {
        "commit": commit,
        "previousCommit": previous_commit,
        "frontendSha256": web_digest(staged_hashes),
        "frontendFiles": len(staged),
        "retained": sum(group == "retained" for group in recorded.values()),
        "shared": sum(group == "shared" for group in recorded.values()),
        "skippedEncodings": skipped,
        "changed": before != staged,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--previous-commit", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument(
        "--verify", action="store_true", help="Require the exact staged result without publishing"
    )
    parser.add_argument("--web-receipt", help="Independently measured Web source receipt for package only")
    parser.add_argument("--history-sha256")
    args = parser.parse_args()
    try:
        require(ROOT == Path("/work/src") and Path.cwd() == ROOT, "Expected the builder source export")
        mode = "package" if args.web_receipt is not None else "update"
        for key, expected in (
            ("MODE", mode),
            ("CODEX_RC_BUILD_PROFILE", mode),
            ("PREVIOUS_COMMIT", args.previous_commit),
            ("CODEX_RC_RUST_COMMIT", args.commit),
            ("CODEX_RC_WEB_COMMIT", args.commit),
        ):
            require(os.environ.get(key, expected) == expected, "Update job identity mismatch")
        report = retain(
            Path("/work"),
            args.previous_commit,
            args.commit,
            verify=args.verify,
            web_receipt=args.web_receipt,
            history_sha=args.history_sha256,
        )
    except Rejected as exc:
        parser.exit(1, f"Rust retention rejected. {exc}\n")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Rust retention rejected ({type(exc).__name__}).\n")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
