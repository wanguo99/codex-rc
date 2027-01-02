"""Make temporary controls for sendRace. Leave the application and existing fixtures unchanged."""

from hashlib import sha256
from pathlib import Path

from batch import FE, ROOT, git, require
from preflight_probe import AMEND, BROWSER, NEW, ORIGINAL, SCRIPT, expected

TYPES = ("normal", "cancel", "wrong")
OBSERVE = r"""
  const markRequests = []
  const failedRequests = []
  const notify = (stage, data) => console.error('INT063:' + JSON.stringify({stage, ...data}))
  let aborted
  first.on('request', req => {
    if (req.method() === 'GET' && req.url() === endpoint + '/control') markRequests.push(req)
  })
  first.on('requestfailed', req => {
    if (markRequests.includes(req)) failedRequests.push(req)
  })
  async function press() {
    if ('__ACTION__' === 'cancel') {
      // Introduce one independent same-URL GET after the watchers start, before
      // the click. Only this synthetic read is cancelled, with no server action.
      await first.route(endpoint + '/control', route => {
        aborted = route.request()
        return route.abort('aborted')
      }, { times: 1 })
      const stopped = await first.evaluate(
        url => fetch(url, {method: 'GET'}).then(() => false, () => true),
        endpoint + '/control',
      )
      assert.ok(stopped && aborted && markRequests.includes(aborted))
    }
    return button(first, '发送').click()
  }
"""

TRANSPORT = r"""
    const last = markRequests.at(-1)
    const latest = last && (await last.response())
    let sameVersion = null
    if (latest && latest.status() === 200 && await latest.finished() === null) {
      const observed = await latest.json()
      sameVersion = observed.targetId === target && observed.thread.id === thread &&
        observed.inputVersion === held.postDataJSON().inputVersion
    }
    notify('control', {
      reads: markRequests.length, selected: markRequests.indexOf(control) + 1,
      aborted: markRequests.indexOf(aborted) + 1, cancellations: failedRequests.length,
      selectedCancelled: failedRequests.includes(control), selectedStatus: preflight?.status() ?? null,
      finalStatus: latest?.status() ?? null, sameVersion, posts: posts.length,
    })
"""

VERSION = r"""
    if ('__ACTION__' === 'wrong') {
      // Alter only the observation used as the test's expected value. Neither
      // transport bytes nor the UI's message are modified.
      snapshot.inputVersion = snapshot.inputVersion.startsWith('0') ? '1'.repeat(64) : '0'.repeat(64)
    }
    notify('compare', {same: stale.inputVersion === snapshot.inputVersion})
"""

READ = r"""            first_line = await child.stdout.readline()
            def mark_native(stage):
                import sys
                calls = [name for wire in self.wires.values() for name, _ in wire.calls]
                records = [state for state, _ in receipts().values()]
                print("INT063:" + json.dumps(dict(
                    stage=stage, eof=first_line == b"", starts=calls.count("turn/start"),
                    confirmed=records.count("confirmed"), rejected=records.count("rejected"),
                    total=len(records),
                )), file=sys.stderr, flush=True)

            mark_native("peer")
            event = json.loads(first_line)
"""


def cases(mode):
    require(mode == "controls", "Use original or controls")
    return [revision + "-" + action for action in TYPES for revision in ("old", "amended")]


def replace_one(value, old, new):
    require(value.count(old) == 1, "Changed send-race fixture")
    return value.replace(old, new)


def patch(browser, parent, action):
    require(action in TYPES, "Unknown control")
    observe = OBSERVE.replace("__ACTION__", action)
    browser = replace_one(browser, "button(first, '发送').click()", "press()")
    browser = replace_one(
        browser, "  await editor.fill(originalText)\n", "  await editor.fill(originalText)\n" + observe
    )
    line = "    assert.ok(preflight)\n"
    browser = replace_one(browser, line, TRANSPORT + line)
    compare = "    assert.equal(stale.inputVersion, snapshot.inputVersion)\n"
    browser = replace_one(browser, compare, VERSION.replace("__ACTION__", action) + compare)
    parent = replace_one(
        parent,
        '            event = json.loads(await child.stdout.readline())\n            self.assertEqual(event["stage"], "peer-started")',
        READ + '            self.assertEqual(event["stage"], "peer-started")',
    )
    end = '            self.assertEqual(receipts(), {**after, retry: ("confirmed", after[stale][1])})\n'
    parent = replace_one(parent, end, end + '            mark_native("done")\n')
    return browser, parent


def transformed(name, pins):
    require(name in cases("controls"), "Unknown case")
    revision, action = name.split("-")
    old = git(ROOT, "show", ORIGINAL + ":" + BROWSER)
    new = git(ROOT, "show", AMEND + ":" + BROWSER)
    require(
        new == git(ROOT, "show", NEW + ":" + BROWSER) and pins[FE] in (ORIGINAL, NEW),
        "Different upstream file",
    )
    parent = git(ROOT, "show", pins["main"] + ":" + SCRIPT)
    js, py = patch((old if revision == "old" else new).decode(), parent.decode(), action)
    return {BROWSER: js.encode(), SCRIPT: py.encode()}


def prepare(src, name, pins):
    records = expected(pins)
    require(
        src.name == "src"
        and src.parent.name == "stage"
        and src.resolve() == src
        and not src.is_relative_to(ROOT),
        "Use a fresh isolated fixture",
    )
    for file, data in transformed(name, pins).items():
        path = Path(src) / file
        require(path == path.resolve() and path.is_file() and path.stat().st_nlink == 1, "Unsafe fixture")
        path.write_bytes(data)
        records[file] = sha256(data).hexdigest()
    return records


def public_015():
    from frontend_increment import RECORDS, reviewed

    pins, matrix = reviewed("015")
    require(
        RECORDS["015"] == "6c51831e20c149bd520c1ecbe5506e592d7aecd5b47148febac6fd1dcb2ea13e"
        and pins[FE] == NEW,
        "Requires the fixed 015 increment",
    )
    return matrix, pins


def fixed_015(source, group):
    from evidence import checked_group, context

    matrix, pins = public_015()
    state = context(source, pins)
    target, proof = checked_group(source, state, group)
    require(
        state[0]["batch"] == matrix["batch"]
        and state[1] == matrix["sources"]
        and state[2]["snapshot"] == matrix["snapshot"]
        and state[2]["versions"] == matrix["versions"]
        and proof == matrix["groups"][group],
        "Different 015 run",
    )
    return matrix, pins, target, proof
