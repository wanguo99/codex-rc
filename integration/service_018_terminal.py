"""018 native WebKit replacement and Firefox paste, with separate diagnostic controls."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from types import SimpleNamespace

from batch import require
from candidate_controls import bound
from scripts.build.common import digest
import service_018 as service
from service_lab import CHANNELS, select_engine
from timing_review import change

SUITE = "terminal_browser"
CASES = {"webkit": "replacement", "firefox": "paste"}
WRAPPER = "d67598f077e36b0ca3b8ddb5c6b7835c1c92ff078f8cff275385592a549be6aa"


def browser(raw, engine, observe):
    text = select_engine(
        SUITE,
        raw,
        engine,
        paste=observe and engine == "firefox",
        observe_close=observe and engine == "webkit",
    ).decode()
    if observe and engine == "firefox":
        # Measure whether the constructor supplied the original text before repairing the event.
        text = change(
            text,
            "    if (ev.clipboardData?.getData('text/plain') !== text)\n",
            """    const intact = ev.clipboardData?.getData('text/plain') === text
    if (!intact)
""",
        )
        text = change(text, "    el.dispatchEvent(ev)", "    el.dispatchEvent(ev)\n    return Number(intact)")
        text = change(
            text,
            "    await dispatchPaste(pane, text)",
            "    console.error('INT paste', await dispatchPaste(pane, text))",
        )
    return text.encode()


def outcomes(log, engine, observe, candidate_only=False):
    active = None
    case = CASES[engine]
    facts = {
        name: dict(started=False, completed=False, sockets=[], originalPaste=[])
        for name in ("Python", "Rust")
    }
    for line in log.splitlines():
        if line in ("Python " + case, "Rust " + case):
            side = line.split()[0]
            require(
                not active
                and not facts[side]["started"]
                and (side == "Rust" if candidate_only else side == "Python" or facts["Python"]["completed"]),
                "Out of order",
            )
            active = facts[side]
            active["started"] = True
        elif line.startswith("PASS ") and line.endswith(" " + case):
            require(
                active
                and line in ("PASS Python " + case, "PASS Rust " + case)
                and active is facts[line.split()[1]],
                "Mismatched completion",
            )
            active["completed"] = True
            active = None
        elif line.startswith("INT "):
            require(active and observe, "Orphan diagnostic")
            if engine == "webkit":
                codes = re.fullmatch(r"INT replacement ([01]) (\d+) ([01])", line)
                require(codes and not active["sockets"], "Invalid socket evidence")
                active["sockets"] = list(map(int, codes.groups()))
            else:
                require(line in ("INT paste 0", "INT paste 1"), "Invalid synthetic input evidence")
                active["originalPaste"].append(int(line[-1]))
    if observe:
        for row in facts.values():
            if not row["completed"]:
                continue
            if engine == "webkit":
                require(len(row["sockets"]) == 3 and row["sockets"][2] == 1, "Missing close proof")
            else:
                require(len(row["originalPaste"]) == 5, "Verify five synthetic events")
    return facts


def execute(opts, engine, observe, candidate_only=False):
    case = CASES[engine]
    selection = ["--case", case]
    if candidate_only:
        selection.append("--candidate-only")
    directive = f"driver.OPTIONS[{SUITE!r}] = {selection!r}\ndriver.main()"
    register = change(service.REGISTER, "driver.main()", directive)
    command = bound(service.command, REGISTER=register)

    def stage(*args):
        lab = service.stage(*args)
        wrapper = lab / "scripts/test_rust_terminal_browser.py"
        require(digest(wrapper) == WRAPPER, "Review verification wrapper")
        path = lab / "scripts" / CHANNELS[SUITE][0]
        path.write_bytes(browser(path.read_bytes(), engine, observe))
        return lab

    launch = bound(service.run, execute=bound(service.execute, stage=stage, command=command))
    status = launch(opts)
    folder = opts.output
    report = json.loads((folder / "service.json").read_text())
    log = folder / "captures/terminal_browser.log"
    facts = outcomes(log.read_text(), engine, observe, candidate_only)
    require(
        status or (facts["Rust"]["completed"] and (candidate_only or facts["Python"]["completed"])),
        "Incomplete browser proof",
    )
    accepted = not status and all(not r["sockets"] or r["sockets"] == [1, 0, 1] for r in facts.values())
    row = {k: v for k, v in report.items() if k not in ("results", "suites")}
    row.update(
        engine=engine,
        case=case,
        observe=observe,
        candidateOnly=candidate_only,
        accepted=accepted,
        steps=facts,
        selector=sha256(register.encode()).hexdigest(),
        probe=digest(folder / "lab/scripts" / CHANNELS[SUITE][0]),
        detail=digest(log),
        adapter=digest(Path(__file__)),
    )
    return row


def run(args):
    folder = args.output.absolute()
    require(
        folder.resolve() == folder
        and folder.is_relative_to(service.ROOT / ".local")
        and not folder.is_relative_to(args.matrix.absolute()),
        "Private output required",
    )
    folder.mkdir(mode=0o700)
    failed = False
    with (folder / "terminal.jsonl").open("x") as stream:
        for engine in args.engines:
            for observe in (False, True):
                options = SimpleNamespace(
                    matrix=args.matrix,
                    pair=args.pair,
                    suite=[SUITE],
                    browsers=args.browsers,
                    output=folder / (engine + ("-observed" if observe else "-original")),
                )
                row = execute(options, engine, observe)
                print(json.dumps(row, separators=(",", ":")), file=stream, flush=True)
                failed |= not row["accepted"]
                if row["steps"]["Python"]["started"] and not row["steps"]["Rust"]["started"]:
                    options.output = options.output.with_name(options.output.name + "-rust")
                    direct = execute(options, engine, observe, candidate_only=True)
                    print(json.dumps(direct, separators=(",", ":")), file=stream, flush=True)
                    failed |= not direct["accepted"]
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pair", required=True, choices=("C", "D"))
    parser.add_argument("--engines", nargs="+", choices=tuple(CASES), default=list(CASES))
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(parser.parse_args()))
