"""Select the current W08-124..129 checks on an extracted, pinned FE fixture.

The FE10 originals must remain available for historical replay. On FE b302558d
(and 05ab68e4) watch expects Rust to scan without a subscriber, and backoff
expects the first malformed lookup to take Rust offline. Neither matches
315a1e8b backend/codex_rc/server/runtime.py:921-957 or the Rust supervision in
dc3b2d55/c8e29306 rust/src/connections.rs and sessions/health.rs. Both Rust
versions require a subscription. c8e29306 also checks the individual page.
These cases use distinct valid devices. They do not establish revocation behavior.
"""

from hashlib import sha256
from textwrap import dedent, indent

CATALOG = {
    "catalog-watch": "int_catalog_watch_pair",
    "catalog-backoff": "int_catalog_backoff_pair",
}
# registry_fixture.fixture adds its own scope check for every device, including
# the peer *before* unloading. W08-128 belongs to the interval between devices.
WATCH_PREFIX = (
    "FE4.watch.client.1",
    "FE4.watch.client.2",
    "W08-124",
    "W08-125.loaded",
    "FE3.account.scope",
    "W08-125.unloaded",
    "FE3.account.scope",
)
ASSERTIONS = {
    "catalog-watch": (
        *WATCH_PREFIX,
        "W08-128.stopped",
        "FE4.watch.client.3",
        "W08-129",
        "FE3.account.scope",
    ),
    "catalog-backoff": (
        "FE4.backoff.initial",
        "W08-126.degraded",
        "W08-126.manual",
        "W08-127",
        "FE3.account.scope",
    ),
}

# The unmodified positive FE10 control records the quiet interval only after
# opening client 3. Never accept this order for the new, independently gated test.
LEGACY = {
    "legacy-discovery-watch": (
        *WATCH_PREFIX,
        "FE4.watch.client.3",
        "W08-128.stopped",
        "W08-129",
        "FE3.account.scope",
    ),
    "legacy-discovery-backoff": ASSERTIONS["catalog-backoff"],
}

COMMON = {
    "scripts/rust_fixture.py": "b712db370ffb543cf4f0fc6b2787d0c22e2eaedb41d081b7612d3648a1872e73",
    "frontend/tests/fixture-browser.mjs": "f524321a65b33f9ff3fe986e282dd23bead12f7556b4fef6eacad2e9250de518",
}
PAIRS = "scripts/frontend_acceptance/"
SHARED = {
    "single_target.py": "a7d729c5667c775b34cb26fbdde7370e6e38133052b3e1d1437d0883ee5f1cca",
    "runtime_pair.py": "edc0df5314638dfe35a6ea716ec518ca48f69d3b1694712ddf3b1352795ff39e",
    "runtime_pair_targets.py": "bf5bdd8874e75ddc9a7bd53fbdcf721e6615cebb873802c084697ff33a36a8dc",
    "plan_target.py": "8de483a055c5322c3aa92357aed37b3f710bd4752fdadbc059465c033d0f2f66",
    "plan_fixture.mjs": "16411f9d7c2195d8c933a5a511344a4a5d84ee09975df203b78edd59453dd846",
    "registry_fixture.mjs": "9ba8318d6dbbf039d83254fc238b4794260fa78e3476c468fdc7b5ec92f8bb0a",
    "reader_fixture.mjs": "7ed29c827bcdafc3693088f6a309e8cf84fead1efcd64927afadd15b37dffc54",
}
SOURCES = {
    "catalog_watch_pair.py": "ee44eb14134d8acd6ce3cd933ed08ed88ae0da1d7e4e7bd87cf1cb6f2c60fdb2",
    "catalog_watch_pair.mjs": "efba4dfa8fa3bcecec34d5c52262840dd5c2087dfaed1cd5dcfce21eff459181",
    "catalog_backoff_pair.py": "41d1220a4fe05a600486bf392afdb8d7b12bb60af56a39c252d7a87658e436e4",
    "catalog_backoff_pair.mjs": "0a826534331e62277d621ca474312b0df632b47993dddcf343922dd8a71f077c",
}


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Review changed catalog fixture")
    return text.replace(old, new)


def portion(text, start, end):
    if text.count(start) != 1 or text.count(end) != 1 or text.index(start) >= text.index(end):
        raise ValueError("Review changed catalog branch")
    return text[text.index(start) : text.index(end)]


def watch_driver(text):
    # Do not acknowledge quiet until the actual native samples agree. Otherwise
    # a slow login could look like an idle period even if discovery was running.
    text = once(
        text,
        "            self.loaded = {SAVED}",
        """            assert self.samples["before"] == self.samples["after"]
            assert self.samples["after"][1] == [ACTIVE, SAVED]
            self.loaded = {SAVED}
        if step == "again":
            assert self.samples["again"][0] > self.samples["after"][0]
            assert self.samples["again"][1] == [ACTIVE, SAVED, SAVED]""",
    )
    return once(
        text,
        """        if mode == "python":
            assert scans == 0
        else:
            assert scans > 0""",
        "        assert scans == 0",
    )


