"""Isolated paired runs with a durable input journal. Keep the frozen paired/rollup formats."""

import argparse
from contextlib import contextmanager, redirect_stdout
from io import StringIO
from itertools import product
import inspect
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns
from types import SimpleNamespace
from uuid import uuid4

from batch import ROOT, require
from candidate_controls import bound
import paired
import rollup
import replay_trace
import replay_refresh
from scripts.build.common import digest

RUNTIME = "edc0df5314638dfe35a6ea716ec518ca48f69d3b1694712ddf3b1352795ff39e"
CLUES = {
    "alreadyHandled": b"already handled",
    "closed": b"has been closed",
    "routeFetch": b"route.fetch:",
    "routeFulfill": b"route.fulfill:",
    "timeout": b"TimeoutError",
    "uncaught": b"triggerUncaughtException",
    "assertion": b"AssertionError",
    "connectionReset": b"ECONNRESET",
    "socketPath": b"AF_UNIX path too long",
    "storageFull": b"No space left on device",
}
FIELDS = ("group", "case", "engine", "view")


def parser(description):
    cli = argparse.ArgumentParser(description=description, allow_abbrev=False)
    for key in ("pins", "matrix", "output"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.set_defaults(explain=False)
    return cli


def selection(args, cases):
    for key, options in zip(
        ("groups", "cases", "engines", "views"),
        (tuple("ABCD"), cases, paired.ENGINES, ("desktop", "touch")),
        strict=True,
    ):
        values = getattr(args, key)
        require(values and len(set(values)) == len(values) and set(values) <= set(options), "Invalid " + key)
    require(all(re.fullmatch(r"[a-z0-9-]+", c) for c in args.cases), "Unsafe scenario name")
    return list(product(args.groups, dict.fromkeys(["clients", *args.cases]), args.engines, args.views))


def observe_runtime(src):
    """Observe Node's private pipe after existing selectors finish checking the original hashes."""
    path = src / "scripts/frontend_acceptance/runtime_pair.py"
    require(digest(path) == RUNTIME, "Review changed runtime")
    marker = "    if not output:\n"
    body = path.read_text()
    require(body.count(marker) == 1, "Unknown report boundary")
    observer = (
        "    clues = [k for k, v in " + repr(CLUES) + ".items() if v in _]\n"
        "    print('RC_NODE ' + json.dumps([process.returncode, bool(output), clues]),"
        " file=__import__('sys').stderr, flush=True)\n"
    )
    path.write_text(body.replace(marker, observer + marker))


def runtime_temp(parent):
    # Linux sockaddr_un has 108 bytes including the terminator. Reserve space
    # for the private subdirectories and socket created by the SSH fixture.
    root = parent if len(os.fsencode(parent)) <= 40 else "/tmp"
    return TemporaryDirectory(prefix="rc-", dir=root)


def diagnostics(errors):
    clues = [k for k, v in CLUES.items() if v in errors]
    for line in errors.splitlines():
        if line.startswith(b"RC_NODE "):
            try:
                code, output, labels = json.loads(line[8:])
                if (
                    type(code) is int
                    and type(output) is bool
                    and isinstance(labels, list)
                    and set(labels) <= CLUES.keys()
                ):
                    return dict(nodeExit=code, nodeOutput=output, clues=labels, wrapperClues=clues)
            except (ValueError, TypeError, UnicodeError):
                continue
    return dict(clues=clues)


@contextmanager
def interruptible():
    def stop(*_):
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGTERM, stop)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


def execute(command, **kwargs):
    """A fresh session lets interruption clean up only children of this probe."""
    with subprocess.Popen(command, start_new_session=True, **kwargs) as job:
        try:
            code = job.wait()
        finally:
            try:
                os.killpg(job.pid, signal.SIGTERM)
                if job.poll() is None:
                    job.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            except ProcessLookupError:
                pass
            try:
                os.killpg(job.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    return subprocess.CompletedProcess(command, code)


class Journal:
    def __init__(self, output, keys):
        self.output = output
        self.keys = keys
        self.run = uuid4().hex
        self.done = set()
        self.active = None
        self.failed = False
        self.phase = "source"
        self.data = {"attempt": self.run, "inputs": [list(k) for k in keys], "groups": {}}

    def save(self, state):
        path = self.output / "run.json"
        self.data.update(state=state, phase=self.phase)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.data, sort_keys=True, indent=2) + "\n")
        temp.replace(path)

    def emit(self, key, state, **details):
        require(key in self.keys and key not in self.done, "Unknown or repeated input")
        require(self.active is None or (self.active == key and state != "started"), "Unfinished input")
        row = dict(zip(FIELDS, key, strict=True))
        row.update(attempt=self.run, state=state, phase=self.phase, **details)
        with (self.output / "attempts.jsonl").open("a") as log:
            print(json.dumps(row, separators=(",", ":")), file=log)
        if state == "started":
            self.active = key
        else:
            self.done.add(key)
            self.failed |= state != "passed"
            self.active = None

    def finish(self, interrupted=False):
        if self.active:
            self.emit(self.active, "interrupted" if interrupted else "tool-error")
        for key in self.keys:
            if key not in self.done:
                self.emit(key, "not-run")
        # Keep the original observation, but never expose a partial or rejected
        # run as a complete input to the old rollup collector.
        ledger = self.output / "results.jsonl"
        if (interrupted or self.failed) and ledger.exists():
            ledger.rename(self.output / "base-results.jsonl")
        self.save("interrupted" if interrupted else "failed" if self.failed else "finished")


