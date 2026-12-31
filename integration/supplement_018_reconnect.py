"""INT-022. Observe 018 draft reconnect clicks and private SSH counts at the original timeouts."""

from textwrap import indent

from batch import require
import catalog_recheck_draft as detail
import catalog_recheck_press as press
import catalog_recheck_reconnect as old
from goal_flows import replace_once
import replay
from scripts.build.common import digest
from upload_018 import fixed

FROZEN = {
    "single_target.py": "a7d729c5667c775b34cb26fbdde7370e6e38133052b3e1d1437d0883ee5f1cca",
    "draft_pair.py": "0ca12186050f9a24fdaaaf9673b81f0805c21fd2096c1c1831c79068752f062a",
    "registry_fixture.mjs": "bb8898972ea328686448a5beb3900048d01b8db3f5ed536a2c4593a9056f3fd5",
}
# Run synchronously before the framework handles click. Keep the original fetch promise,
# never retain URLs, request bodies or response text.
WATCH = """
    let total = 0, current
    const action = (button) => button?.closest('.environment-card') ? target(button) : 0
    document.addEventListener('click', e => {
      const button = e.target.closest('button')
      if (target(button) === 3) {
        current = { prior: total, before: 0, after: 0, taps: 0, opens: 0, reads: 0, following: 0 }
      } else if (current && e.isTrusted && action(button) === 1) {
        current.taps++
      } else if (current && e.isTrusted && action(button) === 2) {
        current.opens++
      }
    }, true)
    const nativeFetch = window.fetch
    window.fetch = function (input, options) {
      const url = new URL(input?.url ?? input, location.href)
      const method = options?.method ?? input?.method ?? 'GET'
      if (url.origin === location.origin && url.pathname.startsWith('/api/v2/targets/')) {
        if (url.pathname.endsWith('/reconnect') && method === 'POST') {
          total++
          if (current) current[current.taps ? 'after' : 'before']++
        }
        if (current && url.pathname.endsWith('/status') && method === 'GET') {
          current[current.opens ? 'following' : 'reads']++
        }
      }
      return Reflect.apply(nativeFetch, this, arguments)
    }
    window.readReconnect = () => current
"""
CORRELATE = """
    const operation = opening.request().postDataJSON().operationId
    check('INT.epoch.' + label,
      opening.status() === 202 && opening.request().method() === 'POST' &&
      operation && operations.has(operation) && reply.operationId === operation &&
      latest.operationId === operation && known.targetId === target.id &&
      known.connectionEpoch === epoch && latest.connectionEpoch !== first.epoch &&
      (label === 'same' ? verified.scope === first.scope : verified.scope !== first.scope),
      '同一次 H075 发出、回执、详情操作号对应，目标一致，新代次和身份范围分别符合预期')
"""
REPORT = """
      const counts = await page.evaluate(() => window.readReconnect())
      for (const [field, count] of Object.entries(counts ?? {})) {
        check('INT.action.' + label + '.' + field + '.' + count,
          Number.isSafeInteger(count) && count >= 0, '断开确认后到本轮结束的触点及请求数')
      }
"""
NATIVE = """
                verified = 0
                try:
{exercise}
                    verified = 1
                finally:
                    if script == "draft_pair.mjs":
                        turns = sum(f.get("method", "").startswith("turn/") for f in host.frames)
                        print("INT draft", len(host.auth), len(host.calls("thread/start")),
                              len(host.calls("turn/start")), len(host.calls("turn/steer")), turns,
                              int(host.account == "beta"), verified,
                              file=__import__("sys").stderr, flush=True)"""


def service(text):
    begin = text.index("                await probe(")
    end = text.index("\n\n\ndef run_single", begin)
    exercise = text[begin:end]
    return replace_once(text, exercise, NATIVE.format(exercise=indent(exercise, "    ")))


def observe(text, fault):
    text = old.instrument(text, fault, False)
    anchor = "    const active = []"
    text = replace_once(text, anchor, anchor + press.WATCH + WATCH)
    anchor = "      page.off('request', watch)"
    text = replace_once(text, anchor, anchor + press.REPORT + REPORT)
    anchor = "    step = 'done'"
    return replace_once(text, anchor, CORRELATE + anchor)


def prepare(src, scenarios, group, fault=False):
    folder = src / "scripts/frontend_acceptance"
    require(all(digest(folder / name) == value for name, value in FROZEN.items()), "Changed fixture")
    detail.install(src, scenarios, group)
    browser = folder / "draft_pair.mjs"
    browser.write_text(observe(browser.read_text(), fault))
    single = folder / "single_target.py"
    single.write_text(service(single.read_text()))


def counts(checks, label):
    prefix = "INT.action." + label + "."
    fields = [check.removeprefix(prefix).split(".") for check in checks if check.startswith(prefix)]
    require(len(dict(fields)) == len(fields), "Duplicate click marker")
    return {k: int(n) for k, n in fields}


def assess(row, report):
    if row["case"] == "clients":
        return True
    if not detail.assess(row, report) or row["view"] != "touch":
        return False
    checks = row["checks"]
    if not {"W15-104.restore", "W15-095.separate", "W15-108.active", "W15-107.edit"} <= set(checks):
        return False
    for index, label in enumerate(("same", "changed")):
        values = counts(checks, label)
        if values.pop("reads", -1) < 0 or values.pop("following", 0) < 1:
            return False
        if values != dict(prior=index, before=0, after=1, taps=1, opens=1):
            return False
        if checks.count("INT.epoch." + label) != 1:
            return False
    return True


def main():
    parser = replay.parser(__doc__)
    parser.add_argument("--fault", action="store_true", help="Abort only the second H075 in B Chromium")
    args = parser.parse_args()
    fixed(args.pins)
    args.cases = ["draft"]
    args.groups = ["B"] if args.fault else ["B", "D"]
    args.engines = ["chromium"] if args.fault else ["chromium", "firefox", "webkit"]
    args.views = ["touch"]

    def install(src, scenarios, group):
        prepare(src, scenarios, group, args.fault)

    def verify(row, report):
        return row["case"] == "clients" or (not args.fault and assess(row, report))

    return replay.run(args, prepare_extra=install, assess=verify)


if __name__ == "__main__":
    raise SystemExit(main())
