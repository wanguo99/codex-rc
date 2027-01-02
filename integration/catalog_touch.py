"""Trace the held touch batch on 006 D, retaining the original controls, native verifier and deadlines."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import BE, FE, ROOT, read_pins
from evidence import checked_group, context
from paired import summarize
from prepare_matrix import extract
from scripts.build.artifacts import manifest
from scripts.build.common import digest, require

BATCH = "1cf36f52bf2f440c9a70d48c02799bd7"
MAIN = "315a1e8b986f4692015035fe19a591ed0c86f46a"
FRONT = "b302558d2a668e7209625077e6f33e460dc6140b"
RUST = "c8e2930646b3843bef6442ae21f1761d38f58888"
PUBLIC = ROOT / "docs/acceptance/006"
PROBE = "catalog_batch_round_pair.mjs"
NATIVE = "fe11_catalog_pair.py"
PINS = {
    PROBE: "2f50ab04a377d7adf57fdc5a2650d6aaf885c15c54595d5916b31952e8856f05",
    NATIVE: "2d341c93f9e851a8e9617069bbd2f48b1b8215a1abae0e61c399aefe577a20a2",
    "fe11_catalog_pair.mjs": "67d8a7a6a8230a5cdced25e9b851a2544865e6f8512fb0413f648b8399e52c20",
    "catalog_batch_round_pair.py": "1d388089502afeacc25ac0402e54c8b815a92cb284b69c996f29b02271d769d0",
    "registry_fixture.mjs": "9ba8318d6dbbf039d83254fc238b4794260fa78e3476c468fdc7b5ec92f8bb0a",
    "single_target.py": "a7d729c5667c775b34cb26fbdde7370e6e38133052b3e1d1437d0883ee5f1cca",
    "runtime_pair.py": "edc0df5314638dfe35a6ea716ec518ca48f69d3b1694712ddf3b1352795ff39e",
}
ENGINES = {"chromium": "158.0.8127.18", "firefox": "159.0"}
SCHEDULE = ("chromium", "chromium", "firefox", "chromium", "firefox", "chromium")
DONE = [
    "FE4.batch.cold",
    "W10-153.archive",
    "W10-160.archive",
    "W10-155.archive",
    "W10-223",
    "W10-153.unarchive",
    "W10-160.unarchive",
    "W10-155.unarchive",
    "W10-224",
    "FE4.batch.returned",
    "FE3.account.scope",
    "FE11.catalog.native",
]

# Mark only the original checks. Everything before the end of line 143 remains
# on its original source line. Read the trace after the final check or after a
# caught failure. Never issue a second click, a request, or a synthetic reply.
OBSERVE = r"""
import { writeFileSync } from 'node:fs'
const trace = { stages: [], fallback: 0, held: 0 }
let sample, began
function startTrace(action) {
  sample = { action, checks: {}, waitingMs: 0 }
  trace.stages.push(sample)
}
function marked(key, value) {
  sample.checks[key] = value
  return value
}
function beforeRelease(requests, start, batch, batches) {
  const recent = requests.slice(start)
  sample.writes = batches()
  sample.replies = recent.filter(r => r.url() === batch).length
  sample.indexes = recent.filter(r => r.url() === base+'/pending' && r.ok()).length
  sample.targets = recent.filter(r => r.url() === targets && r.ok()).length
  sample.held = trace.held
  sample.fallback = trace.fallback
}
async function installTrace(page, writes) {
  process.once('exit', () => {
    trace.writes = writes.filter(url => url === base+'/batch').length
    writeFileSync('/r/observer.json', JSON.stringify(trace), {flag: 'wx'})
  })
  await page.addInitScript(() => {
    const traces = []
    let track, previous
    function state() {
      const selector = document.querySelector('select[aria-label="批量操作"]')
      const button = selector?.nextElementSibling
      const controls = selector?.parentElement
      const title = button?.textContent.trim() ?? ''
      const label = /^确认(归档|恢复归档) (\d+) 项$/.exec(title)
      const rows = [...document.querySelectorAll('.thread-entry .batch-row-check input')]
      const statuses = [...document.querySelectorAll('.reader-batch-results li')]
      const exit = document.querySelector('button[aria-label="关闭批量管理"]')
      return {
        connected: track.original.isConnected,
        same: button === track.original,
        button: button?.tagName === 'BUTTON',
        disabled: !!button?.disabled,
        action: label ? label[1] === '归档' ? 'archive' : 'unarchive' : button ? 'other' : 'absent',
        count: label ? Number(label[2]) : -1,
        busy: !!controls?.querySelector('[role="status"]')?.textContent.includes('正在处理所选会话'),
        comboDisabled: !!selector?.disabled,
        clearDisabled: !!controls?.querySelector('button:last-of-type')?.disabled,
        exitDisabled: !!exit?.disabled,
        rows: rows.length, checked: rows.filter(row => row.checked).length,
        pending: statuses.filter(row => row.textContent.includes('提交中')).length,
        confirmed: statuses.filter(row => row.textContent.includes('已确认')).length,
      }
    }
    function stamp() {
      if (!track) return
      const current = state()
      const key = JSON.stringify(current)
      if (key === previous) return
      previous = key
      if (track.values.length < 48) track.values.push(current)
      else track.record.overflow = true
      if (current.busy) track.busy = true
      if (!current.busy && track.busy) track = null
    }
    document.addEventListener('click', event => {
      const original = event.target.closest?.('button')
      if (!original || !/^确认(归档|恢复归档) 2 项$/.test(original.textContent.trim())) return
      const values = []
      const record = { values, overflow:false }
      traces.push(record)
      track = {original, values, record, busy:false}
      previous = ''
      stamp()
    },true)
    const mutations = new MutationObserver(stamp)
    mutations.observe(document, {attributes:true, characterData:true, childList:true, subtree:true})
    window.readBatchSamples = (failed) => {
      stamp()
      const result = { traces }
      if (failed) {
        const el = document.querySelector('select[aria-label="批量操作"]')?.nextElementSibling
        result.final = {
          visible: !!el && el.getClientRects().length > 0 && getComputedStyle(el).visibility === 'visible',
          excluded: !!el?.closest('[inert],[aria-hidden="true"],[hidden]'),
          labelOverride: !!el?.matches('[aria-label],[aria-labelledby]'),
          ...stateAtEnd()
        }
      }
      return result
    }
    function stateAtEnd() {
      return track ? state() : traces.at(-1)?.values.at(-1)
    }
  })
}
async function collectTrace(page,failed) {
  try {
    trace.ui = await page.evaluate(broken => window.readBatchSamples(broken),failed)
  } catch {
    trace.observerError = true
  }
}
"""

# Read only the private synthetic host after run() has returned or failed.
# Its original verifier still runs under exactly its former conditions.
NATIVE_TRACE = """
def collect_counts(host):
    from catalog_batch_round_pair import COLD
    counts = dict(archived=len(host.archived & COLD), saved=len(host.saved & COLD),
                  archive=len(host.calls("thread/archive")), unarchive=len(host.calls("thread/unarchive")),
                  version=host.version)
    with open("/r/native.json","x") as stream:
        print(json.dumps(counts),file=stream)

