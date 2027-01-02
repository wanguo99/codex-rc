"""Keep the 018 first failure, the 023 product run and synthetic Playwright controls separate."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import BE, FE, ROOT, git, require
import input_023 as driver
import input_023_exact as narrowed
import input_023_routes as routes
from message_states import unique
from order_023_seen_results import read
from preflight_probe_report import exact
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from service_results import attempt, summarize

NAME = "input_browser"
MESSAGE = "Chromium input limits, upload receipts, delayed H086 and H101"
PASS = [f"PASS {lang} {MESSAGE}" for lang in ("Python", "Rust")]
FINISH = "PASS: 5 v2 HTTP operations validated against the reference route models"
EXPECTED = {
    "early": "context-held remove received continue already-handled",
    "wait": "context-held remove received continue already-handled",
    "after": "context-held continue continued received remove",
    "exact": "context-held remove continue continued received",
}


def classify(lines, code):
    if code == 0:
        require(lines == [*PASS, FINISH], "Missing, repeated or partial service result")
        return dict(Python="passed", Rust="passed")
    prior = [line for line in lines if line.startswith("PASS")]
    require(prior == PASS[: len(prior)], "Inconsistent service order")
    index = len(prior)
    result = dict(Python="not-run", Rust="not-run")
    for i in range(index):
        result[("Python", "Rust")[i]] = "passed"
    if index == 2:
        return result | dict(failure="after-cases")
    marker = "route.continue: Route is already handled!"
    if (
        lines.count(marker) == 1
        and lines[-1] == "rust_diff.CheckFailed: Chromium input limits"
        and re.search(r"/rust_input_browser\.mjs:57:30 \{$", lines[lines.index(marker) + 1])
        and all(lines.index(item) < lines.index(marker) for item in prior)
    ):
        result[("Python", "Rust")[index]] = "failed"
        return result | dict(failure="context-continue-already-handled", line=57, column=30)
    # No start marker in this fixture. A launch error need not mean a browser ran.
    result[("Python", "Rust")[index]] = "unknown"
    return result | dict(failure="unclassified")


def historical(early, repeat):
    public = read(ROOT / "docs/acceptance/018/service-full-D.json")
    first, retry = public["results"]["attempts"][NAME]
    require(
        first["mode"] == "initial"
        and first["exit"] == 1
        and retry["mode"] == "repeat"
        and retry["exit"] == 0,
        "Wrong 018 history",
    )
    fields = ("batch", "pair", "run", "pins", "binary", "web", "matrixSource")
    source = git(ROOT, "show", public["pins"][BE] + ":scripts/rust_input_browser.mjs")
    require(source.splitlines()[56].strip() == b"return route.continue()", "Wrong context guard")
    require(digest(repeat / "captures/input_browser.json") == retry["capture"], "Wrong 018 capture")

    def outcome(folder, entry):
        plan = read(folder / "plan.json")
        exact({k: plan[k] for k in fields}, {k: public[k] for k in fields}, "Wrong 018 plan")
        lab = folder / "lab"
        require(
            NAME in plan["suites"]
            and digest(folder / "captures/input_browser.log") == entry["log"]
            and (lab / "scripts/rust_input_browser.mjs").read_bytes() == source
            and digest(lab / "scripts/test_rust_input_browser.py")
            == driver.INPUTS["test_rust_input_browser.py"]
            and digest(lab / "frontend/package-lock.json") == routes.LOCK
            and digest(lab / "frontend/node_modules/playwright-core/lib/coreBundle.js") == routes.CORE,
            "Wrong 018 log, route guard or browser harness",
        )
        state = classify((folder / "captures/input_browser.log").read_text().splitlines(), entry["exit"])
        return dict(exit=entry["exit"], log=entry["log"], state=state)

    return dict(
        batch=public["batch"],
        run=public["run"],
        script=sha256(source).hexdigest(),
        initial=outcome(early, first),
        repeat=outcome(repeat, retry),
    )


def check_control(rows):
    require(len(rows) == 4, "Incomplete controls")
    version = rows[0]["version"]
    require(re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,6}){3}", version), "Invalid browser version")
    expected = [
        dict(mode=mode, version=version, handled=1, requests=1, gets=1, events=sequence.split())
        for mode, sequence in EXPECTED.items()
    ]
    exact(rows, expected, "Unexpected routing evidence")


def controls(folder, lab):
    status = read(folder / "result.json")
    log = folder / "routes.log"
    exact(
        status,
        dict(exit=0, script=sha256(routes.probe(lab).encode()).hexdigest(), log=digest(log)),
        "Wrong control inputs",
    )
    rows = [json.loads(s, object_pairs_hook=unique) for s in log.read_bytes().splitlines()]
    check_control(rows)
    return dict(status, rows=rows, core=routes.CORE, lock=routes.LOCK)


def report(matrix, folder, *, adjusted=False):
    pins, ids, target, proof = driver.candidate(matrix)
    lab = folder / "lab"
    module = narrowed if adjusted else driver
    scripts = narrowed.checksums(pins) if adjusted else driver.INPUTS
    for filename, checksum in scripts.items():
        require(digest(lab / "scripts" / filename) == checksum, "Changed browser fixture")
    require(
        digest(lab / "frontend/package-lock.json") == routes.LOCK
        and digest(lab / "frontend/node_modules/playwright-core/lib/coreBundle.js") == routes.CORE,
        "Different browser harness",
    )
    require(manifest(lab / "frontend/dist")["sha256"] == proof["frontendSha256"], "Different Web")
    binary = proof["binarySha256"]
    plan = dict(
        batch=driver.locked.BATCH,
        pair="D",
        run=proof["run"],
        pins=pins,
        inventory=driver.locked.INVENTORY,
        matrixSource=[pins[BE], pins[FE], digest(target / "backend/build-evidence.json")],
        binary=binary,
        web=proof["frontendSha256"],
        runner=driver.INPUTS["rust_regression.py"],
        tool=digest(Path(module.__file__)),
        suites=driver.SUITES,
    )
    exact(read(folder / "plan.json"), plan, "Different run plan")
    log = folder / "result.log"
    captures = folder / "captures"
    rows, samples = attempt(captures, log, binary, ids, driver.SUITES, driver.locked.INVENTORY)
    result = rows[NAME]
    code = int(result["exit"] != 0)
    summary = summarize(ids, driver.SUITES, [("initial", rows, samples)])
    exact(
        read(folder / "service.json"),
        dict(plan, exit=code, log=digest(log), results=summary),
        "Changed service receipt",
    )
    observed = classify((captures / "input_browser.log").read_text().splitlines(), code)
    if not code:
        read(captures / "input_browser.json")
        for side in ("python", "rust"):
            require(
                {op for op, s, k, _ in samples[NAME] if s == side and k == "checked"}
                == {"H020", "H022", "H027", "H030", "H105"},
                "Wrong model observations",
            )
    return dict(
        plan,
        exit=code,
        suite=result,
        service=observed,
        log=digest(log),
        scripts=scripts,
        receipt=digest(folder / "service.json"),
        observations=samples.get(NAME, []),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("run", type=Path)
    p.add_argument("controls", type=Path)
    p.add_argument("archive", type=Path)
    p.add_argument("--adjusted", type=Path)
    p.add_argument("--history", nargs=2, type=Path, metavar=("INITIAL", "REPEAT"))
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    product = report(a.matrix.resolve(strict=True), a.run)
    data = dict(product=product, controls=controls(a.controls, a.run / "lab"))
    if a.history:
        data["history"] = historical(*a.history)
    status = product["exit"]
    if a.adjusted:
        data["adjusted"] = report(a.matrix.resolve(strict=True), a.adjusted, adjusted=True)
        status |= data["adjusted"]["exit"]
        print("adjusted", data["adjusted"]["service"])
    if a.check:
        exact(read(a.archive), data, "Different INT-078 record")
    else:
        with a.archive.open("x") as f:
            print(json.dumps(data, indent=2, sort_keys=True), file=f)
    print(product["service"], len(data["controls"]["rows"]), "route controls")
    raise SystemExit(status)
