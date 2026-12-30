"""INT-044. Independently inspect failed 007 desktop re-entry attempts using counts only."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import goal_reentry as baseline
from goal_reentry_fixture import DETAIL, SCENARIO
import paired
from rust_archive import MATRIX_007
from scripts.build.common import digest, require

TOOLS = {
    "goal_reentry.py": "387c00fa1aa6a0b64957138462cdd65de4ba7c145a674783a9a1656e441c3fc8",
    "goal_reentry_fixture.py": "fecc7cbb208ea7ab9f35e37c4599c312cf94593c002a46faa050bd67fc796cb2",
    "current_goals.py": "3052e467eaf385a614be270480acf43dc82f96efbc2dc7ed8a47c0c3119dc0aa",
    "paired.py": "967eb7b86073328301f3bdb4101f3b7864374176bb88db7a77ac92252b094b21",
}
# Hash the selected, uninstrumented copy after the upstream temporary edits.
SCRIPTS = {
    "AB": {
        SCENARIO: "9bb3cbff8345ef6fca68fbe97fd5f068ad7de3f986e6e5ee9f5e66850662a07f",
        DETAIL: "7a4a2dbbe28ba2206c1b37c21e5276f4c0d49b03ebb456829d9cda4329656834",
    },
    "CD": {
        SCENARIO: "e5b0b8e246556ef2bb1cbab374c26cb5e27aed8f9cb79fde646bbe88dab61bf1",
        DETAIL: "4aa4fecc531d99038549b90a7eeb1f30ee93c8f303d8e27188b38a0e1a1e3525",
    },
}
# No calls to the browser before a failed assertion or timeout. Keep pointers
# to the exact H045 response used by directory(), not a later refresh.
SAMPLE = r"""
import { writeFileSync } from 'node:fs'

function counters(window) {
  const request = (url) => window.filter(r => r.url() === url)
  const targets = request(api + 'targets')
  const controls = request(scope.path + '/control')
  const operations = request(scope.base + '/operations?threadId=' + encodeURIComponent(scope.id))
  const good = r => r.ok() && r.headers()['x-rc-stub'] !== 'true'
  const latest = rows => rows.length > 0 && good(rows.at(-1))
  return {
    total: window.length, targets: targets.length, controls: controls.length, operations: operations.length,
    lastTargetOK: latest(targets), lastControlOK: latest(controls), lastOperationsOK: latest(operations),
    goals: request(scope.path + '/details?section=goal').length,
    plans: request(scope.path + '/details?section=plan').length,
  }
}

function snapshot() {
  const { response, target, expected } = watch.selected ?? {}
  const recent = watch.offset == null ? [] : reads.slice(watch.offset)
  const last = recent.findLast(r => r.url() === api + 'targets')
  return {
    entered: !!watch.ui, routed: watch.offset != null, directoryReturned: !!watch.returned,
    waitingPermission: !!watch.permission, waitingHidden: !!watch.hidden,
    denied: watch.denials?.() ?? 0, intents: ids.length,
    selected: {
      received: !!response, ok: !!response?.ok(), stub: response?.headers()['x-rc-stub'] === 'true',
      expectedManageable: expected === true, found: !!target, online: target?.connectionState === 'online',
      hasFlag: typeof target?.manageable === 'boolean', manageable: target?.manageable === true,
      lastInWindow: !!response && response === last,
    },
    all: counters(reads), recent: counters(recent),
  }
}

function record(values) {
  if (watch.saved) return
  writeFileSync('/r/reentry-counts.json', JSON.stringify(values), { flag: 'wx' })
  watch.saved = true
}

// An unhandled rejection can terminate Node without a Playwright report.
// Do not install recovery handlers or change its exit code.
function emergency(uncaught, rejection) {
  if (watch.saved) return
  try { record({ ...(watch.atFailure ?? snapshot()), uncaught, rejection, emergency: true }) } catch {}
}