class FixtureCache:
    """Reuse one clean offline installation per Web source within this invocation only."""

    def __init__(self, base, groups):
        self.base = Path(base)
        self.groups = groups
        self.copies = {}

    def prepare(self, folder, target, version, group, matrix, browsers, proof):
        web = "frontend" if group in "AC" else "rust-frontend"
        key = (version["batch"], web, version["sources"][web]["tree"], proof["frontendSha256"])
        if key in self.copies:
            clean, env = self.copies[key]
            src = folder / "src"
            shutil.copytree(clean, src, symlinks=True)
            for name in ("home", "tmp"):
                (folder / name).mkdir()
            return src, env | {"HOME": str(folder / "home"), "TMPDIR": str(folder / "tmp")}, True
        src, env = paired.prepare(folder, target, version, group, matrix, browsers)
        if sum((g in "AC") == (group in "AC") for g in self.groups) > 1:
            clean = self.base / group
            shutil.copytree(src, clean, symlinks=True)
            self.copies[key] = clean, env.copy()
        return src, env, False


def tool_digests(hooks):
    """Include the CLI even when every callback was bound from another driver."""
    recorder = Path(replay_trace.__file__)
    files = [
        Path(__file__),
        Path(paired.__file__),
        Path(rollup.__file__),
        recorder,
        recorder.with_suffix(".mjs"),
        Path(replay_refresh.__file__),
    ]
    entry = getattr(sys.modules.get("__main__"), "__file__", None)
    if entry:
        path = Path(entry).absolute()
        # Do not publish launchers outside the integration tree, including test runners.
        if path.parent == Path(__file__).resolve().parent:
            require(
                path == path.resolve(strict=True) and re.fullmatch(r"[a-zA-Z0-9_-]+\.py", path.name),
                "Unverified integration entry",
            )
            files.append(path)
    files.extend(Path(inspect.getfile(hook)) for hook in hooks if hook is not None)
    tools = {}
    for path in files:
        source = path.resolve(strict=True)
        require(tools.setdefault(path.name, source) == source, "Ambiguous tool source")
        require(
            path.absolute() == source
            and source.parent == Path(__file__).resolve().parent
            and source.is_file()
            and re.fullmatch(r"[A-Za-z0-9_-]+\.(?:py|mjs)", source.name),
            "Unverified replay tool",
        )
    return {name: digest(path) for name, path in tools.items()}


