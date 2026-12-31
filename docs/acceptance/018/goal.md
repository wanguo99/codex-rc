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

## Firefox 和 WebKit

Firefox 159.0、WebKit 27.2 使用相同桌面、触摸模拟和两台合成目标。[换号复验](goal-identity-browsers/paired.jsonl)及[运行记录](goal-identity-browsers/runs.json)包含 8 条专项和 8 条独立先导。全部通过，原生计数、页面换号和重登检查与 Chromium 首轮一致。

[管理范围复验](goal-scope-browsers/paired.jsonl)及[运行记录](goal-scope-browsers/runs.json)另有 24 条专项和 8 条先导，全部通过。三内核合计 48 场专项，C、D 各 24 场。合计 24 条先导不增加专项或功能覆盖数。12 场真实撤权原目录均返回 404，24 场在浏览器内撤下并恢复 H045 的管理标志，12 场换号由合成原生端发送事件。全部专项无业务写入。

[请求核验器](../../../integration/supplement_018_goal_traffic.py)将每份原始轨迹同[48 条交互记录](goal-traffic.jsonl)按尝试号、组、场景、内核和视口逐项核对。按请求编号关联响应，H020 60 次、H021 12 次、H075 12 次、H108 144 次、H088 300 次，顺序和回执均符合输入。H075 的 202 后另验页面、账号、新代次和原生读取。H045、H067、H086 按场记录未观察到中断的 200 响应头数量。H074、H103 及其他未经允许的写入均为零。

`complete` 只标记上述主操作轨迹。另在 `incomplete` 按编号、接口、响应头状态和终态保留 20 次背景读取，状态 0 表示未观察到响应头。D 的 6 次 H080 无头中断，Chromium 的 D 详情两次 H070 收到 200 头后中断。另有 7 次 H052、5 次 H070 到观察结束仍未回执。这些读取不算通过。

### INT-080 · 换号后重接的历史目录读取

比较三内核双视口 12 条换号输入，取浏览器收到 H075 重接回执 202 之后、用户再次发起 H108 正文读取之前的窗口。C 六场均有三条 H080 返回 200。D 六场均有四条 H080，三条返回 200，一条未收到响应头便中断。D 的中断都发生在 H073 读取新偏好之后，仍有一条后续 H080 完成。随后 H108 和 H088 读取新账号所属正文与方案，无跨账号旧稿或额外业务写入。

固定的新版前端提交 `964504b3` 在 `rust-frontend/src/workspace/SessionWorkspace.vue` 第 780–786 行按账号变化调用 `recheckAccount`。同版本 `features/catalog/useCatalogCoordinator.ts` 第 364–371 行要求在新绑定下补读受影响目标。账号更替清退旧目录时，`features/catalog/sessionCatalogStore.ts` 第 155–157 行的取消入口可经协调器第 97–101、127–132 行中止旧读取。原始轨迹只有请求号，无法凭时间或同一路径判断两条并发请求各自所属目标。

在 [D 的 Chromium 桌面独立诊断](goal-cancel/paired.jsonl)中，[观察器](../../../integration/supplement_018_goal_cancel.py)保留原页面和原生断言，监听请求信号与浏览器中断。两条诊断均通过，另有一条先导。[执行摘要](goal-cancel/runs.json)与首轮分开。

- 换号场景的第一台目标共 5 次 H080，其中 1 次触发 AbortError，浏览器记录 1 次 `net::ERR_ABORTED` 且未收到响应头。取消时已有 1 次重接和 4 次详情读取。第二台共 6 次 H080，无中断。结合账号变化路径，INT-080 记录为新版前端主动中止和重新读取的差异，符合新账号隔离目的。未发现需要修复的功能失败。其他内核仅有请求、响应和失败事件，未直接采到取消信号。
- 受控撤下管理标志的详情场景，第一台 6 次 H070 有 1 次 AbortError 和 1 次浏览器中断，已收到 200 响应头，发生在原目标方案和目标详情读完、另一目标尚未打开时。第二台 5 次 H070，无中断。这次观察不证明中断请求的正文已被读取。
- `reconnect.reads` 的记录值依次为距 H075 回执的毫秒数、请求编号、接口、事件、响应码。无响应的事件以 0 标记。`INT.observe` 按目标和接口记录信号数、网络请求数、AbortError 次数、浏览器中断数、其他错误数、唯一中断的响应头状态、未结束请求数。`INT.phase` 记录原因类别、发起时的重接和详情读取次数、取消时的同一组数值。类别 1 为 AbortError，2 为其他原因。

## 复验

令 `py` 指向隔离的 018 Python 解释器，`matrix` 指向已核验的 018 完整矩阵，`private` 为独立私有根。各命令串行，保留每次运行产物。正式证据由 `replay_evidence.py` 复核原始报告、轨迹、摘要及执行日志后导出，仓库只留去敏结果。

```bash
pins=integration/batches/018.json
"$py" -EsB integration/supplement_018_goal.py "$pins" "$matrix" "$private/first"
"$py" -EsB integration/supplement_018_goal_identity.py "$pins" "$matrix" "$private/identity"
"$py" -EsB integration/replay_evidence.py "$pins" "$matrix" "$private/goal-scope" "$private/first"
"$py" -EsB integration/replay_evidence.py "$pins" "$matrix" "$private/goal-identity" "$private/identity"
"$py" -EsB integration/supplement_018_goal_identity.py "$pins" "$matrix" "$private/identity-browsers" --engines firefox webkit
"$py" -EsB integration/supplement_018_goal.py "$pins" "$matrix" "$private/scope-browsers" --engines firefox webkit
"$py" -EsB integration/replay_evidence.py "$pins" "$matrix" "$private/goal-identity-browsers" "$private/identity-browsers"
"$py" -EsB integration/replay_evidence.py "$pins" "$matrix" "$private/goal-scope-browsers" "$private/scope-browsers"
"$py" -EsB integration/supplement_018_goal_traffic.py "$matrix" "$private" "$private/goal-traffic.jsonl" \
  "$private/goal-scope" "$private/goal-identity" "$private/goal-identity-browsers" "$private/goal-scope-browsers"
"$py" -EsB integration/supplement_018_goal_cancel.py "$pins" "$matrix" "$private/cancel"
"$py" -EsB integration/replay_evidence.py "$pins" "$matrix" "$private/goal-cancel" "$private/cancel"
"$py" -EsB -m unittest discover -s integration -p 'test_supplement_018_goal*.py'
```

[双目标入口](../../../integration/supplement_018_goal.py)与[换号入口](../../../integration/supplement_018_goal_identity.py)核验原始夹具摘要，[工具回归](../../../integration/test_supplement_018_goal.py)核验转换后两组脚本摘要、脚本语法、组别及读写反例。固定前端提交为 `964504b387198efb5afef52341ca5fa4bc0f709d`。失败时保留首轮、未执行节点与后续复跑，不以新通过覆盖旧结果。
