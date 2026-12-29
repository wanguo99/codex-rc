"""Apply the successful H114 contract to today's Rust service in independent copies."""

from hashlib import sha256

FILES = {
    "ranks-slots": (
        "catalog_slots_pair",
        "492fe5fb4e0fce3231d3211e33a0b70b5f730ea8addc4f5ae57688c44ae5451d",
        "b41292dfef99d6e50b227dd4be1447b5d2bda8337f18e36f9149ea78cf4992d2",
    ),
    "ranks-session": (
        "session_order_pair",
        "f8ae1cdbf34ff20e49eeff8384ac239c2a0d1ca7c932f25e43694fc85007cabb",
        "303613f6434962a4e688f043394e0092db12993b0725353987d5e2467a0f2262",
    ),
    "ranks-temporary": (
        "temporary_order_pair",
        "51de1730b178710091069cdd3872b179170807b19066c282938b5a8f1d8731af",
        "5e306f7e9e4316ac92bc81cff32690a9809f7b17fe8442ca499a55f22389597e",
    ),
    "ranks-seen": (
        "preference_timing_pair",
        "9879ae739d2e998d21d83d57771809afeca05d4b82993a59eaec2c2782d7feb3",
        "d597bfb2c2c0fa2543ace28e8a35417897145eddf7d51e746d67d4dad2938b39",
    ),
    "ranks-receipt": (
        "catalog_receipts_pair",
        "57ee27cceb27ec5463399cabda39f68b2f633170c88395494df8149600358b15",
        "de268126ef899c10d1992e0805fa519a6bfd3bb529cbaaf8b37a71d5720757e9",
    ),
}

# Changes are limited to which assertions are selected. Preserve native service identity.
PYTHON = {
    "ranks-slots": (
        'if binary or (not narrow and host.account == "beta"):',
        'if not narrow and host.account == "beta":',
    ),
    "ranks-session": ('if mode == "python":', 'if mode in ("python", "rust"):'),
    "ranks-receipt": ("            elif binary:\n                assert success(r) == old\n", ""),
}
JS_BRANCH = "const rust = mode === 'rust'"
RETIRED = "ranks-retired"
TRACE = {
    "ranks-gesture": (
        "ranks-session",
        "  const actual = await onPage(primary, refreshed)",
        """
  const last = primary.requests.filter((q) => q.url() === orderUrl).at(-1).postDataJSON()
  const ranks = initial.map((title) =>
    byTarget(last.targets, rows.get(title).target)?.positions[rows.get(title).id])
  const saved = initial.map((title) => position(actual, title))
  const pattern = (a) => a.every((n) => Number.isInteger(n) && n >= 0 && n < 4) ? a.join('') : 'other'
  const goal = initial.map((title) => desired.indexOf(title))
  check('INT.ranks.last.' + real.status() + '.' + pattern(goal) + '.' + pattern(ranks) + '.' + pattern(saved),
    last.targets.length === 2 && ranks.length === 4 && saved.length === 4,
    '最后一次手势。按页面初始行序记下预期、实际提交与回读的相对排名，不含目标及原生编号')
""",
    ),
    "ranks-reads": (
        "ranks-receipt",
        "    await alert.waitFor()\n    await stable()",
        """
    const counts = [beta,alpha].map((t) => requests.slice(from).filter((q) => q.url() === prefs(t)).length)
    check('INT.ranks.reads.' + id + '.' + counts.join('.') + '.' + Number(same(confirmed,original)) +
      '.' + (transactions.length - before) + '.' + writes.length,
      counts.every((n) => n > 0), '按设备列出两次回读计数、与原始成功响应的一致性、排序提交与其他写请求计数')
""",
    ),
}
GEOMETRY = ("ranks-point", "ranks-live", "ranks-sync", "ranks-confirm")


def associated(data):
    """The same equality and time limit, matching each browser reply to a post-write request."""
    edits = [
        ("const pull = async (device, from) => {", "const pull = async (device, from, after = -1) => {"),
        (
            "const slice = () => device.readings.slice(from)",
            """const slice = () => device.readings.slice(from).filter((r) =>
      after < 0 || device.requests.indexOf(r.request()) > after)""",
        ),
        (
            "const refreshed = await pull(primary, before)",
            """const finalWrite = primary.requests.findLastIndex((q) => q.url() === orderUrl)
  if (finalWrite < 0) throw Error('Missing order write')
  const refreshed = await pull(primary, before, finalWrite)""",
        ),
        ("'W09-241',", "'INT.ranks.confirmed',"),
    ]
    for before, after in edits:
        if data.count(before.encode()) != 1:
            raise ValueError("Changed readback anchor")
        data = data.replace(before.encode(), after.encode())
    return data


