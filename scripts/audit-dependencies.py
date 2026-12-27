"""Run the full lockfile audit and report the temporary ImageMath exception explicitly."""

import json
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

LOCK = Path(__file__).resolve().parents[1] / "requirements.lock"
REVIEW_BY = date(2027, 1, 15)


def locked_versions():
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    versions = set()
    for line in LOCK.read_text().splitlines():
        if not line or line.startswith(("#", "--find-links ")):
            continue
        dependency = Requirement(line)
        if dependency.marker and not dependency.marker.evaluate():
            continue
        (pin,) = dependency.specifier
        if pin.operator != "==":
            raise ValueError("Expected a pinned lockfile")
        versions.add((canonicalize_name(dependency.name), pin.version))
    return versions


def verify(result, expected, today):
    report = json.loads(result.stdout)
    dependencies = report["dependencies"]
    if (
        not expected
        or len(dependencies) != len(expected)
        or any("skip_reason" in d or not isinstance(d.get("vulns"), list) for d in dependencies)
        or {(d["name"], d["version"]) for d in dependencies} != expected
    ):
        raise ValueError("Incomplete Python dependency audit")
    findings = []
    for dependency in dependencies:
        for vuln in dependency["vulns"]:
            findings.append((dependency["name"], dependency["version"], vuln["id"], vuln["fix_versions"]))
    if result.returncode == 0 and not findings:
        return
    print(json.dumps(findings), file=sys.stderr)
    # The affected module and native extension are explicitly excluded and checked
    # in every Linux build. Any published fix ends this exception immediately.
    if (
        result.returncode == 1
        and findings == [("pillow", "13.0.0", "CVE-2026-137940", [])]
        and today < REVIEW_BY
    ):
        print(
            f"::warning::Pillow 13.0.0 CVE-2026-137940 remains open. "
            f"Linux builds exclude ImageMath. Exception expires {REVIEW_BY} UTC.",
            file=sys.stderr,
        )
        return
    raise ValueError("Python dependency audit failed")


if __name__ == "__main__":
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip_audit",
            "-r",
            str(LOCK),
            "--no-deps",
            "--disable-pip",
            "--strict",
            "--progress-spinner",
            "off",
            "--format",
            "json",
            "--desc=off",
        ],
        stdout=subprocess.PIPE,
    )
    verify(result, locked_versions(), datetime.now(timezone.utc).date())
