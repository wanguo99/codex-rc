"""Attach current-result checks to isolated copies, leaving archive locations intact."""

from pathlib import Path
import os
import shutil

from case_assertions import strip_case

# Each entry is a source guard followed by a call into condition-probes.mjs.
# Append after the action (or final wait), never inside the assertion under test.
SITES = {
    "startup": {155: ("工作台资源未加载", "startup(page, reloadLink(page))")},
    "early-enrollment": {
        96: ("port.waitFor()", "advanced(form, summary, key, true)"),
        98: ("port.waitFor({", "advanced(form, summary, key, false)"),
        131: ("port.waitFor()", "advanced(form, summary, 'tap', true)"),
        133: ("port.waitFor({", "advanced(form, summary, 'tap', false)"),
    },
    "connection-view": {
        162: ("getByText(label,", "connecting(box, progress)"),
        168: ("此前验证并保存", "recovering(box)"),
        173: ("已手动断开", "manual(box)"),
    },
    "early-connections": {
        88: ("not([open])", "diagnostics(box, 'tap', false)"),
        134: ("diagnostics[open]", "diagnostics(box, key, true)"),
        136: ("not([open])", "diagnostics(box, key, false)"),
    },
    "workspace/mobile-interactions": {
        288: ("else assert.ok", "captureCancel(page)"),
        290: ("await settled()", "cancelled(page, input, menu)"),
    },
    "workspace/appearance": {240: ("})", "viewport(page)")},
    "early-navigation": {103: ("connections.waitFor()", "switched(settings, connections)")},
    "organize": {
        108: ("gone(panel)", "selectedFilter(panel, deviceFilter, 'east')"),
        111: ("gone(panel)", "selectedFilter(panel, statusFilter, 'loaded')"),
    },
    "preferences": {133: ("会话偏好读取超时", "preferenceTimeout(p, thread(ctx))")},
    "lifecycle-checks": {137: ("派生会话", "related(p)")},
    "workspace/session-actions": {236: ("在原终端退出", "linked(dialog)")},
    "workspace/lifecycle": {246: ("批量跳过", "skipped(resultRegion)")},
    "probes-mid-reading": {86: ("input.waitFor()", "historical(input)")},
    "decisions-validity": {248: ("正在提交", "disabled(p)")},
    "planning-panels": {
        63: ("check(0, 0)", "childKey(plan, original)"),
        71: ("check(0, 0)", "stationary(plan, original)"),
        80: ("onlostpointercapture", "released(plan, original)"),
        107: ("430 - 174", "keyboardHeight(panel)"),
        172: ("gone(panel)", "backdrop(p, panel, name)"),
        220: ("当前后台无法", "children(panel, false)"),
        224: ("暂无子智能体", "children(panel, true)"),
        275: ("暂无可显示", "emptyChild(panel)"),
        283: ("合成轮次失败", "failedChild(panel)"),
        308: ("}", "child(panel, reads, name)"),
    },
    "planning-stages": {
        123: ("})", "observeCopy(p)"),
        126: ("已复制", "copied(p)"),
    },
    "planning-goals": {
        175: ("getByText(label", "goalStatus(p, status, label)"),
        195: ("RegExp(label)", "goalExecution(p, update)"),
        392: ("尚未确认目标", "changedGoal(p)"),
    },
    "planning-mode": {
        59: ("其他客户端也会", "firstPlan(p, mode)"),
        62: ("gone(note)", "dismissPlan(p, mode)"),
        68: ("note.isHidden", "nextPlan(p, mode, switching)"),
        123: (".waitFor()", "rejectedMode(p, mode, switching)"),
    },
    "planning-tools": {
        101: ("确认关闭", "closedTool(p, withThread, key, fixture)"),
        146: ("无法读取配置", "invalidTool(p)"),
        152: ("已开启（继承）", "retryTool(p, withThread, fixture)"),
        188: ("未单独设置", "reviewTool(p, withThread, waiting, true)"),
        204: ("当前账号配置已关闭", "reviewTool(p, withThread, waiting, false)"),
        267: ("confirm.isHidden", "unavailableTool(p, override, fixture)"),
        276: ("未能暂停订阅", "rejectedTool(p, fixture)"),
    },
    "late-plans": {228: ("预览中的修改", "conflictDraft(p, summary)")},
    "usage-status": {
        85: ("连接不可用", "offline(group)"),
        207: ("panel.isVisible", "dragQuota(panel, title, origin)"),
    },
    "usage-models": {
        129: ("applyProfile.isEnabled", "modelFailure(fields(p))"),
        135: ("applyModel.isEnabled", "profileFailure(fields(p))"),
        140: ("当前权限模式：未知", "bothFailed(fields(p))"),
        144: ("writes(p)", "emptyCatalog(fields(p))"),
        266: ("fast])", "pending(fields(p), warning, false)"),
        270: ("fast])", "pending(fields(p), warning, true)"),
        293: (")", "modelLayout(dialog)"),
        352: ("设置接口不可用", "unavailableSettings(dialog, await writes(p), await closeEvents(p))"),
        565: ("gone(panel)", "tappedQuota(panel, title, trigger, settingsWrites)"),
    },
    "usage-quota": {
        320: ("当前额度已用完", "quota(p, 'waiting', commandWrites)"),
        330: ("visible(text)", "quota(p, status, commandWrites)"),
    },
    "history-review": {428: ("辅助项目", "historyChanged(p, panel, id)")},
    "terminal-session": {
        104: ("不支持断线保持", "temporary(panel)"),
        107: ("一分钟后", "idleWarning(ctx)"),
        114: ("gone(panel)", "disconnect(ctx, true)"),
        190: ("gone(panel)", "disconnect(ctx, false)"),
        199: ("仅显示前台活动", "inventory(ctx)"),
        236: ("summary.filter", "terminalState(summary, state)"),
        240: ("summary.count", "terminalEnded(summary, ctx)"),
    },
    "terminal-extra": {78: ("状态未知", "inspectTimeout(panel, refresh)")},
    "terminal-clipboard": {
        20: ("请先选中", "noSelection(panel, area, binary)"),
        105: ("剪贴板中没有文本", "pasteRejected(panel, binary, true)"),
        109: ("剪贴板不可用", "pasteRejected(panel, binary, false)"),
    },
    "system-appearance": {
        89: ("界面模式", "editDraft(dialog, choose)"),
        93: ("show()", "settingsReopened(dialog, menu)"),
        96: ("gone(dialog)", "closedSettings(dialog, menu)"),
        354: ("正在读取设置", "settingsLoading(dialog)"),
        356: ("choose(", "settingsLoaded(dialog, writes)"),
        375: ("个人设置未确认保存", "settingsFailed(dialog, writes)"),
    },
    "system-notify-panel": {
        162: ("})", "traceDisable(p)"),
        167: ("请使用 HTTPS", "disabledPush(p, on)"),
        197: ("page.off.waitFor", "reprompted(page)"),
        231: ("send.isVisible", "testChannel(send, off)"),
        299: ("unsubscribe", "unmountedPush(p, await trace())"),
        340: (")", "notificationLayout(panel)"),
        353: ("send.waitFor", "testChannel(send, remove)"),
        386: ("remove.isVisible", "testChannel(send, remove)"),
    },
    "system-notify-preferences": {42: ("勿扰会话", "mute(panel, categories)")},
    "system-pwa-cache": {
        110: ("calls.includes", "assetInstall(calls)"),
        254: ("assert.rejects", "assetOffline(calls, stored)"),
        276: ("window.tried", "noWorker(p, login, mode)"),
    },
    "system-guide": {
        24: ("gone(panel)", "guideHidden(rail)"),
        26: ("Linux 平台", "guideReopened(panel, rail)"),
        30: ("rail.click", "watchEscape(p)"),
        33: ("gone(panel)", "guideEscaped(panel, rail)"),
        38: ("gone(panel)", "guideDismissed(panel, rail, false)"),
        80: ("gone(panel)", "guideDismissed(panel, open, true)"),
    },
    "system-update": {
        51: ("gone(dialog)", "versionToggle(dialog, trigger, reads)"),
        63: ("gone(dialog)", "versionDismissed(dialog, trigger, false)"),
        101: ("gone(dialog)", "versionDismissed(dialog, open, true)"),
        115: ("稳定版", "versionBuild(box, true)"),
        196: ("含预发布版", "versionBuild(box, false)"),
        200: ("已是最新版本", "currentVersion(box)"),
    },
    "system-update-policy": {
        100: ("由管理员", "notificationStrategy(p, strategy, period, confirm)"),
        197: ("尚未检查", "policyDate(p, false)"),
        200: ("已是最新版本", "policyDate(p, true)"),
        221: ("整台服务器", "sharedPolicy(p)"),
    },
}