async function failed() {
  if (watch.saved || watch.atFailure) return
  try {
    const result = watch.atFailure = snapshot()
    if (watch.ui) {
      const { page, view, input, start, pause, draft, permission } = watch.ui
      // evaluateAll and count do not wait for hidden or removed controls.
      const count = locator => locator.evaluateAll(nodes => {
        const visible = nodes.filter(el => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden')
        const enabled = visible.filter(el => !el.matches(':disabled') && el.getAttribute('aria-disabled') !== 'true')
        return { count: nodes.length, visible: visible.length, enabled: enabled.length }
      })
      const alerts = '[role=alert]:visible,.error:visible'
      const [dialog, editor, create, paused, matching, draftInDOM, warning, warningAnywhere, dialogErrors, pageErrors] =
        await Promise.all([
          count(view), count(input), count(start), count(pause),
          input.evaluateAll((nodes, value) => nodes.filter(el => el.value === value).length, draft),
          page.evaluate(value => document.body.textContent.includes(value) ||
            [...document.querySelectorAll('textarea,input')].some(el => el.value === value), draft),
          exact(view, permission).count(), exact(page, permission).count(),
          view.locator(alerts).count(), page.locator(alerts).count(),
        ])
      result.ui = { dialog, editor, create, paused, matching, draftInDOM, warning, warningAnywhere, dialogErrors, pageErrors }
    }
    record({ ...result, emergency: false, uncaught: false, rejection: false })
  } catch { emergency(false, false) }
}
"""


def instrument(text, group, name):
    require(group in ("A", "B", "C", "D") and name in (SCENARIO, DETAIL), "Unexpected diagnostic input")
    expected = SCRIPTS["AB" if group in "AB" else "CD"][name]
    require(sha256(text.encode()).hexdigest() == expected, "Review changed re-entry scenario")
    # Inline insertions preserve the original source line numbers and all assertions.
    additions = [
        (
            "await task(async (page, activate) => {",
            "const watch = {}; process.once('uncaughtExceptionMonitor', (_,o) => emergency(true, o === 'unhandledRejection')); "
            "process.once('exit', code => { if (code) emergency(false, false) }); ",
            " try {",
        ),
        (
            "    const goalCount = () =>",
            "    watch.ui = {page,view,input,start,pause,draft,permission}; ",
            "",
        ),
        (
            "      check('INT.reentry.' + (expected ? 'restored' : 'denied'),",
            "      watch.selected = {response:r, target:env, expected}; ",
            "",
        ),
        (
            "    const control = goalReads()\n    await page.route(api + 'targets', deny)",
            "    watch.offset = reads.length; watch.denials = () => denied; ",
            "",
        ),
        ("      await directory(() => signal('default'), false)", "", "; watch.returned = true"),
        (
            "        await exact(view, permission).waitFor()",
            "        watch.permission = true; ",
            "; watch.permission = false",
        ),
        (
            "        await view.waitFor({ state: 'hidden' })",
            "        watch.hidden = true; ",
            "; watch.hidden = false",
        ),
        (
            "    } finally {\n      await page.unroute(api + 'targets', deny)",
            "    } catch (originalError) { await failed(); throw originalError ",
            "",
        ),
    ]
    for marker, before, after in additions:
        require(text.count(marker) == 1, "Review re-entry observation point")
        text = text.replace(marker, before + marker + after)
    require(text.endswith("\n})\n"), "Review task boundary")
    return text[:-3] + "} catch (originalError) { await failed(); throw originalError } })\n" + SAMPLE


def validate(data):
    """No text, locators, response bodies or arbitrary fields can enter the published data."""

    def fields(value, flags="", numbers="", nested=""):
        require(
            type(value) is dict and set(value) == set((flags + " " + numbers + " " + nested).split()),
            "Unexpected diagnostic fields",
        )
        require(
            all(type(value[k]) is bool for k in flags.split())
            and all(type(value[k]) is int and 0 <= value[k] <= 10000 for k in numbers.split()),
            "Invalid diagnostic values",
        )

    flags = "entered routed directoryReturned waitingPermission waitingHidden emergency uncaught rejection"
    fields(data, flags, "denied intents", "selected all recent" + (" ui" if "ui" in data else ""))
    require(
        not (data["waitingPermission"] and data["waitingHidden"])
        and (not data["uncaught"] or data["emergency"])
        and (not data["rejection"] or data["uncaught"]),
        "Inconsistent failure phase",
    )
    selected = data["selected"]
    fields(selected, "received ok stub expectedManageable found online hasFlag manageable lastInWindow")
    require(
        (selected["received"] or not any(selected.values()))
        and (selected["found"] or not (selected["online"] or selected["hasFlag"]))
        and (not selected["manageable"] or selected["hasFlag"]),
        "Invalid target observation",
    )
    counts = "targets controls operations goals plans"
    for key in ("all", "recent"):
        values = data[key]
        fields(values, "lastTargetOK lastControlOK lastOperationsOK", "total " + counts)
        require(
            sum(values[k] for k in counts.split()) <= values["total"]
            and all(
                not values[flag] or values[k]
                for k, flag in (
                    ("targets", "lastTargetOK"),
                    ("controls", "lastControlOK"),
                    ("operations", "lastOperationsOK"),
                )
            ),
            "Invalid read observation",
        )
    require(
        all(data["recent"][k] <= data["all"][k] for k in ("total " + counts).split()),
        "Impossible read window",
    )
    if "ui" in data:
        require(data["entered"] and not data["emergency"], "Missing browser context")
        ui = data["ui"]
        fields(
            ui,
            "draftInDOM",
            "matching warning warningAnywhere dialogErrors pageErrors",
            "dialog editor create paused",
        )
        for name in ("dialog", "editor", "create", "paused"):
            item = ui[name]
            fields(item, numbers="count visible enabled")
            require(item["enabled"] <= item["visible"] <= item["count"], "Invalid visibility")
    return data


def tools():
    require(
        all(digest(Path(__file__).with_name(k)) == v for k, v in TOOLS.items()), "Review new re-entry inputs"
    )
    return {**TOOLS, Path(__file__).name: digest(Path(__file__))}


def diagnostic(row, folder):
    require(row["case"] in (SCENARIO, DETAIL), "Not a re-entry attempt")
    count = folder / row["case"] / "reentry-counts.json"
    require(not count.is_symlink() and not (row["passed"] and count.exists()), "Contradictory observation")
    if row["passed"]:
        return row
    item = dict(stdoutPresent=(folder / (row["case"] + ".out")).stat().st_size > 0, measured=count.is_file())
    if item["measured"]:
        item["failureState"] = validate(json.loads(count.read_bytes()))
    return {**row, **item}


def run_group(matrix, source, browser, folder, group, details, published):
    """Keep the two-device lead, proposal control and original native checks intact."""
    target, proof = paired.checked_group(matrix, source, group)
    require(proof == published["groups"][group], "Different 007 re-entry program")
    name = DETAIL if details else SCENARIO
    cases = ("clients", name) if details else ("clients", baseline.CONTROL, name)
    result = {k: proof[k] for k in ("run", "frontendSha256", "binarySha256", "frontendFiles")}
    result["cases"] = []
    # Private files emitted by paired.prepare and probe are removed after this group.
    with TemporaryDirectory(dir=folder) as tmp:
        work = Path(tmp)
        src, _ = paired.prepare(work, target, source[0], group, matrix, browser)
        result["fixtures"] = baseline.install(src, group, details=details)
        script = src / "scripts/frontend_acceptance/goal_limits_pair.mjs"
        for case in cases:
            if case == name:
                script.write_text(instrument(script.read_text(), group, name))
                result["measuredScript"] = digest(script)
            require(
                paired.manifest(src / "frontend/dist")["sha256"] == proof["frontendSha256"]
                and digest(target / "backend/codex-rc") == proof["binarySha256"],
                "Program changed",
            )
            row = baseline.probe(src, browser, target, work, group, case, proof["frontendFiles"])
            if case == name:
                row = diagnostic(row, work)
            result["cases"].append(row)
            print(group, case, row["exit"], row.get("failure"), row.get("measured"), flush=True)
            if case == "clients" and not row["passed"]:
                break
    return result


def run(args):
    os.umask(0o077)
    require(
        os.geteuid() and __debug__ and sys.prefix != sys.base_prefix and sys.platform == "linux",
        "Use an unprivileged private Linux venv",
    )
    require(
        args.batch == "007"
        and args.groups
        and len(set(args.groups)) == len(args.groups)
        and set(args.groups) <= set("ABCD"),
        "Choose unique groups in 007",
    )
    matrix, browser, output = (
        args.matrix.absolute(),
        args.browsers.resolve(strict=True),
        args.output.absolute(),
    )
    require(
        output == output.resolve()
        and not any(output.is_relative_to(p) for p in (matrix, paired.ROOT, browser, sys.prefix)),
        "Use new private output",
    )
    drivers = tools()
    pins = paired.read_pins(paired.ROOT / "integration/batches/007.json")
    path = paired.ROOT / "docs/acceptance/007/matrix.json"
    require(path == path.resolve() and digest(path) == MATRIX_007, "Review 007 matrix")
    public = json.loads(path.read_bytes())
    source = paired.context(matrix, pins)
    require(
        source[0]["batch"] == public["batch"]
        and source[0]["branches"] == public["branches"]
        and source[1] == public["sources"]
        and source[2] == {k: public[k] for k in ("batch", "snapshot", "versions")},
        "Different 007 source",
    )
    output.mkdir(mode=0o700)
    report = dict(
        batch=public["batch"],
        number="007",
        issue="INT-044",
        kind="independent-diagnostic",
        pins=pins,
        matrixSha256=MATRIX_007,
        engine="chromium",
        view="desktop",
        phase="details" if args.details else "preview",
        tools=drivers,
        groups={},
    )
    failed = False
    for group in args.groups:
        folder = output / group
        folder.mkdir(mode=0o700)
        result = run_group(matrix, source, browser, folder, group, args.details, public)
        require(tools() == drivers, "Diagnostic tools changed")
        report["groups"][group] = result
        failed |= any(not row["passed"] for row in result["cases"])
        with (folder / "result.json").open("x") as stream:
            print(json.dumps(result, indent=2, sort_keys=True), file=stream)
    with (output / "results.json").open("x") as stream:
        print(json.dumps(report, indent=2, sort_keys=True), file=stream)
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("batch", choices=("007",))
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--groups", nargs="+", choices=list("ABCD"), required=True)
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    sys.exit(run(parser.parse_args()))
