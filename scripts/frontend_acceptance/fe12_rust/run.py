"""Replay the original FE11 checks and additional FE12 cases on private builds.

A non-zero exit means there was a failed original assertion, failed probe, or
an explicit incompatibility. Inspect the per-case evidence to distinguish them.
"""

import argparse, hashlib, json, os, subprocess, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from build import check, manifest, static_files

HERE = Path(__file__).resolve().parent
CASES = {
    "timeout": ("fe11_report_pair.py", "--wait-report"),
    "appearance12": ("appearance12.py",),
    "old-appearance": ("fe11_appearance.py",),
    "appearance": ("fe11_preferences_pair.py", "--section", "appearance"),
    "plan": ("fe11_plan_pair.py",),
    "report": ("fe11_report_pair.py",),
    "paths": ("fe11_creation_pair.py", "--case", "paths"),
    "earlier": ("fe11_activity_pair.py", "--case", "earlier"),
    "history": ("fe11_activity_pair.py", "--case", "history"),
    "start": ("fe11_task_views_pair.py", "--case", "start"),
    "steer": ("fe11_task_views_pair.py", "--case", "steer"),
    "rows": ("rows12.py",),
    "rows-narrow": ("rows12.py", "--narrow"),
    "sort": ("sort12.py",),
    "chain-earlier": ("cycle_chain.py", "earlier"),
    "chain-history": ("cycle_chain.py", "history"),
}
EXTRA = ("appearance12.py", "sort12.py", "rows12.py", "cycle_chain.py")


def command(name, binary):
    if name.startswith("entry-"):
        return ["scripts/frontend_acceptance/runtime_pair.py", "--rust-binary", str(binary)]
    script, *args = CASES[name]
    flags = (
        []
        if script in ("appearance12.py", "fe11_appearance.py", "cycle_chain.py", "sort12.py")
        else ["--rust-binary"]
    )
    where = HERE if script in EXTRA else Path("scripts/frontend_acceptance")
    return [str(where / script), *args, *flags, str(binary)]


def verify(home):
    proof = json.loads((home / "logs/provenance.json").read_text())
    group = proof["group"]
    check(group in {"C", "D"}, "Unknown group")
    exe = home / (group + "-rust")
    check(hashlib.sha256(exe.read_bytes()).hexdigest() == proof["binary"], "Rust executable has changed")
    files = manifest(home / "frontend/dist")
    check(files == json.loads((home / "logs/assets.json").read_text()), "Static resources have changed")
    check(all(proof[k] == v for k, v in static_files(files).items()), "Unexpected static manifest")
    return proof, exe


def execute(home, work, proof, binary, case):
    engine = case.removeprefix("entry-") if case.startswith("entry-") else "chromium"
    env = dict(
        os.environ,
        PLAYWRIGHT_BROWSER=engine,
        TMPDIR=str(home / "tmp"),
        PYTHONPATH="backend:tests:scripts:scripts/frontend_acceptance",
        PYTHONDONTWRITEBYTECODE="1",
    )
    cmd = [str(home / ".venv/bin/python"), "-B", *command(case, binary)]
    start = time.monotonic()
    log = work / (case + ".jsonl")
    with log.open("x") as out, (work / (case + ".err")).open("x") as err:
        proc = subprocess.run(cmd, cwd=home, env=env, stdout=out, stderr=err)
    row = {
        "group": proof["group"],
        "case": case,
        "engine": engine,
        "code": proc.returncode,
        "elapsed": round(time.monotonic() - start, 3),
    }
    return row


def report(proof, folder, outcome):
    result = dict(outcome)
    raw = (folder / (outcome["case"] + ".jsonl")).read_bytes()
    lines = [json.loads(line) for line in raw.splitlines() if line.strip()]
    observations = []
    for one in lines:
        if "engine" not in one:
            observations.append(one)
            continue
        check(
            one["engine"] == outcome.get("engine", "chromium") and one["backend"] == "rust",
            "Wrong backend or browser",
        )
        for key in ("manifestSha256", "publicFiles", "compressedFiles", "compressedSha256"):
            check(one[key] == proof[key], f"Wrong {key}")
        observations.append(
            {
                "engine": one["engine"],
                "version": one["browserVersion"],
                "checks": [j["id"] for j in one["checks"]],
                "native": [j["id"] for j in one.get("serviceChecks", [])],
                **{k: one[k] for k in ("failed", "kind", "line") if k in one},
            }
        )
    ids = [k for o in observations for k in o.get("checks", [])]
    result["sha256"] = hashlib.sha256(raw).hexdigest()
    result["observations"] = observations
    if not observations:
        result["outcome"] = "no-report"
    elif any("failed" in o for o in observations) or outcome["code"]:
        result["outcome"] = "failed"
    elif any("gap" in k or "rejected" in k for k in ids) or outcome["case"] == "appearance12":
        result["outcome"] = "capability-measured"
    else:
        result["outcome"] = "completed"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    parser.add_argument("logs", type=Path)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--case", action="append", choices=list(CASES))
    parser.add_argument("--with-entry", action="store_true")
    args = parser.parse_args()
    home = args.home.resolve()
    proof, binary = verify(home)
    jobs = args.case or list(CASES)
    if args.with_entry:
        jobs += ["entry-" + e for e in ["chromium", "firefox", "webkit"]]
    check(1 <= args.jobs <= 4 and len(jobs) == len(set(jobs)), "Use unique cases and 1–4 parallel processes")
    args.logs.mkdir(parents=True, exist_ok=False, mode=0o700)
    (args.logs / "provenance.json").write_text(json.dumps(proof, indent=2) + "\n")
    failed = False
    with ThreadPoolExecutor(max_workers=args.jobs) as pool, (args.logs / "results.jsonl").open("x") as out:
        futures = [pool.submit(execute, home, args.logs, proof, binary, key) for key in jobs]
        for future in as_completed(futures):
            row = future.result()
            evidence = report(proof, args.logs, row)
            print(json.dumps(evidence, ensure_ascii=False), file=out, flush=True)
            print(row["group"], row["case"], row["code"], row["elapsed"], evidence["outcome"], flush=True)
            failed |= evidence["outcome"] != "completed"
    check(verify(home)[0] == proof, "Artifact changed during verification")
    return int(failed)


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