"""


def instrument(script, raw):
    require(
        script in (PROBE, NATIVE) and sha256(raw).hexdigest() == PINS[script], "Review changed catalog script"
    )
    text = raw.decode()
    if script == NATIVE:
        call = '            await run(home, binary, narrow, Current, "fe11_catalog_pair.mjs", active_catalog=case == "search")'
        require(
            text.count(call) == 1 and text.count("    class Current(target):") == 1,
            "Unexpected native verifier",
        )
        text = text.replace(
            "    class Current(target):",
            """    hosts = []
    class Current(target):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            hosts.append(self)
""",
        )
        text = text.replace(
            call,
            "            try:\n    "
            + call
            + "\n            finally:\n                if hosts:\n                    collect_counts(hosts[0])",
        )
        return (NATIVE_TRACE + text).encode()
    steps = [
        ("  await page.goto(origin)", "  await installTrace(page, writes); await page.goto(origin)"),
        ("      ready.resolve(route.request())", "      trace.held++; ready.resolve(route.request())"),
        ("    await route.fallback()", "    trace.fallback++; await route.fallback()"),
        ("    await activate(confirm)", "    startTrace(action); await activate(confirm)"),
        (
            "    } finally {\n      unlock.resolve()",
            """    } catch (error) { sample.waitingMs = began ? Math.round(performance.now()-began) : 0; await collectTrace(page,true); throw error } finally {
      beforeRelease(requests,start,batch,batches); unlock.resolve()""",
        ),
        ("  )\n}\nif (process.argv", "  ); await collectTrace(page,false)\n}\nif (process.argv"),
    ]
    for key, target in (
        ("close", "close"),
        ("combo", "combo"),
        ("confirm", "confirm"),
        ("clear", "button(page, '清空')"),
    ):
        expression = f"(await {target}.isDisabled())"
        wrapper = f"marked('{key}',{expression})"
        if key == "confirm":
            wrapper = "(began=performance.now()," + wrapper + ")"
        steps.append((expression, wrapper))
    for marker, replacement in steps:
        require(text.count(marker) == 1, "Changed control probe")
        text = text.replace(marker, replacement)
    require(
        len(text.splitlines()) == len(raw.splitlines())
        and "await confirm.isDisabled()" in text.splitlines()[142],
        "Shifted original checks",
    )
    return (text + OBSERVE).encode()


def setup(matrix, web, root):
    pins = read_pins(ROOT / "integration/batches/006.json")
    require((pins["main"], pins[FE], pins[BE]) == (MAIN, FRONT, RUST), "Review 006 sources")
    src = context(matrix, pins)
    target, actual = checked_group(matrix, src, "D")
    public = json.loads((PUBLIC / "increment.json").read_bytes())
    proof = {k: actual[k] for k in ("run", "binarySha256", "frontendSha256", "frontendFiles")}
    require(
        src[0]["batch"] == public["batch"] == BATCH
        and all(public["groups"]["D"][k] == v for k, v in proof.items()),
        "Wrong build",
    )
    app = root / "app"
    extract(ROOT, FRONT, app, ("scripts", "tests"))
    extract(ROOT, MAIN, app, ("backend",))
    extract(ROOT, src[0]["sources"]["rust-frontend"]["tree"], app / "frontend")
    for name in ("dist", "node_modules"):
        (app / "frontend" / name).mkdir()
    expected = digest(app / "frontend/package-lock.json")
    version = json.loads((web / "node_modules/playwright/package.json").read_bytes())["version"]
    require(
        expected == digest(web / "package-lock.json") and version == "1.65.0",
        "Use the matching offline browser dependencies",
    )
    folder = app / "scripts/frontend_acceptance"
    require(all(digest(folder / k) == v for k, v in PINS.items()), "Unexpected fixture")
    measured = {}
    for name in (PROBE, NATIVE):
        source = folder / name
        source.write_bytes(instrument(name, source.read_bytes()))
        measured[name] = digest(source)
    subprocess.run(
        ["node", "--check", folder / PROBE],
        cwd=root,
        env=dict(PATH="/usr/bin:/bin", HOME=str(root)),
        check=True,
    )
    compile((folder / NATIVE).read_bytes(), NATIVE, "exec")
    return target, dict(
        batch=BATCH,
        group="D",
        case="catalog-round",
        view="touch",
        main=MAIN,
        fe=FRONT,
        rust=RUST,
        program=proof,
        playwright=version,
        lock=expected,
        scripts=PINS,
        measured=measured,
        results=[],
    )


def verified(data, native, passed):
    def number(n, limit=1000):
        return type(n) is int and 0 <= n <= limit

    def flags(s, keys):
        return all(type(s[k]) is bool for k in keys)

    require(
        type(native) is dict
        and set(native) == {"archive", "unarchive", "archived", "saved", "version"}
        and all(number(k) for k in native.values()),
        "Invalid synthetic counts",
    )
    require(
        type(data) is dict
        and set(data) == {"stages", "held", "fallback", "writes", "ui"}
        and all(number(data[k]) for k in ("held", "fallback", "writes")),
        "Invalid counts",
    )
    records = data["stages"]
    require(
        type(records) is list and 1 <= len(records) <= 2 and (not passed or len(records) == 2),
        "Invalid phases",
    )
    if passed:
        require(
            native == dict(archive=2, unarchive=2, archived=0, saved=2, version=2)
            and data["held"] == data["fallback"] == data["writes"] == 2,
            "Mismatch between native and browser totals",
        )
    for i, stage in enumerate(records):
        nums = {"held", "fallback", "writes", "replies", "indexes", "targets"}
        require(
            type(stage) is dict
            and set(stage) == nums | {"action", "checks", "waitingMs"}
            and all(number(stage[k]) for k in nums)
            and stage["action"] == ("archive", "unarchive")[i]
            and number(stage["waitingMs"], 180_000),
            "Invalid action",
        )
        checks = stage["checks"]
        require(
            type(checks) is dict
            and set(checks) <= {"close", "combo", "confirm", "clear"}
            and flags(checks, checks),
            "Invalid phase checks",
        )
        if passed:
            require(
                checks == dict(close=True, combo=True, confirm=True, clear=True)
                and stage["held"] == i + 1
                and stage["fallback"] == stage["writes"] == i
                and stage["targets"]
                and stage["indexes"]
                and stage["replies"] == stage["waitingMs"] == 0,
                "Unverified batch gate",
            )
    view = data["ui"]
    require(
        type(view) is dict and set(view) == ({"traces"} if passed else {"traces", "final"}), "Invalid summary"
    )

    def state(s, final=False):
        bools = set("connected same button disabled busy comboDisabled clearDisabled exitDisabled".split())
        if final:
            bools.update({"excluded", "labelOverride", "visible"})
        nums = set("rows checked pending confirmed".split())
        require(
            type(s) is dict
            and set(s) == bools | nums | {"action", "count"}
            and flags(s, bools)
            and all(number(s[k]) for k in nums)
            and type(s["count"]) is int
            and -1 <= s["count"] <= 1000
            and s["action"] in ("archive", "unarchive", "other", "absent"),
            "Invalid visible state",
        )

    require(type(view["traces"]) is list and len(view["traces"]) == len(records), "Missing activation")
    for item in view["traces"]:
        require(
            type(item) is dict
            and set(item) == {"overflow", "values"}
            and item["overflow"] is False
            and type(item["values"]) is list
            and 1 <= len(item["values"]) <= 48,
            "Invalid DOM trace",
        )
        for step in item["values"]:
            state(step)
    if not passed:
        state(view["final"], True)
    return data


def trial(index, engine, root, web, browsers, target, proof):
    assets = target / "frontend/dist"
    binary = target / "backend/codex-rc"
    args = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc", sys.prefix):
        args.extend(("--ro-bind", path, path))
    for local, dest in (
        (root / "app", "/lab"),
        (assets, "/lab/frontend/dist"),
        (web / "node_modules", "/lab/frontend/node_modules"),
        (browsers, "/browsers"),
        (binary, "/rc/service"),
    ):
        args.extend(("--ro-bind", local, dest))
    args.extend(("--tmpfs", "/tmp", "--tmpfs", "/etc/ssh", "--dev", "/dev", "--proc", "/proc"))
    env = dict(
        PATH="/usr/bin:/bin",
        LANG="C.UTF-8",
        HOME="/r/home",
        TMPDIR="/r",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH="backend:tests:scripts:scripts/frontend_acceptance",
        PLAYWRIGHT_BROWSER=engine,
        PLAYWRIGHT_BROWSERS_PATH="/browsers",
        CODEX_RC_UPDATE_CHECKS="0",
    )
    command = [
        sys.executable,
        "-B",
        "-W",
        "error",
        "scripts/frontend_acceptance/fe11_catalog_pair.py",
        "--case",
        "round",
        "--rust-binary",
        "/rc/service",
        "--narrow",
    ]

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

        def retain(name, data):
            with (root / f"{index}-{engine}.{name}").open("xb") as stream:
                stream.write(data)

        retain("out", job.stdout)
        retain("err", job.stderr)
        for key in ("native", "observer"):
            file = tmp / (key + ".json")
            if file.is_file():
                retain(key, file.read_bytes())
    intact()
    result = json.loads(job.stdout)
    row = summarize(result, job.returncode, engine, "D", "catalog-round", proof["frontendFiles"])
    require(
        row["assets"]
        and result["backend"] == "rust"
        and result["engine"] == engine
        and row["browser"] == ENGINES[engine],
        "Invalid service",
    )
    require(
        all(c["viewport"] == dict(width=390, height=844) and c["input"] == "touch" for c in result["checks"]),
        "Unexpected viewport",
    )
    if row["passed"]:
        require(row["checks"] == DONE, "Missing final checks")
    else:
        require(
            row["exit"] == 1
            and result["kind"] == "timeout"
            and result["line"] == 143
            and row["checks"] in (DONE[:1], DONE[:5]),
            "Unexpected failure",
        )
        row.update(reason=result["kind"], line=result["line"])
    native, observed = (
        json.loads((root / f"{index}-{engine}.{k}").read_bytes()) for k in ("native", "observer")
    )
    verified(observed, native, row["passed"])
    return dict(
        index=index,
        engine=engine,
        stdout=sha256(job.stdout).hexdigest(),
        stderr=sha256(job.stderr).hexdigest(),
        observed=observed,
        native=native,
        **row,
    )


def run(matrix, web, browsers, root):
    require(
        __debug__ and os.geteuid() and sys.prefix != sys.base_prefix and sys.platform == "linux",
        "Use unprivileged Linux and a venv",
    )
    require(
        root.resolve() == root
        and not any(root.is_relative_to(p) for p in (ROOT, matrix, web.parent, browsers, sys.prefix)),
        "Use new private scratch",
    )
    root.mkdir(mode=0o700)
    target, report = setup(matrix, web, root)
    outcomes = set()
    with (root / "results.jsonl").open("x") as stream:
        for i, engine in enumerate(SCHEDULE, 1):
            row = trial(i, engine, root, web, browsers, target, report["program"])
            print(json.dumps(row, sort_keys=True), file=stream, flush=True)
            report["results"].append(row)
            outcomes.add(row["passed"])
            print(i, engine, row["exit"], row.get("line"), row["native"], flush=True)
            if len(outcomes) == 2:
                break
    with (root / "report.json").open("x") as stream:
        print(json.dumps(report, sort_keys=True, indent=2), file=stream)
    return int(False in outcomes)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matrix", "web", "browsers", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    sys.exit(run(*(p.absolute() for p in (args.matrix, args.web, args.browsers, args.output))))
