"""017 touch diagnostics on temporary test copies. Preserve original gates and all service checks."""

import json
import sys

from batch import require
from candidate_controls import bound
import catalog_touch
from goal_flows import replace_once
from message_states import unique
import paired
import replay
from scripts.build.common import digest

# Capture the actual input at the time of the event. Keep the initial page and
# indexed directory independent, including requests with identical paths.
SEARCH = """
  const firstRows = await displayed()
  const metrics = {
    input: timing.length,
    delayUs: Math.round(elapsed * 1000),
    preflight: Number(firstHit.ok),
    max: Number((await input.getAttribute('maxlength')) === '160'),
    rows: firstRows.length,
    alias: Number(same(firstRows, ['alpha alias'])),
    titleCursor: Number(!!firstHit.index.nextCursor),
    catalogCursor: Number(!!firstHit.main.nextCursor),
  }
  for (const [key, value] of Object.entries(metrics)) {
    check('INT.search.' + key + '.' + value, Number.isSafeInteger(value), '搜索首屏分项观察')
  }
  check('INT.search.length', timing.length === 160, '保留完整输入和首尾空格')
"""
CREATE = """
  const observations = {
    preflight: await prior(before, denied.request()),
    rejected: denied.ok() && invalid.state === 'rejected',
    alert: !!(await warning.innerText()).trim(),
    enabled: await submit.isEnabled(),
    name: (await name.inputValue()) === 'First selection',
    path: (await control('工作目录').innerText()).includes('/workspace'),
    posts: sent().length,
  }
  for (const [key, value] of Object.entries(observations)) {
    check('INT.create.' + key + '.' + Number(value), Number.isSafeInteger(Number(value)), '拒绝后分项观察')
  }
  check('INT.create.rejected', Object.values(observations).every(v => Number(v) === 1),
    '当前后端只接受明确拒绝，保留输入、警告和重试能力')
"""
# Keep the original click and response predicates. The additional check also
# links the returned request object to the action window and verifies a real tap.
DRAFT = """
    const status = []
    const track = r => { if (r.url() === base + '/status') status.push(r) }
    page.on('request', track)
"""
BEFORE = """
    const detail = button(card, '详情')
    await detail.evaluate(element => {
      window.detailClick = null
      element.addEventListener('click', e => {
        window.detailClick = { trusted: e.isTrusted, time: performance.now() }
      }, { capture: true, once: true })
    })
    const beforeDetails = status.length
    check('INT.details.' + label + '.before.' + beforeDetails, beforeDetails >= 1, '已见断开前的状态读取')
"""
AFTER = """
    page.off('request', track)
    const action = await page.evaluate(url => {
      const clicks = window.detailClick
      const reads = performance.getEntriesByName(url, 'resource').filter(e => e.startTime >= clicks?.time)
      return [Number(!!clicks?.trusted), reads.length]
    }, base + '/status')
    const observed = {
      after: status.length - beforeDetails,
      matched: Number(status.slice(beforeDetails).includes(after.request())),
      ok: Number(after.ok() && after.request().method() === 'GET'),
      tapped: action[0], resourceReads: action[1],
      changed: Number(!!latest.connectionEpoch && latest.connectionEpoch !== epoch),
      sent: writes.filter(url => url.endsWith('/messages')).length,
    }
    for (const [key, value] of Object.entries(observed)) {
      check('INT.details.' + label + '.' + key + '.' + value, Number.isSafeInteger(value), '详情读取分项观察')
    }
    check('INT.details.' + label + '.bound',
      observed.tapped && observed.matched && observed.ok && observed.changed && !observed.sent,
      '真实点击、操作窗口内的新请求、原请求对象的成功回执、新代次，无自动发送')
"""
FIXTURES = {
    "search": (
        "catalog_search_pair.mjs",
        "1286e686aed0debcd5df9b51660a8ab35181b4cfc4d0b6a30f61a55bd8394d26",
        [
            (
                "start: performance.now(), empty: 0",
                "start: performance.now(), length: search.value.length, empty: 0",
            ),
            ("  const elapsed = timing.empty - timing.start", SEARCH),
        ],
    ),
    "creation-receipts": (
        "creation_receipts_pair.mjs",
        "7846628458e610dbf16bb971906603e0b2ec72f587e33e53f958360ba7834b8e",
        [("  const rejected = denied.request().postDataJSON().operationId", CREATE)],
    ),
    "draft": (
        "draft_pair.mjs",
        "78e15739f8299e390bb48fd88444d1006682182a4920a683441e7b3c932e2c7b",
        [
            ("  async function reconnect(epoch, label) {", DRAFT),
            ("""    await card.locator('.device-state[data-state="online"]').waitFor()""", BEFORE),
            ("    const latest = await after.json()", AFTER),
        ],
    ),
}
CASES = {key: paired.CASES[key] for key in ("catalog-round", *FIXTURES)}


