"""INT-033. Record the original first URL matches alongside the last full preflight before H081."""

from batch import ROOT, read_pins, require
from catalog_recheck import install
from goal_flows import replace_once
import replay

CASE = "creation-window"
CASES = {CASE: replay.paired.CASES["creation-receipts"]}

LISTEN = """
  const observed = new WeakMap()
  let eventIndex = 0
  page.on('request', item => observed.set(item, ++eventIndex))
  page.on('response', item => observed.set(item, ++eventIndex))
"""
ORDER = """
  const delivered = selected.every((q,i) =>
    observed.get(q) < observed.get(replies[i]) &&
    observed.get(replies[i]) < observed.get(denied.request()))
"""
# Keep the old predicate intact. Only export counts, booleans and relative positions, never headers or IDs.
WINDOW = """
  const fingerprint = async () => {
    const end = requests.indexOf(denied.request())
    const range = requests.slice(before,end)
    const fields = [api+'targets',base+'/pending',index]
    const positions = fields.map(url=>range.map((q,i)=>q.url()===url?i:-1).filter(i=>i>=0))
    const selected = positions.map(p=>range[p.at(-1)])
    const replies = selected.map(q=>responses.find(r=>r.request()===q))
    // check dispatch
    const approved = end>=before && selected.every((q,i)=>
      q?.method()==='GET' && q.headers()['x-rc-device']===device && replies[i]?.ok()
      && (!i || positions[i].at(-1)>positions[i-1].at(-1))
      && delivered)
    check('INT.create.window.beforeDispatch.'+Number(delivered),delivered,'每条预检回执早于实际提交请求')
    const latest = !!approved &&
      (await replies[0].json()).items.some(t=>t.id===target.id && t.manageable) &&
      (await replies[1].json()).epoch===epoch &&
      Array.isArray((await replies[2].json()).items)
    for (const [i,key] of ['H045','H070','H067'].entries()) {
      const hits=positions[i]
      const vals=[hits.length,(hits[0]??-1)+1,(hits.at(-1)??-1)+1]
      check('INT.create.window.'+key+'.'+vals.join('.'),vals.every(Number.isSafeInteger),'确认前读取次数及首次和最后位置')
    }
    check('INT.create.window.last.'+Number(latest),latest,'同一目标、设备与代次的有序预检')
  }
  await fingerprint()
"""


def prepare(src, cases, group):
    require(group == "D" and set(cases) == {"clients", CASE}, "Run D separately")
    install(src, {"clients", "creation-receipts"}, group)
    path = src / "scripts/frontend_acceptance/creation_receipts_pair.mjs"
    needle = "  const observations = {"
    marker = "  const before = requests.length"
    body = replace_once(path.read_text(), marker, LISTEN + marker)
    path.write_text(replace_once(body, needle, replace_once(WINDOW, "    // check dispatch", ORDER) + needle))


def assess(row, _):
    if row["case"] == "clients":
        return True
    ids = row["checks"]
    return {
        "INT.create.window.beforeDispatch.1",
        "INT.create.window.last.1",
        "INT.create.preflight.1",
        "INT.create.posts.1",
        "INT.create.rejected",
        "W10-029",
        "W10-039",
        "FE11.creation.native",
        "FE3.account.scope",
    } <= set(ids) and all(
        sum(s.startswith(f"INT.create.window.{name}.") for s in ids) == 1 for name in ("H045", "H070", "H067")
    )


if __name__ == "__main__":
    args = replay.parser(__doc__).parse_args()
    require(read_pins(args.pins) == read_pins(ROOT / "integration/batches/018.json"), "Expected 018")
    args.groups, args.engines, args.views, args.cases = ["D"], ["firefox"], ["touch"], [CASE]
    raise SystemExit(replay.run(args, cases=CASES, prepare_extra=prepare, assess=assess))