MOBILE_TEST = "workspace/mobile-interactions"
MOBILE_STARTS = (287, 288)
MOBILE_CANCEL = (
    "        else assert.ok(await page.locator('.sessions').isVisible())",
    "        await transcript.dispatchEvent('touchcancel')",
    "        await settled()",
)
LINKED_TEST = "workspace/session-actions"
LINKED_LINE = "    await dialog.getByText(/在原终端退出/).waitFor()"
# FE10 and FE11 retain the same assertion after the approval cases moved it.
LINKED_SITES = (236, 364)


def condition_sites(name, lines):
    sites = SITES[name]
    if name == MOBILE_TEST:
        # Main and the rewritten frontend differ by one preceding line.
        starts = [i + 1 for i in range(len(lines) - 2) if tuple(lines[i : i + 3]) == MOBILE_CANCEL]
        if len(starts) != 1 or starts[0] not in MOBILE_STARTS:
            raise ValueError("Review mobile-interactions condition location")
        return {starts[0] + offset: sites[288 + offset] for offset in (0, 2)}
    if name != LINKED_TEST:
        return sites
    if lines.count(LINKED_LINE) != 1 or (number := lines.index(LINKED_LINE) + 1) not in LINKED_SITES:
        raise ValueError("Review session-actions condition location")
    return {number: sites[236]}


