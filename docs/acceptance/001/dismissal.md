# INT-047 · 已关闭的问题同号修订后，另一台设备未自动显示新题

001 · P1 · 待修复验证 · [F15-058](../../product-inventory/features/F15.md#f15-058) · [W18-490](../../product-inventory/interactions/W18-05.md#w18-490) · [H070](../../product-inventory/reports/protocols.md#h070)、[H091](../../product-inventory/reports/protocols.md#h091)、[H092](../../product-inventory/reports/protocols.md#h092)

在 **A（主线 Python 与原版 Web）**，两台设备都已在完整待办索引中重新看到同一题号。未主动关闭的设备在原有 14 秒等待内没有取得新题详情，页面缺少卡片和关闭按钮。主动关闭的设备正常显示新题。C 用同一份原版 Web 搭配 Rust 服务，两端都恢复。建议主线前端优先复核隐藏状态，同时保留 Python 服务的事件顺序作为复现条件。

## 首报与同编号场景

| 固定 001，按浏览器与视口计通过次数 | A | B | C | D | 失败前最后一项 |
| --- | ---: | ---: | ---: | ---: | --- |
| 本项 `pending-dismissal` | 0/6 | 6/6 | 6/6 | 6/6 | `FE7-dismissal-return` |
| [INT-002](../../issues/README.md) 的 `coalesced` | 0/6 | 6/6 | 0/6 | 6/6 | `FE7-coalesced-index` |

- 本项[桌面 Chromium](extended.jsonl)、[触摸 Chromium](extended-touch.jsonl)、[Firefox 和 WebKit 双视口](extended-other.jsonl)中，A 均停在 W18-490。旧版本关闭先被拒绝，按新版本再次显式关闭成功，两端都读完空索引后，合成服务才发送同题号的新修订。[既有逐条件记录](goal-clauses.jsonl)中 A 桌面在 `rows` 短路。
- INT-002 的[桌面 Chromium](core.jsonl)、[触摸 Chromium](mobile.jsonl)、[Firefox 和 WebKit 双视口](other.jsonl)来自另一条流程。它延迟空索引的交付，等同号修订到达才释放。两者共用 W18-490，复现条件和 C 的结果不同。本次没有重跑 INT-002。

## 独立诊断

在新隔离目录按原 [FE11 入口](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/fe11_pending_pair.mjs#L35-L48)串行重放 A、C 各一次。每次一个 Chromium 158.0.8127.18 进程，同一浏览器中的两个独立 1360 × 840 桌面上下文。A 运行主线 Python 模块，C 运行对应 Rust 单文件。两组的 [221 个 Web 文件摘要相同](matrix.json)。计数从发出 `restored` 合成事件前开始，到原 [W18-490 断言](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/interaction_dismissal_pair.mjs#L190-L210)前结束。成功 GET 按[浏览器已有响应列表](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/interaction_pair.mjs#L115-L120)计数。

| [去敏回执](dismissal.json) | 新增 H070 成功响应 | 新增 H091 成功响应 | 取得同键新版本 | 新题可见 | 关闭可用 |
| --- | ---: | ---: | --- | --- | --- |
| A · 设备一，未点关闭 | 3 | 0 | 未取得 | 未显示 | 无按钮 |
| A · 设备二，发起关闭 | 3 | 5 | 是，5 次均为新题 | 是 | 是 |
| C · 设备一，未点关闭 | 1 | 1 | 是 | 是 | 是 |
| C · 设备二，发起关闭 | 1 | 1 | 是 | 是 | 是 |

1. A 的设备一保留的最后一次 H091 来自观察窗之前，范围和代次正确，待办数量 0，无需关注。它没有通过 [latest](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/interaction_pair.mjs#L145-L160) 的[原有等待](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/interaction_pair.mjs#L21-L29)，尚未执行[新题字段、可见性与按钮检查](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/interaction_dismissal_pair.mjs#L31-L55)。原断言失败后只读检查，设备一的卡片和按钮数均为 0，设备二各为 1。零次成功响应无法区分未发起、请求失败或取消。
2. 设备二和 C 的两端都取得同键、同问题标识、不同关闭版本的新内容，原可见性和可用性检查通过。A、C 此时的操作号各 2 个，两台设备的关闭写入分别为 0、2，[原写入条件](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/interaction_dismissal_pair.mjs#L21-L29)均满足。未观察到额外关闭或夹带答案。
3. A 在 8 项检查通过后退出 1。其后迟到回执、最后关闭、两端范围及原生端终检均未执行完成。C 退出 0，完成 16 项，含 [FE11.pending.native](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/fe11_pending_pair.py#L48-L70)。两组等待实际长短不同，响应次数不用于比较性能。失败后附带的正文匹配计数不参与新题判定。

## 排查与验收边界

[交互键](https://github.com/wanguo99/codex-rc/blob/315a1e8b986f4692015035fe19a591ed0c86f46a/frontend/src/domain/scope.ts#L22-L23)由目标、代次、会话和请求标识构成。原版 Web 若先读到空详情，可在[移除分组前隐藏旧键](https://github.com/wanguo99/codex-rc/blob/315a1e8b986f4692015035fe19a591ed0c86f46a/frontend/src/InteractionDock.vue#L506-L520)。[自动建窗](https://github.com/wanguo99/codex-rc/blob/315a1e8b986f4692015035fe19a591ed0c86f46a/frontend/src/InteractionDock.vue#L635-L654)要求至少一个未隐藏的键。[收到新版本后清理旧关闭状态](https://github.com/wanguo99/codex-rc/blob/315a1e8b986f4692015035fe19a591ed0c86f46a/frontend/src/workspace/sessionInteractionStore.ts#L178-L195)依赖读取到新详情。这条路径能解释为何要优先排查同键再入场。此次只观察公开响应和界面，未读取内部隐藏集合或确定服务端事件先后因果。

建议修复后重放 A 的三种内核和两种视口，并与 C 对照。两端都应自动取得新版本，旧回执不应隐藏它，只有再次主动关闭才增加写入，最终原生端检查应通过。本轮逐条件证据只覆盖 Chromium 桌面。没有向真实交互发送决定，未测手动打开后的恢复。

## 复算与重放

[诊断入口](../../../integration/dismissal_observation.py)核对来源及脚本摘要，在临时副本加入计数，保留原有断言和时限。仅在原断言失败后读取已留存响应和当前 DOM，无额外服务请求。按[隔离说明](../../../integration/README.md)使用 Linux 普通用户、Bubblewrap、私有虚拟环境和已就绪的离线浏览器。`matrix` 为 001 矩阵，`history` 含已核验的 A 历史环境，`space` 为私有目录。服务状态、SSH 和普通异步提问均使用原测试创建的本地合成数据。

```bash
umask 077
web="$history/history-A-82df2e9cf94b42e9a5402b0995879a91/frontend"
python -EsB integration/dismissal_observation.py "$matrix" "$web" "$browsers" "$space/dismissal-001"
python -EsB -m unittest discover -s integration -p test_dismissal_observation.py
```

本轮复测按 A 的实际失败返回 1，保留两组结果。每次使用全新输出子目录。[离线自检](../../../integration/test_dismissal_observation.py)独立核对首报、两条流程、临时脚本摘要和计数，不会启动浏览器。
