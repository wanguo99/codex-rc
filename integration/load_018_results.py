"""Recompute the bounded workload summaries from the pinned verifiers and the actual inputs."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import os
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import BE, ROOT, require
import load_018 as runner
from prepare_matrix import extract
from scripts.build.common import digest
from service_018_retry import patch_short_probe
from verify_matrix import checked

INITIAL = "608e4e712928d1e463411c934f4c42191262aad0df4c2cf191f9d1aec4a66814"
RUST = """
import json, sys
sys.path.insert(0, sys.argv[1])
from rust_soak_evidence import input_digests,verify
d = json.load(open(sys.argv[2]))
build = d['observations']['build']
from pathlib import Path
assert all(build[k]==v for k,v in input_digests(Path(sys.argv[3]),Path(sys.argv[4])).items())
verify(d,settings=json.loads(sys.argv[5]),build=build,seconds=int(sys.argv[6]))
"""
PYTHON = """
import json, sys
sys.path.insert(0, sys.argv[1])
from soak_evidence import check_coverage
from soak_metrics import build_context
d = json.load(open(sys.argv[2]))
assert build_context()["sourceAndBundleSha256"] == d["observations"]["build"]["sourceAndBundleSha256"]
check_coverage(d)
"""
SETTINGS = dict(
    users=5,
    targets=10,
    browserClients=10,
    metadata=1000,
    intervalSeconds=1.5,
    slowTargetMs=250,
    faultIntervalSeconds=60,
    restartEvery=3,
)


def before_ceiling():
    return (
        Path(runner.__file__)
        .read_bytes()
        .replace(b'        env["GIT_CEILING_DIRECTORIES"] = str(output)\n', b"")
    )


def check_input(initial):
    after = before_ceiling()
    needle = b'"scripts", "requirements.lock"'
    require(
        after.count(needle) == 1
        and sha256(after.replace(needle, needle + b', "pyproject.toml"')).hexdigest() == INITIAL,
        "Different initial load driver",
    )
    original = checked(initial / "inputs.json")
    log = initial.with_suffix(".log")
    require(
        not (initial / "report.json").exists()
        and not (initial / "exit.json").exists()
        and b"fatal: pathspec 'pyproject.toml' did not match" in log.read_bytes()
        and original["driver"] == INITIAL,
        "Missing original preparation failure",
    )
    return original, dict(
        state="not-run", inputs=digest(initial / "inputs.json"), log=digest(log), driver=INITIAL
    )


def timing(record, stamp):
    require(
        stamp["exit"] == 0
        and stamp["seconds"]
        >= record["elapsedSeconds"]
        >= runner.LOAD["seconds"]
        == record["durationSeconds"]
        and record["complete"] is True
        and record["errors"] == []
        and record["baselineRunId"] is None
        and all(record[k] == v for k, v in SETTINGS.items()),
        "Incomplete load",
    )
    totals = record["delivery"]
    require(
        totals["expected"] == totals["matched"] + totals["coalesced"]
        and totals["matched"] > 0
        and not any(totals[k] for k in ("unexpected", "pending", "timeouts", "duplicates")),
        "Incomplete delivery",
    )


def export(work):
    first, failure = check_input(work / "load-python")
    result = dict(firstPython=failure, settings=SETTINGS, formal=False, groups={})
    for g, name in (("python", "load-retry"), ("C", "load-C"), ("D", "load-D"), ("python", "load-bound")):
        root = work / name
        stamp = checked(root / "exit.json")
        report = root / "report.json"
        require(
            stamp["report"] == digest(report) and stamp["log"] == digest(root / "work.log"),
            "Changed workload",
        )
        data = checked(report)
        timing(data, stamp)
        expected, t, _ = runner.identify(work / "matrix", g)
        extra = {}
        if g == "python":
            build = data["observations"]["build"]
            if name == "load-retry":
                expected["driver"] = sha256(before_ceiling()).hexdigest()
                require(
                    build["commit"] == "542007b2e1f15b5ebb39567e19ec0b78ae7294bb", "Unexpected outer repo"
                )
            else:
                require(build["commit"] is None, "Outer Git checkout leaked")
            require(
                build["clean"] is False and build["bundlePresent"] is False, "Unexpected release provenance"
            )
            extra = {"observerCommit": build["commit"], "sourceSha256": build["sourceAndBundleSha256"]}
            require(
                first == dict(expected, driver=INITIAL) and data["observer"] == "ASGI",
                "Different source or observer",
            )
        else:
            expected["driver"] = INITIAL
        require(checked(root / "inputs.json") == expected, "Different workload source")
        with TemporaryDirectory() as tmp:
            lab = Path(tmp) / "verify"
            scripts = lab / "scripts"
            if g == "python":
                extract(ROOT, expected["pins"]["main"], lab, ("backend", "scripts", "requirements.lock"))
                command = [PYTHON, scripts, report]
                rss = data["peakRssMiB"]
                cpu = data["cpuSeconds"]
            else:
                extract(ROOT, expected["pins"][BE], lab, ("scripts",))
                patch_short_probe(scripts, expected["matrixSource"])
                obs = data["observations"]
                require(
                    obs["build"]["binarySha256"] == expected["binary"]
                    and obs["build"]["package"] == checked(t / "backend/package-info.json")
                    and obs["build"]["frontendSha256"] == expected["bundle"],
                    "Assembled bytes differ",
                )
                command = [
                    RUST,
                    scripts,
                    report,
                    t / "backend/codex-rc",
                    t / "frontend/dist",
                    json.dumps(SETTINGS),
                    str(runner.LOAD["seconds"]),
                ]
                rss = obs["sampledRustPeakRssMiB"]
                cpu = obs["sampledRustCpuSeconds"]
            subprocess.run(
                [sys.executable, "-IB", "-c", *command],
                check=True,
                stdin=subprocess.DEVNULL,
                env={"PATH": os.defpath, "GIT_CEILING_DIRECTORIES": tmp},
            )
        require(stamp["report"] == digest(report), "Changed workload during verification")
        result["groups"]["pythonOuter" if name == "load-retry" else g] = dict(
            **extra,
            inputs=expected,
            proof=stamp,
            peakRssMiB=rss,
            cpuSeconds=cpu,
            delivery={k: v for k, v in data["delivery"].items() if type(v) is int},
            **{
                k: data[k]
                for k in ("runId", "startedAt", "finishedAt", "elapsedSeconds", "counts", "p95Ms", "observer")
            },
        )
    require(len({s["runId"] for s in result["groups"].values()}) == 4, "Reused load")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("output", type=Path)
    a = cli.parse_args()
    summary = export(a.directory.resolve(strict=True))
    with a.output.open("x") as out:
        print(json.dumps(summary, sort_keys=True, indent=2, allow_nan=False), file=out)
