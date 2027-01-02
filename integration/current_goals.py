"""Run the pinned FE8 read-only goal assertions against the selected, real service.

The historical 'permission' probe changes the browser's target.manageable flag.
It records the old editor expectation separately. Only 'proposal' tests loss of
start eligibility while retaining management access.
"""

from hashlib import sha256

GOALS = {
    "goalcheck-manual": "goal_limits_pair --case manual",
    "goalcheck-proposal": "goal_limits_pair --case proposal",
    "goalcheck-permission": "goal_limits_pair --case permission",
    "goalcheck-preflight": "goal_preflight_pair",
}
DISMISSED = "goalcheck-dismissed"
TRACE = "goalcheck-trace"
TRANSPORT = "goalcheck-transport"
# b302558d adds an opt-in active_catalog argument. These entries use the original default.
TASK_FIXTURE_V2 = "dbd369d388f1c9a28b86a1e5217e4eda2a421205cf57fca7d3ea8b258a2fceda"

# FE 05ab68e4. In particular, pin the caller of verify() and the sequence,
# scope and read-only guards inherited by both native fixtures.
COMMON = {
    "single_target.py": "a7d729c5667c775b34cb26fbdde7370e6e38133052b3e1d1437d0883ee5f1cca",
    "runtime_pair.py": "edc0df5314638dfe35a6ea716ec518ca48f69d3b1694712ddf3b1352795ff39e",
    "plan_target.py": "8de483a055c5322c3aa92357aed37b3f710bd4752fdadbc059465c033d0f2f66",
    "plan_modes_pair.py": "e6d606f99235d76e7b9e17f908cfca0482fabd66a7901809780b653e7fd3b7cb",
    "plan_fixture.mjs": "16411f9d7c2195d8c933a5a511344a4a5d84ee09975df203b78edd59453dd846",
    "task_fixture_pair.mjs": "96b0f896a6a6bf0ba8621cebeaa72c8bd7342709ecc075c160a5de73b4d10df7",
    "task_fixture_pair.py": "1d631263ff96d4c329186edd3a0719ee198ab48caa35c634b96c3007444a382b",
    "registry_fixture.mjs": "9ba8318d6dbbf039d83254fc238b4794260fa78e3476c468fdc7b5ec92f8bb0a",
}
LIMITS = {
    "goal_reads.mjs": "327bd955daca866ba22d28ac80b7f93f0036186125b8ebb7bbd509b2129ae72c",
    "goal_plan_pair.py": "811b010dc96a8f5d9adc0628b0abfc36a2503f38c223720a82d1323a59b8f1b8",
    "goal_limits_pair.py": "0532200c665f9fe666ea2aa653674e73ee60a6213fb3f2fa6c74065a52e4b3d0",
    "goal_limits_pair.mjs": "14e3afe7ae0040054503fae56f41816827bc0fd5d1d00fb8bfea0a54a218201b",
}
PREFLIGHT = {
    "goal_events_pair.py": "4ca848229226a057b6b7f106c9e227095270959c483f25513f6b43a9c87da49c",
    "goal_preflight_pair.py": "c2c7214f247edde2491e3c0be13644cec4d95ca31c21165e6cb90aedf66d4c67",
    "goal_preflight_pair.mjs": "a412df2695b8e99d1a582ed920d20a89d96d8cab443546d6b2336a3bc652abf2",
}
KEEP_SEQUENCE = ('if backend == "rust":\n            self.sequence = ()', 'assert backend == "rust"')
LIMIT_EDITS = {
    "goal_limits_pair.py": (
        KEEP_SEQUENCE,
        ('([THREAD] if backend == "python" else [])', "[THREAD]"),
    ),
    "goal_limits_pair.mjs": (
        ("if (!python) return goals(page, activate)", "if (python) throw Error('Expected Rust')"),
    ),
}
PREFLIGHT_EDITS = {
    "goal_preflight_pair.py": (
        KEEP_SEQUENCE,
        ('[THREAD] * (3 if backend == "python" else 0)', "[THREAD] * 3"),
        ('if backend == "python":\n            assert not self.running', "assert not self.running"),
    ),
    "goal_preflight_pair.mjs": (("if (!python) return", "if (python) throw Error('Expected Rust')"),),
    # Only select goals()'s successful read branch for this entry. Do not extend
    # the shared goalOK flag, which also authorizes goal/settings write intents.
    "task_fixture_pair.mjs": (
        (
            "if (!goalOK) {",
            "if (!goalOK && process.argv[1] !== import.meta.dirname + '/goal_preflight_pair.mjs') {",
        ),
    ),
}


