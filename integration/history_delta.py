"""Audit the 0ccced6b FE13 harness change on read-only Git exports, without launching any Web or service."""

import argparse
from hashlib import sha1, sha256
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, require
from coverage_index import BOOK, domains, index, jsonlines
from feature_delta_sources import content, identity

# Read the 009 pins from their original Git object, never from a moving branch.
PINS = "ec2e8abbdf94bbf4391926866f3376c53db56d63"
FOLLOWUP = "0ccced6b9ea7f49d4e9d5ffa6eedbfce181e2d9b"
MAIN = "315a1e8b986f4692015035fe19a591ed0c86f46a"
TOOLS = "scripts/frontend_acceptance"
HISTORY = "docs/web-feature-inventory/tests"
CONTROLS = "frontend/tests/workspace/accessible-controls.mjs"
CHANGES = {
    "fe13_coverage_runs.py": "M",
    "fixtures.py": "M",
    "run_browser.py": "M",
    "test_fe13_accessibility.py": "A",
    "test_fe13_workspace_adapter.py": "A",
}
MOUNTS = {
    "proof-early-batch.test.mjs": (420, 445, 522),
    "proof-mid-editor.test.mjs": (165, 171, 250),
    "proof-mid-read-state.test.mjs": (5, 13, 118),
}
SOURCES = (
    TOOLS,
    *(web + "/" + path for web in ("frontend", "rust-frontend") for path in ("src", "tests", "package.json")),
)
DOCS = (BOOK, HISTORY, "docs/web-feature-inventory/tools/observe.mjs")


def revisions():
    commits = {}
    for label in ("001", "007", "009"):
        pins = json.loads(git(ROOT, "show", PINS + ":integration/batches/" + label + ".json"))
        require(pins["main"] == MAIN, "Different main baseline")
        commits[label] = pins[FE]
    commits["followup"] = FOLLOWUP
    require(git(ROOT, "rev-parse", FOLLOWUP + "^").decode().strip() == commits["009"], "Review 009 ancestry")
    rows = git(ROOT, "diff", "--no-renames", "--name-status", commits["009"], FOLLOWUP).decode().splitlines()
    require(
        sorted(rows) == sorted(f"{kind}\t{TOOLS}/{name}" for name, kind in CHANGES.items()),
        "Review changed paths",
    )
    for label, commit in commits.items():
        require(
            all(identity(commit, name) == identity(FOLLOWUP, name) for name in DOCS),
            "Different common tables",
        )
        require(identity(commit, BOOK) == identity(MAIN, BOOK), "Wrong main ledger")
        if label != "followup":
            for file, kind in CHANGES.items():
                if kind == "M":
                    name = TOOLS + "/" + file
                    require(identity(commit, name) == identity(commits["009"], name), "Different legacy tool")
    return commits


def links():
    """Mainline check references within the three direct mounts. Controls are file references only."""
    tests = git(ROOT, "ls-tree", "-r", "--name-only", FOLLOWUP, "--", HISTORY).decode().splitlines()
    hits = {}
    for path in tests:
        if not path.endswith(".mjs"):
            continue
        source = content(FOLLOWUP, path)
        for match in re.finditer(r"""window\.mount\(\s*['"](workspace/SessionWorkspace\.vue)['"]""", source):
            line = source.count("\n", 0, match.start(1)) + 1
            starts = [i for i, text in enumerate(source.splitlines(), 1) if text.startswith("test(")]
            start = max(i for i in starts if i < line)
            end = min([i - 1 for i in starts if i > line] + [len(source.splitlines())])
            require(path not in hits, "Repeated mount")
            hits[path] = start, line, end
    require(hits == {HISTORY + "/" + k: v for k, v in MOUNTS.items()}, "Review historical workspace mounts")
    ui = index(domains(MAIN, "interactions", "W"), "W")
    owners = index(jsonlines(MAIN, BOOK + "/mappings/interaction-feature.jsonl"), "W to F")
    require(ui.keys() == owners.keys() and len(ui) == 7158, "Wrong W index")
    direct, controls = {}, {}
    for key, row in ui.items():
        if "life" in row:
            continue
        for check in row["checks"]:
            name, _, nums = check.rpartition(":")
            if name == CONTROLS:
                target = controls
            elif name in hits:
                low, _, high = hits[name]
                lines = [int(n) for n in nums.split("-")]
                if lines[0] > high or lines[-1] < low:
                    continue
                target = direct
            else:
                continue
            target.setdefault(key, dict(features=owners[key]["features"], checks=[]))["checks"].append(check)
    require(len(direct) == 16 and len(controls) == 49, "Review referenced mainline checks")
    return dict(testBoundsAndMount=hits, workspaceReferences=direct, controlFileReferences=controls)


def archive(folder, commit, paths):
    """Verify the Git projection, including all imported modules, before mounting it read-only."""
    entries = git(ROOT, "ls-tree", "-rz", commit, "--", *paths)
    blobs = {}
    for entry in entries.rstrip(b"\0").split(b"\0"):
        attrs, name = entry.decode().split("\t")
        mode, kind, oid = attrs.split()
        require(mode in {"100644", "100755"} and kind == "blob", "Expected ordinary files")
        blobs[name] = oid
    folder.mkdir()
    data = git(ROOT, "archive", "--format=tar", commit, "--", *paths)
    with tarfile.open(mode="r:", fileobj=io.BytesIO(data)) as files:
        files.extractall(folder, filter="data")
    actual = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if not p.is_dir()}
    require(actual == blobs.keys(), "Incomplete Git archive")
    for name, oid in blobs.items():
        path = folder / name
        require(path.resolve() == path and path.is_file(), "Linked file in export")
        blob = path.read_bytes()
        require(sha1(f"blob {len(blob)}\0".encode() + blob).hexdigest() == oid, "Different archive contents")


