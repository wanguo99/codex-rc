"""A only. Change threads while a successful first project upload is awaiting delivery."""

import json

from a_browser import main
from baseline_profiles import ENGINES as VERSIONS
import paired
from rollup import boundary
from scripts.build.common import require

CHECKS = [
    "INT.uploadSwitch." + name
    for name in ("original", "held", "switched", "afterRelease", "returned", "noReplay")
] + ["FE3.account.scope"]
# The two published A runs serve the same main build. Check the exact HTTPS
# manifests independently of the copied dist verified by a_browser.
SERVED = {
    "publicFiles": 105,
    "compressedFiles": {"br": 58, "gzip": 58},
    "manifestSha256": "d69bf4ab4847112776fe89bbef42e2e9cdf04b597ce737ebdea512d8f0c54ac2",
    "compressedSha256": "aab0223265b174bab01565b0f6a4a8ec8abec70d67dd9875e4204fe99904f6b1",
}
EXPECTED = dict(
    status=201,
    posts=1,
    originalBytes=20,
    secondFiles=0,
    threadStarts=0,
    starts=0,
    steers=0,
    interrupts=0,
    answers=0,
)


def receipts(data, code, engine, count, case):
    require(case is None and engine in VERSIONS, "Unexpected upload scenario")
    lines = data.splitlines()
    reports = [json.loads(s) for s in lines if s.startswith("{") and s.endswith("}")]
    facts = [json.loads(s.removeprefix("UPLOAD ")) for s in lines if s.startswith("UPLOAD ")]
    require(len(reports) <= 1 and len(facts) <= 1, "Repeated upload report")
    report = reports[0] if reports else {}
    result = paired.summarize(report, code, engine, "A", "upload-switch", count)
    ids = result["checks"]
    require(ids == CHECKS[: len(ids)] and not report.get("serviceChecks"), "Unexpected upload step")
    if report:
        result["assets"] = result["assets"] and all(report.get(k) == v for k, v in SERVED.items())
    if report.get("boundary"):
        result["boundary"] = boundary(report["boundary"])
    if not result["passed"]:
        if result["failure"] not in CHECKS:
            result["failure"] = "unverified"
        if report.get("kind") in ("assertion", "timeout", "exception"):
            result["kind"] = report["kind"]
        if type(report.get("line")) is int and 0 < report["line"] < 500:
            result["line"] = report["line"]
        return result

    require(
        result["assets"]
        and result.get("browser") == VERSIONS[engine]
        and "boundary" not in result
        and ids == CHECKS
        and len(facts) == 1,
        "Missing H101 or browser evidence",
    )
    fact = facts[0]
    require(
        fact.keys() == {*EXPECTED, "resumes", "release"}
        and all(type(fact[k]) is int and fact[k] == value for k, value in EXPECTED.items())
        and type(fact["resumes"]) is int
        and fact["resumes"] >= 0
        and fact["release"] in ("send-returned", "send-error"),
        "Unexpected H101 delivery or native calls",
    )
    result["upload"] = fact
    return result


if __name__ == "__main__":
    raise SystemExit(main("upload_switch", __doc__, receipts))
