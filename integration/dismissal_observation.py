"""Independently diagnose INT-047 on the original Web with the 001 or 007 A/C builds."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import BE, FE, ROOT, read_pins
from catalog_version import MATRICES
from evidence import checked_group, context
from paired import summarize
from prepare_matrix import extract
from scripts.build.artifacts import manifest
from scripts.build.common import digest, require

BATCH = "82df2e9cf94b42e9a5402b0995879a91"
MAIN = "315a1e8b986f4692015035fe19a591ed0c86f46a"
FRONT = "05ab68e4d84c279560b83102500e9aedc8f54a3a"
RUST = "dc3b2d55a05ae1e7d5e245beead5f465daf20618"
PUBLIC = ROOT / "docs/acceptance/001"
MEASURED = "6ae097ab935f368fb040b60b341046458a8cbc648289888da38c2fba406e89dc"
PROBE = "interaction_dismissal_pair.mjs"
PINS = {
    PROBE: "cd29ed3a6cf7a85abc505fa4550529b3dea8eb9143e9b12169d4f5b7b0543f01",
    "interaction_pair.mjs": "8d3af1986ac4219b13f91007e2ddee2d88417735bb1b420dfe6ea4f7e791f409",
    "fe11_pending_pair.mjs": "eda4d4d2ba82e67250d212b537a3e4e8a3520c50f71d2647ff505b4526b999a3",
    "fe11_pending_pair.py": "8eff5ab0d4b504b0e1e9b5110cfb6b40c1e7140d18cea36bf8ad454ead2ef67a",
    "registry_fixture.mjs": "9ba8318d6dbbf039d83254fc238b4794260fa78e3476c468fdc7b5ec92f8bb0a",
    "interaction_dismissal_pair.py": "29c440f8077189583998111f5480c9a3cb6708b5fe138d88ed094ce7651d5c14",
    "single_target.py": "a7d729c5667c775b34cb26fbdde7370e6e38133052b3e1d1437d0883ee5f1cca",
    "runtime_pair.py": "edc0df5314638dfe35a6ea716ec518ca48f69d3b1694712ddf3b1352795ff39e",
}

# No new browser calls until after the unmodified W18-490 assertion has already failed.
# All diagnosis uses retained response handles and read-only DOM counts. Never fetch or click.
OBSERVE = r"""
import { writeFileSync } from 'node:fs'
const samples = new Map()
const counter = { peers: [], reason: 'none' }
function beginSampling(a,b,prior) {
  for (const [i,p] of [a,b].entries()) {
    const result = { details: 0, indexes: 0, latest: false, valid: false, visible: false, enabled: false }
    counter.peers.push(result)
    samples.set(p, { result, old: prior[i], details: p.details.length, indexes: p.indices.length })
  }
  process.once('exit', () => writeFileSync('/r/metrics.json', JSON.stringify(counter), { flag: 'wx' }))
}
function reading(p, view) {
  const r = one(view?.pending)
  const old = samples.get(p).old
  return {
    validScope: !!view && view.targetId === p.target && view.threadId === p.thread && view.epoch === p.epoch,
    attached: !!view?.attached, uncertain: !!view?.pendingUncertain, attention: !!view?.needsAttention,
    pending: view?.pending?.length ?? -1, asyncQuestion: r?.method === 'agentMessage/asyncQuestion',
    stableKey: r?.key === old.key, stableId: one(r?.questions)?.id === qid,
    freshVersion: /^[0-9a-f]{64}$/.test(r?.dismissVersion) && r.dismissVersion !== old.dismissVersion,
    restored: one(r?.questions)?.question === question('restored'),
    revised: one(r?.questions)?.question === question('revised')
  }
}
function beforeCheck(a,b,rows) {
  counter.same = !!rows
  counter.clean = clean(a,b,2)
  counter.requests = [a.outgoing.length,b.outgoing.length]
  counter.ids = ids.size
  for (const [p,s] of samples) {
    s.result.indexes = p.indices.length - s.indexes
    s.result.details = p.details.length - s.details
  }
}
async function afterFailure() {
  for (const [p,s] of samples) {
    const detail = p.details[s.details + s.result.details - 1]
    const view = detail ? await detail.json().catch(() => null) : null
    s.result.last = reading(p,view)
    const returned = p.details.slice(s.details, s.details + s.result.details)
    let found = 0
    for (const response of returned) {
      if (reading(p,await response.json().catch(() => null)).restored) found++
    }
    s.result.restoredReplies = found
    s.result.dom = await p.page.evaluate((title) => {
      const list = (selector) => Array.from(document.querySelectorAll(selector))
      const docks = list('.interaction-dock')
      const buttons = list('.interaction-dock button[aria-label="关闭异步提问"]')
      return {
        body: list('.chat .transcript').some(n => n.innerText.includes('Synthetic item restored')),
        docks: docks.length, prompt: docks.some(n => n.innerText.includes(title)),
        buttons: buttons.length, enabled: buttons.filter(n => !n.disabled && !n.matches(':disabled') &&
          n.getAttribute('aria-disabled') !== 'true').length
      }
    }, question('restored'))
  }
}
"""


def observe(raw):
    require(sha256(raw).hexdigest() == PINS[PROBE], "Check frozen dismissal fixture")
    text = raw.decode()
    patches = [
        ("  await stage('restored')", "  beginSampling(a,b,prior)\n"),
        (
            "  assert.equal(view.epoch, p.epoch)",
            """  const sampled = phase === 'restored' ? samples.get(p).result : null
  if (sampled) { sampled.latest = true; sampled.read = reading(p,view) }