def isolated(folder, toolkit, labels):
    script = Path(__file__).with_name("history_delta_probe.py").resolve()
    cmd = ["bwrap", "--die-with-parent", "--new-session", "--unshare-net", "--unshare-pid"]
    for path in ("/usr", "/lib", "/lib64"):
        cmd.extend(["--ro-bind", path, path])
    for label in labels:
        root = f"/sources/{label}"
        cmd.extend(["--ro-bind", folder / label, root, "--ro-bind", folder / "common/docs", root + "/docs"])
    cmd.extend(
        [
            "--ro-bind",
            script,
            "/probe.py",
            "--tmpfs",
            "/tmp",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--chdir",
            "/sources/" + toolkit,
            "--",
            "/usr/bin/python3",
            "-EsB",
            "-W",
            "error",
            "/probe.py",
            *labels,
        ]
    )
    return json.loads(
        subprocess.check_output(
            cmd,
            stdin=subprocess.DEVNULL,
            env=dict(PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME="/tmp", TMPDIR="/tmp"),
        )
    )


def load_receipts(label, commit, driver):
    """Read only published comparisons made with B's common driver, including failed retests."""
    base = f"{PINS}:docs/acceptance/{label}/"
    raw = git(ROOT, "show", base + "load.json")
    data = json.loads(raw)
    matrix = json.loads(git(ROOT, "show", base + "matrix.json"))
    require(
        data["batch"] == matrix["batch"]
        and data["harness"] == commit == matrix["branches"][FE]["commit"]
        and data["web"] == {g: matrix["groups"][g]["frontendSha256"] for g in "AB"},
        "Different fixed Web driver or build",
    )
    result = dict(batch=data["batch"], sha256=sha256(raw).hexdigest(), commonDriver=driver)
    failed = "A-accessible-chromium"
    for lane in ("first", "retest"):
        seen = result[lane] = {}
        for name, item in data[lane].items():
            if "-accessible-" not in name:
                continue
            report = item["result"]
            require(
                item["fixture"] == driver
                and item["exit"] == int(name == failed)
                and report.get("failure") == ("zoom-save-focus" if name == failed else None)
                and report["surveys"] == 13 - item["exit"]
                and report["violations"] == 0,
                "Review common-driver observations",
            )
            seen[name] = dict(exit=item["exit"], **report)
        expected = {g + "-accessible-" + e for g in "AB" for e in ("chromium", "firefox", "webkit")}
        require(set(seen) == (expected if lane == "first" else {failed}), "Missing common-driver trials")
    return result


def audit(folder, commits):
    archive(folder / "common", FOLLOWUP, DOCS)
    for label, commit in commits.items():
        root = folder / label
        archive(root, commit, SOURCES)
        # fixture_ports() and archived_cases() use presence only. This synthetic marker
        # is never a FE13 checkout, build or run manifest.
        (root / "docs").mkdir()
        (root / "fe13-source.json").touch()
    old = {
        label: isolated(folder, label, [label])["projections"][label]
        for label in commits
        if label != "followup"
    }
    results = isolated(folder, "followup", list(commits))
    projections = results["projections"]
    for label, groups in old.items():
        for group, before in groups.items():
            after = projections[label][group]
            require(before["engines"] == after["engines"], "Historical fixture reconstruction changed")
            after["legacyParser"] = {
                k: v for k, v in before["syntheticParser"].items() if k.startswith("accepts")
            }
    for label, groups in projections.items():
        for group, data in groups.items():
            web = "frontend" if group == "A" else "rust-frontend"
            source = folder / label / web / "src"
            adapter = source / "adapters/v2/workspace.ts"
            mount = source / "workspace/SessionWorkspace.vue"
            binds = "source.readInteractionPreview.bind(source)" in mount.read_text()
            exposes = (
                adapter.is_file() and "readInteractionPreview = readInteractionPreview" in adapter.read_text()
            )
            require(exposes == binds == (group == "B" and label != "001"), "Unexpected adapter API")
            data.update(webTree=identity(commits[label], web), setupBindsPreview=binds)
            require(
                data["syntheticParser"] == projections["009"][group]["syntheticParser"], "Different JS driver"
            )
            for engine, observed in data["engines"].items():
                require(observed["preview"] == (group == "B" and label == "followup"), "Unexpected preview")
                if label == "followup":
                    earlier = projections["009"][group]["engines"][engine]
                    diff = {k for k in observed if earlier[k] != observed[k]}
                    require(
                        diff == ({"harness", "preview"} if group == "B" else set()), "Review fixture delta"
                    )
    results.update(
        evidenceCommit=PINS,
        publishedCommonDriver={
            label: load_receipts(label, commits[label], projections[label]["B"]["syntheticParser"]["driver"])
            for label in ("001", "007")
        },
        reconstructedIdentically=list(old),
        commits=commits,
        main=MAIN,
        changedFiles={f"{TOOLS}/{file}": kind for file, kind in CHANGES.items()},
        fixtureSha256={
            k: sha256((folder / k / TOOLS / "fixtures.py").read_bytes()).hexdigest() for k in commits
        },
        sourceOnlyReconstruction=True,
        browserRun=False,
        realLogAudit=False,
        **links(),
    )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    require(
        __debug__ and os.geteuid() and not args.output.exists(), "Use an unprivileged process and new file"
    )
    os.umask(0o077)
    commits = revisions()
    with TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        require(not folder.is_relative_to(ROOT), "Keep private exports outside the repository")
        result = audit(folder, commits)
    with args.output.open("x") as out:
        out.write(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print("3 unit tests, 18 legacy reconstructions, 6 source comparisons. No runtime verdict.")


if __name__ == "__main__":
    main()
