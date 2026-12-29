"""Read-only audit of one rust_regression.py batch and any targeted retries.

    python -B scripts/rust_acceptance_coverage.py RESULTS --binary FILE
        [--transcript RUN.log] [--rerun RETRY_DIR RETRY.log] ...

Capture the runner's combined stdout and stderr separately for each invocation.
Without that record the directory is an inventory only. Captures contain no
run ID or signature, so keep the original directories and transcripts together.
Every HTTP operation must have a successful model check on both Rust and Python,
including operations listed in outsidePhases. missingOnEither lists all gaps.
Exit 0 means clean first pass, 1 incomplete or failed, 2 invalid evidence,
3 complete only after explicitly recorded retries. Only stdout receives JSON.
"""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

import rust_matrix as matrix
from rust_regression import SUITES

FORMAT = "rust-acceptance-v1"
EXIT = {"passed": 0, "failed": 1, "incomplete": 1, "invalid": 2, "passed_after_rerun": 3}
RESULT = re.compile(rb"([1-9][0-9]*)/([1-9][0-9]*) ([a-z0-9_]+) exit=(0|-?[1-9][0-9]*) seconds=[0-9]+\.[0-9]")
FIELDS = {"format", "inventory", "script", "binarySha256", "observations"}


class Invalid(ValueError):
    """Only constant codes and known suite names may reach the report."""

    def __init__(self, code, suite=None):
        super().__init__(code)
        self.code, self.suite = code, suite


def require(condition, code, suite=None):
    if not condition:
        raise Invalid(code, suite)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate_json_key")
    return obj


def decode(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject_constant)
    except (json.JSONDecodeError, UnicodeError, RecursionError):
        raise Invalid("invalid_json") from None


def reject_constant(_):
    raise Invalid("invalid_json_number")


def stamp(path):
    info = path.lstat()
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def read_file(path, *, candidate=False):
    before = stamp(path)
    require(stat.S_ISREG(before[2]), "not_regular_file")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        require((info.st_dev, info.st_ino) == before[:2], "changed_input")
        if candidate:
            require(info.st_size > 0, "empty_candidate")
            result = hashlib.file_digest(stream, "sha256").hexdigest()
        else:
            require(info.st_nlink == 1 and info.st_size <= 16 * 1024 * 1024, "invalid_evidence_file")
            result = stream.read(info.st_size + 1)
            require(len(result) == info.st_size, "changed_input")
    require(stamp(path) == before, "changed_input")
    return result


def catalog():
    # Reuse the frozen mappings only. matrix.report() also audits Git history.
    keys = set(matrix.transports())
    tasks = matrix.read("gaps/tasks.jsonl")
    require(len(keys) == 114 and all(re.fullmatch(r"H[0-9]{3}", k) for k in keys), "invalid_http_catalog")
    phases = {}
    for phase, (_, count, _, _) in matrix.PHASES.items():
        selected = {
            key
            for task in tasks.values()
            if task["priority"] == phase
            for key in task["operations"]
            if key.startswith("H")
        }
        require(len(selected) == count and selected <= keys, "phase_mapping_changed")
        phases[phase] = selected
    return keys, phases


def transcript(path, digest, expected):
    """Only the parent runner records exits. Parallel completion order is arbitrary."""
    if path is None:
        return {}, None, "unverified"
    raw = read_file(path)
    lines = raw.splitlines()
    require(lines and lines[0] == b"Candidate " + digest.encode(), "runner_candidate_mismatch")
    require(raw.endswith(b"\n"), "truncated_transcript")
    exits = {}
    total = None
    failed = []
    pending = None
    for index, line in enumerate(lines[1:], 1):
        if line.startswith(b"Execution error "):
            require(pending is None, "duplicate_execution_error")
            pending = line.split(b" ", 3)[2]
            continue
        if line.startswith(b"Failed suites: "):
            require(
                index == len(lines) - 1
                and pending is None
                and failed
                and line == b"Failed suites: " + b" ".join(sorted(failed)),
                "invalid_failure_summary",
            )
            require(len(exits) == total, "premature_failure_summary")
            return exits, total, "failed"
        row = RESULT.fullmatch(line)
        require(row is not None, "invalid_runner_record")
        number, count, name, status = row.groups()
        suite = name.decode("ascii")
        code = int(status)
        require(suite in expected, "unexpected_suite")
        require(suite not in exits, "duplicate_result", suite)
        require(int(number) == len(exits) + 1 <= int(count) <= len(expected), "invalid_sequence", suite)
        require(total is None or total == int(count), "mixed_batch_sizes", suite)
        require(-127 <= code <= 255, "invalid_exit", suite)
        require(pending is None or (pending == name and code == 1), "invalid_execution_error", suite)
        pending = None
        total = int(count)
        exits[suite] = code
        if code:
            failed.append(name)
    complete = total == len(exits) and pending is None and not failed
    return exits, total, "passed" if complete else "incomplete"


