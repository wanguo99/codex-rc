"""Explicit adaptations for the compact three-button work plan, ee625a36."""

PLAN_CONTROLS = {
    "paths-mid-plans": [
        ("当前会话的工具可用性尚未核实。", "当前会话尚未收到阶段清单，无法确认工具是否生效。"),
        ("MCP 连接.*临时状态可能丢失.*手动恢复/", "MCP 连接.*临时状态可能丢失.*手动恢复/s"),
        ("其他终端可能延迟卸载.*约 2 分钟.*恢复监控/", "其他终端退出同一会话.*约 75 秒.*恢复监控/s"),
    ],
    "refresh-plan-switch": [
        ("浮窗按复选框、标签", "浮窗按模式按钮"),
        (
            "const mode = (root) => root.getByRole('checkbox', { name: 'Plan 模式' })",
            "const mode = (root) => root.locator('button.plan-mode')",
        ),
        (
            "const sender = mode(p.locator('.composer-status'))",
            "const sender = p.locator('.composer-status').getByRole('checkbox', { name: 'Plan 模式' })",
        ),
        (
            "panel.locator('.plan-mode input:enabled:not(:checked)')",
            "panel.locator('button.plan-mode:enabled:has-text(\"开启 Plan\")')",
        ),
        ("swipe(panel.locator('.dialog-body'),", "swipe(panel.locator('.dialog-body').first(),"),
        ("/其他客户端，保留当前草稿/", "/只讨论方案，不执行任务/"),
        (
            "'.plan-mode input:enabled' + (entering ? ':checked' : ':not(:checked)')",
            "'button.plan-mode:enabled' + (entering ? ':has-text(\"关闭 Plan\")' : ':has-text(\"开启 Plan\")')",
        ),
        ("浮窗缺少当前会话控制时隐藏开关", "浮窗缺少当前会话控制时禁用按钮"),
        (
            "assert.equal(await toggle.count(), 0)\n  await progress(p, { section: 'plan', thread: { collaborationMode: null } })",
            "assert.ok(await toggle.isDisabled())\n  await progress(p, { section: 'plan', thread: { collaborationMode: null } })",
        ),
        ("panel.getByText('启用 Plan')", "panel.getByText('开启 Plan')"),
        (
            "assert.ok(await toggle.evaluate((el) => el.indeterminate && !el.disabled))",
            "assert.ok(await toggle.isEnabled())",
        ),
        ("'Plan 待核对'", "'开启 Plan'"),
        ("/无法核实原生设置/", "/只讨论方案，不执行任务/"),
        ("assert.ok(await toggle.isChecked())", "assert.equal(await toggle.innerText(), '关闭 Plan')"),
        ("await button(panel, '取消').click()", "await button(p, '取消').click()"),
    ],
}
