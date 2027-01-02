"""Revalidate the matched control-recovery checks in 015 and 016."""

from itertools import product
import json
from collections import Counter

from baseline_profiles import ENGINES
from batch import FE, ROOT, git, require
from frontend_increment import reviewed
from review_016 import CASES, CHECKS, FRONT, PREVIOUS
from review_016_detail import DETAIL
from rollup import identity
from scripts.build.common import digest

FIX = "465c2539923855c356c48664392e17ca74e0d185"
DEVICES = "FE7-devices W18-660 FE7-replay W18-272 FE7-read FE7-reconnect W18-764 W18-631 W18-765 W18-647 W18-768 FE7-cancel FE7-expired FE3.account.scope FE3.account.scope".split()


def target(number, case, details):
    if case == "clients":
        return DEVICES, True
    require(case == "reconcile" and number in ("015", "016"), "Unexpected case or version")
    fixed = number == "016"
    extra = DETAIL + ["INT.guard.cleared" if fixed else "INT.guard.stale"] if details else []
    rest = CHECKS[5:] + ["FE3.account.scope"] if fixed else []
    return CHECKS[:5] + extra + rest, fixed


def check(number, details, rows, book):
    expected = set(
        product(
            "BD",
            CASES,
            ("chromium",) if details else ENGINES,
            ("desktop",) if details else ("desktop", "touch"),
        )
    )
    require(
        len(rows) == len(expected) and {identity(row) for row in rows} == expected,
        "Missing or duplicate replay",
    )
    for row in rows:
        group, case, engine, _ = identity(row)
        keys, ok = target(number, case, details)
        required = dict(
            batch=book["batch"],
            run=book["groups"][group]["run"],
            browser=ENGINES[engine],
            passed=ok,
            exit=int(not ok),
            assets=True,
            checks=keys,
        )
        if not ok:
            required.update(failure="FE13.guard.restored", reason="assertion", line=35)
        source = {k: v for k, v in row.items() if k not in ("case", "group", "engine", "view")}
        require(
            json.dumps(source, sort_keys=True) == json.dumps(required, sort_keys=True),
            "Different receipt or outcome",
        )
    return Counter((row["case"], row["passed"]) for row in rows)


def inputs():
    for number, sha in [("015", PREVIOUS), ("016", FRONT)]:
        pins, book = reviewed(number)
        require(pins[FE] == sha and pins["main"] == reviewed("015")[0]["main"], "Wrong source")
        for detail in (False, True):
            path = (
                ROOT
                / f"docs/acceptance/{number}"
                / ("reconcile-detail.jsonl" if detail else "reconcile.jsonl")
            )
            rows = list(map(json.loads, path.read_text().splitlines()))
            result = check(number, detail, rows, book)
            yield number, path.name, dict(result), digest(path)
    f = "rust-frontend/src/application/commands/commandStore.ts"
    require(
        git(ROOT, "diff", "--name-only", PREVIOUS, FRONT, "--", "rust-frontend/src").decode().splitlines()
        == [f]
        and git(ROOT, "show", FIX + ":" + f) == git(ROOT, "show", FRONT + ":" + f),
        "Changed product delta",
    )


if __name__ == "__main__":
    for row in inputs():
        print(*row)