def capture(path, name, digest, keys):
    obj = decode(read_file(path))
    require(isinstance(obj, dict) and set(obj) == FIELDS, "invalid_capture", name)
    require(obj["format"] == matrix.FORMAT and obj["inventory"] == matrix.CATALOG, "wrong_catalog", name)
    require(obj["binarySha256"] == digest, "wrong_candidate", name)
    require(obj["script"] == f"test_rust_{name}.py", "wrong_script", name)
    rows = obj["observations"]
    require(isinstance(rows, list), "invalid_observations", name)
    seen = set()
    for row in rows:
        require(isinstance(row, list) and len(row) == 4, "invalid_observation", name)
        key, side, kind, code = row
        require(
            isinstance(key, str)
            and key in keys
            and side in matrix.SIDES
            and type(code) is int
            and 100 <= code <= 599
            and kind == matrix.category(code, kind == "placeholder"),
            "invalid_observation",
            name,
        )
        require(tuple(row) not in seen, "duplicate_observation", name)
        seen.add(tuple(row))
    return seen


def check_v2(summary, rows, keys):
    """Registration includes denials. It cannot replace a successful model check."""
    require(isinstance(summary, dict) and set(summary) == {"python", "rust"}, "missing_v2_side")
    for side, report in summary.items():
        require(
            isinstance(report, dict)
            and type(report.get("registered")) is int
            and report.get("registered") == len(keys)
            and type(report.get("validationFirst")) is int
            and 0 <= report["validationFirst"] <= len(keys)
            and report.get("missing") == []
            and report.get("placeholders") == [],
            "invalid_v2_summary",
        )
        hist = report.get("anonymous")
        require(
            isinstance(hist, dict)
            and all(re.fullmatch(r"[1-5][0-9]{2}", k) and type(v) is int and v > 0 for k, v in hist.items())
            and sum(hist.values()) == len(keys)
            and not {"404", "405"}.intersection(hist),
            "invalid_anonymous_counts",
        )
        codes = Counter(str(code) for _, runtime, _, code in rows if runtime == side)
        require(
            {key for key, runtime, _, _ in rows if runtime == side} == keys
            and not (Counter(hist) - codes)
            and not any(kind == "placeholder" for _, _, kind, _ in rows),
            "incomplete_v2_observations",
        )


def check_upgrade(summary, digest):
    # This suite runs the Python reference directly. The separately packaged
    # predecessor has its own receipt and cannot stand in for this matrix.
    require(
        isinstance(summary, dict)
        and set(summary) == {"candidate", "candidateSha256", "backupProvider", "previousSha256", "cases"}
        and summary["candidate"] == "replacement"
        and summary["candidateSha256"] == digest
        and summary["backupProvider"] == "python-reference"
        and summary["previousSha256"] is None,
        "wrong_rehearsal_inputs",
    )
    cases = summary["cases"]
    require(isinstance(cases, list) and len(cases) == 5, "incomplete_rehearsal")
    for version, row in zip(range(25, 20, -1), cases, strict=True):
        common = {"sourceSchema", "schema", "sourceUnchanged", "route", "backups"}
        fields = common if version == 25 else common | {"personalCopied", "preview", "authorization"}
        require(
            isinstance(row, dict)
            and set(row) == fields
            and type(row["sourceSchema"]) is int
            and row["sourceSchema"] == version
            and type(row["schema"]) is int
            and row["schema"] == 25
            and row["sourceUnchanged"] is True
            and type(row["backups"]) is int,
            "invalid_rehearsal_case",
        )
        if version == 25:
            require(row["route"] == "same" and row["backups"] == 0, "unexpected_migration")
        else:
            personal = version == 24
            require(
                row["route"] == ("prepare-upgrade" if personal else "stage-restore")
                and row["backups"] == (2 if personal else 1)
                and row["personalCopied"] is personal
                and row["preview"] == "isolated"
                and row["authorization"] == "released",
                "incomplete_upgrade",
            )


