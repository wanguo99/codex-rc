# 001 · E04 旧版目标快照与版本恢复

[协议对照第 7 项](../../comparison/001/protocols/websocket.tsv#L8) · [F14-030](../../product-inventory/features/F14.md#f14-030) · [W22-127](../../product-inventory/interactions/W22-02.md#w22-127) · [固定矩阵](matrix.json) · [三轮记录](catalog-version.json) · [回执自检](../../../integration/test_catalog_version.py)

**A 原版 Web 与 B 新版 Web 在 Chromium 中的最终复验均为 4/4。** 两套页面都接受缺省顶层版本的合法目标映射。每个缺少偏好修订的就绪目标，在一次前台轮询中多读一次偏好。完整修订恢复后，下一轮不再补读。未见额外目录请求、重复行或业务写入。

证据键 `catalog-version.E04`。只覆盖 A、B 的真实构建页面，固定工作台夹具模拟 HTTP 和 WebSocket。两组均为部分验证，C、D 未测。没有启动产品后端或访问真实账号、SSH 环境。本记录不代表完整 E04 协议验收。

## 同一组输入在两套页面的结果

[输入构造](../../../integration/catalog_version.mjs#L10-L31)始终保留两个目标各自的 `epoch` 与非负整数 `revision`。首帧使用下列四种形式，后续都在原连接收到版本 2 的完整映射。每次仅修改东侧会话的置顶状态，西侧存在同编号会话，用来检查不同目标的会话是否混淆。

| 首帧 | 缺省项 | 首个轮询补读偏好，东／西 | 收到完整映射时再读，东／西 | 下个轮询，东／西 | 选中后订阅带恢复标志 |
| --- | --- | --- | --- | --- | --- |
| `legacy` | 顶层版本、恢复能力、两侧目录与偏好修订 | 1／1 | 1／0 | 0／0 | 否 |
| `mixed` | 东侧偏好修订、西侧目录修订 | 1／0 | 1／0 | 0／0 | 是 |
| `unversioned` | 顶层版本及恢复能力 | 0／0 | 1／0 | 0／0 | 否 |
| `current` | 无 | 0／0 | 1／0 | 0／0 | 是 |

- [列表及目标归属](../../../integration/catalog_version.mjs#L80-L99)在每个阶段均保持东侧两行、西侧一行。逐行核对目标、代次、会话编号和可见标题，首帧与完整映射各刷新一次标题。只有东侧偏好修订缺省的两种输入会在首个轮询显示新增置顶。其余两种等到完整映射才显示。西侧始终未被置顶。随后仅增加东侧偏好修订，两套页面都只读一次东侧偏好并取消置顶。
- [请求计数](../../../integration/catalog_version.py#L26-L54)从模拟登录和初始加载结束后开始，到最后一次偏好变化显示为止。五个观察段内，每段每个目标的 `active-threads` 和 `threads` 各读取一次。与完整对照相比，目标列表、待处理项和其余 GET 的分段计数均无增量。每个页面合计 GET 分别为 61、60、59、59 次，差值全来自表中首个轮询的偏好补读。四种输入的非 GET 均为零。最后单独选中东侧会话，未产生写入，选中后的读取未计入上表。
- [订阅能力](../../../integration/catalog_version.mjs#L141-L152)依同一连接的首个有效版本映射确认。无版本且未宣告能力的首帧，收到后续完整映射仍使用普通订阅。首帧宣告版本 2 和恢复能力时，选中后发送 `transcriptRecoveryV1`。符合[原版处理](https://github.com/wanguo99/codex-rc/blob/315a1e8b986f4692015035fe19a591ed0c86f46a/frontend/src/adapters/events.ts#L183-L190)与[新版处理](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/rust-frontend/src/adapters/events/transcript.ts#L51-L64)。只核对 [F14-025](../../product-inventory/features/F14.md#f14-025) 的这个订阅分支，未检验恢复数据流或跨连接重协商。

## 首轮与两次复验

1. [首轮](catalog-version.json#L3)。八个样本均通过首帧和第一次轮询。完整映射到达后，驱动只让页面时钟前进 1 秒就等待新标题，时钟暂停期间八项均未等到。保留原始退出码 1、脚本第 85 行和前两段计数。两个目标的代次未变，[原版](https://github.com/wanguo99/codex-rc/blob/315a1e8b986f4692015035fe19a591ed0c86f46a/frontend/src/workspace/SessionWorkspace.vue#L2431-L2444)与[新版](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/rust-frontend/src/application/runtime/useWorkspaceRuntime.ts#L41-L47)都会执行至少 6 秒的实时目录刷新间隔。
2. [时序复验](catalog-version.json#L129)。保留 1 秒处的观察，确认旧标题仍可见且目录请求尚未发出，再[推进 4 秒越过上次刷新起算的间隔](../../../integration/catalog_version.mjs#L101-L121)。八项均显示新标题并完成浏览器断言。汇总工具原先认为东侧已经补读过便不会再读，因此仍将四个 `legacy`、`mixed` 样本记为失败。实际八项在完整映射时都读东侧一次。
3. [最终复验](catalog-version.json#L287)。[原版偏好存储](https://github.com/wanguo99/codex-rc/blob/315a1e8b986f4692015035fe19a591ed0c86f46a/frontend/src/workspace/preferencesStore.ts#L57-L86)和[新版偏好存储](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/rust-frontend/src/features/catalog/preferencesStore.ts#L68-L102)缓存请求发出时已知的事件修订。未声明时回退读取使用 0，HTTP 返回的账号修订不能代替事件标记。完整映射首次给出东侧标记 1，需再读一次。按此规则逐段核对全部请求计数，保留上轮浏览器脚本不变，八项均通过，逐段观测与时序复验一致。

## 已有证据与重放范围

[F14-030](../../product-inventory/features/F14.md#f14-030) 的 V4680 会[发送旧格式](https://github.com/wanguo99/codex-rc/blob/315a1e8b986f4692015035fe19a591ed0c86f46a/frontend/tests/auth-schedule-baseline.mjs#L75-L90)，V5777 属于另一条异常路径。[旧调度专项](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/docs/web-feature-inventory/tests/sync-workspace.test.mjs#L185-L205)已有按目标补读的断言。本次补充同一连接内恢复完整映射前后的显示和请求对照。只测试正常的兼容输入、前台页面和一轮恢复后的定时检查。没有重放损坏消息，也没有测量真实网络耗时或长期轮询。

按[隔离说明](../../../integration/README.md)准备 001 矩阵、对应的 A/B 历史测试依赖及本机 Chromium 缓存。`history` 指含两个 `history-组别-批次` 目录的父目录。使用仓库、矩阵、依赖和浏览器目录之外的新私有位置。

```bash
umask 077
python -EsB integration/catalog_version.py "$matrix" "$history" "$browsers" "$space/catalog-version"
python -EsB -m unittest discover -s integration -p test_catalog_version.py
```

[驱动](../../../integration/catalog_version.py#L89-L214)只读挂载 001 对应 Web 资源、Playwright 1.65.0 和浏览器，每个样本独立回环网络空间。每轮 `report.json` 均按原字段顺序、缩进两格和末尾换行计算 SHA-256。公开回执保留三轮原判定、阶段、计数和摘要，不含原始请求、正文、日志及账号资料。
