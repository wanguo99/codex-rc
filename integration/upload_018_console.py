"""018 follow-up. Correlate Chromium console categories with the unmodified full-page trace."""

import json
from types import SimpleNamespace

from batch import require
from candidate_controls import bound
from goal_flows import replace_once
import replay
import replay_trace
from rollup import identity
from scripts.build.common import digest
import upload_018 as probe
from upload_018_results import export

TRACE_SHA = "122cccd592964ea26b68001a6de1034af9735f46680ba4fe4a81e59c6edf0c4e"
# Never log actual message text, browser URLs or headers, including on unexpected errors.
CATEGORIES = r"""
const diagnostics = []
process.once('exit', () => {
  writeFileSync(process.env.RC_TRACE_PATH + '.console', JSON.stringify(diagnostics), { flag: 'wx', mode: 0o600 })
})
function classify(message, origin) {
  const raw = message.text()
  const url = message.location().url
  const source = !url ? 'none' : !url.startsWith(origin + '/') ? 'external' :
    url.startsWith(origin + '/api/v2/') ? 'api' : url.startsWith(origin + '/manifest.') ? 'manifest' :
    url.startsWith(origin + '/assets/') ? 'asset' : url.startsWith(origin + '/icons/') ? 'icon' : 'page'
  const reasons = {
    status401: /status of 401/i,
    status409: /status of 409/i,
    status422: /status of 422/i,
    status404: /status of 404/i,
    policy: /content.security.policy|cross.origin|CORS/i,
    certificate: /certificat|ERR_CERT/i,
    aborted: /abort|cancel/i,
    serviceWorker: /service.?worker/i,
    manifest: /manifest/i,
    preload: /preload/i,
    network: /net::ERR_|failed to load resource/i,
    socket: /websocket/i,
  }
  return [source, Object.keys(reasons).find(k => reasons[k].test(raw)) ?? 'other']
}
"""
SOURCES = {"none", "external", "api", "manifest", "asset", "icon", "page"}
REASONS = set(
    "status401 status409 status422 status404 policy certificate aborted serviceWorker manifest preload network socket other".split()
)


def extend(trace):
    require(digest(trace) == TRACE_SHA, "Review changed trace")
    text = replace_once(
        trace.read_text(),
        "    if (message.type() === 'error') log('console')",
        """    if (message.type() === 'error') {
      log('console')
      const [ms, device] = events.at(-1)
      diagnostics.push([ms, device, ...classify(message, origin)])
    }""",
    )
    trace.write_text(text + CATEGORIES)


def hook(src, contracts):
    require(
        bound(replay_trace.install, REGISTRY=probe.REGISTRY_EXPORT)(src, contracts), "Missing event recorder"
    )
    extend(src / "scripts/frontend_acceptance/replay_trace.mjs")
    return True


def prepare(src, scenarios, group):
    probe.install(src, scenarios, group)


def diagnose(folder, row):
    trace = folder / "private" / ("-".join(identity(row)) + ".trace")
    path = trace.with_suffix(".trace.console")
    require(digest(trace) == row["traceSha256"], "Changed event record")
    events = json.loads(trace.read_bytes())
    errors = json.loads(path.read_bytes())
    require(
        isinstance(errors, list)
        and all(
            type(ms) is int and type(device) is int and kind in SOURCES and why in REASONS
            for ms, device, kind, why in errors
        )
        and [r[:2] for r in errors] == [e[:2] for e in events if e[2] == "console"],
        "Console data or event order mismatch",
    )
    return dict(row, console=errors, consoleSha256=digest(path))


if __name__ == "__main__":
    parser = replay.parser(__doc__)
    parser.add_argument("group", choices=tuple("ABCD"))
    args = parser.parse_args()
    probe.fixed(args.pins)
    args.groups = [args.group]
    args.cases = ["denied-enter"]
    args.views = ["desktop", "touch"]
    args.engines = ["chromium"]
    recorder = SimpleNamespace(__file__=replay_trace.__file__, install=hook, check=replay_trace.check)
    code = bound(replay.run, replay_trace=recorder)(
        args, cases=probe.SCENARIOS, prepare_extra=prepare, assess=probe.assess, select_goals=None
    )
    verified = [diagnose(args.output, row) for row in export(args.matrix.resolve(strict=True), [args.output])]
    with (args.output / "diagnosis.jsonl").open("x") as stream:
        for row in verified:
            print(json.dumps(row, separators=(",", ":")), file=stream)
    raise SystemExit(code)
