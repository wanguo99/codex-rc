"""Apply the exact A/C late-control action to 010 B/D, preserving the earlier receipts."""

from hashlib import sha256
from pathlib import Path
import re

from batch import require
from scripts.build.common import digest, read
import upload_destination_offers as source
from upload_destination_offers import recorder, direct, supplement

REFERENCE = recorder.base.PUBLIC / "upload-destination-offers.json"
PREVIOUS = "99b1f91b48b69bf60b560cdca7b928e8cbddff25f445e0ab7d4d36fb67036ef7"
GROUPS = {"B-deferred": "A-deferred", "D-deferred": "C-deferred"}
PROFILES = {k: (k[0], "chromium", "desktop", "waiting") for k in GROUPS}


def projected(key):
    reference = GROUPS[key]
    result = {}
    old = "_" + reference[0].lower() + "_deferred_pair"
    new = "_" + key[0].lower() + "_deferred_pair"
    for name, body in source.projected(reference).items():
        filename = source.replace(name, old, new)
        if name.endswith(".py"):
            body = source.replace(body.decode(), old + ".mjs", new + ".mjs").encode()
        result[filename] = body
    return result


def binding():
    require(
        digest(REFERENCE) == PREVIOUS and read(REFERENCE)["source"] == source.binding(),
        "Changed A/C reference",
    )
    return dict(
        reference=PREVIOUS,
        tool=digest(Path(__file__)),
        projected={k: sha256(v).hexdigest() for key in PROFILES for k, v in projected(key).items()},
    )


def classify(key, trace, page, host):
    require(
        trace.keys() == set(source.COUNTS + source.FLAGS)
        and direct.integers(trace, source.COUNTS)
        and all(type(trace[k]) is bool for k in source.FLAGS)
        and trace["deferred"]
        and 0 < trace["held"] == trace["released"] <= page["transport"]["movedControl"]
        and trace["clicks"] + trace["cancels"] == 1
        and trace["realClick"] == bool(trace["clicks"])
        and trace["clicks"] >= page["attempts"]
        and page["cancelEnabled"]
        and sum((trace["clicks"], page["confirmDisabled"], trace["becameDisabled"])) == 1,
        "Missing delayed control or actual click",
    )
    outcome = supplement.verdict(PROFILES[key][0], "waiting", page, host)
    if trace["becameDisabled"]:
        return "disabled-before-click"
    if trace["clicks"] and not page["attempts"]:
        return "clicked-without-upload"
    return outcome


def validate(kind, row):
    require(
        row.keys() == {"log", "exit", "browser", "checks", "page", "host", "transfer", "result"}
        and re.fullmatch("[0-9a-f]{64}", row["log"])
        and type(row["exit"]) is int
        and row["exit"] == 0
        and row["checks"] == list(supplement.STEPS)
        and row["browser"] == direct.ENGINES["chromium"]
        and row["result"] == classify(kind, row["transfer"], row["page"], row["host"]),
        "Incomplete or mixed negative control",
    )


def decode(kind, entry, path, served):
    report, host = recorder.fields(kind, entry, path, served, PROFILES[kind], projected)
    require(
        not report.get("failed") and "boundary" not in report and "rejected" not in report,
        "Unfinished observer",
    )
    page = report["checks"][0]["scope"]
    trace = page["transport"].pop("transfer")
    return dict(
        log=entry["log"],
        exit=entry["exit"],
        browser=report["browserVersion"],
        checks=[c["id"] for c in report["checks"]],
        host=host,
        page=page,
        transfer=trace,
        result=classify(kind, trace, page, host),
    )


if __name__ == "__main__":
    args = recorder.arguments(__doc__)
    if args.action == "run":
        raise SystemExit(recorder.execute(args, PROFILES, binding, projected))
    raise SystemExit(recorder.review(args, PROFILES, binding, decode, validate, source.FIRST))
