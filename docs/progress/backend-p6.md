# Rust 后端 P6 总验收与最终交接

2026-12-29，`feature/rust-rc-backend`。第 75～84 阶段涵盖服务运维、隔离安装、备份恢复、迁移、升级与回退。本文按验证对象分列结果。第 70～74 阶段的个人偏好和协同验收见 [P5 报告](backend-p5.md)。[最初盘点](#initial-review)的失败保留在文末。

## 核销范围

本轮实际复核 **942/942**，其中 **937 已实现、5 部分实现、0 未实现、0 占位实现**。P5 已实现 150/150，P6 已实现 122/122。P6 接手时有 20 项部分实现、18 项占位、84 项未实现。全队列原先 343 项未实现、374 项部分实现、223 项占位，以及两项新增偏好。通过全量审计的队列内增量共 1,075 条，引用 2,913 处源码位置。全清单 1,442 项中，1,048 项已实现、371 项前端直接复用、18 项不适用、5 项部分实现。

**结论**　Linux x64 同候选的 235 组回归中，234 组首次通过，1 组复测通过。双端 114 个 HTTP 操作均有成功模型。整体质量门禁因两份独立依赖审计回执缺失而退出 2。实机缺证、人工许可核对、旧脚本差异及暂缓测试见下文。本次只做隔离开发验收，未部署，未创建正式发行版。

[逐项记录](backend.jsonl)按 F 编号保存原结论和每次增量的实现提交、当时的行号、关联场景、验证方法及剩余限制。[阶段记录](backend.md)列出命令及先前失败。[交接](backend-handoff.md#数量与证据)列出各阶段数量。队列取自 `96bfb982` 的 940 项，追加 F21-140 和 F21-141，不重排原始序号。接手时远端 `7f405113` 已有 70～84 阶段文字和部分代码，实际台账仅复核 788 项、776 项已实现。后续沿用有效结果，补齐 154 项的逐项复核，并处理旧批次中的部分实现。

| 阶段与明细 | 项数 | 主要实现与验证 |
| --- | ---: | --- |
| [75 · P6-01](backend.md#p6-01) | 15 | `2dd156b8`、`b47182a6`。管理员更新查询、安装请求、显式策略、诊断和就绪探针。 |
| [76 · P6-02](backend.md#p6-02) | 13 | `065b7eed`、`796a04b1`、`9146340b`。快照、密钥、单文件凭据、关停和协议检查。 |
| [77 · P6-03](backend.md#p6-03) | 38 | `846aeb10`、`6b7462a5`。更新授权、发布来源与通道选择、告警、准备及备份。 |
| [78 · P6-04](backend.md#p6-04) | 16 | `510d25b8`。恢复暂存、自动更新、下载、发布互斥与故障拦截。 |
| [79 · P6-05](backend.md#p6-05) | 14 | `045bbc01`。显式离线导入、旧库检查、身份和凭据处理。 |
| [80 · P6-06](backend.md#p6-06) | 14 | `c68a4d41`。双库授权差异预览、事务应用、发布验证、回退材料。 |
| [81 · P6-07](backend.md#p6-07) | 6 | `61f67aaa`。零差异预检、升级目录放行、故障回退与人工恢复。 |
| [82 · P6-08](backend.md#p6-08) | 4 | `5a624319`。双容器移交、离线准备报告和五种源库版本。 |
| [83 · P6-09](backend.md#p6-09) | 1 | `9dd9113e`。两个完整标签引用选择同一个经固定的 0.0.5-rc.1。 |
| [84 · P6-10](backend.md#p6-10) | 1 | `73ec75f6`。F24-161 前版首页双读、签名更新及回退。另补历史资源、许可和提示词证据。 |

应用代码为 `73ec75f62038539a9afc2e3a19261eace15e7481`，补测脚本为 `2453054dde42ea0749b603bed69be91cd1d13ad4` 和 `6e4e4fa4853868581fbb538a08a8fd90bfaedb0a`。运行版本为 Rust 0.0.4、原版 Web 0.0.5、中央库 25、Rust 个人库 8。与 `ee625a36` 比较，`frontend/`、`backend/`、`tests/`、生成类型及两个 v2 契约均未改。统一清单仍与 `96bfb982` 一致。Rust 直接服务工作台和已授权的 SSH 目标，Python 仅作为隔离测试参考及合成旧副本的生成方。

## 程序、来源和摘要

同候选矩阵只使用下表第一行的程序。更新演练、保留资源、带标签引用的比较和跨平台构建各有独立输出，不能相互替代。

| 用途 | 程序 SHA-256 | 内嵌文件 | 组件 |
| --- | --- | ---: | ---: |
| Linux x64 普通单文件 | `74829cb31f9a8d85f8e2bc6d37d86d540aeedf976afbd405a12bdd26b0795731` | 218 | 348 |
| 两个完整 Web 标签引用的私有包 | `789e5c29d0c387d7fa8b7c2e91488f9ed95cb52984ffa2b091c500fefed26d97` | 348 | 389 |
| 已标记前版 `9dd9113e` | `63e095ecdeb01e81842151ec7f23d46a103580b51d0d6c79930c512fae949f42` | 348 | 389 |
| 连续更新包内程序 | `8630105746c05ae0cdfb3a14b289e3625ac77b385dee693d03b39fae5b453df3` | 348 | 430 |

普通候选的资源树摘要为 `400ea4c51a7938c5df2b826c47a66d87de6152a938a72373c309ba295374a004`，构建记录摘要为 `c2b9b97184befee8005819396100f2eaa5788d65ab411462ab5d62361fc6858d`。校验和覆盖程序、包信息、构建记录、组件及许可报告五份文件。断网构建镜像为 `sha256:9972c2f76f80ba852e2500af519e2095a92c3c384acb5606a237b852cc31fff4`。

两个完整引用 `refs/tags/v0.0.5`、`refs/tags/v0.0.5-rc.2` 均选择 `91a7096a5f8d24a3277621ad53b84c1f2bfaa533`。独立构建后各有 45 项历史独用、47 项共享。仅去掉 `webBaseline.ref` 后两份构建记录相同。因保留各自原始引用，归档分别为 `b362b7c0d92a023fa1c63e1b320d8c90e5ad6be21e649654e8b22b7db919ed68` 与 `bf22e579a45879b053142a2f96d5fb7ecdd314894e2a9151656ac9e5244d4dfb`。没有检出或创建标签。

### F24-161 前版首页

1. 对旧程序的回环 HTTPS 用受信测试证书独立请求两次 `/`。先比对全部字节，直匹配净首页时无需读取旧包 CLI。普通候选匹配净首页 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79`。
2. 内容稳定但摘要不同时，对照可信程序、`--package-info` 和完整的 40 位前驱提交。旧版 Rust 原始包信息没有单独的 `currentIndexSha256` 时，以实际旧程序导出的逐文件清单复核整个内嵌树，再取首页摘要。在内存中只移除 `head` 末尾的唯一精确标记，余下字节必须还原上述净首页。
3. 前版首页双读均为 `d05c279b8f771a49d75d6d48e970e55af90eb4b6fe21ab10022fe617cb96df0a`，更新版均为 `28d86bc1ead340eac2198c885a0e909ee19e3ef87bfa661da095010483c999ce`。两份受检程序的测试前后摘要未变。每版分别验证 4 种探针错配和 6 种内存负例。响应漂移、错误证书、字段替换、错位、重复标记与额外字节另经 HTTP、HTTPS 夹具或纯函数检查。程序摘要错配在发请求前就拒绝。
4. 升级与回退重新请求旧程序的首页。前版构建记录的独立可信摘要为 `2c33b608767e8de8199a577305342225bc5dab6d0f449fe072df4ba54ab7e177`，签名归档摘要为 `bc02011640d5493224eb0b1f416341b6e2419a2c5c827bfedb48c32bc856a7c4`。用隔离 Ed25519 密钥验签。全新安装和从旧版切换均得到 `86301057…`，回退后为 `63e095ec…`。旧程序的版本相同，程序提交和字节摘要分别核对。

### 旧页面与许可

实测 rc.1 旧页面先接 `9dd9113e`，再接更新程序。浏览器经 HTTPS 与 WSS 重接并冷加载历史 JS、CSS，保存两次后修订为 2。连续更新包保留 45 项历史独用和 95 项共享资源。按实际不可变文件去重，纯后端更新不占一代，恢复旧代先去重再保留最近三代历史。同名异字节、超限、来源错序和被替换的报告均拒绝。三代淘汰由合成多代输入验证。

普通、标签引用及连续更新包各有 253 份去重许可文本，无缺失。历史代即便全部资源共享，也按来源和锁文件核对，淘汰的来源同步移除。历史来源使用绑定的记录，未逐代重新构建。**每包均有 5 处标准文本替代需人工核对。**

## 同候选回归

- `dev`、`build` 和 `test` 的格式、全目标严格 Clippy、Rust 单测通过。常规测试 **496 通过、0 失败、4 默认忽略**。另外用专门驱动运行签名与下载互通 16 项、服务日志 5 项和 Python 个人库转换，签名链 8 项也通过。候选构建及验收工具 336 项、台账和差异工具 23 项通过，补测后另验汇总器及相邻工具。各组有重叠，不相加。
- `container-build-rust.sh test` 的 34 个离线步骤全部返回 0，`quality.json` 中 `offline=passed`、`failed=[]`、`blocked=[]`。没有独立可信的 Python 和 npm 生产依赖审计回执，二者均为 `incomplete`。**整体退出 2，质量门禁未放行。**
- 冻结版 Python 在隔离容器内跑 1,007 项，跳过 10 项。另用带 tmux 的独立命名空间执行全套，998 通过，跳过 7 个 NTFS 和 2 个 Winsock 用例。另测 tmux 4/4。中央库 schema、OpenAPI 和事件生成、兼容检查及前端类型再生成均在临时副本完成。
- 冻结版 Web 类型、格式、构建、预算、预压缩、时间线与交互性能通过。静态文件 3,321,716 / 3,400,000 字节。领域 57、列表 69、资源 8、夹具 3、运维 58、工作台 397、登录共享、无障碍、完整 Chromium 浏览器组及浏览器回执 6 项通过。三项身份检查包括静态 17 处 19 次引用、协调器 8 项和带延迟及慢目标的基准。
- 官方 CLI 0.180.0 和离线模型只在一次性断网容器运行。通过 SSH StreamLocal 及官方代理，分别用容器内固定控制 Socket 和隔离回环 WebSocket 验证，每组 19 类 v2 操作。原客户端创建线程后，Rust 接入同一运行中线程，重放问题、审批，分别确认解决和取消，断开后原客户端仍能读取。新一轮和运行中追加各一次，历史仅在明确恢复时加载。只读探针另验 11 类操作，未创建线程或轮次。
- 运行主体均为普通用户。主机临时目录位于 `/builder/RAN`，只在断网容器内将 CLI 固定 Socket 路径映射到该私有目录。两端分别使用合成用户、设备、SSH 目标、证书、数据库和端口。未访问运行中的预览、真实账号、Codex 会话或推送设备，未重启共享 Daemon。

### 接口、设备和通信

主矩阵并行运行 7 组独立采集任务，**235 组首次 234 组通过**，`catalog_browser` 退出 1。只对该组用原脚本和原程序单独复测，78.1 秒通过。首次汇总为 `failed`，退出 1。带首次日志及复测日志的严格汇总为 `passed_after_rerun`，退出 3。无遗留失败组，无缺失或重复采集。`6e4e4fa4` 的额外复核单独记录。单文件为 30,808,952 字节，Linux x64 通过 312 次资源检查、HTTPS/WSS、SQLite 重开、SSH 和 Chromium 离线入口检查。

| 阶段 | F 项 | 交互映射 | 页面映射 | 双端成功模型 / HTTP 操作 |
| --- | ---: | ---: | ---: | ---: |
| P0 | 154 | 402 | 2 | 45 / 45 |
| P1 | 136 | 173 | 0 | 25 / 25 |
| P2 | 110 | 262 | 0 | 16 / 16 |
| P3 | 123 | 799 | 0 | 26 / 26 |
| P4 | 147 | 894 | 0 | 24 / 24 |
| P5 | 150 | 1062 | 0 | 14 / 14 |
| P6 | 122 | 120 | 1 | 8 / 8 |

每阶段都用相同的 235 份有效采集单独运行 `rust_matrix.py report`，交互与页面列是静态关联数。各阶段含重复操作，去重后共 112 个，加上阶段外的 H042、H043，**双方均核验 114/114**。

首轮聚合只按阶段映射可漏掉 H042、H043。现按完整的 114 个 HTTP 操作独立检查，再按阶段汇总。两个程序都须实际返回经模型校验的成功样本。每个状态集合另列观察到的拒绝与故障，不代表每种响应或 WSS 路径行为都相同。

冻结契约有 94 个路径、114 个 HTTP 操作。匿名逐路请求时 Python 为 200 × 4、401 × 54、422 × 56，Rust 为 200 × 4、401 × 101、422 × 9。观察到先做参数验证的路径分别有 55 和 8 个。双方都没有未注册路径、占位标记或未声明的匿名成功。Rust 自有的 macOS SSH 扩展另计。

<details>
<summary>展开查看 114 项 HTTP 状态码和差异来源</summary>

按单侧明确归属的样本分别去重，混合采集不推定为任何一侧。48 组状态集合不相同，其中 37 组的单侧特有状态只见于 `v2_contract`。其余 11 组还涉及专项请求。末列列出单侧特有状态的来源，横线表示集合相同。相同状态码仍可能有载荷差异。

| 操作 | 方法与路径 | Python | Rust | 单侧特有状态的采集组 |
| --- | --- | --- | --- | --- |
| H001 | `GET /api/v2/admin/account-tickets` | 200、401、403 | 200、401、403 | — |
| H002 | `POST /api/v2/admin/account-tickets` | 201、409、422 | 201、401、409、422 | `v2_contract` |
| H003 | `DELETE /api/v2/admin/account-tickets/{ticket_id}` | 200、401、404 | 200、401、404 | — |
| H004 | `GET /api/v2/admin/open-invitations` | 200、401、403 | 200、401、403 | — |
| H005 | `POST /api/v2/admin/open-invitations` | 201、401、409、422 | 201、401、409、422 | — |
| H006 | `GET /api/v2/admin/updates` | 200、401、403 | 200、401、403 | — |
| H007 | `POST /api/v2/admin/updates` | 202、409、422 | 202、401、409、422 | `v2_contract` |
| H008 | `GET /api/v2/admin/users` | 200、401、403 | 200、401、403 | — |
| H009 | `POST /api/v2/admin/users` | 201、403、409、422、503 | 201、401、403、409、422、503 | `v2_contract` |
| H010 | `POST /api/v2/admin/users/generated` | 201、409、422 | 201、401、409、422 | `v2_contract` |
| H011 | `PATCH /api/v2/admin/users/{user_id}` | 200、409、422、503 | 200、401、409、503 | `v2_contract` |
| H012 | `POST /api/v2/admin/users/{user_id}/offboard` | 200、401、403、409、503 | 200、401、403、409、503 | — |
| H013 | `PATCH /api/v2/admin/users/{user_id}/role` | 200、403、404、409、422 | 200、401、403、404、409、422 | `v2_contract` |
| H014 | `POST /api/v2/admin/users/{user_id}/temporary-password` | 200、404、409、422 | 200、401、404、409、422 | `v2_contract` |
| H015 | `GET /api/v2/appearance` | 200、401、503 | 200、401、503 | — |
| H016 | `PUT /api/v2/appearance` | 200、403、409、422、503 | 200、401、403、409、422、503 | `v2_contract` |
| H017 | `GET /api/v2/approved-bindings` | 200、401 | 200、401 | — |
| H018 | `POST /api/v2/auth/account-tickets/consume` | 200、403、409、422、503 | 200、403、409、422、503 | — |
| H019 | `POST /api/v2/auth/confirm` | 200、422 | 200、401 | `v2_contract` |
| H020 | `POST /api/v2/auth/login` | 200、401、422 | 200、401、422 | — |
| H021 | `POST /api/v2/auth/logout` | 200、422 | 200、422 | — |
| H022 | `POST /api/v2/auth/password` | 200、422 | 200、401 | `v2_contract` |
| H023 | `POST /api/v2/auth/recover` | 200、403、422、429、503 | 200、403、422、429、503 | — |
| H024 | `GET /api/v2/auth/recovery-settings` | 200、401 | 200、401 | — |
| H025 | `POST /api/v2/auth/recovery-settings` | 200、422、503 | 200、401、422、503 | `v2_contract` |
| H026 | `POST /api/v2/auth/register` | 201、403、404、409、422、429、503 | 201、403、404、409、422、429、503 | — |
| H027 | `GET /api/v2/auth/session` | 200、401 | 200、401 | — |
| H028 | `GET /api/v2/deployment` | 200 | 200 | — |
| H029 | `GET /api/v2/diagnostics` | 200、401、403 | 200、401、403 | — |
| H030 | `POST /api/v2/enroll-ssh` | 201、401、403、409、422、429、503 | 201、401、403、409、422、429、503 | — |
| H031 | `POST /api/v2/enroll-windows-ssh` | 201、403、422 | 201、401、403、422 | `v2_contract` |
| H032 | `GET /api/v2/enrollment-policy` | 200、401 | 200、401 | — |
| H033 | `GET /api/v2/environment-requests` | 200、401 | 200、401 | — |
| H034 | `POST /api/v2/environment-requests` | 200、409、422 | 200、401、409、422、503 | `target_requests`、`v2_contract` |
| H035 | `DELETE /api/v2/environment-requests/{request_id}` | 200、401、404 | 200、401、404、503 | `target_requests` |
| H036 | `GET /api/v2/health/live` | 200 | 200 | — |
| H037 | `GET /api/v2/health/ready` | 200、503 | 200、503 | — |
| H038 | `GET /api/v2/notifications` | 200、401 | 200、401 | — |
| H039 | `PUT /api/v2/notifications` | 200、403、409、422 | 200、401、403、409、422 | `v2_contract` |
| H040 | `GET /api/v2/notifications/open/{ticket}` | 200、401、404 | 200、401、404 | — |
| H041 | `POST /api/v2/notifications/test` | 200、401 | 200、401 | — |
| H042 | `GET /api/v2/prompts` | 200、401 | 200、401 | — |
| H043 | `PUT /api/v2/prompts` | 200、401、409、422 | 200、401、409、422 | — |
| H044 | `POST /api/v2/ssh-host-check` | 200、403、422、502 | 200、401、403 | `target_sources`、`v2_contract` |
| H045 | `GET /api/v2/targets` | 200、401、403 | 200、401、403 | — |
| H046 | `POST /api/v2/targets` | 200、401、404、409、422 | 200、401、404、409、422、503 | `target_claim` |
| H047 | `DELETE /api/v2/targets/{target_id}` | 200、401、404、503 | 200、401、404、503 | — |
| H048 | `GET /api/v2/targets/{target_id}` | 200、401、404 | 200、401、404 | — |
| H049 | `PATCH /api/v2/targets/{target_id}` | 200、404、409、422 | 200、401、404、409、422、503 | `target_admission`、`v2_contract` |
| H050 | `GET /api/v2/targets/{target_id}/account` | 200、401、404 | 200、401、404 | — |
| H051 | `GET /api/v2/targets/{target_id}/account/usage` | 200、401、404、503 | 200、401、404、503 | — |
| H052 | `GET /api/v2/targets/{target_id}/active-threads` | 200、401、409 | 200、401、409 | — |
| H053 | `POST /api/v2/targets/{target_id}/batch` | 200、409、422、503 | 200、401、404、409、422、503 | `preflight`、`v2_contract` |
| H054 | `GET /api/v2/targets/{target_id}/batches/{batch_id}` | 200、401、404 | 200、401、404 | — |
| H055 | `POST /api/v2/targets/{target_id}/connect` | 202、404、409、422、429、503 | 202、401、404、409、422、429、503 | `v2_contract` |
| H056 | `GET /api/v2/targets/{target_id}/credentials` | 200、401、404 | 200、401、404 | — |
| H057 | `POST /api/v2/targets/{target_id}/credentials` | 201、401、404、409、422、503 | 201、401、404、409、422、503 | — |
| H058 | `DELETE /api/v2/targets/{target_id}/credentials/candidates/{candidate_id}` | 200、401、404、409 | 200、401、404、409、503 | `rotation` |
| H059 | `POST /api/v2/targets/{target_id}/credentials/rotate` | 200、404、409、422、503 | 200、401、404、409、422、503 | `v2_contract` |
| H060 | `GET /api/v2/targets/{target_id}/directories` | 200、401、409 | 200、401、409 | — |
| H061 | `POST /api/v2/targets/{target_id}/directories` | 201、409、422 | 201、401、409、422 | `v2_contract` |
| H062 | `POST /api/v2/targets/{target_id}/directory-tree` | 200、409、422 | 200、401、409、422 | `v2_contract` |
| H063 | `POST /api/v2/targets/{target_id}/disconnect` | 200、401、404、409 | 200、401、404、409 | — |
| H064 | `GET /api/v2/targets/{target_id}/limits` | 200、401、404 | 200、401、404 | — |
| H065 | `GET /api/v2/targets/{target_id}/models` | 200、404、409、422 | 200、401、404、409 | `v2_contract` |
| H066 | `GET /api/v2/targets/{target_id}/operation-history` | 200、401、404、409、422 | 200、401、404、409、422 | — |
| H067 | `GET /api/v2/targets/{target_id}/operations` | 200、401、404、422 | 200、401、404、422 | — |
| H068 | `GET /api/v2/targets/{target_id}/operations/{operation_id}` | 200、401、404、503 | 200、401、404、503 | — |
| H069 | `POST /api/v2/targets/{target_id}/operations/{operation_id}/review` | 200、401、404、409 | 200、401、404、409 | — |
| H070 | `GET /api/v2/targets/{target_id}/pending` | 200、401、404 | 200、401、404 | — |
| H071 | `GET /api/v2/targets/{target_id}/plan-tool` | 200、404、409、422、503 | 200、401、404、409、422、503 | `v2_contract` |
| H072 | `PATCH /api/v2/targets/{target_id}/plan-tool` | 200、404、409、422 | 200、401、404、409、422 | `v2_contract` |
| H073 | `GET /api/v2/targets/{target_id}/preferences` | 200、401、404、409 | 200、401、404、409 | — |
| H074 | `PATCH /api/v2/targets/{target_id}/preferences` | 200、403、409、422、503 | 200、401、403、409、422、503 | `v2_contract` |
| H075 | `POST /api/v2/targets/{target_id}/reconnect` | 202、404、409、422、503 | 202、401、404、409、503 | `v2_contract` |
| H076 | `POST /api/v2/targets/{target_id}/recovery` | 200、404、409、422 | 200、401、404、409、422、503 | `extended_recovery`、`v2_contract` |
| H077 | `DELETE /api/v2/targets/{target_id}/saved-password` | 200、401、404、409、422 | 200、401、404、409、422、503 | `saved` |
| H078 | `POST /api/v2/targets/{target_id}/scan` | 200、401、409、503 | 200、401、409、503 | — |
| H079 | `GET /api/v2/targets/{target_id}/status` | 200、401、404 | 200、401、404 | — |
| H080 | `GET /api/v2/targets/{target_id}/threads` | 200、401、403、404、409、422、503 | 200、401、404、409、422、503 | `dedicated`、`rotation` |
| H081 | `POST /api/v2/targets/{target_id}/threads` | 200、401、403、404、409、422 | 200、401、403、404、409、422 | — |
| H082 | `DELETE /api/v2/targets/{target_id}/threads/{thread_id}` | 200、422 | 200、401、422 | `v2_contract` |
| H083 | `POST /api/v2/targets/{target_id}/threads/{thread_id}/archive` | 200、409、422 | 200、401、409、422 | `v2_contract` |
| H084 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/children/{child_id}/transcript` | 200、404、409、422、503 | 200、401、404、409、422、503 | `v2_contract` |
| H085 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/collaboration` | 200、404、409、422 | 200、401、404、409 | `v2_contract` |
| H086 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/control` | 200、401、404 | 200、401、404 | — |
| H087 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/delete-diagnostics` | 200、422 | 200、401 | `v2_contract` |
| H088 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/details` | 200、401、404、409、422 | 200、401、404、409、422 | — |
| H089 | `PATCH /api/v2/targets/{target_id}/threads/{thread_id}/goal` | 200、401、403、404、409、422 | 200、401、403、404、409、422 | — |
| H090 | `POST /api/v2/targets/{target_id}/threads/{thread_id}/history-search` | 200、404、409、422 | 200、401、404、409、422 | `v2_contract` |
| H091 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/interactions` | 200、401、404 | 200、401、503 | `pending_revisions` |
| H092 | `POST /api/v2/targets/{target_id}/threads/{thread_id}/interactions/{request_key}/responses` | 200、401、409、422 | 200、401、409、422 | — |
| H093 | `POST /api/v2/targets/{target_id}/threads/{thread_id}/interrupt` | 200、422 | 200、401、422 | `v2_contract` |
| H094 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/items/{item_id}` | 200、403、404、409、422、503 | 200、401、403、404、409、422、503 | `v2_contract` |
| H095 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/message-time` | 200、401、404 | 200、401、404 | — |
| H096 | `POST /api/v2/targets/{target_id}/threads/{thread_id}/messages` | 200、401、403、404、409、422、429、503 | 200、401、403、404、409、422、429、503 | — |
| H097 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/models` | 200、401、404、409 | 200、401、404、409 | — |
| H098 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/permission-profiles` | 200、401、404、409 | 200、401、404、409 | — |
| H099 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/plan-release` | 200、404、409、422 | 200、401、404、409、422 | `v2_contract` |
| H100 | `POST /api/v2/targets/{target_id}/threads/{thread_id}/plan-release` | 200、404、409、422 | 200、401、404、409、422 | `v2_contract` |
| H101 | `POST /api/v2/targets/{target_id}/threads/{thread_id}/project-files` | 201、400、401、403、409、413、422、429、503 | 201、400、401、403、409、413、422、429、503 | — |
| H102 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/reading` | 200、404、409、422 | 200、401、404、409 | `v2_contract` |
| H103 | `PATCH /api/v2/targets/{target_id}/threads/{thread_id}/reading` | 200、409、422 | 200、401、409、422 | `v2_contract` |
| H104 | `POST /api/v2/targets/{target_id}/threads/{thread_id}/rename` | 200、409、422 | 200、401、409、422 | `v2_contract` |
| H105 | `POST /api/v2/targets/{target_id}/threads/{thread_id}/resume` | 200、401、403、404、409、422、503 | 200、401、403、404、409、422、503 | — |
| H106 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/settings` | 200、401、404 | 200、401、404 | — |
| H107 | `PATCH /api/v2/targets/{target_id}/threads/{thread_id}/settings` | 200、403、404、409、422 | 200、401、403、404、409、422 | `v2_contract` |
| H108 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/transcript` | 200、401、403、404、409、503 | 200、401、403、404、409、503 | — |
| H109 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/turns/{turn_id}/activity` | 200、401、404、409 | 200、401、404、409 | — |
| H110 | `POST /api/v2/targets/{target_id}/threads/{thread_id}/unarchive` | 200、422 | 200、401、422 | `v2_contract` |
| H111 | `GET /api/v2/threads` | 200、401、403、422 | 200、401、403、422 | — |
| H112 | `GET /api/v2/workspaces` | 200、401、403 | 200、401、403 | — |
| H113 | `GET /api/v2/workspaces/{workspace_id}/members` | 200、401、403、404 | 200、401、403、404 | — |
| H114 | `PATCH /api/v2/session-order` | 200、401、403、404、409、422、429、503 | 200、401、403、404、409、422、429、503 | — |

</details>

- H044 的 Python 侧额外模拟公钥查找超时和系统错误。H034、H035、H046、H049、H058、H076、H077 在 Rust 专项中另观察到 503。H053 丢失连接时本次记录到 Rust 404。各组均保留最初断言。
- H080 更换专用凭据后，授权先失效和连接先被移除分别可产生 403、409，详见 [P2](backend-p2.md)。H091 在扫描无法核实待办归属时本次观察到 Python 404、Rust 503。两端都隐藏原问题和可执行的键，旧回答不投递，恢复核实后重新显示。

- H016 完整面板两端均只写一次，修订 0→1。H114 单目标与跨目标均为 200，修订分别推进 [1]、[1, 1]。独立 `rust_diff.py` 退出 0。P4 旧程序另验真实 405、回读和撤回界面排序。双目标提交在最终锁前复验身份，第二设备在提交前看不到新修订，超时不发布。触摸与鼠标各在两端验证筛选、隐藏行、跨层取消、保存及重载。
- H042/H043 追加复核 F21-034、035、037～040。工作区和账号隔离，最多 20 条，单条修剪后 1～2,000 个 Unicode 码点，去重并按提交顺序保存。同修订并发只有一笔成功，陈旧同内容仍为 409。真实浏览器每端 20 个回执、7 次写入，覆盖拖回原位、重排、丢回执不重发、单删和清空。
- 另在实际聊天输入框从无头 Chromium 的独立剪贴板粘贴补充平面字符和汉字。每端 4 次受信粘贴，2,000 码点只存一次，2,001 码点不预填且保留草稿，重复内容不写。另一设备读回一致，无新增原生操作。独立竞争专项每端核对 10 次浏览器响应，第二设备删除后第一设备清空收到 409 并重读修订 2。换账号后放行前一主体已解析的真实响应，新账号列表未被覆盖。
- H054 合法批次均能读取。替换批次和成员指纹后，Python 仍返回 200 和原成员，Rust 返回 404 且不展示成员。由 [P0 路由夹具](../../scripts/test_rust_p0_routes.py#L89-L111)独立断言。H029 在已登录、未登录和 API Key 三种同代次重叠读取中，较新的核对失败后 Python 仍可返回旧待办计数。Rust 隐藏旧数量。

## 安装、迁移和回退

### 状态和授权

1. 普通启动只认 Rust 专属目录。验证终端首次初始化、非交互重启、口令变更、TLS、端口和实例锁、损坏与未知状态、只读检查、在线快照、密钥封套、分批轮换和中断续跑。中央库与个人库各自保持已提交的一致快照，不承诺跨库同一时刻的全局快照。
2. [显式导入 Python 合成副本](../rust-rc-server.md#显式导入-python-合成副本)使用 `import-python`，要求来源为停服的独立副本、目标为新目录。结构 21～24 拦截提交中或待确认操作。25 按恢复规则转为未知，不能重放。个人库与已提交 WAL 单独核对。完整源副本和配套密钥均须保留，中央快照不包含个人库。
3. [离线准备](../rust-rc-server.md#离线准备旧版副本)与直接导入分开。单文件参考程序由 PyInstaller 在断网容器构建，SHA-256 为 `c440a743d8e6b1856b494c28f3a5fec75db596743932e59d9000e5ecff607800`。结构 25 仅核对同结构路径。结构 24 先由旧 Python 程序生成第一份备份，再由 Rust `prepare-upgrade` 创建第二份备份并独立复制个人库。结构 23、22、21 分别用一份旧版备份和 `stage-restore` 核对没有个人库的样本。各例源数据未改变，跨版本预览为 `isolated`，显式放行后为 `released`。源码参考和单文件前驱分别运行。
4. `prepare-upgrade` 和 `import-python` 要求五项授权差异归零后才发布新目录，发布后保持隔离。普通 `stage-restore` 可先生成隔离副本，再对账。先 `inspect-restore` 和 `reconcile-restore` 预览，确认后显式 `--apply`。双库持锁重新比较，冲突整体回滚。结构 24 与 25 分别验证四进程竞争仅一次放行。保留撤权，旧设备失效。放行后重查状态，不会自动切换服务。既有用户撤权时间 100.125 在 Python 停用触发器下可能推进至当次时间，Rust 取两库原有最大值。两端均未恢复权限。详见 [P6-06](backend.md#p6-06)。
5. 同一普通单文件通过两个断网 Linux x64 容器移交合成快照。发送 6 项、接收 16 项，核对完整提交、摘要、快照时序、撤权、恢复和回退。此次显式允许同系统演练，未做跨系统实机移交或真实服务迁移。

### 更新和回退

- H027 返回会话及管理能力。H006 查询更新，H007 提交操作，均检查登录、设备、管理员身份及策略。安装请求还按所见候选的来源、版本或本地提交绑定清单。管理员角色本身不授予目标权限。托管安装另需明确名单和授权的安装方式。便携模式不准安装。浏览器驱动的合成邮箱与真实程序对分别验收。下载、验签、发布互斥、切换前备份、就绪及身份检查分别验证。
- 私有签名包用原程序 `9dd9113e` 和更新程序 `73ec75f6` 运行 **26/26** 个场景。系统服务管理、日志及 FRP 用夹具，程序和文件切换真实执行。覆盖撤权、通道变化、篡改、并发、备份失败、旧版身份变化、成功清理、回退和回退失败。未使用线上发布凭据。
- 在途补充指令与等待人工答复确认各由一个独立 SSH 目标承接。分别挂起原生回复和解决通知。每例在检查前后及放行后核验 3 次回执，工作器拒绝安装，服务 PID 和程序未变。解除挂起后状态均为 `confirmed`，各一次原生提交。人工响应仅对合成请求选择拒绝。
- P4 `ef5b9f3b` 与 P5-06 `225e0802` 的重建程序摘要和 [P5](backend-p5.md#安装故障和回退)相同。个人库分别从 3、7 升到 8，旧程序拒绝倒读，使用配套升级前备份在另一目录恢复原版本。保留新版目录和备份原件。
- 代码回退以 `9dd9113e` 的受检旧程序和整套配对状态为基准。若原程序、备份、库结构或运行身份无法复核，保留事务并转人工恢复。不要盲目覆盖、重放结果未知的操作或恢复已失效授权。实际服务未切换。

## 平台和暂缓项

| 目标 | 开发交叉构建 SHA-256 | 测试程序 SHA-256 |
| --- | --- | --- |
| Windows x64 GNU | `4c1e307f111f6a38d108fedb6956219f7985c1608c593aa22fd032496243f7d7` | `d562667f130414ce55ebd2d830e2419328467eaff6fdafc21075d175d6b6ce1d` |
| Apple Silicon | `5fa804bb6249bf3db9b2f5388970ea0bf4006d22b5bb06f0bedf5c2f422077a5` | `52df40611c54f680eca6456c9429605d521110980017ae0c248dc9c82bcf33df` |

Windows 和 macOS 接入使用合成 SSH 目标。交叉构建含 Windows PE 与 Apple arm64，Apple 使用 Zig 的 macOS 13 链接输入，未用官方 SDK，保留 xcrun 缺失提示。上述程序均未在相应硬件运行。[实机清单](../rust-rc-server.md#原生设备验收清单)仍有以下 5 项部分实现。

| 编号 | 需补实机证据 |
| --- | --- |
| F01-010 | Windows 提升令牌及 Apple Silicon 本机启动。 |
| F01-049 | Windows 普通用户、NTFS 目录和卷类型、原生 ACL。 |
| F01-050 | Windows 硬链接、重解析点与 SQLite 辅助文件。 |
| F01-051 | Windows 目录别名争用、Winsock 排他监听。 |
| F05-033 | Windows 本机所有者 ACL、公钥、启动用户与 SID 联验。 |

手机视口与触摸均为模拟。故障短测实际运行 18.008 秒，60/60 个预期事件匹配，无重复、超时或未结项，包含两次撤权和一次隔离运行时重启。目录、事件与正文的 P95 分别为 315.234、187.004、116.780 毫秒，仅为本机本轮观察。双端延长恢复用时 1,223.5 秒，相对第一次准入的第六、七次，Python 为 300.01、607.41 秒，Rust 为 300.03、600.97 秒。24 小时性能基准和 72 小时长稳按要求暂缓，未执行。

## 参考端和原始失败

### 与最新主线的核对

最终抓取时 `origin/main` 仍为 `9b68fa976d734ff71ae3ac42d74d9a41b14510c9`。从共同祖先后有 15 次提交，7 次涉及产品，其中 3 次改动后端。Rust `5fb81176` 已同步有效计划清单保留、原生上报及修订、账号偏好合并读取与慢读统计。详见[逐项比较](backend.md#main-9b68fa97)。仅用 Git 归档建立隔离参考，没有合并 main 或改动冻结 Web。

- 主线归档的 Python 完整容器运行 1,011 项，跳过 10 项。另在具备 tmux 的独立命名空间通过 66 个相关用例。主线计划与偏好参考 50/50。先前命令中测试名被截断，保留一次加载错误。针对主线的额度、排序通知与扫描退避重新通过。
- 主线工作台领域 406/406。主线 Web 连接 Rust 临时构建，两个 Chromium 上下文与 5 类 v2 操作通过。主线 Web 连接主线 Python 在 `repeat` 等待计划上报时再次失败。未修改主线代码。
- 主线 `test:accessibility` 在 `accessible-controls.mjs:129` 两次等待 8 秒超时。对照焦点时，冻结版在交互横幅，主线在「同意本次」按钮，均没有提交审批。主线完整浏览器组首次在 `interactions-settings.mjs:276` 的焦点检查失败，整组重新执行通过。保持主线独立结果，不计入冻结版门禁。

### 隔离脚本与回归

| 原始结果 | 后续核对 |
| --- | --- |
| 原交接的 P6 审计在 F21-001 缺记录处失败。 | 保留[历史盘点](#initial-review)。本轮按真实实施提交、行号、测试和关联项追加记录。 |
| `test-rust-server.py --browser --native --proxies` 退出 1。错误公钥期望 403，实得 409 `HTTP_409`。 | 当前契约区分未受信主机和已知主机指纹不符，见 [P1 记录](backend-p1.md)。保留旧断言，未到达的后续步骤不计通过。 |
| `test-rust-native.sh` 退出 1。重连 202 后立即读取交互为 409 `TARGET_OFFLINE`。 | 旧探针和等待操作号、代次及在线状态的双客户端专项分别计数。 |
| `connection_stop --case keepalive` 退出 1。 | Python 在 4.89 秒内认证计数从 [1,1,2,0,0] 到 [1,2,2,0,0]。Rust 0.01 秒，保持原值。两端退出后均无重试。释放客户端的常规关停另验。 |
| 最初 234 组中 230 组返回 0，4 组返回 1，未并入后续矩阵。 | 同一程序单跑原始 `order_publication`、`usage`、`scan_supervision` 通过。首次未能唯一确定各时序触发原因。 |
| `order_publication` 首次在 Rust 目录核对断言失败。`usage` 的 Rust 跨代账号读取计数不符。 | 排序先等初次扫描完成，再按目录和最终账号复核顺序检查两份证明及 SQLite 提交锁。额度读先等同一代次的首次发现完成，再按原次数核对两设备冷读。 |
| `order_filter` 首次在 Python 触控等待槽位超时。第二次在重载后读取旧页面响应失败。 | 触控和鼠标用逐帧位置核对，等待实际预览再移动。重载只匹配新文档发出的请求。两端四种组合通过。 |
| `scan_supervision` 在 Python 退避的诊断读取遇到 `RemoteProtocolError`。 | 5 秒等待与客户端及服务的空闲边界相同。每对读取结束时关闭该 HTTP 连接，WSS 和时间、次数断言保留。重跑两端带诊断场景通过。 |
| 初轮 `loss_admission` 退出 0，日志却有只读历史通道 `requiredHumanApproval` 异常。旧汇总器另无法识别移交和升级回执。 | 汇总拒绝该批。逐代核验两条通道，仅主通道声明审批能力。移交按精确终行、升级按程序摘要和五项结构化结果校验。 |
| 235 组首次采集中的 `catalog_browser` 在 Python 前台读取退出 1。`route.fetch` 遇到已关闭的浏览器请求上下文。 | 原脚本同程序单独复跑 78.1 秒通过，计入复测。`6e4e4fa4` 关闭前等齐所有已开始的核对，两轮并发及完整组 73.9 秒复核通过，另列证据。在临时副本延迟到关闭阶段，正常回执通过，注入异常退出 1。 |
| 首轮切换直接插入没有执行者的 `submitting`，更新意外完成，复现时记录成为 `unknown`。 | 后台恢复可正常结算孤立记录。改用真实在途请求阻塞回复，仍保留停机后故障注入。调试时遇到历史通道数量、阻塞读循环和 404，改为只挂起指定回复。签名场景两轮均通过。 |
| 多代来源的旧摘要和共享集合判定有误，另有 4 个前版包信息摘要反例未被拒绝。签名链观察函数少接前版参数，两个标签分支报错。 | 复核历史索引、组件和共享集合，约束包信息摘要与程序摘要各自的用途。修正观察参数后 8 项签名链通过。 |
| 隔离副本最初缺少只读挂载点。提示词浏览器首次读取遇到导航取消。 | 分离依赖挂载，保留原版输入，重跑 tmux 及主线对照。浏览器在请求完整结束后取响应并核对状态、正文及设备。 |

## 复现

使用完整历史和 Bash。`SOURCE84` 是应用实现 `73ec75f6` 的独立干净副本，核对脚本在包含本报告的后端副本运行。两个目录的 `rust/`、原版 Web 和参考代码应相同。`SOURCE84` 也需备好 `.venv/bin/python`、`.venv/bin/ruff`、Python 3.13 依赖和 Playwright 浏览器缓存。按 [P5 隔离环境](backend-p5.md#复现)准备 Python 3.13、原版工作台和 Playwright 缓存，按[镜像说明](../rust-rc-server.md#共用离线构建镜像)核对基础及扩展镜像。每次运行使用新的私有目录，以下片段在同一个 Bash 会话执行。预备的前版程序与构建记录来自 [P6-09](backend.md#p6-09) 的 `v0.0.5` 组，`PREVIOUS_EXE` 使用其中 `codex-rc` 的绝对路径，同目录保留 `package-info.json`、`build-evidence.json`、`component-inventory.json` 和 `notice-review.json`。

### 固定候选与离线检查

```bash
set -euo pipefail
umask 077
test "$(id -u)" != 0
test "$(git branch --show-current)" = feature/rust-rc-backend
app=73ec75f62038539a9afc2e3a19261eace15e7481
test "$(git -C "$SOURCE84" rev-parse HEAD)" = "$app"
[[ $SOURCE84 == /* && $PREVIOUS_EXE == /* ]]
unset RUST_WEB_REF PORTABLE_BASELINE PREVIOUS_EVIDENCE_SHA256
git diff --exit-code "$app" HEAD -- rust frontend backend tests docs/api-v2.json docs/events-v2.json
git diff --exit-code 96bfb982 HEAD -- docs/product-inventory
scratch=$(mktemp -d /builder/RAN/rc84.XXXXXXXX)
trap 'rm -r -- "$scratch"' EXIT
export TMPDIR="$scratch" TMP="$scratch" TEMP="$scratch" RUST_TMPDIR="$scratch"
export DIST="$PWD/.local/verify/src/frontend/dist" RC="$scratch/candidate/codex-rc"
test "$(docker image inspect --format '{{.Id}}' codex-rc-rust-builder:1.101.0)" = sha256:9972c2f76f80ba852e2500af519e2095a92c3c384acb5606a237b852cc31fff4
(
  cd "$SOURCE84"
  bash scripts/container-build-rust.sh dev
  OUT="$scratch/candidate" bash scripts/container-build-rust.sh build
  quality=0
  RUST_QUALITY_OUT="$scratch/quality" bash scripts/container-build-rust.sh test || quality=$?
  printf 'quality exit=%s\n' "$quality"
  cat "$scratch/quality/quality.json"
  case "$quality" in 0|2) ;; *) exit "$quality" ;; esac
  bash scripts/verify-rust-cross.sh "$app"
)
(cd "$scratch/candidate" && sha256sum -c SHA256SUMS)
echo '74829cb31f9a8d85f8e2bc6d37d86d540aeedf976afbd405a12bdd26b0795731  '"$RC" | sha256sum -c --strict
bash scripts/verify-rust-container.sh cargo fmt clippy build all release-vectors release-journal personal-import release-chain
bash scripts/verify-rust-container.sh --binary "$RC" schema
bash scripts/verify-rust-container.sh --binary "$RC" unit test_rust_previous_index test_rust_history_notices test_rust_previous_export test_rust_retained_history test_rust_acceptance_coverage test_rust_candidate_inventory test_rust_previous_commit test_rust_baseline_source test_rust_baseline_cache test_rust_retain_assets test_rust_linux_gate test_rust_publish_build test_rust_linux_candidate test_rust_release_sign test_rust_history_binding test_rust_candidate_assets test_build_diagnostics test_linux_release test_binary_release test_rust_discovery test_rust_publish_source test_rust_publish_window test_rust_quality test_rust_shared_release test_rust_soak_evidence test_rust_upgrade_rehearsal
```

返回 2 时只继续独立离线核对，禁止把门禁记作通过。补证需要受信审计作业对同一提交、锁文件、环境和策略生成的回执及独立摘要。主线增量参考见 [9b68fa97 复现](backend.md#main-9b68fa97)，使用 `--reference` 的结果独立存放。

### 严格汇总和补测

```bash
suite_status=0
.venv/bin/python -B scripts/rust_regression.py "$RC" --jobs 7 --output "$scratch/matrix" >"$scratch/matrix.log" 2>&1 || suite_status=$?
cat "$scratch/matrix.log"
printf 'matrix exit=%s\n' "$suite_status"
evidence=("$scratch"/matrix/*.json)
retry=()
if [[ $suite_status != 0 ]]; then
  mapfile -t failed < <(awk '$3 ~ /^exit=/ && $3 != "exit=0" {print $2}' "$scratch/matrix.log")
  (( ${#failed[@]} > 0 ))
  args=()
  for name in "${failed[@]}"; do args+=(--suite "$name"); done
  retry_status=0
  .venv/bin/python -B scripts/rust_regression.py "$RC" --jobs 1 --output "$scratch/retry" "${args[@]}" >"$scratch/retry.log" 2>&1 || retry_status=$?
  cat "$scratch/retry.log"
  printf 'retry exit=%s\n' "$retry_status"
  evidence+=("$scratch"/retry/*.json)
  retry=(--rerun "$scratch/retry" "$scratch/retry.log")
fi
summary=0
.venv/bin/python -B scripts/rust_acceptance_coverage.py "$scratch/matrix" --binary "$RC" \
  --transcript "$scratch/matrix.log" "${retry[@]}" >"$scratch/coverage.json" || summary=$?
cat "$scratch/coverage.json"
printf 'coverage exit=%s\n' "$summary"
case "$summary" in 0|3) ;; *) exit "$summary" ;; esac
for phase in P0 P1 P2 P3 P4 P5 P6; do
  .venv/bin/python -B scripts/rust_matrix.py report --phase "$phase" "${evidence[@]}" --output "$scratch/$phase.json"
done
.venv/bin/python -B scripts/rust_inventory.py --audit-through P6
.venv/bin/python -B scripts/rust_inventory.py --tasks | wc -l
```

汇总退出 0 表示首轮通过，3 表示保留失败后复测通过。失败或证据不全不能继续标记通过。单独复测只接受原来失败的组，同一个组不能重复计入。原始失败应先核对触发原因。复现本次首次结果可用 `2453054d` 的脚本，关闭时序补测使用 `6e4e4fa4`。浏览器仅访问隔离网络中的测试服务。核对并记录失败阶段及去敏结果后清理私有临时目录。

### 独立差异和旧库

```bash
run_rust_fixture() (
  fixture=$(mktemp -d)
  trap 'rm -r -- "$fixture"' EXIT
  mkdir -m 700 "$fixture/home" "$fixture/t" "$fixture/empty"
  env -i PATH=/usr/bin:/bin LANG=C.UTF-8 HOME=/r/home TMPDIR=/r/t TMP=/r/t TEMP=/r/t \
    PYTHONPATH="$PWD/backend:$PWD/tests:$PWD/scripts" PLAYWRIGHT_BROWSERS_PATH="$PWD/.local/verify/browser" \
    bwrap --unshare-net --die-with-parent --ro-bind /bin /bin --ro-bind /usr /usr \
    --ro-bind /lib /lib --ro-bind /lib64 /lib64 --ro-bind /etc /etc --tmpfs /etc/ssh \
    --dev /dev --proc /proc --ro-bind "$PWD" "$PWD" --ro-bind "$scratch" "$scratch" \
    --ro-bind "$PWD/.local/verify/src/frontend" "$PWD/frontend" --bind "$fixture" /r \
    --ro-bind "$fixture/empty" /tmp --chdir "$PWD" -- .venv/bin/python -B "$@"
)
run_rust_fixture scripts/rust_diff.py "$RC" --dist "$DIST"
run_rust_fixture scripts/test_rust_prompt_races.py "$RC" --dist "$DIST"
run_rust_fixture scripts/test_rust_catalog_browser.py "$RC" --dist "$DIST" --case foreground
run_rust_fixture scripts/test_rust_approval_browser.py "$RC" --dist "$DIST" --claim
run_rust_fixture scripts/test_rust_disconnect_browser.py "$RC" --dist "$DIST" --details
bash scripts/test-rust-native-clients.sh "$RC"
bash scripts/test-rust-native-clients.sh "$RC" --loopback
bash scripts/test-rust-native-clients.sh "$RC" --readonly
bash scripts/verify-rust-previous.sh ef5b9f3b43a66e22c54dca319376a4c3a36aec9e "$scratch/p4"
bash scripts/verify-rust-previous.sh 225e08021ab950b3e31ae97158478b52a2b13f9a "$scratch/v7"
run_rust_fixture scripts/test_rust_catalog_browser.py "$scratch/p4/codex-rc" --dist "$DIST" --legacy-405 --candidate-only --case order --case sync
run_rust_fixture scripts/test_rust_release_rollback.py "$RC" --dist "$DIST" --previous "$scratch/p4/codex-rc"
run_rust_fixture scripts/test_rust_personal_rollback.py "$RC" --dist "$DIST" --previous "$scratch/v7/codex-rc"
bash scripts/verify-rust-python-upgrade.sh verify "$RC"
bash scripts/verify-rust-transfer.sh "$RC" "$app"
```

三个旧入口分开执行，逐项记录非零退出和停止位置，原始命令见 [P5 复现](backend-p5.md#复现)。直接导入 `import-python` 和双库对账还需在上述矩阵核对 `python_import`、`restore_reconciliation` 和 `restore_race`，不能用单文件升级替代。

### 签名升级、首页与回退

```bash
test "$(sha256sum "$PREVIOUS_EXE" | cut -d' ' -f1)" = 63e095ecdeb01e81842151ec7f23d46a103580b51d0d6c79930c512fae949f42
trusted=2c33b608767e8de8199a577305342225bc5dab6d0f449fe072df4ba54ab7e177
test "$(sha256sum "$(dirname "$PREVIOUS_EXE")/build-evidence.json" | cut -d' ' -f1)" = "$trusted"
out="$scratch/update"
(
  cd "$SOURCE84"
  PREVIOUS_EXE="$PREVIOUS_EXE" PREVIOUS_EVIDENCE_SHA256="$trusted" OUT="$out" bash scripts/container-build-rust.sh update
)
(cd "$out" && sha256sum -c SHA256SUMS && sha256sum -c codex-rc-rust-candidate.tar.gz.sha256)
openssl genpkey -algorithm ED25519 -out "$scratch/local.key"
openssl pkey -in "$scratch/local.key" -pubout -out "$scratch/local.pub"
sign=(--previous "$PREVIOUS_EXE" --commit "$app" --version 0.0.4 --public-key "$scratch/local.pub")
.venv/bin/python -IB scripts/rust_release_sign.py sign "$out" "$scratch/signed" "${sign[@]}" --key "$scratch/local.key"
.venv/bin/python -IB scripts/rust_release_sign.py verify "$scratch/signed" "${sign[@]}"
(cd "$scratch/signed" && sha256sum -c SHA256SUMS)
bash scripts/verify-rust-previous-index.sh "$PREVIOUS_EXE" "$DIST" "$out" "$scratch/signed" "$scratch/local.pub" "$app" "$DIST"
.venv/bin/python -IB scripts/test_rust_switch.py "$PREVIOUS_EXE" "$scratch/signed" "$scratch/local.pub" --dist "$DIST" --case all
```

前版构建记录摘要须从独立可信来源取得。独立的两个标签引用按 [P6-09](backend.md#p6-09) 的 `package` 循环在 `SOURCE84` 的子 Shell 中执行。先在该子 Shell 内 `unset PREVIOUS_EXE PREVIOUS_EVIDENCE_SHA256`，避免将程序前驱传给只使用 Web 基线的构建。复现旧页面冷加载时，先独立构建 rc.1 资源，再用程序对切换。

```bash
(
folder=$(mktemp -d)
trap 'rm -r -- "$folder"' EXIT
git archive 91a7096a5f8d24a3277621ad53b84c1f2bfaa533 frontend | tar -xf - -C "$folder"
docker run --rm --network none --read-only --pull never --cap-drop=ALL --security-opt=no-new-privileges --user "$(id -u):$(id -g)" --mount "type=bind,src=$folder,dst=/r" -e HOME=/r -e TMPDIR=/r -e TMP=/r -e TEMP=/r -e VITE_CODEX_RC_BUILD=91a7096a5f8d24a3277621ad53b84c1f2bfaa533 -e npm_config_cache=/r/npm -w /r sha256:86ef7e46f7ede4d7a86c6ce33e30519acf3cd050de65d41ca82d881d4adfa2a7 bash -euc '
umask 077
cp -r /opt/rc-npm /r/npm
npm --prefix frontend ci --offline --no-audit --no-fund --ignore-scripts
npm --prefix frontend run build
'
echo '16a1f8a651e9dd29036153cb6b06d4f5625b295396eb08df43664237aa1fd9f5  '"$folder/frontend/dist/index.html" | sha256sum -c --strict
PYTHONPATH=scripts .venv/bin/python -B -c 'import rust_linux_candidate as c,sys;from pathlib import Path;t=c.workbench(Path(sys.argv[1]));h=c.web_digest({k:c.sha(v) for k,v in t.items()});print(len(t),h);assert len(t)==211 and h=="2d382e6e641937feb67503248862616576234c709f9d0dab502754798ef1a685"' "$folder/frontend/dist"
mv -T "$folder/frontend/dist" "$scratch/rc1"
)
.venv/bin/python -B scripts/test_rust_retained_browser.py "$out/codex-rc" --dist "$DIST" \
  --previous-dist "$scratch/rc1" --intermediate-binary "$PREVIOUS_EXE" \
  --intermediate-sha256 63e095ecdeb01e81842151ec7f23d46a103580b51d0d6c79930c512fae949f42 --require-retained
```

---

<a id="initial-review"></a>

## 初次盘点（保留原结果）

以下保留接手时 `7f405113` 中的原文，仅标题层级调整。原记录使用当时的阶段名称和测试结果。当前验收以上文和新增逐项记录为准。

### Rust 后端 P6 总验收与最终交接

日期：2026-12-29。分支：`feature/rust-rc-backend`。本报告对应第 75～84 阶段，保留原版前端、Python 后端、主线测试、API/事件契约和统一清单不变；Rust 只使用独立状态目录和隔离验证环境。

#### 阶段结果

| 阶段 | 结果 | 主要结论 |
| --- | --- | --- |
| P6-01 | 完成边界实现 | 管理员更新控制面、策略核验和持久邮箱；不启动 updater。 |
| P6-02 | 完成边界实现 | 固定候选构建来源、package-info、build-evidence 和 SHA256SUMS。 |
| P6-03 | 完成边界实现 | 候选缓存通道隔离，operationId 绑定主体/动作/目标/通道。 |
| P6-04 | 完成边界实现 | 活动更新任务阻断策略变更，旧通道任务不再发布。 |
| P6-05 | 完成核对 | 明确 Rust 拒绝 Python 21–24 外来库；没有伪造跨库导入能力。 |
| P6-06 | 完成核对 | 保留撤权、实例锁和未决操作恢复底座；授权对账与回退链未实现。 |
| P6-07 | 完成核对 | 安装/发布扫描和已准备切换识别通过；签名安装、换包、回退未实现。 |
| P6-08 | 完成核对 | 候选来源摘要和私有目录隔离可核对；真实快照移交和准备报告未实现。 |
| P6-09 | 完成盘点 | 实际只有 F24-154；标签共同前版选择未实现。 |
| P6-10 | 完成 | 完成总回归、证据边界、台账和交接推送。 |

#### 实测验收

- `bash scripts/verify-rust-container.sh --dist .local/verify/src/frontend/dist cargo all`：Rust 全量 346 项通过，含格式检查、Clippy、构建和单测。
- `cargo test updates::tests`：更新专项 5 项通过。
- `bash scripts/verify-rust-container.sh --dist .local/verify/src/frontend/dist installed maintenance release_check release_scan`：安装、维护、发布检查和发布扫描隔离入口通过；发布检查 8 个 v2 HTTP 操作、发布扫描 14 个 v2 HTTP 操作通过。
- `codex-rc --package-info`：输出版本 0.0.4、schema 25、Linux x86_64、Rust/Web 提交和构建模式。
- Python 参考安装/升级/回退/签名/来源测试：58 项通过。它们只证明 Python 参考实现，不转移为 Rust 能力证据。
- `git diff --check`、`backend.jsonl` JSONL 解析和远端分支 SHA 核对通过。
- `scripts/rust_inventory.py --audit-through P6` 未通过，首个阻断为 `F21-001 尚无实施记录`。该工具要求整个历史清单逐项有实施记录，不能把阶段专项通过写成全清单审计通过。

#### 最终能力与限制

Rust 已有隔离安装、显式私有状态目录、权限/链接/身份检查、TLS/SAN、端口冲突拒绝、单实例锁、schema/完整性/恢复检查点拒绝、管理员更新授权、更新邮箱和候选构建来源证据。

仍未实现或未取得 Rust 证据：Python schema 21–24 到 25 的副本导入、backup/key-envelope 解包、跨副本授权对账、备份新鲜度报告、WAL/个人库独立快照、签名下载和发布者认证、候选版本/标签前版选择（含 F24-154/F24-161）、原子换包、健康验收、失败回退、SSH 凭据批次迁移、Windows x64/Apple Silicon 实机、真实设备、24 小时基准和 72 小时长稳。

不得把 Python 参考测试、交叉构建、合成平台或短时测试当作上述缺证的替代。没有部署、没有操作 7002/8001、没有接触真实 Codex 会话、生产状态、凭据或共享 Daemon。

#### 回退与交接

本轮没有创建正式发行版或替换运行程序。代码回退使用阶段提交链，最近阶段提交由 Git 记录；运行状态、真实配置和生产备份均未改变。继续开发应从远端 `feature/rust-rc-backend` 的最终提交开始，优先实现显式隔离导入/授权对账和机器可读备份准备报告，再分别验证签名包、原子换包和回退状态机。