def observe_dismissal(text):
    """Separate positive observation of lost management, never a W19-274 pass."""
    start = "    const control = goalReads()\n    await page.route(api + 'targets', deny)"
    end = "    return restore('default', 'permission')"
    if text.count(start) != 1 or text.count(end) != 1 or text.index(start) >= text.index(end):
        raise ValueError("Review management probe")
    return (
        text.split(start)[0]
        + """    await page.route(api + 'targets', deny)
    const readOnly = () => !ids.length &&
      reads.filter((r) => r.url() === path + '/details?section=goal').length === 1
    try {
      const [response] = await Promise.all([
        page.waitForResponse(r => r.url() === api + 'targets' && r.request().method() === 'GET'),
        signal('default'),
      ])
      const env = (await response.json()).items.find(item => item.id === scope.target)
      check('INT.goal.unmanageable',
        denied > 0 && response.ok() && response.headers()['x-rc-stub'] !== 'true' &&
        env?.manageable === false && env.connectionState === 'online',
        '目标在线，只有向当前浏览器交付的管理标记已撤回')
      await view.waitFor({ state: 'hidden' })
      check('INT.goal.dismissed',
        !(await view.isVisible()) && !(await input.isVisible()) && readOnly(),
        '任务目标及其输入不再可见，未另读目标或提交操作')
    } finally {
      await page.unroute(api + 'targets', deny)
    }
    await signal('default')
    check('INT.goal.afterSignal', !(await view.isVisible()) && readOnly(),
      '第二次同模式信号返回时没有自行重新打开或提交目标')
    return"""
        + text.split(end)[1]
    )


def trace_preflight(text, *, transport=False):
    """Record progress at an existing timeout without extending the deadline or retrying."""
    edits = (
        (
            "    let held = false,",
            """    const traceCounts = [0,0,0,0,0,0,0,0]
    const onResponse = r => {
      if (r.url() === control) traceCounts[3]++
      if (r.request() === chosen) traceCounts[4]++
      if (r.url() === recent) traceCounts[5]++
      if (r.url() === api + 'targets') traceCounts[6]++
    }
    let held = false,""",
        ),
        ("    await page.route(", "    page.on('response', onResponse)\n    await page.route("),
        ("        chosen = route.request()", "        chosen = route.request()\n        traceCounts[0]++"),
        (
            "        if (step === 'changed') {",
            "        traceCounts[1] = response.status()\n        if (step === 'changed') {",
        ),
        (
            "        await route.fulfill({ response })",
            "        await route.fulfill({ response })\n        traceCounts[2]++",
        ),
        (
            "      select(label),\n    ])",
            """      select(label).then(() => ++traceCounts[7]),
    ]).catch((error) => {
      check('INT.goal.trace.'+step+'.'+traceCounts.join('.'), true, '预检超时前的分项观察')
      throw error
    }).finally(() => page.off('response', onResponse))""",
        ),
    )
    for old, new in edits:
        if text.count(old) != 1:
            raise ValueError("Review preflight trace")
        text = text.replace(old, new)
    if transport:
        marker = "    page.on('response', onResponse)"
        text = text.replace(
            marker,
            """    traceCounts.push(0,0,0,0,0)
    const onFailure = request => {
      if (request.url() === control) traceCounts[8]++
      if (request === chosen) {
        traceCounts[9]++
        if (request.failure()?.errorText === 'net::ERR_ABORTED') traceCounts[10]++
      }
    }
    page.on('requestfailed', onFailure)
"""
            + marker,
        )
        text = text.replace(
            "]).catch((error) => {",
            """]).catch(async (error) => {
      traceCounts[11] = Number(await alert.filter({ hasText: '请先退出 Plan 模式' }).isVisible())
      traceCounts[12] = ids.length""",
        ).replace(
            ".finally(() => page.off('response', onResponse))",
            """.finally(() => {
      page.off('requestfailed', onFailure)
      page.off('response', onResponse)
    })""",
        )
    return text


