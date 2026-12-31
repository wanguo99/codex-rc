# 018 · Rust 两目标草稿隔离

[固定提交](../../../integration/batches/018.json) · [成品矩阵](matrix.json) · [INT-044 决议](../../issues/017-decisions.md) · [原 017 结论](../017/README.md)

本页补充 INT-044、INT-048。原 FE13 双目标入口把服务和页面校验写死为 Python，底层 `runtime_pair_targets.server` 已支持 Rust。仅在临时夹具副本切换启动和模式校验。C、D 分别从 018 矩阵启动原版 Web 和新版 Web 的 Rust 成品，逐组复核程序、资源和压缩副本。未改产品。每一场使用私有配置、数据库、回环 HTTPS 和两个独立的合成 SSH 端点。目标的原生线程编号相同，方案、消息、账户不同。

## Chromium 首轮

Chromium 158.0.8127.18 的桌面 1360×840 和触摸模拟 390×844，C、D 各四种输入。16 场均通过。两个入口合计另有 8 条双设备先导，单独保留。先导有控制台错误标记，16 场专项未观察到页面、控制台或套接字错误。

|输入|实际动作和结果|第一台原生计数|第二台原生计数|
|---|---|---|---|
|scope-revoke|独立客户端实际删除临时目标，原目录 404，H045 仅剩第二台。原窗口、行、消息、定位均消失，另一台同号会话只显示自身方案|1 / 1 / 0|1 / 1 / 0|
|scope-preview|仅在浏览器消费真实 H045 时撤下第一台的可管理标志，切到另一台后还原，同一代次重开预览，读回未修改的原方案|2 / 1 / 0|1 / 1 / 0|
|scope-details|同样受控撤下并恢复，改从常用操作直达普通详情，没有旧稿入口或预览编辑框|2 / 1 / 0|1 / 1 / 0|
|scope-identity|合成原生端改变账号并发送 account/updated，转入另一台，手动重接第一台。新代次同号会话仅显示新方案。主动关窗再开、退出后以新设备重登均无旧稿|4 / 2 / 0|1 / 1 / 0|

计数按每场 `thread/goal/get`、`thread/resume`、业务写入依次记录。业务写入汇总 Goal 设置、清除、模式设置、启动轮次和追加，另用原生只读白名单拒绝其他调用。每次打开方案或目标还要验证 H088 的归属、代次和线程。16 场分别在浏览器和合成原生端核对，无多余写入。

- [管理范围输入](goal-scope/paired.jsonl)及[执行摘要](goal-scope/runs.json)保留真实撤销和受控恢复两个证据等级。真实撤销没有重新登记目标，同一代次恢复只验证页面消费的权限变化。
- [换号输入](goal-identity/paired.jsonl)及[执行摘要](goal-identity/runs.json)使用 FE13 `AccountSwitch.step`。账户切换后，重新连接前服务拒绝旧正文读取。点击一次「连接」，原生端又认证一次，旧代次恢复请求 409，未增加原生恢复次数。旧行和输入撤下时可暂存不含草稿的页面定位，`INT.goal.retired.1` 记录这一观察。切到另一台并重接后没有自动打开旧会话。
- `INT.goal.http.0.0.0` 表示扣除授权的登录、退出与重接后，已读、阅读位置、其他写请求均为零。前三种输入各登录一次，换号场景两次登录、一次退出、一次显式重接。换号后主动关窗时编辑过新方案，注销时目标窗已关闭，另有未发消息。没有测试带打开的目标编辑器直接注销。

测试只涉及合成 Linux SSH 和浏览器模拟，不外推至真实设备、Windows 目标、真实 Codex 或其他候选。仅缺少开工资格、仍有管理权的输入另见[已有浏览器验证](browser.md)。本页没有重跑 A/B 或四组早到和迟到的重接保护输入。

## 复验

令 `py` 指向隔离的 018 Python 解释器，`matrix` 指向已核验的 018 完整矩阵，`private` 为独立私有根。各命令串行，保留每次运行产物。正式证据由 `replay_evidence.py` 复核原始报告、轨迹、摘要及执行日志后导出，仓库只留去敏结果。

```bash
pins=integration/batches/018.json
"$py" -EsB integration/supplement_018_goal.py "$pins" "$matrix" "$private/first"
"$py" -EsB integration/supplement_018_goal_identity.py "$pins" "$matrix" "$private/identity"
"$py" -EsB integration/replay_evidence.py "$pins" "$matrix" "$private/goal-scope" "$private/first"
"$py" -EsB integration/replay_evidence.py "$pins" "$matrix" "$private/goal-identity" "$private/identity"
"$py" -EsB -m unittest discover -s integration -p 'test_supplement_018_goal*.py'
```

[双目标入口](../../../integration/supplement_018_goal.py)与[换号入口](../../../integration/supplement_018_goal_identity.py)核验原始夹具摘要，[工具回归](../../../integration/test_supplement_018_goal.py)核验转换后两组脚本摘要、脚本语法、组别及读写反例。固定前端提交为 `964504b387198efb5afef52341ca5fa4bc0f709d`。失败时保留首轮、未执行节点与后续复跑，不以新通过覆盖旧结果。
