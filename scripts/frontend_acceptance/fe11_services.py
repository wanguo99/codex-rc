"""Run the current FE11 positive scenarios independently of archived negative tests.

Each process receives only fixed arguments. The scripts launch temporary services
with synthetic targets. Keep the detailed logs in the private run directory.
A complete observation can describe a gap. It is not a verdict for a W.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from fe11_replay_review import observations
from matrix import ROOT, require
from pair_evidence import ENGINES, resources, summarize
from run_pairs import capture


# Registration fixtures exercise their own viewport(s). All other inputs
# have independent normal and narrow runs.
SUITES = {
    "clients": ("",),
    "plan": ("",),
    "goal": (
        "mode",
        "lifecycle",
        "receipt",
        "quiet",
        "usage",
        "launch",
        "switch",
        "adopt-default",
        "adopt-paused",
        "adopt-start",
        "attachment",
        "unbound",
    ),
    "preflight": ("",),
    "tool": ("workspace", "connection"),
    "report": ("", "timeout"),
    "preferences": ("order", "appearance"),
    "capability": ("activity", "children", "receipts-distinct", "receipts-same"),
    "activity": ("earlier", "history", "outputs"),
    "interaction": ("popup", "inline", "topics", "mcp", "writeStdin"),
    "registry": (
        "account",
        "links",
        "invitations",
        "administration",
        "members",
        "recovery",
        "deadline",
        "invite-delivery",
        "recovery-delivery",
        "link-entry",
    ),
}


@dataclass(frozen=True)
class Probe:
    backend: str
    suite: str
    variant: str
    narrow: bool
    env = ()

    @property
    def name(self):
        return "-".join(filter(None, [self.suite, self.variant, "narrow" if self.narrow else "default"]))

    @property
    def entry(self):
        return f"fe11_{self.suite}_pair"

    @property
    def script(self):
        return Path("scripts/frontend_acceptance") / (self.entry + ".py")

    @property
    def args(self):
        if not self.variant:
            flags = ()
        elif self.suite == "report":
            flags = ("--wait-report",) if self.variant == "timeout" else ("--observe-main-gap",)
        else:
            flags = ("--section" if self.suite == "preferences" else "--case", self.variant)
        return flags + (("--narrow",) if self.narrow else ())


# Separate full runs keep the original 234/228-case comparison reproducible.
SUPPLEMENT = {
    "delivery": (
        "shortcuts-enter",
        "shortcuts-control",
        "shortcuts-meta",
        "shortcuts-alt",
        "echo-before",
        "echo-after",
        "echo-lost",
        "echo-text",
        "echo-many",
        "echo-other",
        "echo-unknown",
        "retry-pointer",
        "retry-enter",
        "retry-replaced",
        "retry-updated",
        "scope-revision",
        "scope-binding",
        "scope-permission",
        "scope-session",
        "scope-epoch",
    ),
    "panels": ("context", "forms"),
    "uploads": ("",),
    "catalog": ("batch", "round", "recovery", "manage", "review", "search", "inspection"),
    "pending": ("expand", "stack", "revision", "queue", "dismissal", "coalesced", "delivery"),
    "creation": ("paths", "targets", "receipts", "followup", "directories"),
    "task_views": ("entries", "navigation", "parent", "child", "follow", "start", "steer"),
    "archives": ("pins", "copy"),
}


# Fresh contexts and restart use dedicated service processes. Keep the two
# earlier suites and their recorded sizes unchanged.
RETENTION = {"retention": ("",), "selection": ("",)}


def probes(group, supplement=False, retention=False, drained=False):
    require(sum((supplement, retention, drained)) <= 1, "Choose one service set")
    if drained:
        require(group in ("A", "B"), "The WebSocket shutdown diagnostic requires Python")
        for narrow in (False, True):
            yield Probe("python", "retention", "drained", narrow)
        return
    suites = RETENTION if retention else SUPPLEMENT if supplement else SUITES
    service = "python" if group in ("A", "B") else "rust"
    for suite, variants in suites.items():
        if group == "A" and suite == "report":
            # Strict and timeout checks must run even if this extra counterexample passes.
            variants = (*variants, "early-end")
        for variant in variants:
            for narrow in (False,) if suite == "registry" else (False, True):
                yield Probe(service, suite, variant, narrow)


def observe(probe, engine, folder, binary, assets):
    started = time.monotonic()
    result = {"name": probe.name, "engine": engine, "args": probe.args}
    try:
        raw = capture(probe, engine, folder, binary)
        version = raw[0]["browserVersion"]
        reports = summarize(probe, engine, raw, assets, version)
        checks = list(observations(ROOT, reports))
        require(checks, "Empty result")
        result.update(status="observed", version=version, checks=checks, limits=reports[0]["limits"])
    except (IndexError, KeyError, ValueError, TypeError, OSError, subprocess.SubprocessError) as exc:
        # Reject the entire scenario. Never print the raw failure or any partial checks.
        result.update(status="failed", reason=type(exc).__name__)
    result["elapsed"] = round(time.monotonic() - started, 3)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=list("ABCD"))
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--engine", choices=ENGINES, action="append")
    sets = parser.add_mutually_exclusive_group()
    sets.add_argument("--supplement", action="store_true", help="Run the separate 306 supplemental jobs")
    sets.add_argument("--retention", action="store_true", help="Run the 12 restart and dual-device jobs")
    sets.add_argument("--drained", action="store_true", help="Six separate Python shutdown controls")
    parser.add_argument("--suite", choices=tuple(SUITES | SUPPLEMENT | RETENTION), action="append")
    parser.add_argument("--case", action="append", help="exact probe name from --list")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    inputs = [
        p
        for p in probes(args.group, args.supplement, args.retention, args.drained)
        if not args.suite or p.suite in args.suite
    ]
    require(not set(args.suite or ()) - {p.suite for p in inputs}, "Unknown suite for this set")
    names = {p.name for p in inputs}
    require(not set(args.case or ()) - names, "Unknown input")
    engines = args.engine or ENGINES
    require(len(engines) == len(set(engines)), "Duplicate engine")
    jobs = [(p, e) for p in inputs if not args.case or p.name in args.case for e in engines]
    if args.list:
        for probe, engine in jobs:
            print(probe.name, engine, probe.script, *probe.args)
        return 0
    require(__debug__ and os.geteuid() != 0 and 1 <= args.jobs <= 6, "Invalid execution settings")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    require((binary is not None) == (args.group in ("C", "D")), "Backend mismatch")
    assets = resources(ROOT / "frontend/dist")
    local = ROOT / ".local"
    local.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=f"fe11-{args.group}-", dir=local))
    snapshot = dict(group=args.group, selected=len(jobs), **assets)
    if args.supplement:
        snapshot["supplement"] = True
    if args.retention:
        snapshot["retention"] = True
    if args.drained:
        snapshot["drained"] = True
    if binary:
        snapshot["rustSha256"] = sha256(binary.read_bytes()).hexdigest()
    (folder / "snapshot.json").write_text(json.dumps(snapshot))
    print(folder.relative_to(ROOT), len(jobs), assets["manifestSha256"], flush=True)
    failed = 0
    with (
        (folder / "results.jsonl").open("x") as report,
        ThreadPoolExecutor(max_workers=args.jobs) as pool,
    ):
        futures = [pool.submit(observe, p, e, folder, binary, assets) for p, e in jobs]
        for future in as_completed(futures):
            row = future.result()
            print(json.dumps(row, ensure_ascii=False), file=report, flush=True)
            if row["status"] != "observed":
                failed += 1
            print(row["name"], row["engine"], row["status"], len(row.get("checks", ())), flush=True)
    require(assets == resources(ROOT / "frontend/dist"), "Assets changed")
    if binary:
        require(snapshot["rustSha256"] == sha256(binary.read_bytes()).hexdigest(), "Binary changed")
    print(len(jobs), failed, flush=True)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