def install_batch(folder):
    # 006 and 017 share exactly these fixture bytes. Capture both stages
    # while the request is still held, before the original unlock() executes.
    js = folder / catalog_touch.PROBE
    py = folder / catalog_touch.NATIVE
    probe = catalog_touch.instrument(js.name, js.read_bytes()).decode()
    native = catalog_touch.instrument(py.name, py.read_bytes()).decode()
    probe = replace_once(probe, "'/r/observer.json'", "process.env.RC_TRACE_PATH + '.ui'")
    probe = replace_once(
        probe,
        "      beforeRelease(requests,start,batch,batches); unlock.resolve()",
        """      try {
        const end = await page.evaluate(() => window.readBatchSamples(true).final)
        writeFileSync(process.env.RC_TRACE_PATH + '.' + action, JSON.stringify(end), {flag:'wx'})
      } finally { beforeRelease(requests,start,batch,batches); unlock.resolve() }
""",
    )
    native = replace_once(native, '"/r/native.json"', 'os.environ["RC_TRACE_PATH"] + ".native"')
    native = replace_once(native, "if hosts:", 'if hosts and case == "round":')
    js.write_text(probe)
    py.write_text(native)


def install(src, scenarios, group):
    require(group in ("B", "D") and not (src / ".git").exists(), "Private FE fixture required")
    folder = src / "scripts/frontend_acceptance"
    if "catalog-round" in scenarios:
        install_batch(folder)
    for case in set(scenarios) - {"clients", "catalog-round"}:
        name, pinned, steps = FIXTURES[case]
        path = folder / name
        require(digest(path) == pinned, "Changed fixture " + name)
        body = path.read_text()
        for marker, extra in steps:
            body = replace_once(body, marker, extra if marker.startswith("start:") else marker + extra)
        path.write_text(body)


def batch_details(folder, key, passed):
    def read(suffix):
        path = folder / ("-".join(key) + ".trace." + suffix)
        return json.loads(path.read_bytes(), object_pairs_hook=unique)

    native = read("native")
    ui = catalog_touch.verified(read("ui"), native, passed)
    stages = []
    for i, stage in enumerate(ui["stages"]):
        gate = read(stage["action"])
        # Apply the existing schema for an additional sample from inside the gate.
        view = dict(ui["ui"], final=gate)
        catalog_touch.verified(dict(ui, ui=view), native, False)
        states = ui["ui"]["traces"][i]["values"]
        stages.append(dict(stage, heldState=gate, counts=[v["count"] for v in states]))
    return dict(native=native, writes=ui["writes"], stages=stages)


def locked(gate):
    return (
        all(
            gate[k]
            for k in (
                "button",
                "same",
                "connected",
                "visible",
                "busy",
                "disabled",
                "comboDisabled",
                "clearDisabled",
                "exitDisabled",
            )
        )
        and not gate["excluded"]
    )


def run(args):
    require(args.views == ["touch"] and not args.explain, "Use the touch control without --explain")

    def assess(row, _):
        cases = {
            "creation-receipts": {"INT.create.rejected", "W10-029", "W10-039", "FE11.creation.native"},
            "search": {
                "INT.search.length",
                "W09-020",
                "W09-020.unchanged",
                "W09-033.both",
                "FE11.catalog.native",
            },
            "draft": {
                "INT.details.same.bound",
                "INT.details.changed.bound",
                "W15-104.once",
                "W15-108.saved",
                "FE6.2.noReplay",
            },
            "catalog-round": set(catalog_touch.DONE),
            "clients": paired.CLIENTS,
        }
        if row["case"] == "catalog-round":
            data = batch_details(args.output / "private", tuple(row[k] for k in replay.FIELDS), True)
            if not all(locked(stage["heldState"]) for stage in data["stages"]):
                return False
        return cases[row["case"]] | {"FE3.account.scope"} <= set(row["checks"])

    return replay.run(args, prepare_extra=install, assess=assess)


if __name__ == "__main__":
    sys.exit(bound(paired.cli, CASES=CASES, run=run)())
