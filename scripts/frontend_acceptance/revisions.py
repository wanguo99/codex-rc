"""Branch-only changes to expectations for reproduced defects.

The canonical W definitions and the legacy files stay frozen. A replacement
must match the exact old line before running and its new assertion must be
observed in a successful run. Keep old runs addressable by their own commit.
"""

from pathlib import Path


# Marker file, test path, source-line substitutions, replacement V references.
GOAL_READY = "; await p.locator('.progress-body dd').first().waitFor()"
REVIEWS = [
    # The first history read can still be in flight when the active rows
    # appear. Arm the expiry at the requested scan so it cannot remove the
    # scan button before the explicit click. Test the earlier 401 separately.
    (
        "features/catalog/useCatalogCoordinator.ts",
        "shared.test.mjs",
        {
            10: (
                "controls.expireOnRead = api + '/' + endpoint",
                "await p.route('**/api/v2/targets/*/scan', r => { "
                "controls.expireOnRead = api + '/' + endpoint; return r.fallback() }, { times: 1 })",
            ),
        },
        {},
    ),
    # The FE11 async component loads after the isolated fixture mount returns.
    # Begin controlling the clock only after the goal usage has rendered.
    (
        "features/tasks/useTaskView.ts",
        "refresh-plan-usage.test.mjs",
        {
            n: (line, line + GOAL_READY)
            for n, line in (
                (28, "await progress(p, { thread: { tokenUsage: { total: { totalTokens: 987 } } } })"),
                (69, "await progress(p)"),
                (104, "await progress(p, { goal: { tokensUsed: 38 } })"),
                (157, "await progress(p)"),
            )
        },
        {},
    ),
    # The archive options are rendered by a lazy panel. Keep the five
    # values and their original order checks after the select is mounted.
    (
        "features/lifecycle/SessionBatchPanel.vue",
        "probes-early-menu.test.mjs",
        {
            118: (
                "const select = field(p, '批量操作')",
                "const select = field(p, '批量操作'); await select.waitFor()",
            ),
        },
        {},
    ),
    (
        "features/tasks/useTaskView.ts",
        "review/review-goal-transitions.test.mjs",
        {303: ("await progress(p)", "await progress(p)" + GOAL_READY)},
        {},
    ),
    (
        "features/tasks/useTaskView.ts",
        "probes-usage.test.mjs",
        {
            33: (
                "await disclosure.getByText('上次阶段', { exact: true })[use]()",
                "const past = disclosure.locator('ol[aria-label=上次阶段]'); "
                "await past.waitFor(); assert.equal(await disclosure.locator('.plan-controls').count(),0); "
                "await disclosure.getByText('上次阶段', { exact: true })[use](); "
                "await past.waitFor({state:'hidden'}); assert.equal(await past.count(),1); "
                "await disclosure.getByText('上次阶段', { exact: true })[use]()",
            )
        },
        {},
    ),
    (
        "features/interactions/InteractionDock.vue",
        "decisions-cards.test.mjs",
        {
            number: (
                "assert.equal(await p.evaluate(() => document.activeElement.tagName), 'BODY')",
                "assert.ok(await panel(p).evaluate((el) => document.activeElement === el))",
            )
            for number in (367, 543)
        },
        {"V0389": [367], "V0407": [543]},
    ),
    (
        "features/connections/EnvironmentConnection.vue",
        "proof-early-connections.test.mjs",
        {
            178: (
                "assert.equal(await key.inputValue(), switchAway ? 'synthetic-current' : 'synthetic-original')",
                "assert.equal(await key.inputValue(), 'synthetic-current')",
            ),
        },
        {"V2231": [178]},
    ),
    (
        "features/connections/EnvironmentConnection.vue",
        "connection-auth.test.mjs",
        {
            84: (
                "assert.equal(writes.at(-1).body.method, 'dedicated')",
                "assert.equal(writes.at(-1).body.method, 'dedicated')",
            ),
            85: (
                "assert.equal(writes.at(-1).body.revision, 'key-revision')",
                "assert.equal(writes.at(-1).body.revision, 1)",
            ),
            90: (
                "assert.deepEqual(writes.at(-1).body, { expectedRevision: 'key-revision' })",
                "assert.deepEqual(writes.at(-1).body, { expectedRevision: 1 })",
            ),
            91: (
                "assert.equal(await field(box, '授权新公钥后验证并替换').inputValue(), 'example-candidate')",
                "assert.equal(await field(box, '授权新公钥后验证并替换').inputValue(), 'example-candidate')",
            ),
            100: ("assert.equal(op.path, 'connect')", "assert.equal(op.path, 'connect')"),
            101: ("assert.equal(op.body.method, 'candidate')", "assert.equal(op.body.method, 'candidate')"),
            102: (
                "assert.equal(op.body.candidateId, 'candidate')",
                "assert.equal(op.body.candidateId, 'candidate')",
            ),
            103: (
                "assert.equal(op.body.revision, 'candidate-revision')",
                "assert.equal(op.body.revision, 2)",
            ),
            104: (
                "assert.equal(await box.locator('textarea[readonly]').inputValue(), 'example-candidate')",
                "assert.equal(await box.locator('textarea[readonly]').inputValue(), 'example-candidate')",
            ),
            129: (
                "assert.ok(await button(box, '保存名称').isDisabled())",
                "assert.ok(await button(box, '保存名称').isDisabled())",
            ),
            134: (
                "assert.deepEqual(writes.at(-1).body, { expectedRevision: 4, label: 'label-' + how })",
                "assert.deepEqual(writes.at(-1).body, { expectedRevision: how === 'click' ? 4 : 5, label: 'label-' + how })",
            ),
        },
        {
            "V0292": [84, 85],
            "V0293": [90],
            "V0294": [90, 91],
            "V0297": [100, 101, 102, 103, 104],
            "V0301": [129, 134],
            "V0302": [134],
            "V0303": [134],
        },
    ),
    # The old fixture never left queued. Supply a final GET so closing the
    # progress window really does leave an idle workspace (W24-715).
    (
        "features/settings/UpdatePolicy.vue",
        "system-update.test.mjs",
        {295: ("{ updates: [] },", "{ updates: [], updateOutcome: 'completed' },")},
        {},
    ),
    (
        "features/settings/UpdatePolicy.vue",
        "paths/paths-late-remark.test.mjs",
        {
            8: (
                "test('自动更新策略保存后只重新勾确认框，第二次提交失败时原成功提示仍在', () => {",
                "test('自动更新策略保存后只重新勾确认框，第二次提交失败时清除原成功提示', () => {",
            ),
            40: (
                "assert.deepEqual([await error.isVisible(), await saved.isVisible()], [true, true])",
                "assert.deepEqual([await error.isVisible(), await saved.isVisible()], [true, false])",
            ),
        },
        {"V1414": [40]},
    ),
    (
        "features/settings/NotificationPanel.vue",
        "paths/paths-late-remark.test.mjs",
        {
            256: (
                "test('旧本机订阅注销期间关闭通知页，浏览器仍发起新订阅但不登记服务器配置', async (t) => {",
                "test('旧本机订阅注销期间关闭通知页，不再申请、序列化或登记新订阅', async (t) => {",
            ),
            263: (
                "await p.waitForFunction(() => window.steps.includes('serialize'))",
                "await p.evaluate(() => window.hold.promise)",
            ),
            266: (
                "assert.deepEqual(await p.evaluate(() => window.steps), ['unsubscribe', 'subscribe', 'serialize'])",
                "assert.deepEqual(await p.evaluate(() => window.steps), ['unsubscribe'])",
            ),
        },
        {"V1429": [266]},
    ),
    (
        "shared/accessibility/dialogFocus.ts",
        "paths/settings.test.mjs",
        {
            129: (
                "test(name + '设置保存按钮禁用后在页面本体按 Esc 和在面板中按 Esc 分开处理', () =>",
                "test(name + '保存后焦点恢复，Esc 关闭设置，重开后页签也能关闭', () =>",
            ),
            162: (
                "assert.equal(await p.evaluate(() => document.activeElement === document.body), true)",
                "assert.ok(await save.evaluate((el) => document.activeElement === el))",
            ),
            163: ("await p.keyboard.press('Escape')", "assert.ok(await save.isEnabled())"),
            164: ("await tick(p)", "await p.keyboard.press('Escape')"),
            165: ("// CHECK path-setting-stay", "await gone(dialog)"),
            166: ("assert.ok(await dialog.isVisible())", "assert.equal(await dialog.count(), 0)"),
            167: (
                "assert.ok(await save.isEnabled())",
                "if (profile.hasTouch) { await button(p, '展开导航侧栏').tap(); await menu.tap() } "
                "else await menu.click(); await save.waitFor()",
            ),
        },
        {"V1557": [162], "V1558": [163, 166]},
    ),
    (
        "features/tasks/useGoalProgress.ts",
        "review/review-goal-transitions.test.mjs",
        {
            74: (
                "// A quiet success leaves the prior alert in place. A revision change forces an ordinary read.",
                "// W19-700: Both successful paths now retire the obsolete read alert.",
            ),
            76: (
                "assert.equal(await p.getByRole('alert').count(), hidden ? 1 : 0)",
                "assert.equal(await p.getByRole('alert').count(), 0)",
            ),
        },
        {"V3387": [76]},
    ),
]


def enabled(lab: Path):
    for marker, name, lines, checks in REVIEWS:
        if (lab / "run/frontend/src" / marker).is_file():
            yield name, lines, checks


def revise(tests: Path, path: Path, text: str, *, original_reviews=False) -> str:
    for target, changes, checks in enabled(tests.parent):
        if path.relative_to(tests).as_posix() != target:
            continue
        # Compare the old oracle independently. Keep only fixture completion
        # and mount readiness, including the separate wait in the goal review.
        preserve = original_reviews and (checks or target == "probes-usage.test.mjs")
        lines = text.splitlines(keepends=True)
        for number, (old, new) in changes.items():
            original = lines[number - 1]
            if original.strip() != old or "\n" in new:
                raise ValueError(f"Review outdated assumption at {target}:{number}")
            if not preserve:
                lines[number - 1] = original.replace(old, new)
        text = "".join(lines)
    return text


def replacements(lab: Path):
    return {
        vid: {number: changes[number][1] for number in numbers}
        for _, changes, checks in enabled(lab)
        for vid, numbers in checks.items()
    }
