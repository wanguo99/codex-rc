"""Check deliberately reviewed entry mappings against policy, tests, loaders and main definitions."""

import re

from batch import require
from feature_delta_sources import TESTS, UI, VITE, content, touches

MENU = TESTS + "fe13/menu-assets.test.mjs"
DIALOGS = UI + "workspace/sessionDialogs.ts"
TERMINAL = UI + "features/terminal/useTerminalWorkspace.ts"

# The three dialog titles use component variables, not W numbers. Require a matching
# failure definition, import site, displayed label, and the explicit test entry.
ENTRIES = {
    "SshTerminal": (
        "W23-008",
        ("F20-002",),
        "资源失败",
        "清空待连接状态，显示终端加载失败",
        TERMINAL,
        "loader: () => import('./SshTerminal.vue')",
        "终端加载失败，请刷新页面后重试。",
        "failFirstScript(page, 'SshTerminal'",
        "预连接释放、无首帧或输入，保留聊天草稿",
    ),
    "HistorySearchPanel": (
        "W12-019",
        ("F16-028",),
        "加载失败",
        "提示刷新后重试，保留原会话内查找",
        DIALOGS,
        "await import('../HistorySearchPanel.vue')",
        "history: '历史搜索'",
        "['HistorySearchPanel', '历史搜索']",
        "历史搜索保留查找词、焦点及草稿",
    ),
    "QuotaDetailsDialog": (
        "W20-047",
        ("F19-028", "F09-059"),
        "额度窗口资源加载失败",
        "提示刷新后重试，焦点与其所在工作区保持可操作",
        UI + "features/usage/index.ts",
        "loadQuotaDetails = () => import('./QuotaDetailsDialog.vue')",
        "quota: '账户额度'",
        "['QuotaDetailsDialog', '账户额度']",
        "额度触发器仍可用，未打开详情或产生写入",
    ),
    "ModelPermissionsDialog": (
        "W20-046",
        ("F19-003", "F09-059"),
        "模型设置资源加载失败",
        "提示刷新后重试，焦点与其所在工作区保持可操作",
        UI + "features/models/index.ts",
        "loadModelSettings = () => import('./ModelPermissionsDialog.vue')",
        "settings: '模型与权限设置'",
        "['ModelPermissionsDialog', '模型与权限设置']",
        "模型触发器仍可用，不提交设置或其他操作",
    ),
}


def names(script):
    match = re.findall(r"const (?:dialogs|manualRetry) = new Set\(\[([^]]*)\]\)", script)
    require(len(match) == 1, "Review Vite entry rules")
    entries = re.findall(r"^\s*'(\w+)',$", match[0], flags=re.M)
    require(len(entries) == len(set(entries)) == len(match[0].strip().splitlines()), "Unreviewed entry rule")
    return set(entries)


def position(text, fragment):
    matches = [i for i, line in enumerate(text.splitlines(), 1) if fragment in line]
    require(len(matches) == 1, "Recheck lazy entry: " + fragment)
    return matches[0]


def policy(old, new, changes, book):
    if VITE not in changes:
        return [], {}
    before = content(old, VITE)
    after = content(new, VITE)
    original, current = names(before), names(after)
    if original == current:
        return [], {}
    require(original < current and current - original == ENTRIES.keys(), "Review new manual retry entries")
    require(MENU in changes, "Check the actual entry fixture")
    require(
        "return 'static-preloads-v3'" in before and "return 'static-preloads-v4'" in after, "Review cache key"
    )
    for marker in (
        "manualRetry.has(host.name)",
        "!loaded.has(path) && !importOnly.has(path)",
        "if (host.name === 'TaskProgress')",
    ):
        position(after, marker)
    test = content(new, MENU)
    for marker in (
        "if (++observation.scripts === 1) return route.abort()",
        "page.waitForRequest(style), trigger.press('Enter')",
        "if (observation.preloaded) await failed",
        "assert.equal(connections, 1)",
        "assert.deepEqual([frames, ctx.commandWrites, ctx.interactionWrites], [[], [], []])",
        "assert.equal(await query.inputValue(), '最近消息')",
    ):
        position(test, marker)
    require(all(f"['{name}'," in test for name in original), "Missing old control")
    rows = []
    for name, data in ENTRIES.items():
        w, owners, trigger, result, path, fragment, label, registration, expected = data
        item = book.ui[w]
        require(
            w in book.active
            and book.owners(w) == set(owners)
            and item["trigger"] == trigger
            and item["result"] == result,
            "Review the interaction requirement for " + name,
        )
        config_line = position(after, "'" + name + "',")
        test_line = position(test, registration)
        require(
            touches(changes[VITE].new, config_line, config_line)
            and touches(changes[MENU].new, test_line, test_line),
            "Entry not in the candidate diff",
        )
        loader_line = position(content(new, path), fragment)
        notice = TERMINAL if name == "SshTerminal" else DIALOGS
        label_line = position(content(new, notice), label)
        rows.append(
            [
                name,
                w,
                list(owners),
                f"{VITE}:{config_line}",
                f"{path}:{loader_line}",
                f"{notice}:{label_line}",
                f"{MENU}:{test_line}",
                expected,
            ]
        )
    return rows, dict(added=sorted(current - original), retained=sorted(original), cache=["v3", "v4"])
