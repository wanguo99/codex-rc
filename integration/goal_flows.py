"""Positive goal checks for real Web and native transfers on both pinned services."""

from hashlib import sha256

from current_goals import COMMON, TASK_FIXTURE_V2

SIMPLE = ("events", "manual", "proposal", "review", "status", "uncertain", "reentry")
ENTRIES = {
    **{key: f"goal_{key}_pair" for key in SIMPLE},
    "early": "goal_return_guard_pair --case early",
    "synced": "goal_return_guard_pair --case synced",
    "recovery": "goal_draft_pair --case recovery",
    "unchanged": "goal_draft_pair --case unchanged",
}
FLOWS = {"goalflow-" + k: v for k, v in ENTRIES.items()}
TRACES = {"goalinspect-" + k: ENTRIES[k] for k in ("early", "synced")}
RECOVERY = {"goalretain-" + k: ENTRIES[k] for k in ("early", "synced")}
REQUIRED = {
    "events": "223 594 598 599 605 614",
    "manual": "173 257 263",
    "proposal": "174 302 303",
    "review": "252 253 254 595 612",
    "status": "201 202 203 204 205 206 210",
    "uncertain": "289 292",
    "reentry": "269 478 482",
    "early": "282.reentry",
    "synced": "282.reentry",
    "recovery": "275 472 473 474 480 481",
    "unchanged": "479",
}

# Files shared by the nine FE8 scripts and fixed native trace verifiers.
BASE = {s.split()[0] for s in ENTRIES.values()}
SUPPORT = {"goal_reads.mjs", "goal_attachment_pair.py", "goal_switch_pair.py", "goal_plan_pair.py"}
INPUTS = SUPPORT | {stem + ext for stem in BASE for ext in (".py", ".mjs")}
REVIEWED = "7126bb88206b0d89bed6c29b12f662b4d9db3cbe62bfbb2d1ba7f0a121d8813a"

# 017 only substitutes escaped anchored URL matches in two goal routes.
# Bind the new fixtures to the matching registry helper, never mix generations.
REVIEWED_017 = "0b1602375d4fe3af4e8942047b0c2f54bfb6b01b3cbe3c35d6e34adb8ec57f76"
REGISTRY_017 = "bb8898972ea328686448a5beb3900048d01b8db3f5ed536a2c4593a9056f3fd5"


def replace_once(text, target, value):
    if text.count(target) != 1:
        raise ValueError("Changed FE8 goal branch")
    return text.replace(target, value)


def browser(stem, text):
    # Fail on an accidental Python run of a Rust-only fixture. Select the current
    # goal capability without changing the service name or the HTTP intent guard.
    if stem == "goal_draft_pair":
        start = text.index("  if (!python) {")
        end = text.index("  const view = dialog(page, '任务目标')", start)
        old = text[start:end].strip()
    elif stem in {"goal_proposal_pair", "goal_reentry_pair", "goal_return_guard_pair"}:
        old = "if (!python) return goals(page, activate)"
    else:
        old = "if (!python) return"
    return replace_once(text, old, "if (python) throw Error('Expected Rust')")


def native(stem, text):
    target = "    def verify(self, backend):"
    text = replace_once(
        text, target, target + '\n        assert backend == "rust"\n        self.require_goals = True'
    )
    if stem in {"goal_return_guard_pair", "goal_review_pair"}:
        text = replace_once(
            text, '        if backend == "rust":\n            return super().verify(backend)\n', ""
        )
    elif stem == "goal_uncertain_pair":
        text = replace_once(
            text,
            '        if backend == "rust":\n            self.verify_scope(backend)\n            return\n',
            "",
        )
    elif stem in {"goal_events_pair", "goal_reentry_pair"}:
        # Preserve the complete event sequence and exact native read counts.
        text = replace_once(text, '        if backend == "rust":\n            self.sequence = ()\n', "")
        n = 8 if stem == "goal_events_pair" else 5
        text = replace_once(text, f'({n} if backend == "python" else 0)', str(n))
    if 'if backend == "python":' in text:
        text = replace_once(text, 'if backend == "python":', 'if backend == "rust":')
    return text


def fingerprint(folder):
    return sha256(
        b"".join(k.encode() + b"\0" + sha256((folder / k).read_bytes()).digest() for k in sorted(INPUTS))
    ).hexdigest()


def inspect_guard(text):
    # Only sample after the existing check. A failed check must remain a failure.
    begin = text.index("    check(\n      'W19-282.reentry',")
    end = text.index("    const [refresh]", begin)
    return (
        text[:begin]
        + """    let verifiedGuard = false
    try {
"""
        + text[begin:end]
        + """      verifiedGuard = true
    } finally {
      const fields = await editor.count()
      const submits = await submit.count()
      const state = [
        count(), Number(await alert.isVisible()), fields,
        Number(fields === 1 && (await editor.inputValue()) === draft),
        submits, Number(submits === 1 && (await submit.isDisabled())),
        ids.length, await saved.count(), Number(await view.isVisible()),
        Number(verifiedGuard)
      ]
      check('INT.goal.reentry.' + state.join('.'),
        state.every(x => Number.isInteger(x) && x >= 0 && x <= 100),
        '原检查完成后记录目标读取、提示、编辑、提交、已登记操作、旧稿和窗口计数')
      if (!verifiedGuard) check('W19-282.reentry', false, '保留原失败位置')
    }
"""
        + text[end:]
    )