def select_goals(src, scenarios, group):
    """Validate all inputs before editing the private paired.prepare() copy."""
    selected = {name for name in scenarios if name.startswith("goalcheck-")}
    if not selected:
        return
    if DISMISSED in selected and (set(scenarios) - {"clients"} != {DISMISSED} or group not in ("B", "D")):
        raise ValueError("Separate dismissal observation on the new Web only")
    if selected & {TRACE, TRANSPORT} and len(set(scenarios) - {"clients"}) != 1:
        raise ValueError("Separate preflight trace")
    if selected - GOALS.keys() - {DISMISSED, TRACE, TRANSPORT} or group not in ("A", "B", "C", "D"):
        raise ValueError("Unknown goal scenario or group")
    if (src / ".git").exists():
        raise ValueError("Expected extracted goal fixture copy")
    folder = src / "scripts/frontend_acceptance"
    inputs, edits = COMMON.copy(), {}
    if {"goalcheck-preflight", TRACE, TRANSPORT} & selected:
        inputs.update(PREFLIGHT)
        edits.update(PREFLIGHT_EDITS)
    if selected - {"goalcheck-preflight", TRACE, TRANSPORT}:
        inputs.update(LIMITS)
        edits.update(LIMIT_EDITS)
    changes = {}
    for name, expected in inputs.items():
        path = folder / name
        raw = path.read_bytes()
        actual = sha256(raw).hexdigest()
        if actual != expected and not (name == "task_fixture_pair.py" and actual == TASK_FIXTURE_V2):
            raise ValueError(f"Review changed goal fixture {name}")
        if group in ("C", "D") and name in edits:
            text = raw.decode()
            for old, new in edits[name]:
                if text.count(old) != 1:
                    raise ValueError(f"Changed goal branch in {name}")
                text = text.replace(old, new)
            changes[path] = text
        if DISMISSED in selected and name == "goal_limits_pair.mjs":
            changes[path] = observe_dismissal(changes.get(path, raw.decode()))
        if selected & {TRACE, TRANSPORT} and name == "goal_preflight_pair.mjs":
            changes[path] = trace_preflight(changes.get(path, raw.decode()), transport=TRANSPORT in selected)
    for path, text in changes.items():
        path.write_text(text, encoding="utf-8")


PREFIX = ("FE8.thread", "FE8.H088.plan", "FE8.H088.goal")
EDITING = ("FE8.limits.initial", "FE8.limits.enabled")
ASSERTIONS = {
    DISMISSED: EDITING + ("INT.goal.unmanageable", "INT.goal.dismissed", "INT.goal.afterSignal"),
    "goalcheck-manual": EDITING
    + ("W19-242", "FE8.limits.restored.settled", "W19-244", "FE8.limits.restored.manual"),
    "goalcheck-proposal": EDITING
    + (
        "W19-272",
        "FE8.limits.restored.settled",
        "W19-273",
        "FE8.limits.restored.idle",
        "W19-271",
        "FE8.limits.restored.unknown",
        "W19-274",
        "FE8.limits.restored.partial",
        "W19-270",
    ),
    "goalcheck-permission": EDITING + ("W19-274.permission", "FE8.limits.restored.permission"),
    "goalcheck-preflight": ("W19-256", "W19-575", "W19-576"),
}


def check_goals(case, ids):
    """paired.summarize also requires exit 0, including single_target's post-browser verify()."""
    if not case.startswith("goalcheck-"):
        return True
    if case in (TRACE, TRANSPORT):
        case = "goalcheck-preflight"
    return case in ASSERTIONS and tuple(ids) == PREFIX + ASSERTIONS[case] + (
        "FE8.intents",
        "FE3.account.scope",
    )
