"""Run the pinned FE13 archive auditor offline and export bounded, de-identified observations."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, read_pins
from evidence import context, checked_group
from paired import ENGINES
from rollup import tls_files
from scripts.build.artifacts import manifest
from scripts.build.common import digest, require

JOB = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{1,99}")
W = re.compile(r"W[0-9]{2}-[0-9]{3}")
SHA = re.compile(r"[0-9a-f]{64}")
STAGE = re.compile(r"(?:W[0-9]{2}-[0-9]{3}|FE[0-9]+)[a-zA-Z0-9._-]*|start|login|browser|native|service")
KINDS = {"assertion", "native", "python-check", "dispatch-label", "negative-label", "order-trace", "derived"}
FLAGS = {"negative-text", "trigger-text", "controlled-text"}


def check_lab(matrix, pins, checkout, group, runs):
    require(
        git(checkout, "rev-parse", "HEAD").decode().strip() == pins[FE]
        and not git(checkout, "branch", "--show-current")
        and not git(checkout, "status", "--porcelain", "--untracked-files=all"),
        "Use the detached FE clone",
    )
    src = context(matrix, pins)
    path, proof = checked_group(matrix, src, group)
    key = "frontend" if group == "A" else "rust-frontend"
    binding = dict(
        batch=src[0]["batch"],
        commit=pins[FE],
        main=pins["main"],
        group=group,
        web=src[0]["sources"][key]["tree"],
        python=src[0]["sources"]["backend"]["tree"],
        run=proof["run"],
        sha256=proof["frontendSha256"],
    )
    local = checkout / ".local" / f"integration-{group}-{binding['batch']}" / ".local"
    require(
        local == local.resolve() and json.loads((local / "binding.json").read_bytes()) == binding,
        "Wrong archive",
    )
    require(
        len(set(runs)) == len(runs) > 0
        and all(
            p.resolve() == p
            and p.parent == local
            and p.name.startswith("fe13-replay-" + group + "-")
            and (p / "finished.json").is_file()
            for p in runs
        ),
        "Select complete runs in the same lab",
    )
    web = path / "frontend/dist"
    require(manifest(local.parent / "frontend/dist")["sha256"] == proof["frontendSha256"], "Changed Web")
    expected = dict(
        backend=pins["main"],
        backendTree=binding["python"],
        checkout=pins[FE],
        group=group,
        source=key,
        tree=binding["web"],
        frontend=pins["main"] if group == "A" else pins[FE],
        **tls_files(web),
    )
    return binding, expected


def audit(checkout, group, commit, runs, scratch, partial):
    """Original auditor checks every snapshot, old test reference, log hash and result."""
    python = Path(sys.executable)
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for p in ("/bin", "/lib", "/lib64", "/usr", "/etc", checkout, python.parents[1]):
        cmd.extend(["--ro-bind", p, p])
    cmd.extend(
        [
            "--tmpfs",
            "/tmp",
            "--tmpfs",
            "/etc/ssh",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--bind",
            scratch,
            "/evidence",
            "--chdir",
            checkout,
            "--",
            python,
            "-B",
            "-W",
            "error",
            "scripts/frontend_acceptance/fe13_replay_audit.py",
            "--commit",
            commit,
            "--summary",
            "/evidence/summary.json",
            "--details",
            "/evidence/details.jsonl",
            "--retry-dir",
            "/evidence",
            "--" + group.lower(),
            *runs,
        ]
    )
    if not partial:
        cmd.append("--require-all")
    env = dict(
        PATH="/usr/bin:/bin",
        HOME="/tmp",
        TMPDIR="/tmp",
        LANG="C.UTF-8",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH="backend:tests:scripts:scripts/frontend_acceptance",
    )
    code = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL).returncode
    require(code in (0, 1), "Missing or quarantined archive evidence")
    summary = json.loads((scratch / "summary.json").read_bytes())
    require(
        summary["exit"] == code
        and summary["requireAll"] is (not partial)
        and summary["checkout"] == commit
        and set(summary["groups"]) == {group},
        "Audit receipt differs",
    )
    return summary


def observation(item):
    job = item["job"]
    require(
        JOB.fullmatch(job) and item["engine"] in ENGINES and job.endswith("-" + item["engine"]),
        "Unexpected archived job",
    )
    result = {k: item[k] for k in ("job", "engine", "run", "line", "status", "rawSha256", "logSha256")}
    require(
        all(SHA.fullmatch(result[key]) for key in ("rawSha256", "logSha256"))
        and all(type(result[key]) is int and result[key] > 0 for key in ("line", "run")),
        "Invalid pointer",
    )
    if "version" in item:
        require(re.fullmatch(r"[0-9]+(?:[.][0-9]+){0,4}", item["version"]), "Invalid browser")
        result["version"] = item["version"]
    if item["status"] == "observed":
        require(
            item["matched"] == [0] and item["reason"] is None and "version" in result,
            "Missing reference match",
        )
    else:
        require(
            item["status"] == "failed"
            and item["reason"]
            in ("capture", "invalid-report", "worker-timeout", "earlier-oracle", "different-oracle"),
            "Invalid failure",
        )
        result["reason"] = item["reason"]
        if re.fullmatch(r"[a-z][a-z0-9-]{0,48}", item.get("failure", "")):
            result["failure"] = item["failure"]
        detail = [x for x in item.get("failedReports", []) if STAGE.fullmatch(x.get("stage", ""))]
        if detail:
            result["stage"] = detail[0]["stage"]
        if type(item.get("lineNumber")) is int:
            result["sourceLine"] = item["lineNumber"]
    return result


def compact(path, summary, group):
    """Do not count prior assertions in a failed job or attribute an indirect label to the browser."""
    jobs, runs, history, inputs, pairs = [], [], defaultdict(list), {}, {}
    by_run = defaultdict(dict)
    with path.open() as stream:
        require(json.loads(next(stream)) == dict(record="summary", **summary), "Inconsistent archive summary")
        for line in stream:
            item = json.loads(line)
            kind = item["record"]
            if kind == "input":
                require(JOB.fullmatch(item["job"]) and item["job"] not in inputs, "Bad archived input")
                labels = sorted(set(item["sources"][0]["labels"]))
                require(all(W.fullmatch(w) for w in labels), "Bad archived expectation")
                inputs[item["job"]] = labels
            elif kind == "run":
                require(
                    "invalid" not in item
                    and item["group"] == group
                    and item["run"] == len(runs) + 1
                    and item["selected"] == item["received"] > 0
                    and all(SHA.fullmatch(item[key]) for key in ("resultsSha256", "snapshotSha256")),
                    "Incomplete run",
                )
                runs.append(
                    {k: item[k] for k in ("run", "received", "failures", "snapshotSha256", "resultsSha256")}
                )
            elif kind == "attempt":
                entry = observation(item)
                index = by_run[entry["run"]]
                require(
                    item["group"] == group
                    and entry["run"] == len(runs)
                    and entry["job"] not in index
                    and entry["line"] == len(index) + 1,
                    "Different or duplicate archive attempt",
                )
                index[entry["job"]] = entry["status"]
                history[entry["job"]].append(entry)
                jobs.append(entry)
            elif kind == "check":
                require(
                    jobs
                    and jobs[-1]["status"] == "observed"
                    and item["group"] == group
                    and all(item[k] == jobs[-1][k] for k in ("engine", "run", "line", "job")),
                    "Check without observation",
                )
                category = item["kind"]
                require(category in KINDS and set(item.get("flags", [])) <= FLAGS, "Unknown classification")
                if "w" in item:
                    w = item["w"]
                    require(W.fullmatch(w), "Bad interaction")
                    classes = jobs[-1].setdefault("labels", {})
                    for name in (category, *item.get("flags", [])):
                        classes.setdefault(name, set()).add(w)
            else:
                require(kind == "pair" and item["job"] not in pairs, "Unknown or duplicate archive record")
                pairs[item["job"]] = item[group]
    data = summary["groups"][group]
    require(
        data["expected"] == 2556
        and inputs.keys() == history.keys() == pairs.keys()
        and len(history) == data["present"] == (2556 if summary["requireAll"] else len(inputs))
        and runs
        and summary["exit"] == int(any(row["failures"] for row in runs)),
        "Incomplete job record",
    )
    for row in runs:
        index = by_run[row["run"]]
        require(
            len(index) == row["received"] and Counter(index.values())["failed"] == row["failures"],
            "Different attempt counts",
        )
    for name, series in history.items():
        require(
            pairs[name]
            == dict(
                latest=series[-1]["status"], attempts=[[r["run"], r["line"], r["status"]] for r in series]
            ),
            "Inconsistent failure or retry history",
        )
    for entry in jobs:
        if entry["status"] == "failed":
            # References aid triage. A failed invocation does not assert any of them.
            entry["affected"] = inputs[entry["job"]]
        else:
            entry["labels"] = {n: sorted(ids) for n, ids in entry.get("labels", {}).items()}
    return runs, jobs, history


def publish(dst, group, binding, summary, runs, jobs, history, retry, partial):
    expected = {"A": 2556, "B": 2556, "C": 2283, "D": 2283}[group]
    require(
        partial is not summary["requireAll"]
        and (partial or (len(history) == expected and runs[0]["received"] == expected)),
        "Full first attempt required",
    )
    distinct = defaultdict(set)
    first, latest = Counter(), Counter()
    for attempts in history.values():
        first[attempts[0]["status"]] += 1
        latest[attempts[-1]["status"]] += 1
        for category, labels in attempts[-1].get("labels", {}).items():
            distinct[category].update(labels)
    require(
        sorted(retry) == sorted(job for job, rows in history.items() if rows[-1]["status"] == "failed"),
        "Retry list differs",
    )
    public = dict(
        **binding,
        partial=partial,
        expected=expected,
        present=len(history),
        first=first,
        latest=latest,
        retryAfterFailure=sum(
            rows[0]["status"] == "failed" and rows[-1]["status"] == "observed" for rows in history.values()
        ),
        runs=runs,
        archiveExit=summary["exit"],
        distinctLatest={k: len(v) for k, v in distinct.items()},
    )
    dst.mkdir(mode=0o700)
    output = dst / "jobs.jsonl"
    with output.open("x") as f:
        for row in jobs:
            print(json.dumps(row, sort_keys=True, separators=(",", ":")), file=f)
    public.update(
        jobsSha256=digest(output),
        retrySha256=sha256(("\n".join(retry) + "\n" if retry else "").encode()).hexdigest(),
    )
    with (dst / "summary.json").open("x") as f:
        print(json.dumps(public, sort_keys=True, indent=2), file=f)
    print(group, len(jobs), "attempts", dict(first), dict(latest), len(retry), "pending review")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("pins", "matrix", "checkout", "dest"):
        parser.add_argument(key, type=Path)
    parser.add_argument("group", choices=("A", "B"))
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument("--partial", action="store_true", help="Allow a private trial subset only")
    parser.add_argument("--retry-dir", type=Path, required=True)
    a = parser.parse_args()
    os.umask(0o077)
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Private unprivileged venv only")
    check = a.checkout.resolve(strict=True)
    pins = read_pins(a.pins)
    matrix = a.matrix.resolve(strict=True)
    retry_dir = a.retry_dir.resolve(strict=True)
    require(not any(retry_dir.is_relative_to(d) for d in (check, matrix, ROOT)), "Private retry folder")
    require(not a.partial or not a.dest.resolve().is_relative_to(ROOT), "Do not publish a partial trial")
    runs = [path.absolute() for path in a.runs]
    binding, expected = check_lab(matrix, pins, check, a.group, runs)
    with TemporaryDirectory(dir=retry_dir) as temp:
        work = Path(temp)
        summary = audit(check, a.group, pins[FE], runs, work, a.partial)
        source = summary["groups"][a.group]["source"]
        require(all(expected[k] == source[k] for k in expected), "Different matrix assets")
        records, jobs, history = compact(work / "details.jsonl", summary, a.group)
        file = "retry-" + a.group + ".txt"
        retry = (work / file).read_text().splitlines()
        publish(a.dest, a.group, binding, summary, records, jobs, history, retry, a.partial)
        with (retry_dir / file).open("xb") as out:
            out.write((work / file).read_bytes())


if __name__ == "__main__":
    main()
