"""F24-103. Validate the independently attested offline audit for the selected locks.

Exit 2 means incomplete evidence. A valid, failing report exits 1.
"""

from contextlib import redirect_stderr
from datetime import UTC, datetime
import hashlib
from importlib import metadata
from importlib.util import find_spec
import io
import json
import os
from pathlib import Path
import re
import runpy
import sqlite3
import subprocess
import sys


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def python_inventory(root, policy):
    # The test cache may have only pip's vendored packaging. Reuse the main
    # marker/canonical-name logic without requiring the network audit CLI.
    # The repository also has a packaging/ directory without an __init__.py.
    # Do not import that namespace before adding the cached implementation.
    if not getattr(find_spec("packaging"), "origin", None):
        import pip

        sys.path.append(str(Path(pip.__file__).parent / "_vendor"))
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    runtime = policy["locked_versions"]()
    require(runtime, "No active Python dependencies")
    wanted = list(runtime)
    for name in ("requirements.txt", "requirements-test.txt", "requirements-dev.txt"):
        for line in (root / name).read_text().splitlines():
            if not line or line.startswith(("#", "-r ")):
                continue
            dep = Requirement(line)
            if dep.marker and not dep.marker.evaluate():
                continue
            (pin,) = dep.specifier
            require(pin.operator == "==", "Unpinned dependency")
            item = (canonicalize_name(dep.name), pin.version)
            if name == "requirements.txt":
                require(item in runtime, "Runtime dependency outside lock")
            # The optional receipt covers pip-audit output, never its installation.
            if item[0] != "pip-audit":
                wanted.append(item)
    for name, version in wanted:
        require(metadata.version(name) == version, f"Installed Python version mismatch for {name}")
    require(sqlite3.sqlite_version == "3.54.1", "Unexpected SQLite runtime")
    return runtime


def npm_counts(packages):
    # npm audit v2 counts the full virtual tree, including the root in prod
    # and excluding it from total. The omit policy belongs to the scan request.
    flags = ("dev", "optional", "peer", "peerOptional")
    result = {flag: sum(bool(p.get(flag)) for p in packages.values()) for flag in flags}
    result["total"] = len(packages) - 1
    result["prod"] = sum(not any(p.get(flag) for flag in flags) for p in packages.values())
    return result


def npm_inventory(root):
    web = root / "frontend"
    pkg = json.loads((web / "package.json").read_bytes())
    lock = json.loads((web / "package-lock.json").read_bytes())
    packages = lock["packages"]
    require(lock["lockfileVersion"] == 3 and len(packages) > 1, "Invalid npm lock")
    for key in ("name", "version", "dependencies", "devDependencies"):
        require(packages[""][key] == pkg[key], f"npm lock mismatch for {key}")
    for name, version in (pkg["dependencies"] | pkg["devDependencies"]).items():
        require(packages["node_modules/" + name]["version"] == version, f"npm version mismatch for {name}")
    return packages


def verify_npm(entry, packages):
    report = entry["report"]
    require(entry["omit"] == ["dev"], "Expected a production npm audit")
    require(report["auditReportVersion"] == 2 and "error" not in report, "Unexpected npm audit report")
    counts = report["metadata"]["dependencies"]
    require(
        counts == npm_counts(packages) and all(type(n) is int for n in counts.values()),
        "Incomplete npm dependency counts",
    )
    findings = report["metadata"]["vulnerabilities"]
    require(
        entry["exitCode"] == 0
        and report["vulnerabilities"] == {}
        and set(findings) == {"info", "low", "moderate", "high", "critical", "total"}
        and all(type(n) is int and n == 0 for n in findings.values()),
        "npm dependency audit failed",
    )


def unique_object(pairs):
    item = dict(pairs)
    require(len(item) == len(pairs), "Ambiguous audit receipt")
    return item


def audit_receipt(path, trusted, commit, locks, policy, runtime, packages, now):
    result = {"python": "incomplete", "npm": "incomplete"}
    try:
        if not path.is_file() or path.is_symlink() or not re.fullmatch("[a-f0-9]{64}", trusted):
            return result
        data = path.read_bytes()
        require(sha(data) == trusted, "Receipt digest mismatch")
        receipt = json.loads(data, object_pairs_hook=unique_object)
        require(
            type(receipt["format"]) is int and receipt["format"] == 1 and receipt["commit"] == commit,
            "Unrelated audit receipt",
        )
        stamp = datetime.fromisoformat(receipt["auditedAt"])
        require(stamp.tzinfo == UTC and stamp <= now, "Invalid audit time")
    except (OSError, KeyError, TypeError, ValueError):
        return result
    result.update(auditedAt=receipt["auditedAt"], sha256=trusted)
    for kind in ("python", "npm"):
        entry = receipt.get(kind)
        if (
            not isinstance(entry, dict)
            or entry.get("lockSha256") != locks[kind]
            or "report" not in entry
            or "exitCode" not in entry
        ):
            continue
        try:
            require(type(entry["exitCode"]) is int, "Invalid audit exit code")
            if kind == "python":
                require("error" not in entry["report"], "Failed Python scan")
                proc = subprocess.CompletedProcess([], entry["exitCode"], json.dumps(entry["report"]))
                with redirect_stderr(io.StringIO()) as warnings:
                    policy["verify"](proc, runtime, now.date())
                if warnings.getvalue():
                    result["warning"] = "Pillow 13.0.0 CVE-2026-137940"
                    print(
                        f"::warning::{result['warning']} (Python exception until {policy['REVIEW_BY']} UTC)"
                    )
            else:
                verify_npm(entry, packages)
        except (AttributeError, KeyError, TypeError, ValueError):
            result[kind] = "failed"
        else:
            result[kind] = "passed"
    return result


def verify_audit():
    root = Path.cwd()
    policy = runpy.run_path("scripts/audit-dependencies.py")
    runtime = python_inventory(root, policy)
    packages = npm_inventory(root)
    locks = {
        name: sha((root / path).read_bytes())
        for name, path in (
            ("python", "requirements.lock"),
            ("npm", "frontend/package-lock.json"),
            ("rust", "rust/Cargo.lock"),
        )
    }
    result = audit_receipt(
        Path("/work/audit.json"),
        os.environ.get("RUST_QUALITY_AUDIT_SHA256", ""),
        os.environ["CODEX_RC_RUST_COMMIT"],
        locks,
        policy,
        runtime,
        packages,
        datetime.now(UTC),
    )
    statuses = {result["python"], result["npm"]}
    Path("/work/result/audit.json").write_text(json.dumps({"locks": locks, "audit": result}, indent=2) + "\n")
    if "failed" in statuses:
        raise SystemExit("Audit rejected")
    if "incomplete" in statuses:
        print("Missing or incomplete trusted audit evidence", file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    verify_audit()