def readback(data):
    """Keep both original reads and distinguish a stale first snapshot from an incorrect write."""
    before = "  const actual = await onPage(primary, refreshed)"
    after = """
  const orderIndex = primary.requests.findLastIndex((q) => q.url() === orderUrl)
  const priorRequests = primary.requests.slice(orderIndex + 1)
  const observed = primary.readings.slice(before)
  const revisions = (set) => targets.map((t) => byTarget(set, t.id)?.revision)
  const counts = (items) => targets.map((t) => items.filter((r) => r.url() === prefs(t.id)).length)
  const reads = counts(observed)
  const posted = counts(priorRequests)
  const actual = await onPage(primary, refreshed)
  const previous = revisions(refreshed)
  const current = revisions(actual)
  const validRevisions = [...previous, ...current].every((i) => Number.isInteger(i) && i >= 0 && i < 10)
  check('INT.ranks.revision.'+posted.join('-')+'.'+reads.join('-')+'.'+previous.join('-')+'.'+
    current.join('-')+'.'+Number(same(actual, refreshed)),
    validRevisions && targets.length === 2, '最终提交后 H073 请求数、本次窗口中收到的回复数、页面和独立读回修订、快照相等')
"""
    if data.count(before.encode()) != 1:
        raise ValueError("Changed revision check")
    return data.replace(before.encode(), after.encode())


def last_position(data, live):
    """Measure the last drag again after the long press. Only the live variant uses the new box."""
    edits = [
        ("async function gesture(page, index) {", "async function gesture(page, index, record = false) {"),
        ("  await gesture(page, pos)\n  const real", "  await gesture(page, pos, true)\n  const real"),
        (
            "      await touch('touchMove', b.y + b.height * 0.75)",
            """
      const oldY = b.y + b.height * 0.75
      let y = oldY
      if (record) {
        const visible = await page.locator('.thread-entry:not(.drag-preview) .thread-row')
          .evaluateAll((nodes) => nodes.map((el) => {
            const {top,bottom,height} = el.getBoundingClientRect()
            return {top,bottom,height}
          }))
        const current = visible[index+1]
        const oldHit = visible.findIndex((v) => v.top <= oldY && v.bottom >= oldY)
        const newY = current.top + current.height * 0.75
        if (USE_LIVE) y = newY
        const hit = visible.findIndex((v) => v.top <= y && v.bottom >= y)
        check('INT.ranks.box.' + (index+1) + '.' + oldHit + '.' + hit + '.' + Math.round(newY-oldY),
          visible.length === 4 && Number.isFinite(y), '长按后记录期望行、原坐标命中行、本次命中行和纵向位移')
      }
      await touch('touchMove', y)""".replace("USE_LIVE", "true" if live else "false"),
        ),
    ]
    for before, after in edits:
        if data.count(before.encode()) != 1:
            raise ValueError("Unexpected gesture location")
        data = data.replace(before.encode(), after.encode())
    return data


def retired(data):
    """An explicit different postcondition, never a fallback for the same-epoch test."""
    changes = [
        (
            "  if (!rust) {\n    await next(() => readings.slice(mark)",
            "  if (mode !== 'rust') {\n    await next(() => readings.slice(mark)",
        ),
        (
            "t.state === 'failed' && !t.connectionEpoch",
            "t.state === 'failed' && t.errorCode === 'codex_account_changed' && !t.connectionEpoch",
        ),
        ("'W09-212.blocked'", "'INT.ranks.retired'"),
        (
            "inactive && submitted().length === 1",
            "inactive && same(await names(page), [b, a]) && submitted().length === 1",
        ),
    ]
    for old, new in changes:
        if data.count(old.encode()) != 1:
            raise ValueError("Review account switch postcondition")
        data = data.replace(old.encode(), new.encode())
    return data