def check_log(raw, name, rows, digest, size, keys):
    lines = raw.strip().splitlines()
    require(lines and raw.endswith(b"\n"), "missing_log_terminal", name)
    last = lines[-1].strip()
    require(
        not re.search(rb"(?m)^(?:Traceback \(most recent call last\):|FAILED\b|FAIL:|AssertionError:)", raw),
        "failure_in_success_log",
        name,
    )
    if name == "transfer":
        require(
            lines == [b"F24-112 isolated Rust transfer passed (explicit same-OS rehearsal)"],
            "invalid_transfer_terminal",
            name,
        )
        return None
    if name == "upgrade_rehearsal":
        require(len(lines) == 1, "invalid_upgrade_terminal", name)
        check_upgrade(decode(last), digest)
        return None
    if name in {"soak", "platform_package", "v2_contract"}:
        summary = decode(last)
        if name == "v2_contract":
            check_v2(summary, rows, keys)
            return None
        build = summary.get("build") if isinstance(summary, dict) else None
        require(
            isinstance(build, dict) and build.get("binarySha256") == digest, "log_candidate_mismatch", name
        )
        identity = tuple(build.get(field) for field in ("frontendSha256", "observerSha256"))
        require(
            all(isinstance(v, str) and re.fullmatch("[a-f0-9]{64}", v) for v in identity),
            "invalid_build_digests",
            name,
        )
        if name == "soak":
            # The standard regression suite runs the short check. Formal baseline
            # and candidate durations require their own separate evidence.
            seconds, elapsed = summary.get("durationSeconds"), summary.get("elapsedSeconds")
            require(
                summary.get("complete") is True
                and summary.get("kind") == "short"
                and type(seconds) is int
                and 12 <= seconds < 86400
                and type(elapsed) in (float, int)
                and seconds <= elapsed < seconds + 90,
                "incomplete_soak",
                name,
            )
        else:
            checks = summary.get("checks")
            require(
                type(summary.get("executableBytes")) is int
                and summary["executableBytes"] == size
                and type(summary.get("assetChecks")) is int
                and summary["assetChecks"] > 0
                and isinstance(checks, list)
                and checks
                and all(isinstance(s, str) and s for s in checks),
                "incomplete_package",
                name,
            )
        return identity
    # The catalog runners print a final operation list after the model check.
    if last.startswith(b"operations [") and last.endswith(b"]") and len(lines) > 1:
        last = lines[-2].strip()
    require(
        re.match(rb"^(?:PASS\b|OK\b)", last)
        or re.match(rb"^(?:F[0-9]{2}-|Vault restarts,).*\bpassed(?:[.;]|$)", last)
        or (
            name == "reconciliation"
            and last == b"F24-142 authorization previews match Python and refuse stale grants"
        ),
        "missing_log_terminal",
        name,
    )
    return None


def batch(directory, record, expected, digest, size, keys, builds):
    require(stat.S_ISDIR(directory.lstat().st_mode), "not_a_directory")
    contents = {p.name: stamp(p) for p in directory.iterdir()}
    allowed = {f"{s}.{ext}" for s in expected for ext in ("log", "json")}
    entries = set(contents)
    if record is not None and record.parent.samefile(directory):
        require(record.name not in allowed, "transcript_is_result")
        entries.discard(record.name)
    require(entries <= allowed, "unexpected_result_file")
    exits, total, terminal = transcript(record, digest, expected)
    logs = {n[:-4] for n in entries if n.endswith(".log")}
    files = {n[:-5] for n in entries if n.endswith(".json")}
    names = logs | files | exits.keys()
    if terminal in {"passed", "failed"}:
        require(names == exits.keys(), "results_outside_batch")
    failures = {s for s, code in exits.items() if code}
    require(not files & failures, "capture_for_failed_suite")
    observations = {}
    for name in sorted(names):
        try:
            raw = read_file(directory / f"{name}.log") if name in logs else None
            if name in files:
                rows = capture(directory / f"{name}.json", name, digest, keys)
                if raw is not None:
                    build = check_log(raw, name, rows, digest, size, keys)
                    if build is not None:
                        builds.append(build)
                    observations[name] = rows
        except Invalid as exc:
            raise Invalid(exc.code, name) from None
    require(contents == {p.name: stamp(p) for p in directory.iterdir()}, "results_changed")
    if record is not None:
        require(transcript(record, digest, expected) == (exits, total, terminal), "transcript_changed")
    passed = observations.keys() & exits.keys()
    missing = (names - logs) | (exits.keys() - failures - files)
    return {
        "terminal": terminal,
        "declared": total,
        "exits": exits,
        "failed": sorted(failures),
        "passed": sorted(passed),
        "unverified": sorted(names - exits.keys()),
        "missingEvidence": sorted(missing),
        "logOnly": sorted(logs - files),
        "captureCount": len(observations),
        "withoutObservations": sorted(name for name, rows in observations.items() if not rows),
    }, observations


