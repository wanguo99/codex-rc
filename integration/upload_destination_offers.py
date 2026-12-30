"""010 A/C oversized-attachment transfer with normal or delayed new control delivery."""

from hashlib import sha256
from pathlib import Path
import re

from batch import require
from scripts.build.common import digest, read
import upload_destination_extra as extra
from upload_destination_extra import replace
import upload_destination_extra_results as supplement
import upload_destination_reads as recorder
import upload_destination_results as direct

FIRST = recorder.base.PUBLIC / "upload-destination-extra.json"
SOURCE = "0407330374ec1406fa4e33352c1178b95cffef6083643d9e814669ea5b1774ad"
JS = recorder.HERE / "upload_destination_offers.mjs"
PROFILES = {
    g + "-" + mode: (g, "chromium", "desktop", "waiting") for g in "AC" for mode in ("automatic", "deferred")
}
COUNTS = "clicks cancels held released".split()
FLAGS = "deferred realClick becameDisabled".split()


def projected(kind):
    require(kind in PROFILES, "Unknown observation")
    name = "upload_destination_offers_" + kind.lower().replace("-", "_") + "_pair"
    scripts = extra.projected()
    source = scripts[extra.SCRIPT].decode()
    deferred = "true" if kind.endswith("deferred") else "false"
    source = replace(
        source,
        "const stats = {",
        """const transfer = {clicks:0,cancels:0,held:0,released:0,realClick:false,
                       becameDisabled:false,deferred:"""
        + deferred
        + """}
  const stats = {transfer,""",
    )
    source = replace(
        source,
        "  if (late) {",
        """  let returnFresh
  const delivery = new Promise(resolve => { returnFresh = resolve })
  let holding = transfer.deferred
  gate.releaseTransfer = () => { holding = false; returnFresh() }
  if (late) {""",
    )
    source = replace(
        source,
        "      if (!original) stats.movedControl++",
        """      if (!original) {
        stats.movedControl++
        if (holding) {
          transfer.held++
          await delivery
          transfer.released++
        }
      }""",
    )
    source = replace(source, "async function exercise({", JS.read_text() + "\nasync function exercise({")
    source = replace(
        source,
        """        assert.equal(await offer.locator('code').innerText(), '/workspace')
        counts.cancelEnabled = await cancel.isEnabled()
        counts.confirmDisabled = await confirm.isDisabled()
        await activate(cancel)
        await offer.waitFor({ state: 'detached' })""",
        "        await attemptTransfer({offer,confirm,cancel,activate,page,gate,paint})",
    )
    source = replace(
        source,
        "    if (!waiting) await note.waitFor()",
        "    if ((await snapshot()).transfer.clicks) await note.waitFor()",
    )
    source = replace(
        source, "      window.destinationGate.nextFile?.()", "      window.destinationGate.releaseTransfer()"
    )
    py = replace(scripts[extra.PYTHON].decode(), extra.SCRIPT, name + ".mjs")
    return {name + ".py": py.encode(), name + ".mjs": source.encode()}


def binding():
    require(digest(FIRST) == SOURCE, "Supplementary first attempt required")
    supplement.validate("010", read(FIRST))
    return dict(
        first=SOURCE,
        tools={p.name: digest(p) for p in (Path(__file__), Path(recorder.__file__), JS)},
        projected={k: sha256(v).hexdigest() for kind in PROFILES for k, v in projected(kind).items()},
    )


def classify(kind, trace, page, host):
    require(
        trace.keys() == set(COUNTS + FLAGS)
        and direct.integers(trace, COUNTS)
        and all(type(trace[k]) is bool for k in FLAGS)
        and trace["deferred"] == kind.endswith("deferred"),
        "Invalid button evidence",
    )
    require(
        trace["held"] == trace["released"] <= page["transport"]["movedControl"]
        and bool(trace["held"]) == trace["deferred"],
        "Control delay not observed",
    )
    require(
        trace["clicks"] + trace["cancels"] == 1
        and trace["realClick"] == bool(trace["clicks"])
        and trace["clicks"] >= page["attempts"]
        and page["cancelEnabled"]
        and sum((trace["clicks"], page["confirmDisabled"], trace["becameDisabled"])) == 1,
        "Button and actual click differ",
    )
    result = supplement.verdict(PROFILES[kind][0], "waiting", page, host)
    if trace["becameDisabled"]:
        return "disabled-before-click"
    if trace["clicks"] and not page["attempts"]:
        return "clicked-without-upload"
    return result


def validate(kind, row):
    require(
        row.keys() == {"log", "exit", "browser", "checks", "page", "host", "transfer", "result"}
        and re.fullmatch("[a-f0-9]{64}", row["log"])
        and type(row["exit"]) is int
        and row["exit"] == 0
        and row["checks"] == list(supplement.STEPS)
        and row["browser"] == direct.ENGINES["chromium"],
        "Inspect incomplete offer separately",
    )
    require(
        row["result"] == classify(kind, row["transfer"], row["page"], row["host"]),
        "Changed button assessment",
    )


def decode(kind, entry, path, served):
    report, host = recorder.fields(kind, entry, path, served, PROFILES[kind], projected)
    require(
        not report.get("failed") and "boundary" not in report and "rejected" not in report,
        "Incomplete observation",
    )
    page = report["checks"][0]["scope"]
    trace = page["transport"].pop("transfer")
    row = dict(
        log=entry["log"],
        exit=entry["exit"],
        browser=report["browserVersion"],
        checks=[r["id"] for r in report["checks"]],
        host=host,
        page=page,
        transfer=trace,
        result=classify(kind, trace, page, host),
    )
    validate(kind, row)
    return row


if __name__ == "__main__":
    args = recorder.arguments(__doc__)
    if args.action == "run":
        raise SystemExit(recorder.execute(args, PROFILES, binding, projected))
    raise SystemExit(recorder.review(args, PROFILES, binding, decode, validate, FIRST))
