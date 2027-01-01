"""INT-078. Keep the induced Python collision apart from the two exact matcher pairing runs."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import BE, FE, ROOT, git, require
import input_023_results as prior
import input_route_origin as driver
import input_route_origin_pair as pair
from order_023_seen_results import read
from preflight_probe_report import exact
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from service_results import attempt, summarize

ARCHIVE = ROOT / "docs/acceptance/023/input.json"
HISTORY = "90d88a8d39894cfead476c62e4c39f6c03ad4785d510bb99f8496c04270af0fe"
ERROR = "route.continue: Route is already handled!"
LAST = "rust_diff.CheckFailed: Chromium input limits"


def events(lines, failed):
    evidence = [line[6:] for line in lines if line.startswith("EVENT ")]
    required = "prefix delayed H086-installed H067-held H086-entered H086-returned H086-expiring H086-expired H067-continue H086-200".split()
    if failed:
        required += ["H067-already-handled"]
        if "H067-200" in evidence:
            required.append("H067-200")
    else:
        required += "H067-continued H067-200 H101-installed".split()
    require(sorted(evidence) == sorted(required), "Missing or duplicated control event")

    def ordered(order):
        indexes = [evidence.index(tag) for tag in order.split()]
        require(indexes == sorted(indexes), "Invalid handling order")

    ordered(
        "prefix delayed H086-installed H086-entered H086-returned H086-expiring H086-expired H067-continue"
    )
    ordered("H086-installed H067-held H086-returned")
    ordered("H086-entered H086-200")
    if failed:
        ordered("H067-continue H067-already-handled")
    else:
        ordered("H067-continue H067-continued")
        ordered("H067-continue H067-200")
        ordered("H086-200 H101-installed")
    return evidence


def collision(lines):
    require(
        lines.count(ERROR) == 1 and lines[-1] == LAST and not any(l.startswith("PASS") for l in lines),
        "Not the original route failure",
    )
    i = lines.index(ERROR)
    require(
        i + 2 < len(lines)
        and re.search(r"/rust_input_browser\.mjs:57:30$", lines[i + 1])
        and re.search(r"/input_route_origin\.mjs:30:15 \{$", lines[i + 2])
        and lines.index("EVENT H067-already-handled") < i
        and [n for line in lines for n in re.findall(r'test_rust_input_browser\.py", line (\d+)', line)]
        == ["107", "61"],
        "Different failure or call site",
    )
    return dict(Python="failed", Rust="not-run", line=57, column=30, events=events(lines, True))


def success(lines, held, paired):
    lines = lines.copy()
    result = {}
    for name, marker in zip(("Python", "Rust") if paired else ("Python",), prior.PASS):
        require(lines.count(marker) == 1, "Missing or repeated service verdict")
        pos = lines.index(marker)
        records = lines[:pos]
        require(
            all(line.startswith("EVENT ") for line in records) and (held or not records),
            "Unexpected browser output",
        )
        result[name] = events(records, False) if held else []
        del lines[: pos + 1]
    require(lines == ([prior.FINISH] if paired else []), "Incomplete reference checks")
    return dict(Python="passed", Rust="passed" if paired else "not-run", events=result)


def diagnostic(folder, pins, proof, raw):
    state = read(folder / "state.json")
    require(re.fullmatch("[a-f0-9]{32}", state["attempt"]), "Missing attempt")
    expected = dict(
        attempt=state["attempt"],
        pins=pins,
        batch=driver.asset_origin.BATCH,
        run=proof["run"],
        web=proof["frontendSha256"],
        tools=driver.tools(),
        original=driver.ORIGINAL,
        lock=driver.routes.LOCK,
        core=driver.routes.CORE,
        fixture=driver.input_023.INPUTS["test_rust_input_browser.py"],
        cases={},
    )
    observed = {}
    for mode in driver.MODES:
        log = folder / (mode + ".log")
        code = int(mode == "predicate")
        expected["cases"][mode] = dict(
            state="failed" if code else "finished",
            script=sha256(driver.script(raw, mode)).hexdigest(),
            exit=code,
            log=digest(log),
        )
        lines = log.read_text().splitlines()
        observed[mode] = collision(lines) if code else success(lines, True, False)
    exact(state, expected, "Different control, execution or candidate")
    return dict(source=expected, observed=observed)


def paired(folder, held, pins, target, proof, raw):
    _, ids = pair.reviewed(pair.SUITES)
    lab = folder / "lab"
    scripts = lab / "scripts"
    js = scripts / "rust_input_browser.mjs"
    helper = scripts / "input_route_origin.mjs"
    require(
        js.read_bytes() == pair.adapt(raw, held)
        and digest(scripts / "test_rust_input_browser.py")
        == driver.input_023.INPUTS["test_rust_input_browser.py"]
        and digest(scripts / "rust_regression.py") == pair.service.DRIVER
        and helper.exists() == held
        and (not held or digest(helper) == driver.tools()["input_route_origin.mjs"])
        and digest(lab / "frontend/package-lock.json") == driver.routes.LOCK
        and digest(lab / "frontend/node_modules/playwright-core/lib/coreBundle.js") == driver.routes.CORE
        and manifest(lab / "frontend/dist")["sha256"] == proof["frontendSha256"],
        "Different browser or script",
    )
    binary = proof["binarySha256"]
    plan = dict(
        batch=driver.asset_origin.BATCH,
        pair="D",
        run=proof["run"],
        pins=pins,
        inventory=pair.service.INVENTORY,
        matrixSource=[pins[BE], pins[FE], digest(target / "backend/build-evidence.json")],
        binary=binary,
        web=proof["frontendSha256"],
        runner=pair.service.DRIVER,
        tool=digest(Path(pair.__file__)),
        suites=pair.SUITES,
    )
    exact(read(folder / "plan.json"), plan, "Different service input")
    log = folder / "result.log"
    captures = folder / "captures"
    rows, samples = attempt(captures, log, binary, ids, pair.SUITES, pair.service.INVENTORY)
    summary = summarize(ids, pair.SUITES, [("initial", rows, samples)])
    exact(
        read(folder / "service.json"), dict(plan, exit=0, log=digest(log), results=summary), "Changed receipt"
    )
    require(rows[prior.NAME]["exit"] == 0, "Failed pairing")
    marked = success((captures / "input_browser.log").read_text().splitlines(), held, True)
    return dict(
        plan=plan,
        script=digest(js),
        receipt=digest(folder / "service.json"),
        suite=rows[prior.NAME],
        service=marked,
        observations=samples[prior.NAME],
    )


def review(matrix, single, both, held, history):
    require(digest(ARCHIVE) == HISTORY, "Prior 023 evidence changed")
    earlier = read(ARCHIVE)
    if history:
        exact(prior.historical(*history), earlier["history"], "Changed first failure or retest")
    pins, target, proof = driver.candidate(matrix)
    raw = git(ROOT, "show", pins[BE] + ":scripts/rust_input_browser.mjs")
    data = diagnostic(single, pins, proof, raw)
    variants = {}
    for name, flag, path in (("combined", False, both), ("held", True, held)):
        row = paired(path, flag, pins, target, proof, raw)
        expected = [
            [key, language, kind, status]
            for key, records in (
                ("H020", [("checked", 200)]),
                ("H022", [("checked", 200)]),
                ("H027", [("checked", 200), ("rejected", 401)]),
                ("H030", [("checked", 201)]),
                ("H105", [("checked", 200)]),
            )
            for language in ("python", "rust")
            for kind, status in records
        ]
        exact(row["observations"], expected, "Different coverage sample")
        variants[name] = row
    return dict(
        issue="INT-078",
        prior=HISTORY,
        privateHistoryChecked=bool(history),
        pythonOnly=data,
        paired=variants,
        assessor=digest(Path(__file__)),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("matrix", "single", "both", "held", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--history", nargs=2, type=Path)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    result = review(
        a.matrix.resolve(strict=True),
        a.single,
        a.both.resolve(strict=True),
        a.held.resolve(strict=True),
        a.history,
    )
    if a.check:
        exact(read(a.output), result, "Different archived review")
    else:
        with a.output.open("x") as f:
            print(json.dumps(result, sort_keys=True, indent=2), file=f)
    print("INT-078", [(k, row["suite"]["exit"]) for k, row in result["paired"].items()])
