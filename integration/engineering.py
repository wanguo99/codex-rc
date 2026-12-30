"""Verify Devtool engineering results separately from strictly single-attempt integration builds."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import read_pins
from evidence import checked_group, context
from scripts.build.common import digest, require
from scripts.build.artifacts import verify_web
from verify_matrix import checked, expect
from web_lab import JOBS, TAP, PYTHON

SUITES = ("framework", "contract", "integration", "frontend", "backend")


def tap(text, *, failed=False):
    """Admit a single complete Node test suite. Keep skips and TODOs visible."""
    fields = ("tests", "pass", "fail", "cancelled", "skipped", "todo")
    result = {}
    for name in fields:
        match = re.findall(rf"^# {name} (\d+)$", text, re.M)
        require(len(match) == 1, "Missing or duplicate TAP footer")
        result[name] = int(match[0])
    require(result["tests"] > 0 and sum(result[k] for k in fields[1:]) == result["tests"], "TAP counts")
    failures = [int(i) for i in re.findall(r"^not ok (\d+) - ", text, re.M)]
    require(
        len(set(failures)) == len(failures) == len(re.findall("^not ok ", text, re.M))
        and all(1 <= i <= result["tests"] for i in failures),
        "Invalid failed test numbers",
    )
    require(
        len(failures) == result["fail"] + result["cancelled"] and bool(failures) == failed,
        "Unexpected suite status",
    )
    if failures:
        result["failedTests"] = failures
    return result


def unit(report, *, failed=False):
    """Keep module counts and test-ID digests. No user-controlled output or skip text."""
    modules = report["modules"]
    errors = sorted(m["module"] for m in modules if m["status"] is False)
    require(
        errors == sorted(report["failed"])
        and failed == bool(errors)
        and report["discovered"] == report["tests"] > 0,
        "Python incomplete",
    )
    require(len({m["module"] for m in modules}) == len(modules), "Repeated Python module")
    require(sum(m["tests"] for m in modules) == report["tests"], "Missing Python module")
    require(sum(m["skipped"] for m in modules) == report["skipped"], "Skip count mismatch")
    coverage = {}
    for m in modules:
        require(m["status"] is (m["exitCode"] == 0) and 0 <= m["skipped"] <= m["tests"], "Module exit")
        require(re.fullmatch(r"[a-zA-Z0-9_.]+", m["module"]), "Unexpected module name")
        for key in ("idsSha256", "skippedIdsSha256"):
            require(re.fullmatch(r"[0-9a-f]{64}", m[key]), "Bad test digest")
        coverage[m["module"]] = {k: m[k] for k in ("tests", "skipped", "idsSha256", "skippedIdsSha256")}
    return dict(
        tests=report["tests"],
        skipped=report["skipped"],
        modules=coverage,
        **(dict(failed=errors) if errors else {}),
    )


def failed_python(archive, stamp):
    status = expect(
        checked(archive / "test-backend.json"),
        **stamp,
        task="test-backend",
        status="failed",
        error="CalledProcessError",
        exitCode=1,
    )
    raw = archive / "test-backend/python-tests.json"
    return dict(
        status="failed",
        exit=1,
        seconds=status["seconds"],
        reports={raw.name: digest(raw)},
        python=unit(checked(raw), failed=True),
    )


def failed_web(archive, stamp, group, batch):
    status = expect(
        checked(archive / "test-frontend.json"),
        **stamp,
        task="test-frontend",
        status="failed",
        error="CalledProcessError",
        exitCode=1,
    )
    require(not (archive / "test-backend.json").exists(), "Later task must not reuse a failed run")
    folder = archive / "test-frontend"
    taps, hashes = {}, {}
    for file in sorted(folder.iterdir()):
        require(re.fullmatch(r"[a-z0-9-]+\.(tap|json|failed)", file.name), "Unknown failure artifact")
        hashes[file.name] = digest(file)
        if file.suffix == ".tap":
            taps[file.stem] = tap(file.read_text(), failed=file.with_suffix(".failed").exists())
    failed = {name for name, record in taps.items() if record.get("failedTests")}
    require(failed and failed == {file.stem for file in folder.glob("*.failed")}, "Failure markers differ")
    record = dict(status="failed", seconds=status["seconds"], exit=1, tap=taps, reports=hashes)
    if failed == {"fe13"}:
        # web-tests.sh stops on this suite before running the shared browser probes.
        sizes = {
            "379405bc89bb4cb18ccf9836a9aca5b5": (108, 365),
            "98c1af6c168e4b39a98d1f5aa26a67f4": (110, 375),
        }
        require(batch in sizes, "Review the failed FE13 suite for this build")
        expected = {
            "operations": sizes[batch][0],
            "conversation": 60,
            "tasks": 68,
            "task-review": 28,
            "usage": 24,
            "delta": 16,
            "review": 34,
            "fe13": sizes[batch][1],
        }
        require(
            group in ("B", "D") and {k: v["tests"] for k, v in taps.items()} == expected,
            "Incomplete FE13 prefix",
        )
        files = {k + ".tap" for k in expected} | {
            "audit.json" if group == "B" else "precompression.json",
            "fe13.failed",
        }
        require(
            set(hashes) == files and not (folder / "fe13.failed").stat().st_size, "Unexpected FE13 artifacts"
        )
        if group == "B":
            expect(checked(folder / "audit.json"), status="verified", scanner="npm")
        record["notRun"] = [
            "pair_legacy",
            "test-shared-login",
            "probe-browser-receipts",
            "pair_probe",
            "workspace-domains",
            "browser",
        ]
    else:
        require({"operations", "workspace-domains"} <= taps.keys(), "Incomplete Web")
    return record


def missing_audit(archive, stamp, locks, group):
    """Keep an explicitly incomplete Rust audit distinct from successful tests."""
    require(group in ("C", "D"), "Unexpected audit profile")
    status = expect(
        checked(archive / "test-backend.json"),
        **stamp,
        task="test-backend",
        status="incomplete",
        error="IncompleteAudit",
        exitCode=2,
    )
    folder = archive / "test-backend"
    require({p.name for p in folder.iterdir()} == {"audit.json", "python-tests.json"}, "Audit artifacts")
    frontend = "frontend" if group == "C" else "rust-frontend"
    expected = {
        "python": locks["requirements.lock"],
        "npm": locks[f"{frontend}/package-lock.json"],
        "rust": locks["rust-backend/Cargo.lock"],
    }
    audit = checked(folder / "audit.json")
    require(
        audit == dict(locks=expected, audit=dict(python="incomplete", npm="incomplete")),
        "Review changed audit or lock status",
    )
    return dict(
        status="incomplete",
        exit=2,
        seconds=status["seconds"],
        reports={p.name: digest(p) for p in folder.iterdir()},
        audit=audit,
        python=unit(checked(folder / "python-tests.json")),
    )


def separate_backend(root, pins, group, baseline, versions, *, incomplete=False):
    """Backend-only Devtool execution has a Web provenance receipt and no standalone build."""
    src = context(root, pins)
    require(
        src[0]["batch"] != baseline["batch"]
        and src[1] == baseline["sources"]
        and (src[0] | {k: versions[k] for k in ("batch", "preparedAt")}) == versions,
        "Different backend-only inputs",
    )
    proof = baseline["groups"][group]
    profile = proof["profile"]
    target = root / "output" / profile / "target"
    policy = checked(target.parent / "build/check/inputs.json")
    run = policy["run"]
    require(re.fullmatch("[0-9]{8}T[0-9]{6}Z-[0-9a-f]{32}", run), "Invalid run")
    archive = root / ".local/acceptance" / run / profile
    require(
        [p.name for p in archive.parent.parent.iterdir()] == [run]
        and checked(archive / "inputs.json") == policy,
        "Unmatched backend attempt",
    )
    stamp = dict(
        commit=versions["framework"]["commit"],
        run=run,
        profile=profile,
        dirty=True,
        snapshot=src[2]["snapshot"],
    )
    frontend = "frontend" if group in "AC" else "rust-frontend"
    backend = "backend" if group in "AB" else "rust-backend"
    expect(policy, **stamp, sources={k: src[1][k] for k in (frontend, backend)})
    actual = verify_web(target / "frontend")
    sha = actual["sha256"]
    require(sha == proof["frontendSha256"], "Wrong backend Web")
    build = expect(
        checked(target / "frontend/build-evidence.json"),
        **stamp,
        frontend=src[1][frontend],
        frontendSha256=sha,
        frontendFiles=len(actual["files"]),
    )
    expect(checked(archive / "frontend.json"), **build, task="frontend", status="verified")
    if incomplete:
        return dict(
            **stamp,
            batch=src[0]["batch"],
            frontendSha256=sha,
            **missing_audit(archive, stamp, src[0]["locks"], group),
        )
    suite = target / "reports/backend"
    receipt = expect(
        checked(suite / "report.json"), **stamp, status="verified", suite="backend", frontendSha256=sha
    )
    record = expect(
        checked(archive / "test-backend.json"),
        task="test-backend",
        **{k: v for k, v in receipt.items() if k != "suite"},
    )
    reports = {}
    for file in (archive / "test-backend").iterdir():
        require(
            re.fullmatch(r"[A-Za-z0-9_.-]+", file.name) and digest(file) == digest(suite / file.name),
            "Backend transcript differs",
        )
        reports[file.name] = digest(file)
    return dict(
        **stamp,
        batch=src[0]["batch"],
        status="verified",
        seconds=record["seconds"],
        frontendSha256=sha,
        reports=reports,
        python=unit(checked(suite / "python-tests.json")),
    )


def result(
    root,
    pins,
    group,
    baseline,
    versions,
    *,
    failed_frontend=False,
    failed_python_tests=False,
    incomplete=False,
):
    src = context(root, pins)
    dest, proof = checked_group(root, src, group)
    require(src[0]["batch"] != baseline["batch"], "Keep the strict build separate")
    require(
        src[1] == baseline["sources"]
        and (src[0] | {k: versions[k] for k in ("batch", "preparedAt")}) == versions,
        "Mismatched candidate",
    )
    group_proof = baseline["groups"][group]
    for key in ("profile", "frontendSha256", "frontendFiles"):
        require(proof[key] == group_proof[key], "Different Web inputs")
    archive = root / ".local/acceptance" / proof["run"] / proof["profile"]
    require([p.name for p in archive.parent.parent.iterdir()] == [proof["run"]], "Extra attempts")
    data = checked(archive / "inputs.json")
    stamp = {n: data[n] for n in ("commit", "run", "profile", "snapshot", "dirty")}
    results = {}
    for name in SUITES:
        if incomplete and name == "backend":
            results[name] = missing_audit(archive, stamp, src[0]["locks"], group)
            break
        if failed_python_tests and name == "backend":
            results[name] = failed_python(archive, stamp)
            break
        if failed_frontend and name == "frontend":
            results[name] = failed_web(archive, stamp, group, baseline["batch"])
            results["backend"] = dict(status="not-run")
            break
        suite = "test-" + name
        current = dest / "reports" / name
        check = expect(checked(current / "report.json"), **stamp, status="verified", suite=name)
        record = expect(
            checked(archive / (suite + ".json")),
            task=suite,
            **{k: v for k, v in check.items() if k != "suite"},
        )
        if name != "framework":
            expect(check, frontendSha256=proof["frontendSha256"])
        item = dict(status="verified", seconds=record["seconds"], reports={})
        results[name] = item
        for file in sorted((archive / suite).glob("*")):
            require(file.is_file() and file.suffix in (".tap", ".json", ".log"), "Unexpected test output")
            require(digest(file) == digest(current / file.name), "Archived report differs")
            require(re.fullmatch(r"[A-Za-z0-9_.-]+", file.name), "Unexpected report name")
            item["reports"][file.name] = digest(file)
            if file.suffix == ".tap":
                item.setdefault("tap", {})[file.stem] = tap(file.read_text())
            if file.name == "python-tests.json":
                item["python"] = unit(checked(file))
            if file.name == "audit.json":
                audit = checked(file)
                if "status" in audit:
                    expect(audit, status="verified")
    if not failed_frontend:
        require({"operations", "workspace-domains"} <= results["frontend"]["tap"].keys(), "Incomplete Web")
        require("browser.log" in results["frontend"]["reports"], "Missing workbench")
        if group in "AB":
            require("python" in results["backend"], "Missing Python")
    return dict(
        batch=src[0]["batch"],
        snapshot=src[2]["snapshot"],
        group=group,
        matrix=baseline["batch"],
        **proof,
        sameBinary=proof["binarySha256"] == group_proof["binarySha256"],
        suites=results,
    )


def web(folder, group, baseline):
    rows = {}
    for line in (folder / "results.jsonl").read_text().splitlines():
        row = json.loads(line)
        require(
            row["group"] == group
            and row["run"] == baseline["groups"][group]["run"]
            and row["batch"] == baseline["batch"],
            "Different Web run",
        )
        name, engine = row["suite"], row["engine"]
        require(
            name in JOBS and engine in ("chromium", "firefox", "webkit"),
            "Unknown probe",
        )
        key = f"{name}-{engine}"
        require(key not in rows, "Repeated probe")
        log = (folder / (key + ".log")).read_bytes()
        text = log.decode()
        item = dict(exit=row["exit"], sha256=sha256(log).hexdigest())
        if name in TAP:
            if row["exit"] == 0 or re.search("^# tests ", text, re.M):
                item["tap"] = tap(text, failed=bool(row["exit"]))
            else:
                item["incomplete"] = True
        if row["exit"] == 0:
            if name in PYTHON:
                match = re.search(r"^Ran (\d+) tests in [\d.]+s\s+OK\s*\Z", text, re.M)
                require(match and " ... skipped " not in text, "Not all fixtures executed")
                item["tests"] = int(match[1])
            if name in ("events", "browser"):
                item["checks"] = len(re.findall(r"^PASS[: ]", text, re.M))
                require(item["checks"], "No checks")
        rows[key] = item
    require(rows, "Empty log")
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pins", type=Path)
    p.add_argument("baseline", type=Path)
    p.add_argument("group", choices=list("ABCD"))
    p.add_argument("output", type=Path)
    p.add_argument("--engineering", type=Path)
    failed = p.add_mutually_exclusive_group()
    failed.add_argument("--failed-frontend", action="store_true")
    failed.add_argument("--failed-python", action="store_true")
    p.add_argument("--backend-only", type=Path)
    p.add_argument("--incomplete-audit", action="store_true")
    p.add_argument("--web", type=Path, nargs="+")
    a = p.parse_args()
    pins = read_pins(a.pins)
    baseline = checked(a.baseline.absolute())
    require(pins == {key: v["commit"] for key, v in baseline["branches"].items()}, "Unexpected pins")
    info = dict(matrix=baseline["batch"], group=a.group)
    require(not (a.failed_frontend or a.failed_python) or a.engineering, "Supply failed run")
    require(not a.backend_only or a.failed_frontend or a.failed_python, "Keep backend continuation distinct")
    require(
        not a.incomplete_audit
        or (
            a.engineering
            and a.group in ("C", "D")
            and (a.backend_only or not (a.failed_frontend or a.failed_python))
        ),
        "Missing Rust backend run",
    )
    require(a.web or a.engineering, "Select results")
    if a.engineering:
        version_path = a.baseline.with_name("versions.json").absolute()
        require(digest(version_path) == baseline["versions"], "Wrong matrix versions")
        versions = checked(version_path)
        info = result(
            a.engineering.absolute(),
            pins,
            a.group,
            baseline,
            versions,
            failed_frontend=a.failed_frontend,
            failed_python_tests=a.failed_python,
            incomplete=a.incomplete_audit and not a.backend_only,
        )
        if a.backend_only:
            info["separateBackend"] = separate_backend(
                a.backend_only.absolute(), pins, a.group, baseline, versions, incomplete=a.incomplete_audit
            )
            require(info["separateBackend"]["run"] != info["run"], "Reused task")
            if a.failed_python:
                before = info["suites"]["backend"]["python"]
                require(
                    {k: v for k, v in before.items() if k != "failed"} == info["separateBackend"]["python"],
                    "Different Python modules or skips on retry",
                )
    if a.web:
        info["web"] = {}
        for folder in a.web:
            observations = web(folder, a.group, baseline)
            require(not info["web"].keys() & observations.keys(), "Keep reruns separate")
            info["web"].update(observations)
    with a.output.open("x") as file:
        print(json.dumps(info, ensure_ascii=False, sort_keys=True, indent=2), file=file)
    print("Validated", a.group, info["matrix"], list(info.get("web", {})))


if __name__ == "__main__":
    main()
