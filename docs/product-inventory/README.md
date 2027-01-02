# Codex RC 产品功能清单

[66bf1e64 · 管理员与普通用户按相同规则接入 SSH 和 Codex](reports/verification.md#ssh-role-parity)

[e7feaffb · 维护构建手动升级到下一正式补丁](reports/verification.md#managed-patch-update)

[55bbad92 · 四组合构建的直接依赖一致性](reports/verification.md#dependency-consistency)

[同一提交四组合 · 构建检查与专项复验](reports/verification.md#four-builds)

[de152650 · INT-006 · 原版工作台首次读取常用提示词](reports/verification.md#int-006-workspace)

[53cfda7d · 019 至 023 · 原版工作台、额度时限与状态恢复](reports/verification.md#main-023-web)

[ddd77427 · 019 至 023 · 主线服务端核验](reports/verification.md#main-023-api)

[排序、读取恢复与跟随滚动](reports/verification.md#ordering-017)

[原版专项与共同责任复核](reports/verification.md#main-017)

[联调 017 · 原版六项 P1 修复](reports/verification.md#p1-017)

**2027-01-01 联调 017**　[13 条确认规则、3 项交付策略与待验范围](reports/verification.md#rules-017)。继续使用原版入口，新版 Web 与 Rust 分步评估。

**INT-054**　`610d865a` 区分上传确认前的普通刷新与点击后的逐件复核，补记 H086 的直接读取和目录版本签发。 [专项结果与限制](reports/verification.md#int-054-preflight)

**INT-048**　`c2b71612` 重新接入后退出 Plan 遇到目标冲突时，延迟的旧目录不能清空本次目标草稿。 [专项结果与限制](reports/verification.md#int-048)

**INT-054**　`bbe2dd90` 核对原版上传目录复核及确认界面的体积增量，按实测调整合计预算，保留单块上限。 [专项结果与限制](reports/verification.md#int-054-budget)

**INT-006**　`098a0445` 常用提示词的保存回执只收起仍未改变的原编辑，继续输入时保留文字和焦点。 [专项结果与限制](reports/verification.md#int-006)

**INT-054**　`a8653eed` 页面已经观察到的工作目录变化立即使旧选件失效，每件写前复读控制快照。 [专项结果与限制](reports/verification.md#int-054)

**INT-055**　`909da767` 工程上传使用选件时的目录版本，服务拒绝失效条件并核对发布结果。 [专项结果与限制](reports/verification.md#int-055)

**1,442 项功能 · 7,152 条生效交互 · 140 个操作编号 · 940 项 Rust 开发任务**

[离线阅读](exports/html/index.html) · [全部表格](exports/README.md) · [开发队列](reports/gaps.md) · [运行验证](reports/verification.md) · [维护方法](MAINTENANCE.md)

**2026-12-30 构建工具**　`d8721926` RC 内置 Devtool 升级至 0.35.14。中断和重试验证见 [F24-094](reports/verification.md#devtool-03514)。

**2026-12-29 联调夹具**　`a7006493` 联调准备与复验按后端固定提交选择夹具。范围与证据见 [F24-094](reports/verification.md#matrix-fixtures)。

**2026-12-29 CI 宿主环境**　`db5371f1` 将测试作业固定在 Ubuntu 24.04，保留 Python 3.13.5。范围与证据见 [F24-103](reports/verification.md#ci-runner)。

**2026-12-29 构建框架核对**　`eeeaea9b` 直接使用 `./devtool build`。主线现有配置只选择原版前后端，开发构建可读取工作区修改，候选和更新要求干净提交。[22 项功能与 1 条交互](reports/verification.md#build-framework)沿用原编号。

**2026-12-29 主线核对**　`6cf115d1` 手机交互浮窗保留摘要并按高度上移。偏好读取独立核对账号，15 秒超时，普通目录读取超时后静默补读一次。 [6 项功能和 12 条交互](reports/verification.md#mobile-preferences)沿用原编号。

**2026-12-28 主线核对**　从 `96bfb982` 到产品提交 `d2da14d9`，6 批改动涉及 [14 项功能和 50 条交互](reports/verification.md#plan-delta)。编号和总数不变。按[提交](changes/main-commits.jsonl)查改动范围，按[专项记录](changes/verification.jsonl)查验证条件。

**此前更新**　`d2da14d9` 工作计划按本轮上报确认，支持 500 个阶段。收到有效清单再替换，失败提示原因。已有清单可确认重新生成，超时只重读。

**此前更新**　`f55694f5` 审批浮窗出现、前置、重开或核验完成时优先聚焦可用的「同意本次」。输入和选词时保留编辑焦点。关闭后将焦点交给下一卡或原控件。

**此前更新**　`3e83892a` 会话列表用整行底色和左侧色条高亮当前会话，切换后原行恢复。手机返回列表仍能看到高亮，批量勾选和键盘焦点独立显示。

**此前更新**　`40cd74db` 重启或换轮后默认展示上次确认的清单与进度，空表或非法更新保留原记录，有效非空清单整表替换。

**此前更新**　`3154bc26` 桌面浮窗记住宽高。当前阶段详情默认一行，点按展开或收起。Plan 模式显示生成方案或更新方案，普通模式保留计划操作。

**此前更新**　`c6741182` 更新[计划浮窗尺寸](features/F18.md#f18-011)、[当前阶段摘要及逐项折叠](features/F18.md#f18-014)。[专项验收](changes/verification.jsonl)单列，以下统计仍按原基线。

本清单以 [`ee625a36`](baseline.json) 为全量核对基线，产品定义已按上述主线增量更新。主线维护需求、接口关系和验收条件。前端重构与 Rust 后端分别按编号更新实现进度。这里保留的[完成稿](reports/audit.md)和 [Rust 判定](exports/rust.csv)是固定版本的对照，后续进度以相应分支为准。

此前的偏好更新可从[阶段顺序](features/F21.md#f21-136)、[手机左滑](features/F21.md#f21-140)和[聊天按钮](features/F21.md#f21-141)查起。新增与修订的条目按[增量核对](reports/verification.md#preferences-delta)读取，旧版全量证据见[来源审计](reports/audit.md)。

## 从哪里开始

| 需要做的事 | 先看 | 继续核对 |
|---|---|---|
| 了解某个功能 | [按业务找功能](#features) | 进入 F 条目查看条件、流程、失败处理和验收 |
| 从页面、按键或触摸追查 | [按页面找交互](#interactions) | W 条目中的业务归属、直接请求、依赖、检查和后继 |
| 排查服务、数据或协议 | [后端能力](reports/backend.md) | [HTTP、两条 WebSocket、原生协议和迁移](reports/protocols.md) |
| 确定下一项开发 | [P0 第一轮](gaps/P0.md#wave-1) 或[全部任务](exports/development.csv) | 核对前置、联验、现状、拒绝行为和回归条件 |
| 查一次操作有没有测过 | [逐项验收](exports/acceptance.csv) | [断言行](exports/assertions.csv)、[用例](exports/cases.csv)、[实测批次](exports/runs.csv)和[复现记录](reports/gaps.md#obs-01) |
| 看某次改动涉及的范围 | [主线增量和历史审计](reports/audit.md) | [源码反向检查](reports/coverage.md)、[文件表](exports/source-files.csv)和[控件绑定](exports/web-bindings.csv) |
| 评估技术方案 | [八个项目的技术参考](reports/references.md) | 保留原始结论和固定版本依据，按当前产品需求另作选型 |
| 修改清单或交接 | [维护规范](MAINTENANCE.md) · [数据字典](SCHEMA.md) | [版本来源](baseline.json) · [交付核对](reports/delivery.md) |

下载仓库后可直接在浏览器打开 `exports/html/index.html`。保留整个 `html` 目录。使用浏览器查找编号或名称，并在页内跳转。代码托管页面可直接阅读下方 Markdown 分册。跨条目筛选时使用带中文表头的 CSV。

## 用一个例子走完验收

1. 从 [F21-031](features/F21.md#f21-031) **键盘移动会话顺序** 开始。同一置顶层级内至少有两行可移动。首项再上移、末项再下移都不应发请求。
2. 分别打开 [W09-106](interactions/W09-02.md#w09-106) 和 [W09-107](interactions/W09-02.md#w09-107)，核对上下方向、不可移动行、分区及保存过程。依据 [H114](reports/protocols.md#h114) 检查 `PATCH /api/v2/session-order`。同名会话要按目标区分，移动时保留隐藏位置。
3. 核对保存、刷新和并发冲突。单目标与跨目标都要验证。主线浏览器有命中断言，仍需区分服务写入、整批失败回滚和多端读回。Rust 组合包实测返回 [405](reports/gaps.md#obs-01)。
4. 在 [P5 的这项任务](gaps/P5.md#task-f21-031)检查 [F09-069](features/F09.md#f09-069) 和 [F21-133](features/F21.md#f21-133) 的前置能力。完成后在特性分支记录实现版本、验证范围和余下风险。

<a id="features"></a>

## 按业务找功能

每项功能只维护一份定义。下表统计登记的实现位置。两端均有、仅前端、仅服务或工具三列相加等于功能数。最后两列分别表示有生效交互、进入 Rust 开发队列，分别为 942 项和原有 940 项。新增两项个人偏好待分支复核。

| 业务域 | 功能 | 两端均有 | 仅前端 | 仅服务或工具 | 有交互 | Rust 任务 |
|---|---:|---:|---:|---:|---:|---:|
| [F01 服务启动与配置](features/F01.md) | 55 | 15 | 2 | 38 | 13 | 41 |
| [F02 Web 身份认证](features/F02.md) | 41 | 19 | 14 | 8 | 27 | 15 |
| [F03 账号管理](features/F03.md) | 50 | 37 | 7 | 6 | 42 | 41 |
| [F04 工作区与授权](features/F04.md) | 15 | 8 | 1 | 6 | 1 | 11 |
| [F05 SSH 环境管理](features/F05.md) | 66 | 33 | 13 | 20 | 37 | 49 |
| [F06 SSH 凭据管理](features/F06.md) | 25 | 15 | 3 | 7 | 18 | 22 |
| [F07 SSH 连接生命周期](features/F07.md) | 45 | 18 | 7 | 20 | 22 | 34 |
| [F08 Codex 后台接入](features/F08.md) | 43 | 7 | 0 | 36 | 0 | 31 |
| [F09 会话发现与目录](features/F09.md) | 85 | 25 | 41 | 19 | 70 | 39 |
| [F10 会话生命周期](features/F10.md) | 41 | 27 | 10 | 4 | 36 | 27 |
| [F11 目录与文件管理](features/F11.md) | 39 | 29 | 10 | 0 | 30 | 22 |
| [F12 消息发送](features/F12.md) | 33 | 22 | 11 | 0 | 30 | 16 |
| [F13 附件与图片](features/F13.md) | 29 | 14 | 15 | 0 | 26 | 14 |
| [F14 实时监控](features/F14.md) | 33 | 31 | 2 | 0 | 26 | 25 |
| [F15 人工交互](features/F15.md) | 71 | 53 | 18 | 0 | 54 | 44 |
| [F16 历史与阅读](features/F16.md) | 73 | 39 | 27 | 7 | 52 | 46 |
| [F17 内容展示](features/F17.md) | 52 | 22 | 30 | 0 | 52 | 21 |
| [F18 计划与目标](features/F18.md) | 115 | 87 | 19 | 9 | 99 | 98 |
| [F19 模型与账户](features/F19.md) | 34 | 25 | 6 | 3 | 28 | 28 |
| [F20 SSH 交互终端](features/F20.md) | 75 | 43 | 32 | 0 | 70 | 43 |
| [F21 个人设置与多端协同](features/F21.md) | 141 | 81 | 53 | 7 | 111 | 75 |
| [F22 通知与移动端](features/F22.md) | 59 | 17 | 28 | 14 | 48 | 30 |
| [F23 操作可靠性与安全](features/F23.md) | 61 | 30 | 10 | 21 | 26 | 46 |
| [F24 运维与发布](features/F24.md) | 161 | 26 | 12 | 123 | 24 | 122 |
| 合计 | 1,442 | 723 | 371 | 348 | 942 | 940 |

[全部功能表](exports/features.csv) · [前后端关联](exports/links.csv) · [500 项没有直接生效交互的职责](mappings/independent.jsonl) · [仍需另核的 7 处关联边界](mappings/review.jsonl)

<a id="interactions"></a>

## 按页面找交互

交互按页面单独编号。相同数字不代表相同业务。每 100 条分一册。原 7,118 条完整保留，补充 40 条，6 条旧交互标记已替换。全表 7,158 条，对应 8,398 条关联，其中 8,388 条生效。已替换的编号保留到后继的跳转。

| 页面或场景 | 生效 | 已替换 | 分册起始序号 |
|---|---:|---:|---|
| [W01 应用启动](interactions/W01.md) | 31 | 0 | [001](interactions/W01.md) |
| [W02 登录认证](interactions/W02.md) | 55 | 0 | [001](interactions/W02.md) |
| [W03 账户与找回](interactions/W03.md) | 188 | 0 | [001](interactions/W03.md) · [101](interactions/W03-02.md) |
| [W04 用户管理](interactions/W04.md) | 119 | 0 | [001](interactions/W04.md) · [101](interactions/W04-02.md) |
| [W05 设备登记](interactions/W05.md) | 105 | 0 | [001](interactions/W05.md) · [101](interactions/W05-02.md) |
| [W06 连接管理](interactions/W06.md) | 178 | 0 | [001](interactions/W06.md) · [101](interactions/W06-02.md) |
| [W07 工作台导航](interactions/W07.md) | 429 | 0 | [001](interactions/W07.md) · [101](interactions/W07-02.md) · [201](interactions/W07-03.md) · [301](interactions/W07-04.md) · [401](interactions/W07-05.md) |
| [W08 会话发现](interactions/W08.md) | 134 | 0 | [001](interactions/W08.md) · [101](interactions/W08-02.md) |
| [W09 会话整理](interactions/W09.md) | 268 | 0 | [001](interactions/W09.md) · [101](interactions/W09-02.md) · [201](interactions/W09-03.md) |
| [W10 会话生命周期](interactions/W10.md) | 327 | 0 | [001](interactions/W10.md) · [101](interactions/W10-02.md) · [201](interactions/W10-03.md) · [301](interactions/W10-04.md) |
| [W11 工作目录](interactions/W11.md) | 107 | 0 | [001](interactions/W11.md) · [101](interactions/W11-02.md) |
| [W12 消息阅读](interactions/W12.md) | 279 | 0 | [001](interactions/W12.md) · [101](interactions/W12-02.md) · [201](interactions/W12-03.md) |
| [W13 消息渲染](interactions/W13.md) | 200 | 0 | [001](interactions/W13.md) · [101](interactions/W13-02.md) |
| [W14 执行记录](interactions/W14.md) | 175 | 0 | [001](interactions/W14.md) · [101](interactions/W14-02.md) |
| [W15 消息输入](interactions/W15.md) | 231 | 0 | [001](interactions/W15.md) · [101](interactions/W15-02.md) · [201](interactions/W15-03.md) |
| [W16 附件与上传](interactions/W16.md) | 243 | 0 | [001](interactions/W16.md) · [101](interactions/W16-02.md) · [201](interactions/W16-03.md) |
| [W17 消息执行](interactions/W17.md) | 224 | 0 | [001](interactions/W17.md) · [101](interactions/W17-02.md) · [201](interactions/W17-03.md) |
| [W18 人工交互](interactions/W18.md) | 954 | 0 | [001](interactions/W18.md) · [101](interactions/W18-02.md) · [201](interactions/W18-03.md) · [301](interactions/W18-04.md) · [401](interactions/W18-05.md) · [501](interactions/W18-06.md) · [601](interactions/W18-07.md) · [701](interactions/W18-08.md) · [801](interactions/W18-09.md) · [901](interactions/W18-10.md) |
| [W19 计划与目标](interactions/W19.md) | 790 | 6 | [001](interactions/W19.md) · [101](interactions/W19-02.md) · [201](interactions/W19-03.md) · [301](interactions/W19-04.md) · [401](interactions/W19-05.md) · [501](interactions/W19-06.md) · [601](interactions/W19-07.md) · [701](interactions/W19-08.md) |
| [W20 模型与用量](interactions/W20.md) | 247 | 0 | [001](interactions/W20.md) · [101](interactions/W20-02.md) · [201](interactions/W20-03.md) |
| [W21 操作核对](interactions/W21.md) | 174 | 0 | [001](interactions/W21.md) · [101](interactions/W21-02.md) |
| [W22 实时同步](interactions/W22.md) | 224 | 0 | [001](interactions/W22.md) · [101](interactions/W22-02.md) · [201](interactions/W22-03.md) |
| [W23 独立终端](interactions/W23.md) | 676 | 0 | [001](interactions/W23.md) · [101](interactions/W23-02.md) · [201](interactions/W23-03.md) · [301](interactions/W23-04.md) · [401](interactions/W23-05.md) · [501](interactions/W23-06.md) · [601](interactions/W23-07.md) |
| [W24 系统与扩展](interactions/W24.md) | 794 | 0 | [001](interactions/W24.md) · [101](interactions/W24-02.md) · [201](interactions/W24-03.md) · [301](interactions/W24-04.md) · [401](interactions/W24-05.md) · [501](interactions/W24-06.md) · [601](interactions/W24-07.md) · [701](interactions/W24-08.md) |
| 合计 | 7,152 | 6 | [全部交互表](exports/interactions.csv) |

## 开发与验证边界

- **主线证据**　按[017 增量](reports/verification.md#rules-017)核对，7,152 条生效交互中，6,819 条已验证通过，333 条部分验证。1,442 项产品功能中，1,337 项部分验证，96 项仅静态核对，9 项受环境限制。历史统计见[ee625a36 验收记录](reports/verification.md#preferences-delta)。
- **Rust 快照**　935 项原始差距和 5 项新增差距均已排入 [P0 至 P6](reports/gaps.md)。[排序 405](reports/gaps.md#obs-01) 与[完整外观保存 422](reports/gaps.md#obs-02) 可在隔离组合包中复现。占位响应和预期拒绝仍需单独实现业务行为。
- **条件限制**　[大目录 409](reports/gaps.md#obs-03)、[组件声明](reports/gaps.md#obs-04)、[故障重连 429](reports/gaps.md#obs-05) 各有独立复现条件。Linux 上的模拟与短时负载数据不能推断实机兼容、线上容量或 24 小时加 72 小时的长稳结果。

[返回项目文档](../index.md) · [分类与编号](domains.json) · [源数据与维护流程](MAINTENANCE.md)