def install_order(src, cases, group):
    folder = src / "scripts/frontend_acceptance"
    replacements = {}
    geometry = set(GEOMETRY).intersection(cases)
    if geometry:
        if len(geometry) != 1 or set(cases) - geometry != {"clients"}:
            raise ValueError("Keep drag geometry checks separate")
        cases = ["clients", "ranks-gesture"]
    trace = set(cases).intersection(TRACE)
    if trace:
        if set(cases) - trace != {"clients"}:
            raise ValueError("Keep order diagnostics separate")
        cases = [*cases, *(TRACE[name][0] for name in trace)]
    if RETIRED in cases:
        if "ranks-temporary" in cases or group not in ("C", "D"):
            raise ValueError("Separate retired-connection observation for Rust")
        cases = [*cases, "ranks-temporary"]
    for case in set(cases).intersection(FILES):
        name, py, js = FILES[case]
        for suffix, checksum in ((".py", py), (".mjs", js)):
            file = folder / (name + suffix)
            data = file.read_bytes()
            if sha256(data).hexdigest() != checksum:
                raise ValueError("Review new H114 fixture")
            if group in ("A", "B"):
                continue
            if suffix == ".mjs":
                before, after = JS_BRANCH, "const rust = false"
            elif case in PYTHON:
                before, after = PYTHON[case]
            else:
                continue
            if data.count(before.encode()) != 1:
                raise ValueError("Different H114 branch")
            replacements[file] = data.replace(before.encode(), after.encode())
            if RETIRED in cases and case == "ranks-temporary":
                replacements[file] = retired(replacements[file])
    for name in trace:
        base, marker, code = TRACE[name]
        path = folder / (FILES[base][0] + ".mjs")
        data = replacements.get(path, path.read_bytes())
        if data.count(marker.encode()) != 1:
            raise ValueError("Changed diagnostic marker")
        replacements[path] = data.replace(marker.encode(), (marker + code).encode())
        if geometry:
            replacements[path] = last_position(replacements[path], "ranks-point" not in geometry)
            if "ranks-sync" in geometry or "ranks-confirm" in geometry:
                replacements[path] = readback(replacements[path])
            if "ranks-confirm" in geometry:
                replacements[path] = associated(replacements[path])
    for file, data in replacements.items():
        file.write_bytes(data)


def order_result(case, ids):
    final = "INT.ranks.confirmed" if case == "ranks-confirm" else "W09-241"
    if case in ("ranks-sync", "ranks-confirm"):
        revisions = [k for k in ids if k.startswith("INT.ranks.revision.")]
        if len(revisions) != 1 or not revisions[0].endswith(".1"):
            return False
    if case in GEOMETRY:
        if sum(k.startswith("INT.ranks.box.") for k in ids) != 1:
            return False
        case = "ranks-gesture"
    if case in TRACE:
        base = TRACE[case][0]
        if case == "ranks-gesture":
            if sum(k.startswith("INT.ranks.last.200.") for k in ids) != 1:
                return False
        elif sum(k.startswith("INT.ranks.reads.") for k in ids) != 13:
            return False
        case = base
    if case == RETIRED:
        return ids == [
            "FE4.temporary.open",
            "W09-209",
            "W09-211",
            "W09-098",
            "INT.ranks.retired",
            "FE3.account.scope",
        ]
    if case not in FILES:
        return True
    if "FE3.account.scope" not in ids or any(k.endswith((".blocked", ".gap")) for k in ids):
        return False
    seen = set(ids)
    if case == "ranks-slots":
        return "FE4.slots.initial" in seen and (
            {"W09-207", "FE4.slots.filtered"} <= seen
            or ("FE4.slots.pins" in seen and len(seen & {"W09-201", "FE4.slots.pointer"}) == 1)
        )
    if case == "ranks-session":
        return (
            {final, "W09-243", "W09-242", "W09-248", "W09-245", "W09-239", "W09-127"} <= seen
            and len(seen & {"W09-254", "W09-255"}) == 1
            and ids.count("FE3.account.scope") == ids.count("FE4.rank.open") == 2
        )
    if case == "ranks-temporary":
        return {"FE4.temporary.open", "W09-209", "W09-211", "W09-098", "W09-212"} <= seen
    if case == "ranks-seen":
        return {"FE4.rank.open", "W09-221", "W09-252", "W09-103", "W09-105", "W09-215"} <= seen
    return "FE4.receipt.start" in seen and (
        {"FE4.receipt.held", "W09-014", "W09-240"} <= seen
        or all({f"W09-{i}", f"FE4.receipt.wire.W09-{i}"} <= seen for i in range(226, 239))
    )
