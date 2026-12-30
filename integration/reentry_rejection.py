"""INT-044. Attribute one 007 D desktop rejection, without retaining error text or stack frames."""

import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import reentry_observation as obs
from goal_reentry import CONTROL, DETAIL, SCENARIO, install, probe
import paired
from scripts.build.common import digest, require

OBS_SHA = "e42407b6c25195e9893c145e8f626db0174dfe7be7f156c7f08e8b958c94624b"
MAIN = "goal_limits_pair.mjs"
# Match only the original installed lines, excluding the appended observer.
LINES = {
    "goal_reads.mjs": 46,
    "plan_fixture.mjs": 87,
    "registry_fixture.mjs": 142,
    "task_fixture_pair.mjs": 243,
}
TYPES = (
    "Error",
    "TypeError",
    "SyntaxError",
    "RangeError",
    "ReferenceError",
    "TimeoutError",
    "AssertionError",
    "AbortError",
    "TargetClosedError",
    "ProtocolError",
    "AggregateError",
    "other",
)
FLAGS = {
    "routeFetch",
    "routeFulfill",
    "routeFallback",
    "responseBody",
    "timeout",
    "closed",
    "alreadyHandled",
    "aborted",
    "disposed",
    "connectionError",
    "invalidJson",
    "protocolError",
}

# A monitor never handles the rejection. The upstream Node stderr pipe remains discarded.
# Use only a frame with the exact URL or absolute name of a pinned sibling. Neither is exported.
SAMPLE = r"""
import { writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

function rejectionLocation(stack, message) {
  const limits = __LIMITS__
  // Skip the whole multi-line error message, including text that looks like stack frames.
  const offset = stack.indexOf(message)
  if (message && (offset < 0 || stack.slice(0, offset).includes('\n'))) return {}
  const frames = stack.slice(message ? offset + message.length : 0).split('\n').slice(1)
  for (const frame of frames) {
    const data = /^\s+at (?:async )?(?:[^\n()]*\()?((?:file:\/\/\/|\/)[^\n]+):(\d+):\d+\)?$/.exec(frame)
    if (!data) continue
    const line = Number(data[2])
    for (const [script, limit] of Object.entries(limits)) {
      const url = new URL(script, import.meta.url)
      if (line >= 1 && line <= limit && (data[1] === url.href || data[1] === fileURLToPath(url))) {
        return { script, line }
      }
    }
  }
  return {}
}

function inspectRejection(error) {
  const name = error?.name
  const type = __TYPES__.includes(name) ? name : 'other'
  const message = typeof error?.message === 'string' ? error.message : ''
  const stack = typeof error?.stack === 'string' ? error.stack : ''
  const { script = null, line = null } = rejectionLocation(stack, message)
  return {
    script, line, type,
    routeFetch: /^route\.fetch:/.test(message),
    routeFulfill: /^route\.fulfill:/.test(message),
    routeFallback: /^route\.fallback:/.test(message),
    responseBody: /^(?:apiResponse|response)\.(?:json|body|text):/i.test(message),
    timeout: type === 'TimeoutError' || /\btimeout\b|timed out|ETIMEDOUT/i.test(message),
    closed: type === 'TargetClosedError' || /\b(?:page|context|browser|target|connection)\b.{0,64}\bclosed\b/i.test(message),
    alreadyHandled: /route is already handled/i.test(message),
    aborted: type === 'AbortError' || /abort(?:ed)?|cancell?ed/i.test(message),
    disposed: /disposed/i.test(message),
    connectionError: /ECONNRESET|ECONNREFUSED|EPIPE|socket hang up|net::ERR_CONNECTION_/i.test(message),
    invalidJson: type === 'SyntaxError' && /JSON|unexpected token|unexpected end/i.test(message),
    protocolError: type === 'ProtocolError' || /protocol error/i.test(message),
  }
}

function recordRejection(error, origin) {
  if (origin !== 'unhandledRejection') return
  try {
    writeFileSync('/r/rejection.json', JSON.stringify(inspectRejection(error)), { flag: 'wx' })
  } catch {}
}
"""
MARKER = "await task(async (page, activate) => {"
MONITOR = "process.once('uncaughtExceptionMonitor', recordRejection); "


def limits(case):
    require(case in (SCENARIO, DETAIL), "Unknown D re-entry case")
    return {**LINES, MAIN: 276 if case == DETAIL else 271}


def sample(case):
    return SAMPLE.replace("__LIMITS__", json.dumps(limits(case))).replace("__TYPES__", json.dumps(TYPES))


