"""INT-026. Repeat the observed replacement and account for WebKit page and terminal errors."""

import argparse
import json
from pathlib import Path
import re

from batch import require
from candidate_controls import bound
from scripts.build.common import digest
import service_018_terminal as terminal
from timing_review import change


def browser(raw, engine, observe):
    require(engine == "webkit" and observe, "WebKit observed replacement required")
    source = terminal.browser(raw, engine, observe).decode()
    source = change(
        source,
        "let blocked = false",
        "let blocked = false\nlet pages=0, consoles=0, channelErrors=0",
    )
    source = change(
        source,
        "  page.setDefaultTimeout(12000)",
        """  page.on('pageerror',()=>++pages)
  page.on('console',m=>{if(m.type()==='error')++consoles})
  page.setDefaultTimeout(12000)""",
    )
    source = change(
        source,
        "    sockets.push(ws)",
        "    sockets.push(ws)\n    ws.on('socketerror',()=>++channelErrors)",
    )
    return change(
        source,
        "  await browser.close()",
        """  await browser.close()
  console.error('PROBE replacement',pages,consoles,channelErrors)""",
    ).encode()


def readback(text, steps):
    current = None
    result = {}
    for line in text.splitlines():
        if line in ("Python replacement", "Rust replacement"):
            current = line.split()[0]
        elif line.startswith("PROBE replacement"):
            fields = re.fullmatch(r"PROBE replacement (\d+) (\d+) (\d+)", line)
            require(fields and current and current not in result, "Unattributed browser errors")
            result[current] = dict(
                zip(("page", "console", "terminal"), map(int, fields.groups()), strict=True)
            )
        elif line.startswith("PASS "):
            current = None
    for name, step in steps.items():
        if step["completed"]:
            require(name in result, "Missing browser observation")
    return result


def run(args):
    args.suite = [terminal.SUITE]
    result = bound(terminal.execute, browser=browser)(args, "webkit", True)
    log = args.output / "captures/terminal_browser.log"
    require(result["detail"] == digest(log), "Different observation log")
    observed = readback(log.read_text(), result["steps"])
    result.update(
        errors=observed,
        accepted=result["accepted"] and not any(sum(o.values()) for o in observed.values()),
        observer=digest(Path(__file__)),
    )
    with (args.output / "close.json").open("x") as f:
        print(json.dumps(result, separators=(",", ":")), file=f)
    print(args.pair, observed, result["accepted"])
    return int(not result["accepted"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pair", choices=("C", "D"), required=True)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(parser.parse_args()))
