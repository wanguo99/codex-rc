"""Reconcile the two original body receipts. Distinguish fixture success from dispatch spacing."""

import argparse
import json
from pathlib import Path
import re

from batch import ROOT, git, require
from decision_service_results import load
from import_022_results import exact
import quota_body_023 as probe
from rollup import tls_files
from scripts.build.common import digest

MATRIX = probe.receipt_023.DOC / "matrix.json"
RULE = "docs/product-inventory/interactions/W20.jsonl"
VIEWS = {"desktop": (1360, 840, "mouse"), "touch": (390, 844, "touch")}
CHECKS = {
    "W20-052/059/061": probe.PREFIX + "mjs:97",
    "FE3.account.scope": "scripts/frontend_acceptance/registry_fixture.mjs:75",
}
RESPONSE_CUT = "c723aaef274c3a0794c80ec9624744ba27f330b990c0dc957f85360ef6c4148e"


def interval(main):
    rows = [json.loads(line) for line in git(ROOT, "show", main + ":" + RULE).splitlines()]
    (row,) = [r for r in rows if r["id"] == "W20-057"]
    require(
        row["requires"] == ["H064"] and row["result"] == "从发起时起计时，至少相隔 30 秒才再次尝试",
        "Review changed refresh criteria",
    )
    return 30000


def measurements(values):
    counters = dict(
        opens=1, closes=0, cuts=1, navigations=0, dispatches=2, held=1, cancelled=0, serviceReads=2
    )
    moments = {"open1", "request1", "trigger", "request2", "elapsed", "dispatchInterval", "networkInterval"}
    require(set(values) == counters.keys() | moments | {"nativeReads"}, "Review new event fields")
    require(all(type(n) is int and n >= 0 for n in values.values()), "Only numeric event counters")
    exact({k: values[k] for k in counters}, counters)
    require(
        values["nativeReads"] in (1, 2)
        and values["request1"] <= values["trigger"] <= values["request2"]
        and values["request2"] - values["request1"] == values["elapsed"]
        and 0 < values["elapsed"] < 12000
        and values["dispatchInterval"] > 0
        and values["networkInterval"] > 0,
        "Incomplete timing evidence",
    )
    return {
        "pageMs": values["dispatchInterval"],
        "networkMs": values["networkInterval"],
        "eventMs": values["elapsed"],
    }


def view_details(data, view, assets):
    width, height, method = VIEWS[view]
    device = dict(viewport=dict(width=width, height=height), input=method)
    require(
        data["case"] == "body"
        and data["backend"] == "python"
        and data["engine"] == "firefox"
        and re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", data["browserVersion"])
        and not set(data).intersection({"failed", "boundary", "rejected", "kind"}),
        "Review failed browser",
    )
    exact({k: data[k] for k in assets}, assets)
    exact([item["id"] for item in data["checks"]], list(CHECKS))
    for check in data["checks"]:
        exact({k: check[k] for k in device}, device)
        exact(check["check"], CHECKS[check["id"]])
    return dict(
        **device,
        browser=data["browserVersion"],
        checks=list(CHECKS),
        events=data["events"],
        intervals=measurements(data["events"]),
    )


def archive(matrix, root):
    pins, _, target, info = probe.sources(matrix)
    minimum = interval(pins["main"])
    assets = tls_files(target / "frontend/dist")
    rows = []
    for view in probe.VIEWS:
        folder = root / view
        probe.verify(folder / "src", info)
        record = load(folder / "run.json")
        attempt = record["attempt"]
        require(re.fullmatch("[0-9a-f]{32}", attempt), "Unknown attempt")
        exact(
            record,
            dict(
                batch=probe.receipt_023.ID,
                group="B",
                case="body",
                view=view,
                engine="firefox",
                pins=pins,
                attempt=attempt,
                run=info["run"],
                web=info["frontendSha256"],
                fixtures=probe.FIXTURES,
                runner=digest(Path(probe.__file__)),
                log=digest(folder / "body.out"),
                errors=digest(folder / "body.err"),
                exit=0,
            ),
        )
        exact(record["errors"], RESPONSE_CUT)
        details = view_details(load(folder / "body.out"), view, assets)
        rows.append(
            dict(
                record,
                **details,
                record=digest(folder / "run.json"),
                dispatchBelow30s=details["intervals"]["pageMs"] < minimum,
            )
        )
    require(len({r["attempt"] for r in rows}) == 2, "Duplicate attempt")
    return dict(
        partial=True,
        matrix=digest(MATRIX),
        assets=assets,
        rule="W20-057",
        comparedMs=minimum,
        rows=rows,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("matrix", "directory", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    outcome = archive(args.matrix.absolute(), args.directory.absolute())
    with args.output.open("x") as stream:
        print(json.dumps(outcome, indent=2), file=stream)
    raise SystemExit(int(any(r["dispatchBelow30s"] for r in outcome["rows"])))