def run(args, *, prepare_extra=None, select_goals=None, cases=None, assess=None):
    """Use paired's immutable source checks, fixture selection, ledger and failure exit contract."""
    os.umask(0o077)
    commands = paired.CASES | (cases or {})
    require(commands["clients"] == paired.CASES["clients"], "Keep the mandatory pilot")
    scenarios = list(dict.fromkeys(["clients", *args.cases]))
    output = args.output.absolute()
    root = args.matrix.absolute()
    require(output == output.resolve() and not output.is_relative_to(root), "Private output required")
    require(not output.is_relative_to(ROOT) or output.is_relative_to(ROOT / ".local"), "Keep logs private")
    journal = Journal(output, selection(args, commands))
    journal.data["tools"] = tool_digests((prepare_extra, select_goals, assess))
    claimed = False

    def claim(folder):
        nonlocal claimed
        claimed = True
        journal.save("running")
        return paired.private(folder)

    proofs = {}
    checked = set()

    def context(matrix, pins):
        journal.data.update(pins=pins)
        source = paired.context(matrix, pins)
        journal.data.update(batch=source[0]["batch"], runner=digest(Path(__file__)))
        require(
            "ranks-reads" not in scenarios or args.views == ["desktop"],
            "Keyboard read tracking requires desktop. Use ranks-receipt for touch.",
        )
        return source

    def group_check(matrix, source, group):
        journal.phase = "verify-" + group
        journal.save("running")
        target, proof = paired.checked_group(matrix, source, group)
        proofs[group] = proof, rollup.tls_files(target / "frontend/dist")
        journal.data["groups"][group] = {k: proof[k] for k in ("run", "binarySha256", "frontendSha256")}
        journal.phase = "prepare-" + group
        journal.save("running")
        return target, proof

    def prepare(folder, target, version, group, matrix, browsers):
        start = monotonic_ns()
        src, env, reused = cache.prepare(folder, target, version, group, matrix, browsers, proofs[group][0])
        journal.data["groups"][group].update(reused=reused, prepareMs=(monotonic_ns() - start) // 1000000)
        if prepare_extra:
            prepare_extra(src, scenarios, group)
        return src, env

    driver = bound(
        paired.probe,
        CASES=commands,
        summarize=lambda *values: replay_refresh.summarize(journal.data["batch"], *values),
        subprocess=SimpleNamespace(run=execute, DEVNULL=subprocess.DEVNULL),
    )

    def probe(src, env, binary, raw, group, case, engine, view, count):
        if group not in checked:
            observe_runtime(src)
            instrumented = replay_trace.install(src, root / "docs/product-inventory/contracts/web.jsonl")
            group_info = journal.data["groups"][group]
            group_info["trace"] = instrumented
            group_info["registry"] = digest(src / "scripts/frontend_acceptance/registry_fixture.mjs")
            journal.phase = "probe"
            journal.save("running")
            checked.add(group)
        key = group, case, engine, view
        journal.phase = "probe"
        journal.emit(key, "started")
        label = "-".join(key)
        transport = raw / (label + ".trace")
        start = monotonic_ns()
        # paired prints its base verdict before supplemental assertions have run.
        with (
            runtime_temp(env["TMPDIR"]) as tmp,
            TemporaryDirectory(dir=env["HOME"]) as home,
            redirect_stdout(StringIO()),
        ):
            row = driver(
                src,
                env | {"HOME": home, "TMPDIR": tmp, "RC_TRACE_PATH": str(transport)},
                binary,
                raw,
                *key,
                count,
            )
        content = (raw / (label + ".out")).read_bytes()
        errors = (raw / (label + ".err")).read_bytes()
        proof, expected = proofs[group]
        batch = journal.data["batch"]
        result = replay_refresh.verify(
            dict(row, batch=batch, run=proof["run"]), content, expected, batch, proof
        )
        report = json.loads(content) if row["assets"] else {}
        details = diagnostics(errors)
        if transport.is_file():
            events = replay_trace.check(json.loads(transport.read_bytes()), successful=row["passed"])
            details.update(events=len(events), traceSha256=digest(transport))
        if row["passed"] and journal.data["groups"][group]["trace"]:
            require(transport.is_file(), "Missing transport evidence")
        details.update(elapsedMs=(monotonic_ns() - start) // 1000000, exit=row["exit"], checks=row["checks"])
        for name in ("line", "reason", "boundary", "browser", "failure"):
            if name in result:
                details[name] = result[name]
        if not content:
            if "timeout" in details["clues"]:
                state = "timeout"
            elif b"Address already in use" in errors or b"EADDRINUSE" in errors:
                state = "port-conflict"
            elif (
                b"Connection refused" in errors
                or b"failed to start" in errors
                or {"socketPath", "storageFull"}.intersection(details["clues"])
            ):
                state = "startup-error"
            else:
                state = "no-report"
        elif not row["passed"]:
            state = "failed"
        elif assess and not assess(dict(row), report):
            state = "extra-check-failed"
        else:
            state = "passed"
        journal.emit(key, state, **details)
        print(label, state, len(row["checks"]), flush=True)
        return row

    runner = bound(
        paired.run,
        context=context,
        private=claim,
        checked_group=group_check,
        prepare=prepare,
        probe=probe,
        select_goals=select_goals or paired.select_goals,
    )
    require(not output.exists(), "Preserve the previous run")
    with interruptible(), TemporaryDirectory(prefix="rc-replay-") as cache_root:
        cache = FixtureCache(cache_root, args.groups)
        try:
            status = runner(args)
        except BaseException as error:
            if not claimed:
                if output.exists():
                    raise
                output.mkdir(mode=0o700)
            journal.data["exception"] = type(error).__name__
            journal.failed = True
            journal.finish(isinstance(error, KeyboardInterrupt))
            raise
        journal.phase = "complete"
        journal.finish()
    return int(bool(status or journal.failed))


if __name__ == "__main__":
    sys.exit(bound(paired.cli, run=run)())
