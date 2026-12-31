"""Keep the failed D normal parser result. Independently track every H086 in the successful-prior control."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

from batch import require
from candidate_controls import bound
from message_states import unique
from preflight_probe_controls import replace_one
from preflight_probe_report import PARSER, exact
import supplement_018_guards as probe

FIRST = "9211f4e62cd42f6579061e76f7978bc667af5c96cd4fa4e529827a86dfbd6011"
PRIOR = """
    const witness = first.waitForRequest(req => req.headers()['x-guard-prior'] === 'yes' &&
      req.url() === endpoint + '/control' && req.method() === 'GET')
    const earlier = await first.evaluate(async url => {
      const reply = await fetch(url, {method: 'GET', headers: {'x-guard-prior': 'yes'}})
      await reply.json()
      return reply.status
    }, endpoint + '/control')
    assert.equal(earlier, 200)
    prior = await witness
    assert.ok(markRequests.includes(prior))
"""
DETAIL = """
    const statuses = await Promise.all(markRequests.map(async req => (await req.response())?.status() ?? null))
    assert.ok(prior && prior !== control && markRequests.indexOf(prior) < markRequests.indexOf(control))
    console.error('H086 ' + JSON.stringify({prior: markRequests.indexOf(prior) + 1, statuses}))
"""


def jobs(group):
    return [(group, "device-prior", "chromium", "python")]


def script_pair(js, py, case):
    js, py, hashes = probe.script_pair(js, py, "normal")
    if case in ("prior", "device-prior"):
        js = replace_one(js, "  let aborted\n", "  let aborted, prior\n")
        press = "    return button(first, '发送').click()"
        js = replace_one(js, press, PRIOR + press)
        check = "    assert.ok(preflight)\n"
        js = replace_one(js, check, DETAIL + check)
        if case == "device-prior":
            js = replace_one(js, "const sessions = []", "const sessions = []\nconst devices = new WeakMap()")
            hook = "  sessions.push(page)"
            js = replace_one(
                js,
                hook,
                hook
                + """
  page.on('request', req => {
    if (req.url().startsWith(origin + '/api/v2/targets/') && req.url().endsWith('/control') &&
        req.headers()['x-rc-device']) devices.set(page, req.headers()['x-rc-device'])
  })""",
            )
            js = replace_one(
                js,
                "const earlier = await first.evaluate(async url => {",
                "assert.ok(devices.get(first))\n    const earlier = await first.evaluate(async ({url, device}) => {",
            )
            js = replace_one(
                js,
                "headers: {'x-guard-prior': 'yes'}",
                "headers: {'x-guard-prior': 'yes', 'X-RC-Device': device}",
            )
            js = replace_one(
                js,
                "}, endpoint + '/control')\n    assert.equal(earlier, 200)",
                "}, {url:endpoint + '/control', device:devices.get(first)})\n    assert.equal(earlier, 200)",
            )
        hashes[probe.BROWSER] = sha256(js.encode()).hexdigest()
    return js, py, hashes


def successful_prefix(text, n, failures):
    require(
        text.rstrip().endswith("\nOK")
        and not re.search(r"(?m)^(?:ERROR|FAIL|Traceback|AssertionError)", text)
        and [count for count, _ in PARSER.findall(text)] == ["1"],
        "Incomplete normal control",
    )
    marks = [json.loads(line, object_pairs_hook=unique) for line in re.findall(r"^INT063:(.+)$", text, re.M)]
    require(len(marks) == text.count("INT063:") == 4, "Incomplete control observations")
    exact(
        marks,
        [
            dict(
                stage="control",
                reads=n,
                selected=n,
                aborted=0,
                cancellations=failures,
                selectedCancelled=False,
                selectedStatus=200,
                finalStatus=200,
                sameVersion=True,
                posts=1,
            ),
            dict(stage="compare", same=True),
            dict(stage="peer", eof=False, starts=1, confirmed=1, rejected=0, total=1),
            dict(stage="done", eof=False, starts=2, confirmed=2, rejected=1, total=3),
        ],
        "Unexpected send-race observations",
    )
    return marks


def parse(case, code, text, js):
    if case == "normal":
        return probe.parse(case, code, text, js)
    require(
        case in ("prior", "device-prior") and type(code) is int and code == 0,
        "Expected explicit same-path control",
    )
    (detail,) = re.findall(r"^H086 (.+)$", text, re.M)
    data = json.loads(detail, object_pairs_hook=unique)
    statuses, prior = data["statuses"], data["prior"]
    require(
        data.keys() == {"statuses", "prior"}
        and type(prior) is int
        and 1 <= prior < len(statuses)
        and statuses[prior - 1] == statuses[-1] == 200
        and all(s is None or (type(s) is int and s == 200) for s in statuses),
        "Missing earlier 200 or final read",
    )
    return dict(**data, observations=successful_prefix(text, len(statuses), statuses.count(None)))


driver = bound(
    probe.execute,
    __file__=__file__,
    script_pair=script_pair,
    parse=parse,
    controls=SimpleNamespace(RECEIPT=("normal", "prior", "device-prior")),
)
run = bound(probe.run, jobs=jobs, execute=driver)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("group", choices=("B", "D"))
    args = parser.parse_args()
    sys.exit(
        run(
            args.matrix.resolve(strict=True),
            args.output.absolute(),
            (Path.home() / ".cache/ms-playwright").resolve(strict=True),
            args.group,
        )
    )