def observe_draft(text):
    """Independent reproduction, including the native verifier in the missing-draft path."""
    start = "    await editor.fill(draft)\n"
    text = replace_once(
        text,
        start,
        start
        + """    check('INT.goal.draft.typed',
      (await editor.inputValue()) === draft && draft.length > 0 &&
        draft !== plan.proposal.text && draft !== previous && ids.length === 0,
      '重接后新输入已核实，与方案及重接前输入均不同')
""",
    )
    mark = "    await page.waitForTimeout(730)\n"
    return replace_once(
        text,
        mark,
        mark
        + """    if (count() === 4 && !(await editor.count())) {
      const seen = reads.filter(r => r.url() === goal).at(-1)
      const updated = await seen.json()
      check('INT.goal.draft.refresh',
        seen.ok() && current(updated) && seen.headers()['x-rc-stub'] !== 'true' &&
          updated.goal?.goal?.objective === '合成新目标' &&
          ids.length === 1 && (await view.isVisible()) && !(await alert.isVisible()),
        '未手动刷新却已收到同代目标更新，唯一的明确写入仍为退出 Plan')
      await exact(view, '合成新目标').waitFor()
      const missing = async () =>
        (await view.isVisible()) && (await exact(view, '合成新目标').isVisible()) &&
        !(await saved.count()) && !(await editor.count()) && !(await submit.count()) &&
        !(await view.textContent()).includes(draft) && !(await alert.isVisible()) &&
        count() === 4 && ids.length === 1
      check('INT.goal.draft.absent', await missing(), '新目标可见，无编辑值、原提示或上次草稿入口')
      if (early) {
        const pageOfThread = page.waitForResponse(async r => {
          if (!r.ok() || !catalog(new URL(r.url()))) return false
          const live = await r.json()
          return live.targetId === target && live.epoch === epoch &&
            live.threads.some(t => t.id === id && t.attached)
        }, {timeout: 35000})
        release.resolve()
        await pageOfThread
        await page.waitForTimeout(730)
        check('INT.goal.draft.synced',await missing(),'同一目标的目录确认重新接入后仍未找回编辑')
      }
      check('INT.goal.draft.gap',await missing(),'目标冲突后未保留重接后的新编辑，不计业务通过')
      return
    }
""",
    )


def select_flows(src, scenarios, group):
    jobs = set(scenarios) - {"clients"}
    traced = jobs & TRACES.keys()
    recovery = jobs & RECOVERY.keys()
    if not traced and not recovery and not any(k.startswith("goalflow-") for k in jobs):
        return
    cases = TRACES if traced else RECOVERY if recovery else FLOWS
    extra = inspect_guard if traced else observe_draft if recovery else None
    if jobs - cases.keys() or group not in ("A", "B", "C", "D") or (src / ".git").exists():
        raise ValueError("Run goal flows separately in an extracted copy")
    folder = src / "scripts/frontend_acceptance"
    inputs = fingerprint(folder)
    if inputs not in (REVIEWED, REVIEWED_017):
        raise ValueError("Review changed FE8 goal dependencies")
    for key, want in COMMON.items():
        if inputs == REVIEWED_017 and key == "registry_fixture.mjs":
            want = REGISTRY_017
        got = sha256((folder / key).read_bytes()).hexdigest()
        if got != want and not (key == "task_fixture_pair.py" and got == TASK_FIXTURE_V2):
            raise ValueError(f"Review changed goal helper {key}")
    if group in "AB":
        if extra:
            path = folder / "goal_return_guard_pair.mjs"
            path.write_text(extra(path.read_text()))
        return
    helper = folder / "task_fixture_pair.mjs"
    changes = {
        helper: replace_once(
            helper.read_text(),
            "export const goalOK = python || process.argv[1] === import.meta.dirname + '/fe11_goal_pair.mjs'",
            "export const goalOK = mode === 'rust'",
        )
    }
    for stem in {cases[k].split()[0] for k in jobs}:
        for suffix, update in ((".mjs", browser), (".py", native)):
            path = folder / (stem + suffix)
            changes[path] = update(stem, path.read_text())
            if extra and suffix == ".mjs":
                changes[path] = extra(changes[path])
    for path, text in changes.items():
        path.write_text(text)


def check_flows(scenario, ids, view=None):
    if scenario in RECOVERY:
        return (
            "INT.goal.draft.typed" in ids
            and not any(k.endswith(".gap") for k in ids)
            and check_flows(scenario.replace("goalretain-", "goalflow-"), ids, view)
        )
    if scenario in TRACES:
        markers = [k for k in ids if k.startswith("INT.goal.reentry.")]
        return markers == ["INT.goal.reentry.3.1.1.1.1.1.1.0.1.1"] and check_flows(
            scenario.replace("goalinspect-", "goalflow-"), ids, view
        )
    if not scenario.startswith("goalflow-"):
        return True
    if scenario not in FLOWS:
        return False
    key = scenario.removeprefix("goalflow-")
    required = {"W19-" + w for w in REQUIRED[key].split()}
    if key in {"early", "synced"}:
        required.update(
            {"FE8.reentry.cold", "FE8.reentry.ready", "FE8.reentry.switch", "FE8.reentry.conflict"}
        )
    if key == "manual" and view == "desktop":
        required.update({"W19-697", "W19-698"})
    return (
        required.issubset(ids)
        and ids[:3] == ["FE8.thread", "FE8.H088.plan", "FE8.H088.goal"]
        and ids[-2:] == ["FE8.intents", "FE3.account.scope"]
        and not any(k.startswith("FE8.Rust") for k in ids)
    )