def instrument(script, case):
    """Add the monitor only after the ordinary lead and proposal control."""
    lengths = limits(case)
    require(
        script.name == MAIN
        and digest(script) == obs.SCRIPTS["CD"][case]
        and all(len(script.with_name(name).read_text().splitlines()) == n for name, n in lengths.items()),
        "Review controlled D scripts",
    )
    text = script.read_text()
    require(text.count(MARKER) == 1, "Review D entry point")
    script.write_text(text.replace(MARKER, MONITOR + MARKER) + sample(case))
    return digest(script)


def validate(data, case):
    lengths = limits(case)
    require(
        type(data) is dict
        and data.keys() == FLAGS | {"script", "line", "type"}
        and data["type"] in TYPES
        and all(type(data[k]) is bool for k in FLAGS),
        "Unexpected rejection fields",
    )
    script, line = data["script"], data["line"]
    require(
        (script is None and line is None)
        or (type(script) is str and script in lengths and type(line) is int and 1 <= line <= lengths[script]),
        "Not a pinned D source line",
    )
    return data


def diagnostic(row, work):
    name = row["case"]
    require(name in (SCENARIO, DETAIL), "Only D re-entry")
    path = work / name / "rejection.json"
    require(not path.is_symlink() and not (row["passed"] and path.exists()), "Unexpected rejection")
    if path.is_file():
        return {**row, "rejection": validate(json.loads(path.read_bytes()), name)}
    return row


def drivers():
    require(digest(Path(obs.__file__)) == OBS_SHA, "Review observer dependency")
    return {**obs.tools(), Path(__file__).name: digest(Path(__file__))}


def observe(matrix, source, browser, folder, public, details):
    target, proof = paired.checked_group(matrix, source, "D")
    require(proof == public["groups"]["D"], "Different 007 D program")
    case = DETAIL if details else SCENARIO
    cases = ("clients", case) if details else ("clients", CONTROL, case)
    result = {k: proof[k] for k in ("run", "frontendSha256", "binarySha256", "frontendFiles")}
    result["cases"] = []
    with TemporaryDirectory(dir=folder) as tmp:
        work = Path(tmp)
        src, _ = paired.prepare(work, target, source[0], "D", matrix, browser)
        result["fixtures"] = install(src, "D", details=details)
        for name in cases:
            if name == case:
                result["measuredScript"] = instrument(src / "scripts/frontend_acceptance" / MAIN, case)
            require(
                paired.manifest(src / "frontend/dist")["sha256"] == proof["frontendSha256"]
                and digest(target / "backend/codex-rc") == proof["binarySha256"],
                "Program changed",
            )
            row = probe(src, browser, target, work, "D", name, proof["frontendFiles"])
            if name == case:
                row = diagnostic(row, work)
            result["cases"].append(row)
            print("D", name, row["exit"], "rejection" in row, flush=True)
            if name == "clients" and not row["passed"]:
                break
    return result


def run(args):
    os.umask(0o077)
    require(
        args.batch == "007"
        and os.geteuid()
        and __debug__
        and sys.prefix != sys.base_prefix
        and sys.platform == "linux",
        "Only 007 in an unprivileged private Linux venv",
    )
    matrix, browser, folder = (
        args.matrix.absolute(),
        args.browsers.resolve(strict=True),
        args.output.absolute(),
    )
    require(
        folder == folder.resolve()
        and not any(folder.is_relative_to(path) for path in (matrix, browser, paired.ROOT, sys.prefix)),
        "Use new private output",
    )
    tools = drivers()
    pins = paired.read_pins(paired.ROOT / "integration/batches/007.json")
    path = paired.ROOT / "docs/acceptance/007/matrix.json"
    require(path == path.resolve() and digest(path) == obs.MATRIX_007, "Review 007 matrix")
    public = json.loads(path.read_bytes())
    source = paired.context(matrix, pins)
    require(
        source[0]["batch"] == public["batch"]
        and source[0]["branches"] == public["branches"]
        and source[1] == public["sources"]
        and source[2] == {k: public[k] for k in ("batch", "snapshot", "versions")},
        "Different 007 source",
    )
    folder.mkdir(mode=0o700)
    result = observe(matrix, source, browser, folder, public, args.details)
    require(drivers() == tools, "Rejection tools changed")
    report = dict(
        number="007",
        batch=public["batch"],
        pins=pins,
        matrixSha256=obs.MATRIX_007,
        engine="chromium",
        view="desktop",
        issue="INT-044",
        kind="independent-rejection",
        phase="details" if args.details else "preview",
        tools=tools,
        groups={"D": result},
    )
    with (folder / "results.json").open("x") as stream:
        print(json.dumps(report, indent=2, sort_keys=True), file=stream)
    return int(any(not row["passed"] for row in result["cases"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("batch", choices=("007",))
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    parser.add_argument("--details", action="store_true")
    sys.exit(run(parser.parse_args()))