""",
        ),
        ("  await p.dock.getByText(question(phase)", "  if (sampled) sampled.valid = true\n"),
        ("  await until(() => close(p).isEnabled())", "  if (sampled) sampled.visible = true\n"),
        ("  return r\n}", "  if (sampled) sampled.enabled = true\n"),
        ("  check(\n    'W18-490',", "  beforeCheck(a,b,rows)\n  try {\n"),
        (
            "  await barrier(b, rows[1], false)",
            """  } catch (original) {
    try { await afterFailure() } catch { counter.observerError = true }
    throw original
  }
""",
        ),
    ]
    for marker, insert in patches:
        require(text.count(marker) == 1, "Changed measurement point")
        text = text.replace(marker, insert + marker)
    catch = "same(a, b, 'restored', prior).catch(() => null)"
    require(text.count(catch) == 1, "Changed failure handling")
    text = text.replace(
        catch,
        """same(a, b, 'restored', prior).catch((error) => {
    counter.reason = error instanceof assert.AssertionError ? 'assertion' :
      error.name === 'TimeoutError' ? 'timeout' : error.message === 'condition not met' ? 'until' : 'other'
    return null
  })""",
    )
    return (OBSERVE + text).encode()


START = [
    "FE7-dismissal-devices",
    "W18-483",
    "W18-496",
    "W18-627",
    "W18-492",
    "W18-767",
    "W18-493",
    "FE7-dismissal-return",
]
DONE = START + [
    "W18-490",
    "W18-630",
    "W18-491",
    "W18-776",
    "FE7-dismissal-final",
    "FE3.account.scope",
    "FE3.account.scope",
    "FE11.pending.native",
]
CASE = "pending-dismissal"
MODE = {"A": "python", "C": "rust"}


def validate(metrics):
    require(
        type(metrics) is dict and set(metrics) == {"same", "clean", "requests", "ids", "reason", "peers"},
        "Invalid counters",
    )
    require(
        type(metrics["same"]) is bool
        and type(metrics["clean"]) is bool
        and metrics["reason"] in ("none", "assertion", "timeout", "until", "other"),
        "Invalid outcome",
    )
    require((metrics["reason"] == "none") == metrics["same"], "Invalid reason")

    def count(value):
        return type(value) is int and 0 <= value <= 10000

    require(
        type(metrics["requests"]) is list
        and len(metrics["requests"]) == 2
        and all(map(count, metrics["requests"]))
        and count(metrics["ids"]),
        "Missing counts",
    )
    require(
        not metrics["clean"] or (metrics["requests"] == [0, 2] and metrics["ids"] == 2),
        "Inconsistent write count",
    )
    require(type(metrics["peers"]) is list and len(metrics["peers"]) == 2, "Two peers required")

    def detail(data):
        keys = "validScope attached uncertain attention asyncQuestion stableKey stableId freshVersion restored revised".split()
        require(
            type(data) is dict
            and set(data) == set(keys) | {"pending"}
            and all(type(data[k]) is bool for k in keys)
            and type(data["pending"]) is int
            and -1 <= data["pending"] <= 10000,
            "Invalid H091 counter",
        )

    for rec in metrics["peers"]:
        phases = "latest valid visible enabled".split()
        fields = set(phases) | {"indexes", "details"}
        require(
            type(rec) is dict
            and all(type(rec.get(k)) is bool for k in phases)
            and count(rec.get("indexes"))
            and count(rec.get("details")),
            "Invalid field types",
        )
        ordered = [rec[k] for k in phases]
        require(
            ordered == sorted(ordered, reverse=True) and (not metrics["same"] or all(ordered)),
            "Invalid observed phases",
        )
        if rec["latest"]:
            fields.add("read")
            detail(rec.get("read"))
            reading = rec["read"]
            require(
                reading["restored"]
                and reading["attached"]
                and reading["attention"]
                and not reading["uncertain"]
                and not reading["revised"]
                and reading["pending"] == 1,
                "Latest H091 did not match the requested phase",
            )
            if metrics["same"]:
                require(
                    all(
                        reading[k]
                        for k in ("validScope", "asyncQuestion", "stableKey", "stableId", "freshVersion")
                    ),
                    "Same-key update missing a new version",
                )
        if "dom" in rec:
            fields.update({"last", "dom", "restoredReplies"})
            detail(rec.get("last"))
            d = rec["dom"]
            require(
                type(d) is dict
                and set(d) == {"body", "docks", "prompt", "buttons", "enabled"}
                and all(type(d[k]) is bool for k in ("body", "prompt"))
                and all(count(d[k]) for k in ("docks", "buttons", "enabled"))
                and d["buttons"] >= d["enabled"],
                "Invalid DOM counters",
            )
            require(
                count(rec.get("restoredReplies")) and rec["restoredReplies"] <= rec["details"],
                "Invalid reply count",
            )
        require(set(rec) == fields, "Extra or missing counters")
    return metrics


def inputs(matrix, web, batch):
    """The priority run is independent. No service results are required or reused here."""
    require(batch in ("001", "007"), "Unreviewed dismissal batch")
    pins = read_pins(ROOT / f"integration/batches/{batch}.json")
    path = ROOT / f"docs/acceptance/{batch}/matrix.json"
    expected, checksum = MATRICES[batch]
    require(path == path.resolve() and digest(path) == checksum, "Different dismissal matrix")
    public = json.loads(path.read_bytes())
    require(
        public["batch"] == expected
        and pins == {branch: item["commit"] for branch, item in public["branches"].items()}
        and pins["main"] == MAIN,
        "Review frozen sources",
    )
    src = context(matrix, pins)
    require(
        src[0]["batch"] == expected
        and src[0]["branches"] == public["branches"]
        and src[1] == public["sources"]
        and src[2] == {k: public[k] for k in ("batch", "snapshot", "versions")},
        "Wrong batch",
    )
    programs = {}
    groups = {}
    for group in MODE:
        target, proof = checked_group(matrix, src, group)
        groups[group] = {k: proof[k] for k in ("run", "binarySha256", "frontendSha256", "frontendFiles")}
        require(proof == public["groups"][group], "Unexpected program")
        programs[group] = target
    binding = web.parent / ".local/binding.json"
    require(
        binding == binding.resolve()
        and json.loads(binding.read_bytes())
        == dict(
            batch=expected,
            group="A",
            run=groups["A"]["run"],
            main=MAIN,
            commit=pins[FE],
            sha256=groups["A"]["frontendSha256"],
            web=public["sources"]["frontend"]["tree"],
            python=public["sources"]["backend"]["tree"],
        )
        and manifest(web / "dist")["sha256"] == groups["A"]["frontendSha256"]
        and digest(web / "package-lock.json") == src[0]["locks"]["frontend/package-lock.json"],
        "Review browser dependencies",
    )
    package = json.loads((web / "node_modules/playwright/package.json").read_bytes())
    require(
        package["version"] == "1.65.0" and groups["A"]["frontendSha256"] == groups["C"]["frontendSha256"],
        "Wrong environment",
    )
    return programs, pins, groups, package["version"]


def setup(root, matrix, web, batch="001"):
    programs, pins, groups, playwright = inputs(matrix, web, batch)
    app = root / "app"
    extract(ROOT, pins[FE], app, ("scripts", "tests"))
    extract(ROOT, MAIN, app, ("backend", "frontend"))
    require(
        digest(web / "package-lock.json") == digest(app / "frontend/package-lock.json"), "Wrong package lock"
    )
    for name in ("dist", "node_modules"):
        (app / "frontend" / name).mkdir()
    folder = app / "scripts/frontend_acceptance"
    require(all(digest(folder / k) == v for k, v in PINS.items()), "Unexpected fixture")
    source = folder / PROBE
    source.write_bytes(observe(source.read_bytes()))
    require(digest(source) == MEASURED, "Different diagnostic instrumentation")
    subprocess.run(
        ["node", "--check", source], cwd=root, check=True, env=dict(PATH="/usr/bin:/bin", HOME=str(root))
    )
    report = dict(
        batch=MATRICES[batch][0],
        main=MAIN,
        fe=pins[FE],
        rust=pins[BE],
        programs=groups,
        playwright=playwright,
        scripts=PINS,
        measured=digest(source),
        case=CASE,
        engine="chromium",
        view="desktop",
        results=[],
    )
    if batch == "007":
        report.update(
            number=batch,
            issue="INT-047",
            kind="independent-diagnostic",
            pins=pins,
            matrixSha256=MATRICES[batch][1],
            driverSha256=digest(Path(__file__)),
        )
    return programs, report


def run_case(root, web, browsers, group, target, proof):
    assets = target / "frontend/dist"
    binary = target / "backend/codex-rc"
    args = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for p in ("/bin", "/usr", "/lib", "/lib64", "/etc", sys.prefix):
        args.extend(("--ro-bind", p, p))
    for src, dest in (
        (root / "app", "/lab"),
        (assets, "/lab/frontend/dist"),
        (web / "node_modules", "/lab/frontend/node_modules"),
        (browsers, "/browsers"),
    ):
        args.extend(("--ro-bind", src, dest))
    if group == "C":
        args.extend(("--ro-bind", binary, "/rc/service"))
    args.extend(("--tmpfs", "/tmp", "--tmpfs", "/etc/ssh", "--dev", "/dev", "--proc", "/proc"))
    env = dict(
        PATH="/usr/bin:/bin",
        LANG="C.UTF-8",
        HOME="/r/home",
        TMPDIR="/r",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH="backend:tests:scripts:scripts/frontend_acceptance",
        PLAYWRIGHT_BROWSER="chromium",
        PLAYWRIGHT_BROWSERS_PATH="/browsers",
        CODEX_RC_UPDATE_CHECKS="0",
    )
    command = [
        sys.executable,
        "-B",
        "-W",
        "error",
        "scripts/frontend_acceptance/fe11_pending_pair.py",
        "--case",
        "dismissal",
    ]
    if group == "C":
        command.extend(["--rust-binary", "/rc/service"])

    def intact():
        require(
            manifest(assets)["sha256"] == proof["frontendSha256"] and digest(binary) == proof["binarySha256"],
            "Changed input",
        )

    intact()
    with TemporaryDirectory(dir=root) as scratch:
        tmp = Path(scratch)
        (tmp / "home").mkdir(mode=0o700)
        args.extend(("--bind", tmp, "/r", "--chdir", "/lab", "--", *command))
        try:
            job = subprocess.run(args, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=180)
        except subprocess.TimeoutExpired as exc:
            job = subprocess.CompletedProcess(args, 124, exc.stdout or b"", exc.stderr or b"")
        for name, data in (("out", job.stdout), ("err", job.stderr)):
            with (root / f"{group}.{name}").open("xb") as stream:
                stream.write(data)
        metrics = tmp / "metrics.json"
        raw = metrics.read_bytes() if metrics.is_file() else b""
        with (root / f"{group}.counts").open("xb") as stream:
            stream.write(raw)
    intact()
    report = json.loads(job.stdout)
    row = summarize(report, job.returncode, "chromium", group, CASE, proof["frontendFiles"])
    require(
        row["assets"] and report["backend"] == MODE[group] and report["engine"] == "chromium",
        "Invalid service",
    )
    require(
        row["browser"] == "158.0.8127.18"
        and all(
            c["viewport"] == dict(width=1360, height=840) and c["input"] == "mouse" for c in report["checks"]
        ),
        "Unexpected browser",
    )
    if row["passed"]:
        require(row["checks"] == DONE, "Missing native assertion")
    else:
        require(
            row["exit"] == 1
            and row["checks"] == START
            and row["failure"] == "W18-490"
            and report["kind"] == "assertion",
            "Unexpected failure",
        )
    counts = validate(json.loads(raw))
    require(all(("dom" in p) != row["passed"] for p in counts["peers"]), "Wrong post-failure branch")
    return dict(
        group=group,
        backend=MODE[group],
        stdout=sha256(job.stdout).hexdigest(),
        stderr=sha256(job.stderr).hexdigest(),
        observed=counts,
        **row,
    )


def run(matrix, web, browsers, output, batch="001"):
    require(
        __debug__ and os.geteuid() and sys.prefix != sys.base_prefix and sys.platform == "linux",
        "Use an unprivileged Linux venv with assertions",
    )
    require(
        output.resolve() == output
        and not any(output.is_relative_to(p) for p in (ROOT, matrix, web.parent, browsers, sys.prefix)),
        "Use new private output",
    )
    output.mkdir(mode=0o700)
    programs, report = setup(output, matrix, web, batch)
    failed = False
    with (output / "results.jsonl").open("x") as ledger:
        for group, target in programs.items():
            row = run_case(output, web, browsers, group, target, report["programs"][group])
            print(json.dumps(row, sort_keys=True), file=ledger, flush=True)
            report["results"].append(row)
            failed |= not row["passed"]
            print(group, row["exit"], row.get("failure"), row["observed"]["reason"], flush=True)
    with (output / "report.json").open("x") as stream:
        print(json.dumps(report, sort_keys=True, indent=2), file=stream)
    return int(failed)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--batch", choices=("001", "007"), default="001")
    for label in ("matrix", "web", "browsers", "output"):
        parser.add_argument(label, type=Path)
    args = parser.parse_args()
    sys.exit(
        run(*(p.absolute() for p in (args.matrix, args.web, args.browsers, args.output)), batch=args.batch)
    )