def coverage(samples, keys, phases):
    rows = set().union(*samples.values())
    statuses = {k: {side: set() for side in matrix.SIDES} for k in sorted(keys)}
    for key, side, _, code in rows:
        statuses[key][side].add(code)
    sides = {}
    for side in matrix.SIDES:
        observed = {k for k, s, _, _ in rows if s == side}
        checked = {k for k, s, kind, _ in rows if s == side and kind == "checked"}
        sides[side] = {
            "checked": sorted(checked),
            "observedWithoutCheck": sorted(observed - checked),
            "unobserved": sorted(keys - observed),
        }
    both = set(sides["rust"]["checked"]) & set(sides["python"]["checked"])
    mapped = set().union(*phases.values())
    return {
        "catalogCount": len(keys),
        "coverage": sides,
        "statuses": {k: {side: sorted(v) for side, v in item.items()} for k, item in statuses.items()},
        "checkedOnBoth": sorted(both),
        "outsidePhases": sorted(keys - mapped),
        "missingOnEither": sorted(keys - both),
        "phases": {
            phase: {"expected": len(ids), "checkedOnBoth": sorted(ids & both), "missing": sorted(ids - both)}
            for phase, ids in phases.items()
        },
    }


def report(directory, binary, record=None, reruns=()):
    expected = set(SUITES)
    require(expected and len(expected) == len(SUITES), "invalid_suite_list")
    keys, phases = catalog()
    candidate = stamp(binary)
    digest = read_file(binary, candidate=True)
    builds = []
    original, samples = batch(directory, record, expected, digest, candidate[3], keys, builds)
    failures = set(original["failed"])
    missing = expected - samples.keys() - failures
    remaining = failures.copy()
    retries = []
    original_http = coverage(samples, keys, phases)
    attempted = set()
    for retry_dir, retry_record in reruns:
        require(original["terminal"] == "failed" and not original["missingEvidence"], "no_failed_batch")
        retry, replacements = batch(retry_dir, retry_record, expected, digest, candidate[3], keys, builds)
        targets = set(retry["exits"])
        require(
            retry["terminal"] in {"passed", "failed"}
            and not retry["missingEvidence"]
            and targets
            and targets <= failures
            and not targets & attempted,
            "invalid_rerun",
        )
        attempted.update(targets)
        remaining.difference_update(retry["passed"])
        samples.update(replacements)
        retries.append(retry)
    require(all(build == builds[0] for build in builds), "mixed_builds")
    require(candidate == stamp(binary) and read_file(binary, candidate=True) == digest, "changed_candidate")
    http = coverage(samples, keys, phases)
    unverified = original["terminal"] not in {"passed", "failed"}
    if remaining:
        status = "failed"
    elif unverified or missing or original["missingEvidence"] or http["missingOnEither"]:
        status = "incomplete"
    else:
        status = "passed_after_rerun" if retries else "passed"
    return {
        "format": FORMAT,
        "inventory": matrix.CATALOG,
        "binarySha256": digest,
        "status": status,
        "expectedCount": len(expected),
        "original": original,
        "missingSuites": sorted(missing),
        "reruns": retries,
        "rerunPassed": sorted(failures - remaining),
        "unresolvedFailures": sorted(remaining),
        "httpBasis": "captures_only" if unverified else "verified_exits",
        "http": http,
        **({"originalHttp": original_http} if retries else {}),
    }


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes attacker-controlled arguments.
        raise Invalid("invalid_arguments")


def main(argv=None):
    parser = Parser(prog="rust_acceptance_coverage.py", description=__doc__, allow_abbrev=False)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--binary", type=Path, required=True, action="append")
    parser.add_argument("--transcript", type=Path, action="append", help="combined runner stdout and stderr")
    parser.add_argument("--rerun", nargs=2, type=Path, action="append", default=[], metavar=("DIR", "LOG"))
    try:
        args = parser.parse_args(argv)
        require(len(args.binary) == 1 and len(args.transcript or ()) <= 1, "ambiguous_inputs")
        record = args.transcript[0] if args.transcript else None
        result = report(args.directory, args.binary[0], record, args.rerun)
    except Invalid as exc:
        result = {"format": FORMAT, "status": "invalid", "reason": exc.code}
        if exc.suite in SUITES:
            result["suite"] = exc.suite
    except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError, OverflowError):
        result = {"format": FORMAT, "status": "invalid", "reason": "unreadable_or_malformed_input"}
    print(json.dumps(result, sort_keys=True))
    return EXIT[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