def strip_probe(path: str, n: int, line: str) -> str:
    """Remove only this runner's exact suffix at a registered archive location."""
    line = strip_case(path, n, line)
    history = "docs/web-feature-inventory/tests/"
    frontend = "frontend/tests/"
    if path.startswith(history) and path.endswith(".test.mjs"):
        name = path.removeprefix(history).removesuffix(".test.mjs")
        if "/" in name:
            return line
    elif path.startswith(frontend) and path.endswith(".mjs"):
        name = path.removeprefix(frontend).removesuffix(".mjs")
        if "/" not in name:
            return line
    else:
        return line
    if name == MOBILE_TEST:
        for offset in (0, 2):
            original = MOBILE_CANCEL[offset]
            if (
                n - offset in MOBILE_STARTS
                and line == original + f"; await proof.{SITES[name][288 + offset][1]}"
            ):
                return original
        return line
    if name == LINKED_TEST:
        suffix = f"; await proof.{SITES[name][236][1]}"
        return LINKED_LINE if n in LINKED_SITES and line == LINKED_LINE + suffix else line
    entry = SITES.get(name, {}).get(n)
    if entry and entry[0] in line:
        return line.removesuffix(f"; await proof.{entry[1]}")
    return line


def apply_conditions(tests: Path):
    """Return modified lines. Refuse to edit a source tree instead of a lab."""
    lab = tests.parent
    run = lab / "run/frontend/tests"
    tools = lab / "tools"
    if tests.name != "tests" or not (tools / "observe.mjs").is_file() or not run.is_dir():
        raise ValueError("An isolated historical browser lab is required")
    helper = tools / "condition-probes.mjs"
    changes = {}
    for name in SITES:
        path = run / f"{name}.mjs" if "/" in name else tests / f"{name}.test.mjs"
        lines = path.read_text().splitlines()
        sites = condition_sites(name, lines)
        for number, (guard, call) in sites.items():
            if len(lines) < number or guard not in lines[number - 1] or "await proof." in lines[number - 1]:
                raise ValueError(f"Review condition anchor in {path.name}:{number}")
            lines[number - 1] += f"; await proof.{call}"
        # ESM imports are hoisted. Keep all pre-existing line numbers stable.
        lines.append(f"import * as proof from '{os.path.relpath(helper, path.parent)}'")
        if name == "terminal-session":
            lines.append(
                "test('W23-069 合成目录回退', () => proof.defaultDirectory(terminal, ready, openReady))"
            )
        path.write_text("\n".join(lines) + "\n")
        changes[str(path.relative_to(lab))] = sorted(sites)
    shutil.copyfile(Path(__file__).with_name(helper.name), helper)
    return changes