def watch_page(text):
    text = once(text, "const rust = mode === 'rust'", "const pages = new Set()")
    text = once(text, "  clients.add(deviceId)", "  clients.add(deviceId)\n  pages.add(page)")
    text = once(
        text,
        "    !!deviceId &&",
        """    !!id && !!cold && !!epoch &&
    target.manageable && target.connectionState === 'online' &&
    !!deviceId &&""",
    )
    text = once(text, "  return { scoped, transition }", "  return { scoped, transition, live }")
    old = portion(text, "  const duration = performance.now() - start", "      '重新接入只核验")
    return once(
        text,
        old,
        """  const duration = performance.now() - start
  check(
    'W08-128.stopped',
    duration >= 6000 && clients.size === 2 && pages.size === 2 &&
      [...pages].every((page) => page.isClosed()),
    '两台设备页面已关闭，原生端在清理后完整 5.6 秒内扫描和接入次数均不变',
  )
  await fixture(narrow, async (page, writes, activate) => {
    const last = await open(page, writes, activate, true)
    await signal('again')
    check(
      'W08-129',
      last.scoped() && clients.size === 3 && pages.size === 3 &&
        last.live.loadedComplete === true && last.live.epoch === epoch &&
        last.live.targetId === shared && last.live.loadedIds.length === 1 &&
        last.live.loadedIds[0] === history &&
        last.live.threads.length === 1 && last.live.threads[0].id === history,
""",
    )


def backoff_driver(text):
    # Keep FE's exact timing tolerance, number of requests and native overlap
    # check. Require the same complete signal sequence for both services.
    old = portion(text, '        if mode == "rust":', "        self.verify_reads()")
    full = old.split("        else:\n", 1)
    if len(full) != 2 or "self.sequence = self.sequence[:1]" not in full[0]:
        raise ValueError("Review changed backoff verifier")
    text = once(text, old, indent(dedent(full[1]), "        "))
    return once(
        text,
        "            self.invalid = False",
        """            assert self.invalid and len(self.failure_times) == 6
            self.invalid = False""",
    )


def backoff_page(text):
    old = portion(text, "  if (mode === 'rust') {", "  // Relative to the first invalid read.")
    if "W08-126.offline" not in old:
        raise ValueError("Review changed offline condition")
    text = once(text, old, "")
    text = once(
        text,
        "  const initialVersion = version()",
        """  const initialVersion = version()
  const scoped = (r) =>
    r.request().method() === 'GET' && r.request().headers()['x-rc-device'] === device
  const same = (p) => p.targetId === target.id && p.epoch === first.epoch
  const current = (p) =>
    same(p) && p.loadedComplete === true && p.loadedIds.length === 1 && p.loadedIds[0] === id &&
    p.threads.length === 1 && p.threads[0].id === id
  const connected = () => versions.at(-1)?.[target.id]?.epoch === first.epoch""",
    )
    text = once(
        text,
        "    !!id &&",
        """    !!id && !!device && current(first) && connected() &&
      Number.isSafeInteger(initialVersion) &&""",
    )
    text = once(
        text,
        "  for (const r of affected()) stale.push(await r.json())",
        """  for (const r of affected()) {
    if (!scoped(r)) throw Error('Wrong catalog device')
    stale.push(await r.json())
  }""",
    )
    text = once(
        text, "    version() > initialVersion &&", "    stale.every(same) && version() > initialVersion &&"
    )
    text = once(
        text,
        "      !stale.at(-1).loadedComplete &&",
        """      stale.at(-1).loadedComplete === false &&
      !stale.at(-1).loadedIds.length && !stale.at(-1).threads.length &&""",
    )
    text = once(
        text,
        "if (p.epoch === first.epoch && p.loadedComplete && p.loadedIds.includes(id)) return true",
        "if (scoped(t) && current(p)) return true",
    )
    return once(text, "      permit(q) &&", "      permit(q) && r.request() === q && connected() &&")


def adapt(name, text, backend):
    watch = name.startswith("catalog_watch_")
    if name.endswith(".py"):
        text = (watch_driver if watch else backoff_driver)(text)
        verify = "    def verify(self, mode):"
        text = once(
            text,
            verify,
            verify
            + f'\n        assert mode == "{backend}"\n        assert not self.calls("thread/unsubscribe")',
        )
        script = name.removesuffix(".py") + ".mjs"
        return once(text, '"' + script + '"', '"int_' + script + '"')
    text = (watch_page if watch else backoff_page)(text)
    return once(
        text, "await pair(", f"if (mode !== '{backend}') throw Error('Wrong catalog backend')\nawait pair("
    )


def select_catalog(src, scenarios, group):
    """Create independent entries alongside the originals in paired.prepare's private source."""
    selected = {case for case in scenarios if case.startswith(tuple(CATALOG))}
    if not selected:
        return
    if selected - CATALOG.keys() or group not in ("A", "B", "C", "D"):
        raise ValueError("Unknown catalog case or group")
    src = src.resolve(strict=True)
    if (src / ".git").exists():
        raise ValueError("Use an extracted catalog fixture copy")
    backend = "python" if group in ("A", "B") else "rust"
    names = sorted(CATALOG[c].removeprefix("int_") + suffix for c in selected for suffix in (".mjs", ".py"))
    required = COMMON | {PAIRS + k: v for k, v in SHARED.items()} | {PAIRS + k: SOURCES[k] for k in names}
    originals = {}
    for key, expected in required.items():
        path = src / key
        if path != path.resolve(strict=True):
            raise ValueError("Use unlinked catalog fixtures")
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError(f"Review changed catalog fixture {path.name}")
        if path.name in names:
            originals[path.name] = raw.decode("utf-8")
    outputs = {}
    for name in names:
        dest = src / PAIRS / ("int_" + name)
        if dest.exists() or dest.is_symlink():
            raise ValueError(f"Catalog fixture already exists: {dest.name}")
        outputs[dest] = adapt(name, originals[name], backend)
    for dest, body in outputs.items():
        with dest.open("x", encoding="utf-8") as f:
            f.write(body)


def check_catalog(case, ids):
    """paired.summarize also requires the Python driver's post-browser verify to exit zero."""
    if case.startswith("legacy-discovery-"):
        return case in LEGACY and tuple(ids) == LEGACY[case]
    if not case.startswith(tuple(CATALOG)):
        return True
    return case in ASSERTIONS and tuple(ids) == ASSERTIONS[case]
