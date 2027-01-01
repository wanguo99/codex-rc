"""Verify 018 Devtool receipts, including copied offline attempts and distinct online retries."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from batch import INT, ROOT, read_pins, require
from candidate_controls import bound
import engineering
from evidence import context
from scripts.build.common import digest, key
from verify_matrix import checked, expect

BASE = ROOT / "docs/acceptance/018"
PINS = ROOT / "integration/batches/018.json"
MATRIX = "91f3e0041b5e95a0bccb84555ca75e0b1f699de111170e509d70c5d7568d1560"
RUN = re.compile(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{32}")
COMMON = "check test-framework builder frontend builder-backend test-contract backend test-integration test-frontend".split()
OFFLINE = "Live audit required. Allow audit network access with RC_ONLINE_AUDIT=1."
ENGINEERING = "db04fe02adfec1eca970a57c20df74ec545e1add58e2125c03f8db46bfdb26d0"
# Fixed 018 scripts/build/web-tests.sh order. The two pinned package.json files
# run the same seven final Chromium scripts after their distinct TAP suites.
LEGACY = {"operations": 66, "workspace-domains": 429}
MODERN = {
    "operations": 118,
    "conversation": 60,
    "tasks": 70,
    "task-review": 28,
    "usage": 25,
    "delta": 16,
    "review": 34,
    "fe13": 430,
    "workspace-domains": 698,
}
BROWSER = [
    "PASS shared login, explicit replacement, logout and startup chromium",
    "PASS light/dark login, responsive account links, capabilities, 25 semantic color pairs and reference palette: chromium",
    "PASS public issue links, local-only diagnostics, scoped update controls and narrow layout: chromium",
    "PASS weak-network logout, reload, same-device retry and identity replacement: chromium",
    *(
        f"PASS workspace phase: {phase} (chromium)"
        for phase in (
            "session-list shell catalog-chat preferences-commands interactions-settings "
            "lifecycle recovery-markers account-devices registration"
        ).split()
    ),
    "PASS shared reader (chromium)",
    "PASS Windows target workspace and scoped in-tab draft recovery (chromium)",
    "PASS touch landscape, rotation, draft, navigation, reload and tablet layout: chromium",
    "PASS keyboard-height attachment preview, text and send visibility: chromium",
    "PASS mobile send hint, direct newline insertion and Enter submission: chromium",
]


def children(folder):
    require(folder == folder.resolve() and folder.is_dir(), "Expected unlinked directory")
    return {f.name for f in folder.iterdir()}


def fingerprint(folder):
    """Include empty directories and every byte. Do not follow links or admit special files."""
    children(folder)
    files = {}
    for item in sorted(folder.rglob("*")):
        require(
            not item.is_symlink()
            and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", item.name)
            and (item.is_file() or item.is_dir()),
            "Invalid archive entry",
        )
        files[item.relative_to(folder).as_posix()] = None if item.is_dir() else digest(item)
    require(files, "Missing archive records")
    return files


def isolate(folder, destination, previous, current, profile):
    """The new output must belong to the sole unseen run. Never choose by timestamp."""
    names = children(folder)
    require(all(RUN.fullmatch(name) for name in names), "Unknown acceptance entry")
    require(names - previous.keys() == {current}, "Missing or extra attempt")
    inherited = {}
    for name in sorted(names - {current}):
        files = fingerprint(folder / name)
        require(files == previous[name], "Changed inherited evidence")
        inherited[name] = key(files)
    src = folder / current
    require(children(src) == {profile}, "Wrong or repeated profile")
    files = fingerprint(src)
    copy = destination / ".local/acceptance" / current
    shutil.copytree(src, copy, symlinks=True)
    require(fingerprint(copy) == files == fingerprint(src), "Unstable archive")
    return files, inherited


def published_attempt(group):
    """018 C/D stopped before completion. Retain the entire published attempt, including its failure."""
    path = BASE / "engineering.json"
    require(path == path.resolve() and path.is_file(), "Missing 018 archive")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == ENGINEERING, "Changed 018 archive")
    (row,) = json.loads(raw)["groups"][group]
    expect(row["suites"]["backend"], status="incomplete", exit=2)
    return expect(row, group=group, kind="initial", exit=2)


def audit_stop(archive, stamp, group, batch):
    """Only the pre-browser npm audit stop is supported here. No downstream success is inferred."""
    require(group in "AB" and batch == checked(BASE / "matrix.json")["batch"], "Unexpected frontend")
    folder = archive / "test-frontend"
    data = checked(archive / "test-frontend.json")
    online = data["status"] == "failed"
    expect(
        data,
        **stamp,
        task="test-frontend",
        status="failed" if online else "incomplete",
        error="CalledProcessError" if online else "IncompleteAudit",
        exitCode=1 if online else 2,
    )
    require(children(folder) == ({"audit.json"} if online else set()), "Unexpected frontend output")
    require(
        not any(p.name.startswith("test-backend") for p in archive.iterdir()), "Backend after npm audit stop"
    )
    result = dict(
        status=data["status"],
        exit=data["exitCode"],
        seconds=data["seconds"],
        reports={},
        notRun=["browser", "frontend-tests", "backend"],
    )
    if online:
        require(group == "B", "Unreviewed online rejection")
        result["audit"] = engineering.scanner(folder / "audit.json", "npm", "failed")
        result["reports"]["audit.json"] = digest(folder / "audit.json")
    return result


def compact_python(report):
    modules = report["modules"]
    require(
        all(type(r["tests"]) is int and type(r["skipped"]) is int for r in modules.values()),
        "Invalid Python totals",
    )
    return dict(
        tests=report["tests"], skipped=report["skipped"], modules=len(modules), moduleDigest=key(modules)
    )


def check_web(folder, info, group, package, log):
    """Require each complete archived report once, in the matching Devtool task."""
    expected = LEGACY if group in "AC" else MODERN
    require(info["tap"].keys() == expected.keys(), "Unexpected frontend suite set")
    start = log.index("======== build-test-frontend ========\n")
    end = log.index("======== build-test-backend ========\n")
    for suite, size in expected.items():
        body = (folder / (suite + ".tap")).read_text()
        tally = info["tap"][suite]
        cases = re.findall(r"^ok (\d+) - (.+)$", body, re.M)
        require(
            tally["pass"] == tally["tests"] == size
            and [int(i) for i, _ in cases] == list(range(1, size + 1))
            and len({name for _, name in cases}) == size
            and not re.search(r"^ok .* # (?:SKIP|TODO)\b", body, re.M | re.I)
            and re.findall(r"^1\.\.(\d+)$", body, re.M) == [str(size)],
            "Missing, skipped or duplicate TAP cases",
        )
        require(log.count(body) == 1 and body in log[start:end], "Missing or misplaced TAP output")
        start = log.index(body, start) + len(body)
    browser = (folder / "browser.log").read_text()
    lines = [line for line in browser.splitlines() if line]
    require(
        lines
        == [
            f"> {package['name']}@{package['version']} test:browser",
            "> " + package["scripts"]["test:browser"],
            *BROWSER,
        ]
        and log.count(browser) == 1
        and browser in log[start:end],
        "Incomplete or misplaced browser output",
    )
    info.update(browserChecks=len(BROWSER), browserDigest=key(lines[2:]))


def check_reports(folder, result, versions, original, log):
    group = result["group"]
    suites = result["suites"]
    archive = folder / ".local/acceptance" / result["run"] / result["profile"]
    inputs = checked(archive / "inputs.json")
    stamp = {n: inputs[n] for n in ("commit", "run", "profile", "snapshot", "dirty")}
    expect(
        inputs,
        run=result["run"],
        profile=result["profile"],
        dirty=True,
        snapshot=result["snapshot"],
        commit=versions["framework"]["commit"],
    )
    for task, image in (("builder", "baseImage"), ("builder-backend", "image")):
        expect(
            checked(archive / (task + ".json")), **stamp, task=task, status="verified", image=result[image]
        )
    contracts = checked(archive / "test-contract/contracts.json")
    expect(contracts, **{"docs/" + k: v for k, v in versions["contracts"].items()})
    require(
        set(contracts) == {"docs/api-v2.json", "docs/events-v2.json", "frontend/src/generated-api-v2.ts"}
        and contracts["frontend/src/generated-api-v2.ts"]
        == digest(original / "frontend/src/generated-api-v2.ts"),
        "Unexpected contract results",
    )
    expected = {"inputs.json", "builder.json", "builder-backend.json", "frontend.json", "backend.json"}
    for name, info in suites.items():
        if info["status"] == "not-run":
            continue
        task = "test-" + name
        expected.add(task + ".json")
        if name != "framework":
            expected.add(task)
        if "python" in info:
            info["python"] = compact_python(info["python"])
        if name == "framework":
            continue
        require(children(archive / task) == set(info["reports"]), "Missing or extra reports")
        if info["status"] != "verified":
            continue
        expect(checked(archive / (task + ".json")), image=result["baseImage"])
        if name == "frontend":
            frontend = "frontend" if group in "AC" else "rust-frontend"
            check_web(archive / task, info, group, checked(original / frontend / "package.json"), log)
            require(
                set(info["reports"]) == {s + ".tap" for s in info["tap"]} | {"browser.log", "audit.json"},
                "Unknown Web reports",
            )
            info["audit"] = engineering.scanner(archive / task / "audit.json", "npm", "verified")
        elif name == "backend":
            require(
                set(info["reports"]) == {"audit.json", "python-tests.json"},
                "Unexpected backend evidence",
            )
            info["audit"] = engineering.scanner(archive / task / "audit.json", "pip-audit", "verified")
        else:
            require(
                set(info["reports"])
                == {"contract": {"contracts.json"}, "integration": {"integration.json"}}[name],
                "Unexpected reports",
            )
    require(children(archive) == expected, "Unexpected archived tasks")


IGNORED = [
    "store::import_personal::tests::python_reference",
    "updates::download::tests::signer_download_interop",
    "updates::journal::tests::installed_probe",
    "updates::release::tests::signer_interop",
]


def rust_counts(text):
    """Check the complete frozen 018 Rust suite, including its four ignored tests."""
    statuses = re.findall(r"^test (\S+) \.\.\. (ok|ignored)(?:, [^\n]*)?$", text, re.M)
    ignored = sorted(name for name, status in statuses if status == "ignored")
    require(
        re.findall(r"^running (\d+) tests$", text, re.M) == ["516"]
        and len(statuses) == len({name for name, _ in statuses}) == 516
        and ignored == IGNORED
        and re.findall(r"^test result: .*", text, re.M)
        == re.findall(
            r"^test result: ok\. 512 passed; 0 failed; 4 ignored; 0 measured; 0 filtered out; finished in [0-9.]+s$",
            text,
            re.M,
        )
        and len(re.findall(r"^test result:", text, re.M)) == 1,
        "Unexpected cargo tests",
    )
    return dict(total=516, passed=512, ignored=ignored, names=key(sorted(statuses)))


# These are the findings observed in the frozen 018 logs, not a waiver for new builds.
FINDING = dict(
    package="pillow",
    version="13.0.0",
    id="CVE-2026-137940",
    fixes=[],
    excluded="ImageMath",
    expiresUTC="2027-01-15",
    open=True,
)


def audit_finding(text):
    lines = text.splitlines()
    observed = [i for i, v in enumerate(lines) if re.match(r"^Found .*known vulnerabilit", v)]
    require(len(observed) == 1, "Reassess changed audit findings")
    i = observed[0]
    require(
        lines[i : i + 3]
        == [
            "Found 1 known vulnerability in 1 package",
            '[["pillow", "13.0.0", "CVE-2026-137940", []]]',
            "::warning::Pillow 13.0.0 CVE-2026-137940 remains open. Linux builds exclude ImageMath. Exception expires 2027-01-15 UTC.",
        ]
        and sum(line.startswith("::warning::") for line in lines) == 1,
        "Unexpected 018 advisory or exception",
    )
    return dict(FINDING)


def verify_log(text, stamp, mode, suites):
    lines = text.splitlines()
    expected = (
        COMMON
        if mode in ("offline", "quick-400")
        else ["check", "builder", "frontend", "builder-backend", "test-backend"]
        if mode == "backend"
        else COMMON + ["test-backend"]
    )
    require(
        lines[:3]
        == [
            "devtool: OK",
            "======== build-check ========",
            f"{stamp['profile']} {stamp['commit']} dirty {stamp['run']}",
        ],
        "Log run mismatch",
    )
    tasks = re.findall(r"^======== build-([a-z-]+) ========$", text, re.M)
    require(tasks == expected, "Missing or repeated command")
    errors = re.findall(r"^test-[a-z-]+: exit [0-9]+$", text, re.M)
    if mode == "offline":
        require(
            lines[-2:] == [OFFLINE, "test-frontend: exit 2"] and errors == lines[-1:], "Wrong offline stop"
        )
        return 2
    require(OFFLINE not in lines, "Mixed offline and online records")
    for name in ("frontend", "backend"):
        if name not in suites:
            continue
        scan = suites[name].get("audit", {})
        if "scanner" in scan:
            attempts = re.findall(rf"^test-{name}/audit [0-9.]+s$", text, re.M)
            require(len(attempts) == scan["attempts"], "Wrong scanner attempt count")
    if mode == "quick-400":
        require(
            errors == ["test-frontend: exit 1"]
            and lines[-1] == errors[0]
            and text.count(
                "audit 400 Bad Request - POST https://registry.npmjs.org/-/npm/v1/security/audits/quick "
            )
            == 1
            and text.count("Invalid package tree") == 1
            and "npm error audit endpoint returned an error" in lines,
            "Unexpected registry failure",
        )
        return 1
    python = suites["backend"]["python"]
    total = python["tests"]
    require(
        re.findall(r"^Python verification: (\d+)/(\d+) cases, (\d+) skipped, [0-9.]+s$", text, re.M)
        == [(str(total), str(total), str(python["skipped"]))],
        "Python log totals differ",
    )
    require(
        not errors and re.fullmatch(r"test-backend/python-test [0-9.]+s", lines[-1]), "Unfinished backend"
    )
    suites["backend"]["audit"]["finding"] = audit_finding(
        text.split("======== build-test-backend ========\n", 1)[1]
    )
    return 0


def backend_only(root, folder, src, pins, group, baseline, versions, stamp):
    """Replay the existing backend-only checker on copied receipts and its published files."""
    profile = stamp["profile"]
    for name in ("build/check/inputs.json", "target/frontend", "target/reports/backend"):
        relative = Path("output") / profile / name
        file = root / relative
        dest = folder / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        if file.is_dir():
            before = fingerprint(file)
            shutil.copytree(file, dest, symlinks=True)
            require(fingerprint(dest) == before, "Unstable follow-up result")
        else:
            require(file == file.resolve() and file.is_file(), "Missing inputs")
            shutil.copyfile(file, dest)
    info = bound(engineering.separate_backend, context=lambda r, p: src)(
        folder, pins, group, baseline, versions
    )
    archive = folder / ".local/acceptance" / stamp["run"] / profile
    require(
        children(archive)
        == {
            "inputs.json",
            "builder.json",
            "builder-backend.json",
            "frontend.json",
            "test-backend.json",
            "test-backend",
        },
        "Unexpected separate backend tasks",
    )
    for name, image in (
        ("builder", "baseImage"),
        ("builder-backend", "image"),
        ("frontend", "baseImage"),
        ("test-backend", "baseImage"),
    ):
        expect(
            checked(archive / (name + ".json")),
            **stamp,
            task=name,
            status="verified",
            image=baseline["groups"][group][image],
        )
    require(set(info["reports"]) == {"python-tests.json", "audit.json"}, "Missing separate audit")
    info["audit"] = engineering.scanner(archive / "test-backend/audit.json", "pip-audit", "verified")
    info["python"] = compact_python(info["python"])
    return dict(
        group=group,
        matrix=baseline["batch"],
        batch=info.pop("batch"),
        run=info["run"],
        snapshot=info["snapshot"],
        profile=profile,
        frontendSha256=info.pop("frontendSha256"),
        suites={"backend": info},
    )


def compare_completed(target, archive, suites, stamp):
    """The frozen archive must still match each successful build task on disk."""
    for name, suite in suites.items():
        if suite["status"] != "verified":
            continue
        result = target / "reports" / name
        proof = expect(checked(result / "report.json"), **stamp, suite=name, status="verified")
        task = "test-" + name
        expect(
            checked(archive / (task + ".json")), task=task, **{k: v for k, v in proof.items() if k != "suite"}
        )
        for filename, expected in suite["reports"].items():
            path = result / filename
            require(path == path.resolve() and digest(path) == expected, "Archived report differs")


def validate(root, log, group, previous, pins, baseline, versions, kind):
    require(
        group in ("A", "B", "C", "D")
        and (kind == "initial" or (group in "AB" and kind in ("registry", "backend"))),
        "Unexpected mode",
    )
    require(root == root.resolve() and log == log.resolve() and log.is_file(), "Expected original paths")
    src = context(root, pins)
    version = src[0]
    profile = baseline["groups"][group]["profile"]
    output = root / "output" / profile
    policy = checked(output / "build/check/inputs.json")
    active = policy["run"]
    require(
        RUN.fullmatch(active) and active not in {v["run"] for v in baseline["groups"].values()},
        "Reused matrix run",
    )
    stamp = dict(
        profile=profile,
        run=active,
        commit=versions["framework"]["commit"],
        dirty=True,
        snapshot=src[2]["snapshot"],
    )
    frontend = "frontend" if group in "AC" else "rust-frontend"
    backend = "backend" if group in "AB" else "rust-backend"
    locks = {
        k: v for k, v in versions["locks"].items() if "/" not in k or k.split("/")[0] in (frontend, backend)
    }
    expect(policy, **stamp, locks=locks, contracts=versions["contracts"], devtool=versions["devtool"])
    require(
        src[1] == baseline["sources"]
        and (version | {k: versions[k] for k in ("batch", "preparedAt")}) == versions,
        "Different sources",
    )
    log_sha = digest(log)
    text = log.read_text()
    acceptance = root / ".local/acceptance"
    with TemporaryDirectory(prefix="engineering018-") as private:
        folder = Path(private).resolve()
        files, inherited = isolate(acceptance, folder, previous, active, profile)
        if kind == "registry":
            require(previous and next(iter(previous)) in inherited, "Missing original inherited result")
        if kind == "backend":
            data = backend_only(root, folder, src, pins, group, baseline, versions, stamp)
            mode = "backend"
        else:
            # The unmodified source/cache/binary checks run at the real root. Only
            # the acceptance reader sees the private, single-attempt receipt tree.
            target, proof = engineering.checked_group(root, src, group)
            require(proof["run"] == active, "Wrong target")
            for field in ("baseImage", "image", "cacheKey"):
                require(proof[field] == baseline["groups"][group][field], "Different image or cache identity")
            archive = folder / ".local/acceptance" / active / profile
            if group in "CD":
                data = published_attempt(group)
                expect(
                    data,
                    **proof,
                    files=files,
                    archive=key(files),
                    log=log_sha,
                    kind=kind,
                    batch=version["batch"],
                    versions=src[2]["versions"],
                    locks=locks,
                    snapshot=stamp["snapshot"],
                    inherited=inherited,
                )
                compare_completed(target, archive, data["suites"], stamp)
                pre = checked(target / "reports/frontend/precompression.json")
                manifest = checked(target / "frontend/assets-manifest.json")
                require(pre["files"] == manifest["files"], "Wrong precompression Web")
                back = data["suites"]["backend"]
                python = engineering.unit(checked(archive / "test-backend/python-tests.json"))
                expect(back, rust=rust_counts(text), python=compact_python(python))
                check_web(
                    archive / "test-frontend",
                    data["suites"]["frontend"],
                    group,
                    checked(root / frontend / "package.json"),
                    text,
                )
            else:
                stopped = not (archive / "test-backend.json").exists()
                check = bound(
                    engineering.result,
                    context=lambda r, p: src,
                    checked_group=lambda r, s, g: (target, proof),
                    failed_web=audit_stop,
                )
                data = check(folder, pins, group, baseline, versions, failed_frontend=stopped)
                check_reports(folder, data, versions, root, text)
                mode = "online"
                if stopped:
                    mode = "offline" if data["suites"]["frontend"]["status"] == "incomplete" else "quick-400"
                    require(
                        not any((target / "reports" / name).exists() for name in ("frontend", "backend")),
                        "Stale frontend or backend",
                    )
                require((kind == "initial") == (mode == "offline"), "Unexpected execution order")
        require(
            checked(folder / ".local/acceptance" / active / profile / "inputs.json") == policy,
            "Changed policy",
        )
    if group in "AB":
        data.update(
            kind=kind,
            mode=mode,
            log=log_sha,
            locks=locks,
            versions=src[2]["versions"],
            inherited=inherited,
            archive=key(files),
            files=files,
            exit=verify_log(text, stamp, mode, data["suites"]),
        )
    require(
        digest(log) == log_sha
        and children(acceptance) == set(inherited) | {active}
        and fingerprint(acceptance / active) == files
        and all(fingerprint(acceptance / n) == previous[n] for n in inherited),
        "Evidence changed",
    )
    require(
        all(
            type(s["seconds"]) in (int, float) and 0 <= s["seconds"] < float("inf")
            for s in data["suites"].values()
            if s["status"] != "not-run"
        ),
        "Invalid task duration",
    )
    previous[active] = files
    return data


def registry_attempts(root, group):
    label = "registry-" + group
    found = {p.name for p in root.glob(label + "*") if p.is_dir()}
    logs = {p.stem for p in root.glob(label + "*.log")}
    expected = [label + ("" if i == 1 else str(i)) for i in range(1, len(found) + 1)]
    require(found == logs == set(expected) and found, "Missing online attempt or log")
    return expected


def check_archive(row):
    """Reconstruct the complete tree from public fields, including the empty offline directory."""
    profile = row["profile"]
    files = row["files"]
    require(key(files) == row["archive"], "Archive digest mismatch")
    expected = {profile: None}
    receipts = {"inputs", "builder", "builder-backend", "frontend"}
    statuses = {"backend": "verified"}
    if row["kind"] != "backend":
        receipts.add("backend")
        statuses.update(dict.fromkeys(("framework", "contract", "integration", "frontend"), "verified"))
        if row["mode"] in ("offline", "quick-400"):
            statuses.update(
                frontend="incomplete" if row["mode"] == "offline" else "failed", backend="not-run"
            )
        elif row["group"] in "CD":
            statuses.update(backend="incomplete")
    require({k: v["status"] for k, v in row["suites"].items()} == statuses, "Unexpected suite status")
    for name, info in row["suites"].items():
        if info["status"] == "not-run":
            require(info == {"status": "not-run"}, "Output for unexecuted suite")
            continue
        task = "test-" + name
        receipts.add(task)
        if name != "framework":
            expected[f"{profile}/{task}"] = None
        if name == "frontend" and info["status"] == "verified":
            expect(info, browserChecks=len(BROWSER), browserDigest=key(BROWSER))
            sizes = LEGACY if row["group"] in "AC" else MODERN
            require({k: v["pass"] for k, v in info["tap"].items()} == sizes, "Wrong published TAP totals")
        for file, sha in info["reports"].items():
            expected[f"{profile}/{task}/{file}"] = sha
    for task in receipts:
        path = f"{profile}/{task}.json"
        expected[path] = files.get(path)
    require(
        files == expected
        and all(
            isinstance(sha, str) and re.fullmatch("[a-f0-9]{64}", sha)
            for name, sha in files.items()
            if name.endswith((".json", ".tap", ".log"))
        ),
        "Missing or inconsistent public archive entries",
    )


def check_export(report, groups):
    """Check the JSON round trip. This supplements the original file and log checks."""
    baseline = checked(BASE / "matrix.json")
    expect(report, batch=baseline["batch"], pins=read_pins(PINS), matrix=MATRIX)
    require(report["groups"].keys() == set(groups), "Missing or extra groups")
    seen = {proof["run"] for proof in baseline["groups"].values()}
    for group, rows in report["groups"].items():
        require(rows and (len(rows) >= 2 if group in "AB" else len(rows) == 1), "Missing or extra attempts")
        previous = {}
        for i, row in enumerate(rows):
            expect(row, group=group, matrix=baseline["batch"], profile=baseline["groups"][group]["profile"])
            require(row["run"] not in seen and RUN.fullmatch(row["run"]), "Repeated or invalid run")
            if not i:
                if group in "CD":
                    require(row == published_attempt(group), "Changed historical 018 attempt")
                else:
                    expect(row, kind="initial", mode="offline", exit=2)
            elif row["kind"] == "backend":
                require(i == len(rows) - 1 and rows[i - 1]["mode"] == "quick-400", "Unexpected continuation")
                expect(row, mode="backend", exit=0)
            else:
                require(rows[0]["run"] in row["inherited"], "Missing initial receipt")
                expect(row, kind="registry", batch=rows[0]["batch"], versions=rows[0]["versions"])
                if row["mode"] == "quick-400":
                    require(group == "B", "Wrong registry rejection")
                    expect(row, exit=1)
                else:
                    expect(row, mode="online", exit=0)
            require(row["inherited"].items() <= previous.items(), "Unknown or changed inherited archive")
            if group in "CD":
                expect(row["suites"]["backend"]["rust"], total=516, passed=512, ignored=IGNORED)
            if row["mode"] in ("online", "backend"):
                expect(
                    row["suites"]["backend"].get("audit", {}),
                    scanner="pip-audit",
                    status="verified",
                    finding=FINDING,
                )
            check_archive(row)
            seen.add(row["run"])
            previous[row["run"]] = row["archive"]


def summarize(root, groups, extras):
    require(root == root.resolve() and root.is_dir(), "Use absolute private engineering parent")
    require(groups and len(set(groups)) == len(groups) and set(groups) <= set("ABCD"), "Review groups")
    pins = read_pins(PINS)
    baseline = checked(BASE / "matrix.json")
    require(
        digest(BASE / "matrix.json") == MATRIX
        and pins == {k: v["commit"] for k, v in baseline["branches"].items()}
        and digest(BASE / "versions.json") == baseline["versions"],
        "Wrong 018 inputs",
    )
    versions = checked(BASE / "versions.json")
    results = {}
    names = {}
    for item in extras:
        group, sep, folder = item.partition("=")
        require(
            sep
            and group in ("A", "B")
            and group in groups
            and group not in names
            and re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]*", folder),
            "Invalid backend continuation",
        )
        names[group] = folder
    seen = set()
    python_sets = set()
    for group in groups:
        previous = {}
        first = validate(
            root / ("engineering-" + group),
            root / ("eng-" + group + ".log"),
            group,
            previous,
            pins,
            baseline,
            versions,
            "initial",
        )
        preparation = root / ("eng-" + group + "-prepare.log")
        require(
            preparation == preparation.resolve()
            and preparation.read_text().splitlines() == [f"Matrix prepared {first['batch']} {pins[INT]}"],
            "Different preparation",
        )
        first["prepare"] = digest(preparation)
        rows = [first]
        if group in "AB":
            for folder in registry_attempts(root, group):
                rows.append(
                    validate(
                        root / folder,
                        root / (folder + ".log"),
                        group,
                        previous,
                        pins,
                        baseline,
                        versions,
                        "registry",
                    )
                )
        if group in names:
            require(rows[-1]["suites"]["backend"]["status"] == "not-run", "Unneeded backend continuation")
            folder = names[group]
            rows.append(
                validate(
                    root / folder,
                    root / (folder + ".log"),
                    group,
                    previous,
                    pins,
                    baseline,
                    versions,
                    "backend",
                )
            )
        require(not seen.intersection(previous), "Repeated run across profiles")
        seen.update(previous)
        python_sets.update(
            r["suites"]["backend"]["python"]["moduleDigest"]
            for r in rows
            if "python" in r["suites"]["backend"]
        )
        require(len(python_sets) <= 1, "Python inputs or skips differ")
        results[group] = rows
    return dict(
        batch=baseline["batch"],
        pins=pins,
        matrix=MATRIX,
        validator=digest(Path(__file__)),
        original=digest(Path(engineering.__file__)),
        groups=results,
    )


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("root", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--groups", nargs="+", choices=list("ABCD"), default=list("ABCD"))
    cli.add_argument("--backend-only", action="append", default=[], metavar="B=DIRECTORY")
    args = cli.parse_args()
    report = summarize(args.root.absolute(), args.groups, args.backend_only)
    payload = json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"
    check_export(json.loads(payload), args.groups)
    with args.output.open("x") as stream:
        stream.write(payload)
    require(args.output.read_text() == payload, "Engineering output changed")
    for group, rows in report["groups"].items():
        print(group, [(r["mode"], r["exit"]) for r in rows])
