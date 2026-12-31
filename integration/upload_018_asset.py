"""018 B follow-up. Identify failing static assets by their attested public-path digest only."""

from hashlib import sha256
import json
from types import SimpleNamespace

from batch import require
from candidate_controls import bound
from goal_flows import replace_once
import replay
import replay_trace
from rollup import identity
import upload_018 as probe
from upload_018_console import diagnose, hook
from upload_018_results import export

CODES = (
    "ERR_FAILED ERR_ABORTED ERR_HTTP2_PROTOCOL_ERROR ERR_CONTENT_LENGTH_MISMATCH ERR_CONNECTION_RESET "
    "ERR_CONNECTION_REFUSED ERR_EMPTY_RESPONSE ERR_CONNECTION_CLOSED ERR_INSUFFICIENT_RESOURCES "
    "ERR_CACHE_MISS ERR_INVALID_RESPONSE ERR_NETWORK_CHANGED ERR_HTTP2_PING_FAILED ERR_TIMED_OUT "
    "ERR_CONTENT_DECODING_FAILED ERR_CERT_AUTHORITY_INVALID"
).split()
ASSETS = """
import { createHash } from 'node:crypto'
const assets = []
process.once('exit', () => {
  writeFileSync(process.env.RC_TRACE_PATH + '.assets', JSON.stringify(assets), {flag:'wx', mode:0o600})
})
function watchAssets(page,origin,id) {
  function mark(event,url,text) {
    if (!url.startsWith(origin + '/assets/')) return
    const path = new URL(url).pathname
    const hash = createHash('sha256').update(path).digest('hex')
    const code = CODES.find(code=>text.includes('net::'+code)) ?? 'other'
    assets.push([id,Math.floor(performance.now()-start),event,hash,code])
  }
  page.on('requestfailed',r=>mark('failed',r.url(),r.failure()?.errorText ?? ''))
  page.on('console',m=>{ if (m.type()==='error') mark('console',m.location().url,m.text()) })
}
"""


def instrument(src, contracts):
    hook(src, contracts)
    path = src / "scripts/frontend_acceptance/replay_trace.mjs"
    text = replace_once(
        path.read_text(), "  const id = ++device", "  const id = ++device\n  watchAssets(page,origin,id)"
    )
    path.write_text(text + ASSETS + "\nconst CODES = " + json.dumps(CODES) + "\n")
    return True


def prepare(src, scenarios, group):
    require(group == "B", "Use B")
    probe.install(src, scenarios, group)
    root = src / "frontend/dist"
    for path in (root / "assets").iterdir():
        if path.is_file() and path.suffix in (".js", ".css", ".woff2", ".png", ".svg"):
            public.add(sha256(("/" + str(path.relative_to(root))).encode()).hexdigest())


public = set()


def main(args):
    probe.fixed(args.pins)
    args.groups = ["B"]
    args.cases = ["denied-enter"]
    args.views = ["desktop", "touch"]
    args.engines = ["chromium"]
    trace = SimpleNamespace(__file__=replay_trace.__file__, install=instrument, check=replay_trace.check)
    code = bound(replay.run, replay_trace=trace)(
        args, cases=probe.SCENARIOS, prepare_extra=prepare, assess=probe.assess, select_goals=None
    )
    rows = export(args.matrix.resolve(strict=True), [args.output])
    reviewed = []
    for row in rows:
        path = args.output / "private" / ("-".join(identity(row)) + ".trace.assets")
        records = json.loads(path.read_bytes())
        require(
            isinstance(records, list)
            and all(
                type(device) is int
                and type(ms) is int
                and event in ("console", "failed")
                and digest in public
                and cause in [*CODES, "other"]
                for device, ms, event, digest, cause in records
            ),
            "Unexpected asset diagnostic",
        )
        reviewed.append(dict(diagnose(args.output, row), assetsObserved=records))
    with (args.output / "diagnosis.jsonl").open("x") as stream:
        for row in reviewed:
            print(json.dumps(row, separators=(",", ":")), file=stream)
    return code


if __name__ == "__main__":
    raise SystemExit(main(replay.parser(__doc__).parse_args()))
