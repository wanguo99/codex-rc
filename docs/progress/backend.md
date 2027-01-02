# Rust 后端进度与专项验证

[当前交接](backend-handoff.md)、[P5 总验收](backend-p5.md)和 [P6 总验收](backend-p6.md)列出进度、证据边界和剩余风险。

<a id="base-12"></a>
## 2027-01-01 · BASE-12 后端 023 收尾

[固定交付与复验记录](backend-023-final.md)使用主线 `2ab97024`、Rust 产品 `4130e02a`、验收脚本 `6d3eff3d`。待答详情隔离、上传中途撤权、批次设备及中断恢复已补齐。主线原版工作台与 Rust 单文件在隔离环境通过默认更新轮询与恢复提示 8 场、已读自然顺序 4 场和控制回包顺序 8 场。F24-021 据此恢复为已实现。

[后端功能台账](backend.jsonl)在 1,442 行内追加 31 条记录，涵盖 29 个清单受影响的队列项以及 F16-053、F24-112 两个首败。迁移队列 942 项中 937 项已实现，5 项部分实现。保留原始预取次数差异，迁移夹具已修正。离线质量检查 34 项通过，当时在依赖审计阶段退出 2。后续[同源候选](integration-four-builds.md) C/D 的完整工程与打包通过。真实目标与设备、长稳及正式收录待验。

<a id="base-11"></a>
## 2027-01-01 · BASE-11 联调 023 后端复核

[本轮交付与复验入口](backend-023.md)记录模型目录续页、额度读取、导入恢复、输入路由、终端粘贴、已读时序与更新轮询。产品固定在 `fd92834f`，主线参考 `100b6b2e`。联调 023 的 B/D 结果、首版单文件的完整矩阵及补正后的专项分别列证。

[后端功能台账](backend.jsonl)按原编号追加证据。942 项中 936 项已实现、6 项部分实现。F24-021 在原版工作台停服测试中未达到自动提示的可见性要求，退回部分实现。显式复核登录通过，自动路径仍待验。另五项保留既有平台限制。

<a id="base-10"></a>
## 2027-01-01 · BASE-10 接续与联调 019

主线 100b6b2e 经 360fdc31 合入。已复核 H079 六项关联、登录和工作台恢复、损坏批次读取共十项，保留 017 以前的历史定位。原版与 Python 保持主线实现，分支只改 Rust 和验收工具。参见[本轮来源、产品与验证边界](backend-019.md)及[后端交接](backend-handoff.md)。

<a id="base-09"></a>
## 2027-01-01 · BASE-09 联调 017 整改

以主线 `8e1e7347` 的 [017-rules] 固定定义，通过 `e38585db` 合入后端。首次程序 `fa859f2f` 的 H029 并发诊断未通过，后端修复后重新固定产品 `b00e167afdefe6ac8872d276bbf262981dcf5495`。范围为 Linux x64 服务端、Linux 与 Windows SSH 目标。无部署或正式发行。见[整改台账](backend-017.md)、[全域复核](backend-017-coverage.md)、[共同责任](backend-017-shared.md)、[代码质量](backend-017-quality.md)。

<a id="base-08"></a>
## 2026-12-30 · BASE-08 最终回归与交接

[开发基线升级 8/8](backend-baseline.md#base-08-接收端最终回归)。主线输入 `315a1e8b`，接收提交 `c8e29306`。以该提交重新构建原版 Web 及 A、C，独立 Rust 单文件与 C 的程序和包信息逐字节一致。Rust 0.0.4、原版 Web 0.0.5。未部署或发行。

- 完整矩阵 235/235 首轮通过，双端覆盖 114/114 个 HTTP 操作，仍有 48 个操作的状态码集合不同。H029 的旧待办计数和 H054 的损坏批次差异仍在。
- 离线质量检查 34/34 通过，工作台 406/406。Rust 499 项通过、4 项默认忽略。Python 核对 104 个模块共 1,011 项，含 10 项跳过。断网缺少 Python 和生产 npm 可信审计，退出 2。许可仍需人工复核。
- 个人库 3、7 升到 8，旧版拒绝直接降级，快照回退成功。用 Python 合成数据库副本（版本 21～25）演练显式离线导入，私有更新切换 26/26，Linux 同机移交通过。
- [台账](backend.jsonl)的 942 项已全部复核，937 项已实现、5 项部分实现。实机缺证和暂缓长稳见[剩余工作](backend-baseline.md#跨平台与剩余工作)。回退点 `dc3b2d55`。

<a id="base-07"></a>
## 2026-12-30 · BASE-07 开发分支快进

[单向合入](backend-baseline.md#base-07-单向合入后端开发分支)从 `dc3b2d55` 到 `10e4be5a`。已按来源复核清单、接口契约、台账、离线回执和提交范围。第 6 阶段的合成验收结果按固定程序及 Web 解读。当前 942 项中 937 已实现、5 部分实现，待复核 0 项。56 项有本次增量证据，886 项保留原记录，另有 2 条队列外补证。

**当前兼容性**　根 README 的手动排序 405、设置 422 和文档索引的第 65 阶段均为历史说明。当前原版 Web 验证单目标和跨目标手动排序、完整设置面板保存均返回 200。原 84 阶段已经完成，交接以[本轮进度](backend-handoff.md#当前交接)为准。

<a id="base-06"></a>
## 2026-12-30 · BASE-06 原版工作台与两种后端

[开发基线报告](backend-baseline.md)记录从 `dc3b2d55` 单向引入 `e31dde22`、再追加 `315a1e8b` 的来源、配置、构建及复验。原 84 阶段按当时的清单保留。本轮从 BASE-01 计数。Rust 0.0.4、Web 0.0.5、中央库 25、Rust 个人库 8。两种后端分别独立运行，Rust 没有调用 Python 代办业务。

第一版按稳定 F 号复核 27 项定义变化和 4 项仅交互变化，另给 F01-027、F21-116、F21-136 追加直接验证。34 条新记录分属程序实现和脚本修订的实际提交，均使用 `e31dde2249a107a20e47bc8c76e585458bb7c596` 的 Web、Python、清单和 v2 契约。未更改导入字段、原评审和旧证据。原 P6-10、首版和当前版的核对命令见[交接步骤](backend-handoff.md#1-核对分支和当前批次)。

| 提交 | 核对内容 |
| --- | --- |
| `1db7ead5` | 固定 A、C 和独立 Rust 程序。对照计划、清单事件、偏好等待、构建、升级、恢复和回退 |
| `02c1cb1d` | 已读协调器分包、TLS 完整响应、私有 C 前版签署的独立核对 |
| `bacdd43d` | 单独定位列表折叠与阶段详情。断网单测容器挂载只读 Devtool |
| `551983a6` | 由 Git 输入重算框架镜像依据，核对集成报告、镜像及受测程序的配对关系 |
| `a7ac0644` | 检查 Python 帮助命令、维护命令退出状态和两端共用的基础镜像 |
| `2b235c16` | 复核 F24-094。锁定 0.35.14，核对三代台账和按提交区分的 A/C 回执，处理中断与容器回收 |
| `59de606a` | 采集器独立核对主线 OpenAPI 与 F24 源文件，拒绝连同摘要一起替换 |
| `87275764` | 保护账号切换时的终止原因，逐条核对每次操作的失败记录和审计。F07-041、F08-029、F08-035 |
| `c654bc63` | 重连等待写库期间区分账号变化、路由就绪和撤权。F07-013、F07-041、F08-027 |
| `e99790ce` | 同一固定程序，单独核对筛选和重载前后的行时间读取。F09-069、F09-082、F21-030 |
| `1c646a0f` | 空闲密码连接也核对目标授权，撤权后记录终止原因。F04-010、F07-014、F07-041 |
| `e7e7d467` | 自动发现绑定实际订阅页面和登录。F09-006、F09-009、F14-004、F14-006 |
| `2f7e0e27` | 同代次与退役后的操作回执、重载后的首个更新请求。F23-017、F23-028、F23-057、F24-010、F24-012、F24-019 |
| `2afa50f6` | 筛选排序重载后核对完整手动次序，再放行行时间请求。F09-069、F09-082、F21-030 |
| `3621ea5e` | 先绑定全部合成 SSH 监听，再选择独立 HTTPS 端口。F07-029、F07-030 |
| `6268b7ad` | 独立质量检查使用主线全量 Python 模块运行器，核对发现、执行、跳过及摘要。F24-103 |
| `bf49fd6a` | 确认登录首读和面板复读，双端各保存一次并重启核对。F21-001、F21-005 |

第一版 Linux x64 单文件 SHA-256 `0c201a01c739cc6da7227170e7f2c2647391c97d8783d097923cdec347d184e8`。首轮 235 组有 3 组未通过，同一程序按原失败组串行补测通过，严格汇总退出 3。第二轮完整 235 组一次通过，汇总退出 0。两端 114 条 HTTP 操作均有实际成功响应校验。完整 H016 仅写一次。保留 H029、H054、旧版冒烟、计划等待、关停及质量检查的原始结果。[验收步骤及边界](backend-baseline.md#base-06-双后端验收)区分复测、原生双客户端、模拟及交叉构建。

第一版记录固定在 `61ff1bda`。主线第二版的清单增量只有 F24-094，同一编号按两版分别核对。工具原版宿主任务中断复验 32/32，离线适配器合成任务配实际容器 8/8，两次工作台真实编译中断后均确认回收并重试成功。工具退出 2 时须区分输出锁占用和依赖审计缺证。详见[主线增量](backend-baseline.md#主线增量)。

本次实测另发现账号转回原工作区时可能被迟到的目录结果改记为授权变化。`87275764` 只调整 Rust 已失效连接对扫描结果的处理。双端核对三个操作与代次，Rust 核验前两条操作各一条账号变化审计，第三条无错误。保留原始失败，详见[账号切换与目录扫描](backend-baseline.md#账号切换与目录扫描)。

显式重连还有一处独立的计时问题。完成账号核验后若在等待写锁时换号，`c654bc63` 保留账号变化原因。撤权仍优先，合法路由就绪保留本次重连的代次。合成写锁三组各跑十次通过，详见[上线前的回归](backend-baseline.md#重连上线前的账号变化)。

筛选拖动在 Python 上可能取消仍在开启的合成历史通道。手动排序前和重载后分别读取两个目标的首条时间响应，核对新页面、设备、代次和线程归属。5 组串行专项通过。原始握手异常和延迟诊断单列于[排序专项](backend-baseline.md#筛选排序和历史通道)。该次采集的四个失败及两次补测见[原始回执](backend-baseline.md#筛选专项修订后的独立采集)。两端均可在特定响应顺序下触发[二次阅读漏调](backend-baseline.md#二次阅读与排序回执)。未改原版 Web。

空闲密码连接按当前目标授权退役，拒绝操作的记录继续保留。[持续与短暂降权](backend-baseline.md#授权变化与回执可见性)分别检查无代次时隐藏、显式重连后拒绝和原代次在线时拒绝。工作台只用[实际订阅设备](backend-baseline.md#订阅设备与自动附着)驱动发现。接替页重新核对线程，登录本身可以维持 SSH，但不会替代已过期的订阅。

本轮受测应用取 `2f7e0e27`，采集先用 [`2afa50f6`](backend-baseline.md#筛选重载时的行时间请求)，再用 [`3621ea5e`](backend-baseline.md#恢复授权夹具的独立端口)，最终以 `bf49fd6a` 复验[外观首读](backend-baseline.md#登录首读与外观面板)。Linux x64 独立构建与 C 的程序及包信息逐字节相同，程序 SHA-256 `7a2a845b20d987f7bc502237d778f4c76a17a327a17655fe5eae0ae04ff085d3`。两端各验 221 个原版 Web 文件，更新页面重载核对新文档的首个状态请求。详见[更新回执](backend-baseline.md#更新页面首个状态请求)及[复现步骤](backend-baseline.md#当前版本复现)。

独立质量与配置 C [按模块核对](backend-baseline.md#质量入口按模块运行原版后端测试)，104 个模块、1,011 项（其中 10 项跳过）的用例和跳过摘要一致。保留原写锁、离线账号和商业界面失败。新版独立质量检查首轮触屏排序超时，复跑工作台 406/406、34 组离线检查全部通过。Rust 499 项通过、4 项默认忽略。总入口因 Python 和生产 npm 可信审计缺证而退出 2。完整矩阵按[每次采集](backend-baseline.md#固定程序的完整矩阵)分别记录失败、补测和严格汇总。`bf49fd6a` 的全新矩阵 235/235 一次通过，严格汇总退出 0。双端覆盖 114/114 个 HTTP 操作，48 个状态码集合存在差异，H029 旧待办计数和 H054 损坏批次继续按场景单列。

BASE-06 在 1,442 行内追加 65 条、58 个不同 F 号、375 处定位。队列内 63 条，涉及 56 个编号、363 处。F07-014、F21-005 在队列外各补证 1 条、6 处。累计复核 942 项，1,138 条更新、3,276 处定位，937 已实现、5 部分实现。Windows x64 与 Apple Silicon 仍缺实机，24 小时基准、72 小时长稳暂缓。5 份标准许可文本还需人工核对。未部署、创建标签或发布。

<a id="main-9b68fa97"></a>
## 2026-12-29 · 主线计划上报与偏好读取增量

实现 `5fb81176125b6ceb046cccdc731202c104da8071`。共同祖先 `96bfb982` 至 `origin/main` 的 `9b68fa976d734ff71ae3ac42d74d9a41b14510c9` 有 15 个新提交，7 个涉及产品代码。核对了 3 个后端提交及相关前端变化。保留产品 `ee625a36` 和统一清单 `96bfb982`，未合并主线。测试时通过 git archive 单独导出参考，原版前端、Python、主线测试、生成类型和契约未动。Rust 仅在内存里记录原生报告号及错误原因。

| 主线 | 功能 | Rust 行为和验证范围 |
| --- | --- | --- |
| `40cd74db` | F18-012、013、014、016 | 只有合法非空清单能替换当前进度和加密记录。换轮、关闭重接、同名其他账号、删除标记和写入积压分别验证。 |
| `d2da14d9` | F18-012、015、060、061、113 | 500 项、单项 4096 字符、总计 200000 字符。每次匹配本轮的原生上报分配独立的 `planReportId`，`planIssue` 仅限计划详情。重复内容可确认，非法上报保持修订及确认时间。方案变更不代替阶段回报。 |
| `6cf115d1` | F21-018、021、022 | 普通身份读沿用独立互斥，额度查询阻塞时两个设备共享一次核对。含排队达到 2 秒的 GET 仅记三项耗时，取消路径覆盖，进程内 30 秒限记一次。客户端 15 秒超时及 2 秒后补读一次仍属主线 Web。 |
| `c6741182`、`3154bc26`、`3e83892a`、`f55694f5` 及上述提交的界面部分 | F09-079、080，F15-015、016，F18-011、109、112，F21-032，F22-037 | 尺寸、折叠、会话高亮、焦点、提问布局及重试在独立主线 Web 核对。F18-112 另核方案与清单分离。冻结版页面仍按原行为运行。 |

**差异和原始失败**。修复前同输入下 Rust 清空空表、丢弃 101 项及 1001 字符、接受纯空白。主线 Python 保留旧进度并给出原因。修复后两套参考各自保留原断言。新浏览器专项最初在两端的 `waiting for report` 失败。重新生成消息收到 confirmed 后，刷新控制快照期间回落到普通目录，缺失活动轮次使页面提前显示“本轮已结束”。Rust 仅在目录实时核验及已接入根会话均为活动、身份相同且未释放时补入轮次和起始时间，保留目录原有发送限制。主线 Python 同一断言仍失败，未修改参考或放宽测试。

**隔离实测**。Linux x64 断网构建，Rust 0.0.4，Web 0.0.5。原版开发构建、格式、严格 Clippy、354 个 Rust 测试和中央库 schema 通过。主线 Python 50 项、主线 Web 类型和构建、会话列表 74 项、Chromium 工作台前五段通过。Python 和 Rust 各用临时状态、证书、合成账户、独立回环端口、SSH 和原生协议夹具。两套参考的计划、历史及偏好读专项通过。临时嵌入主线 Web 的 Rust 进程以首页 SHA-256 核对静态资源，两个 Chromium 上下文实测取消、一次确认、重复报告、无效保留、101 项和换轮通过。此临时构建不供安装或部署。

```bash
ref=9b68fa976d734ff71ae3ac42d74d9a41b14510c9
bash scripts/container-build-rust.sh dev
bash scripts/verify-rust-container.sh schema
bash scripts/verify-rust-container.sh task_progress plan_history preference_latency
bash scripts/verify-rust-container.sh --reference "$ref" task_progress plan_history preference_latency
bash scripts/verify-rust-container.sh --reference "$ref" usage preferences plan_review plan_release plan_tool adoption
bash scripts/verify-rust-container.sh --reference "$ref" unit test_plan_history test_plan_proposals test_plan_workflow test_preference_slots test_management.UsageTests.test_preference_account_does_not_wait_for_quota_and_coalesces_reads
bash scripts/verify-rust-plan-browser.sh "$ref" --case rust
# 以下为保留的主线参考失败
bash scripts/verify-rust-plan-browser.sh "$ref" --case python
```

主线参考的 `collaboration first_mode serial_messages preference_wait`、冻结参考的 `active_catalog attachment_order` 通过。容器内 `catalog_pages` 的浏览器子例找不到 node。保留该失败，改用本机隔离命名空间及 Playwright 缓存重跑同一脚本，Python 和 Rust 的 10 对场景全部通过。首次编译期间历史模块修改尚未完成，出现 Rust 类型错误和格式差异，整合后完整开发构建通过。浏览器入口的首次隔离挂载缺少只读目标目录，修正后完整脚本重新构建并通过 Rust 场景。

主线独立前端副本执行 `node --test --test-concurrency=3 tests/workspace/{plan-mode,task-progress,session-preferences,session-actions,session-selection,mobile-interactions}.mjs`，模拟接口 155/156 通过。保留 `session-selection.mjs:210` 长按置顶排序等待 5000 毫秒超时。单例重跑 1/1，通过整文件重跑再次观察到相同超时（11/12）。未调整断言。后续需在真实服务的跨目标排序场景独立核对。

12 个 F 号追加证据，含队列外 F21-018。11 个队列内功能沿用原状态，累计仍为 776/942。P4 审计 670 项通过，至 P5-07 的 788 项有 873 条记录及 2033 处源码定位。P6 全量审计依然在 F21-001 缺记录处失败。回退可在隔离副本按 `7f405113` 重建，数据库版本未改变。旧代码无法显示超过旧限制的清单，回退前需保留新版私有状态副本。H054 历史差异、Windows x64 和 Apple Silicon 实机、24 小时基准与 72 小时长稳继续单列。

<a id="p5-08"></a>
## 2026-12-29 · P5-08 完整设置与新增聊天偏好

### 逐项复验与补正

实现 `de5857f7c51deaf00f934152900e9787031c4be4`。原序号 789–808 加 F21-140、F21-141 共 22 项，另补 F14-014、F16-040 与 F21-062。累计复核 810/942，801 已实现，9 部分实现，132 未进入本轮，待收尾 141。保留初次记录，以下为本次验收依据。

- **同代次身份**　挂起第二个目标最后一次身份核对，在第一个目标的另一读取中观察到无法确认的账号。首次 Python 409、Rust 200。Rust 现在按同一连接的探测开始时间合并两类最新证据，只用于拒绝过时授权，写前和提交前均核对。两端重试均返回 409 STALE_SCOPE，两库写入前后未新增偏好，代次和通知计数保持。后续新请求才可提交。探测计数首测为 3、2，定位到读通知时新建 WSS 另触发各一次核对，现先严格核验请求期间为 2、1 再单独读取计数。
- **外观与个人库**　修正重复索引 settings。五个布局字段统一在独立表解析、比较和回读，省略继承、空集合清空、提交失败整组回滚。返回持久化结果。原版 H016 两端一次 PUT 均 200，1 版重启仍在，H114 单目标与双目标均 200。三处旧项补证包括同主体布局帧、原版同步开关与旧页读写拒绝、恢复同步后滚动、私有库建表和真实 v7 回退。终端失败与同槽替换均不推进旧确认，不自动接入。
- **通知与浏览器**　排队、在途撤回、票据和延后删除都绑定原用户、工作区、目标和会话。独立 TLS 回环验证同名离线静音、四类事件与备用渠道。原版浏览器验证主题、状态顺序、正文 68% 宽度与居中、完整渲染不越过预取页、全局提问转会话内回答、离线静音、跨端菜单与丢回执、三个阶段顺序、左滑、八种按钮集合及粘贴偏好。丢回执分为相同与另一设备覆盖两种，均仅一次 PUT，后者保留草稿。编辑不增加管理回执或原生写入。首轮历史计划断言使用了新主线提示，在冻结版超时。改为检查其“上次阶段”结构、三行原始序号和无本轮清单。首次全屏沿用普通视图 padding 断言超时，按原版 reading.mjs 测实际气泡宽度和中心坐标后通过。

Linux x64 隔离调试构建 SHA-256 `e47da20a659b7cef01abc83be152107aab542324cc2add542682d805b72cf4a8`。并行整合期间通知调用参数未齐导致编译失败，接入三处调用后格式、Clippy、356 个 Rust 单测、开发编译、schema、64 个 Python 参考用例和变更脚本 Ruff、Node 语法、Prettier 通过。双端均使用临时状态、证书、合成 SSH、独立账号和回环端口。按 [P4 复现](backend-p4.md#复现) 设置隔离 runner 和 RC、DIST。

```bash
bash scripts/verify-rust-container.sh cargo fmt clippy all build
bash scripts/verify-rust-container.sh schema
bash scripts/verify-rust-container.sh unit test_personal_sync test_session_order test_notifications test_preference_slots test_thread_cleanup
bash scripts/verify-rust-container.sh appearance_panel session_menus order preference_cleanup
bash scripts/verify-rust-container.sh push
for test in appearance_browser chat_controls terminal_browser terminal_poll terminal_slots; do
  "${runner[@]}" .venv/bin/python -B "scripts/test_rust_$test.py" "$RC" --dist "$DIST"
done
"${runner[@]}" .venv/bin/python -B scripts/test_rust_workspace_presence.py "$RC" --dist "$DIST" --case layouts --case mutes
"${runner[@]}" .venv/bin/python -B scripts/test_rust_reading_position.py "$RC" --dist "$DIST" --case disabled
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
"${runner[@]}" .venv/bin/python -B scripts/test_rust_personal_rollback.py "$RC" --dist "$DIST" --previous "$PREVIOUS"
```

`PREVIOUS` 是在隔离目录从 `225e08021ab950b3e31ae97158478b52a2b13f9a` 导出的 Rust 源码与原版 Web，用相同断网镜像构建并只读映入验证命名空间的旧程序。首次挂载被根和临时目录覆盖，下一次目标为只读目录。改在临时文件系统建立后单独映入，旧程序生成私有 v7 库，新程序只读检查不改库，升级至 v8 后旧程序拒绝打开。恢复到独立目录的停服前整套副本后旧程序可读原修订、顺序及静音。保留新状态，不用旧程序写新库。本批代码回退点 `f63cc46b` 已支持 v8。手机为 Chromium 视口，SSH 与通知渠道使用夹具。P5 总验收留第 74 阶段。H054 原始差异与 Windows x64、Apple Silicon 实机缺证保留。24 小时基准与 72 小时长稳暂缓。

### 初次记录（保留原结果）

修复 Rust H016 完整设置保存的合法请求 422。`chatSwipeLeft` 与 `chatButtons` 使用严格校验并通过个人库 `chat_controls` side table 持久化；个人库追加到版本 8，旧客户端省略字段时沿用既有值，显式空数组仍可清空。旧 `appearance.data` 不写入布局字段，读取时在同一查询快照中合并菜单、计划顺序和聊天控件。首个设置快照只建立 side table，不向已打开工作台发送额外失效事件；后续菜单、阶段、聊天控件和勿扰变化按当前主体/工作区发送修订通知。

验证：断网容器 `cargo fmt`、全目标 Clippy、开发构建通过；偏好单测 7 项通过；隔离 `test_rust_session_menus.py --case menus` 与 `test_rust_workspace_presence.py --case layouts` 的 Python/Rust 场景均通过，Rust layouts 通过 10 个 v2 HTTP 操作模型校验。未触及前端、Python 后端、主线契约或真实状态。Windows/Apple Silicon 实机、完整 P5 回归、24 小时基准和 72 小时长稳仍未执行。

<a id="p5-09"></a>
## 2026-12-29 · P5-09 跨目标事务与跨端同步复核

### 2026-12-29 第 71/84 阶段复核

实现 `2824c1a0b392b4aa5ae07c819a86ae7b83405dcd`。原序 809～813 共 5 项。P5 复核并实现 145/150，累计复核 815/942，已实现 806、部分实现 9、未进入 127、待收尾 136。版本仍为 Rust 0.0.4、Web 0.0.5。

- F21-128　原 Rust 的替换写绕过第二行 UPDATE 触发器，实测 Python 503、Rust 200。改为同一中央事务内带原修订条件的原位写，检查受影响行数与回读修订。单目标写回前也要核对最新原生账号观测。双端首次插入、已有行更新和延迟外键提交失败均 503，另一设备的内容与通知计数不变。反向同修订并发各有一笔 200 和一笔 409，成功写保留原行号。Rust 两个端点遇静默忽略的更新均 503。
- F21-093、F21-139　原版 Web 两个 Chromium 上下文保持菜单和订阅，触屏视口改常用、桌面改全部，四项预览与全量相符。计划浮窗三种顺序共用修订通知，另一页重读。两端各连续两轮通过，每轮 5 次修订、2 次正文增量，第三用户无通知。合成投递检查 19 种操作，调整计划顺序保留原提醒。
- F22-025、F22-026　跨页勿扰关闭已有弹窗与红点，旧 GET 在新修订后送达时只补读一次，期间观察 DOM 无复活，取消勿扰后原问题仅答复一次。双端各两轮通过。写锁延迟清理、原生换号同 ID、不同所有者与离线归属均通过，匹配删除仅增加一次修订，已删除项重新登记 409。菜单、勿扰、清理各核验 10、10、17 种 v2 操作。

```bash
bash scripts/verify-rust-container.sh cargo fmt clippy build preferences
bash scripts/verify-rust-container.sh cargo notifications operations::management::cleanup
bash scripts/verify-rust-container.sh unit test_session_order test_commercial_runtime_events.RuntimeEvents.test_shortcut_order_syncs_to_both_devices_without_invalidating_reminders test_commercial_runtime_events.RuntimeEvents.test_mute_changes_reach_only_the_owners_devices_without_revealing_sessions test_personal_sync test_notifications test_thread_cleanup
bash scripts/verify-rust-container.sh order preferences preference_wait preference_cleanup cleanup_shutdown
bash scripts/verify-rust-container.sh --reference 9b68fa976d734ff71ae3ac42d74d9a41b14510c9 order preferences preference_wait
bash scripts/verify-rust-container.sh push
bwrap --unshare-net --ro-bind / / --tmpfs /tmp --dev /dev --proc /proc -- bash .local/verify/check menu_sync mute_sync
bwrap --unshare-net --ro-bind / / --tmpfs /tmp --dev /dev --proc /proc -- bash .local/verify/check node --test-concurrency=2 tests/workspace/session-menu.mjs tests/workspace/session-preferences.mjs tests/workspace/task-progress.mjs
```

Rust 专项 9 + 10 + 2、Python 59、前端领域 54 项通过。原版 `scripts/probe-browser-receipts.py -k test_session_menu_between_mobile_and_desktop` 在断网临时环境通过。冻结及主线 Python 排序与偏好专项通过。调试二进制 SHA-256 `48d80ad3c82954eeefe419376ed63cbda0cff86c0bcf7b987fe22ee7fc01ccb5`。Ruff、Node 语法、Prettier 与差异检查通过。

保留夹具初测失败。菜单导航误判、拦截已读 PATCH、缺少默认字段和勿扰输入框等待、重复处理路由均已修正。未连接外部推送、真实目标或预览服务。无库升级，回退用 `09717ac4` 与其隔离备份。实机与长稳缺证延续至联验。

### 初次记录（保留原结果）

复核 F21-093、F21-128、F21-139、F22-025、F22-026。现有 Rust 实现已覆盖同主体外观修订通知、菜单和阶段顺序 side table 回读、排序整组事务、并发冲突回滚、勿扰归属登记及删除清理；本阶段未新增代码。服务端核心路径通过，真实 Rust 服务驱动两个浏览器保持菜单/计划浮窗的端到端自动刷新仍未验，不将其记为完全闭环。

隔离双端专项通过：`test_rust_session_menus.py --case menus --case isolation --case atomic`、`test_rust_order.py --case order`、`test_rust_push_delivery.py`、`test_rust_preference_cleanup.py` 及 `test_rust_terminal_poll.py --case one_shot --case observe`。Rust 菜单、排序和观察分别通过 5、10、4 个 v2 HTTP 操作模型校验。未执行真实设备、Windows/Apple Silicon 实机和长稳测试，原有 H054 损坏批次等历史差异保持。

<a id="p5-10"></a>
## 2026-12-29 · P5-10 个人库忙时整组复核

### 2026-12-29 第 72/84 阶段复核

实现 `674742631585d94ad66504a05551ccda771b1717`，原序 814 F21-132。P5 复核并实现 146/150，累计复核 816/942，已实现 807、部分实现 9、未进入 126、待收尾 135。保持 Rust 0.0.4 和 Web 0.0.5。

- 只读删除核查每次重新检查文件权限，各目标共用同一快照。仅个人库返回精确 SQLITE_BUSY 时回滚中央事务，在锁外等待 50、200 毫秒。每轮复核全组身份、连接、授权和修订，目录只在最初查一次。个人库持续忙原 Rust 503 为 `SERVICE_UNAVAILABLE`，Python 503 为 `HTTP_503`。排序和偏好现均返回后者、个人数据不可用提示及请求号，非私有文件同样拒绝写入。
- 双端通过文件开关事件确定检查时点。第二轮延迟期间仍可零等待取得中央写锁，持锁越过旧 75 毫秒预算，在第三轮前释放锁。每个目标的修订和通知计数各增加一次。耗尽三轮无补写。第二目标撤权 404，换号 409，前者两端均移除该目标，后者 Python 保留连接并更换作用域，Rust 退役原连接。只检查仍在场目标的最终计数，逐帧检查被移除前也没有增长。
- 第二目标并发存已读或出现持久删除标记均 409，保留先完成的有效写入。修订冲突时 Python 已重开个人库，Rust 在中央修订检查失败时即返回。最初夹具在原生请求计数中间新建工作台导致读数 3/3 而预期 2/2，改为重试期间直接核对中央行，前后另查 WSS 计数，保留精确原生请求次数。

```bash
bash scripts/verify-rust-container.sh cargo fmt clippy build preferences
bash scripts/verify-rust-container.sh unit test_session_order test_preference_slots test_personal_sync
bash scripts/verify-rust-container.sh schema
bash scripts/verify-rust-container.sh preferences preference_wait order order_wait order_revocation order_conflicts
bash scripts/verify-rust-container.sh --reference 9b68fa976d734ff71ae3ac42d74d9a41b14510c9 preferences preference_wait order order_wait order_revocation order_conflicts
```

Rust 9、Python 39、schema 以及冻结与主线双端专项通过，新增三组各校验 7、7、8 种 v2 操作。调试程序 SHA-256 `b2bcb9a02fc78657edc003663ed4c652e7f0b8295a20e549ebd484770d3592dd`。Ruff、格式、Git 差异核对通过。无新迁移，隔离回退用 `537a088c` 与原备份。未操作真实目标、预览或生产。Windows x64 和 Apple Silicon 实机仍缺，长稳暂缓。

### 初次记录（保留原结果）

复核 F21-132。排序和偏好写入在个人库明确忙时退出主库事务，按有界等待重新核验；现有专项确认目录不重复唤醒、忙失败不写入、撤权/账号变化不补写。`test_rust_preferences.py` 的 Directory、marker、logout、account、revision、order 场景及 `test_rust_order.py --case order` 均通过，容器构建无需新增依赖。

本阶段仍保留 F21-128 第二个持久化 INSERT 失败后的通知计数专项、F21-126 第二目标账号观测竞态和真实浏览器端到端排序证据为后续 P5-11/P5-12 风险，不将 Python 主线测试折算为 Rust 证据。

<a id="p5-11"></a>
## 2026-12-29 · P5-11 排序回执与通知隔离复核

### 2026-12-29 第 73/84 阶段复核

实现 `7946b5e9e2013e4363458c8ba9142c4f59b5b6ea`。原序 815 F21-133 及历史部分项 F09-078。P5 已复核并实现 147/150，累计复核 817/942，已实现 809、部分实现 8、未进入 125、待收尾 133。Rust 0.0.4、Web 0.0.5。

- 写入前仍可取消。提交开始后，由服务跟踪至 SQLite 给出结论并发布变化。工作台版本快照与整组偏好计数更新互斥，计数更新后才唤醒。只保护同步内存操作，等待 SQLite 和原生读取时不占此锁。
- 原调试程序 `b2bcb9a0` 在中央库读锁阻塞 COMMIT 且 HTTP 取消后，解锁已写两行，另一页计数仍为 0/0。新程序 `eeb579b8aaa7f757d177f9b2e13b4e61e2966d5d08d319b045b4a5fa53c22ac4` 与 Python 都在解锁后收到完整 1/1，首次通知即可读到两笔提交，未收到半组。耗尽中央锁返回 503、零行、无通知。独立进程零等待只读确定 SQLite PENDING 时点，避免同进程读锁共享。Rust 另测断联取消未提交工作、到期不丢弃在途提交。
- 三目标同名线程按请求顺序返回完整快照，隐藏项、已读和置顶保留，最后持久修订 4/4/6，当前连接通知计数 4/4/3。末项旧修订 409，计数和数据不变。夹具初测将接入与重连的目录探测计入写入，已分段核对完整请求。初版同进程锁探针会复用读锁，已独立探测。
- 原版 `order-sync` 与 Chromium 长按触摸均通过两端。触屏与桌面各自保留显示方式，另一页在 WSS 后按目标读回，桌面切回手动即同序，键盘回移后重载一致。两次 PATCH、各两次修订，无原生写或恢复。触摸由 Chromium 注入，实体设备未验。

```bash
bash scripts/verify-rust-container.sh cargo fmt clippy build preferences events::feed runtime::tests reads::budget
bash scripts/verify-rust-container.sh unit test_session_order test_personal_sync test_preference_slots
bash scripts/verify-rust-container.sh schema
bash scripts/verify-rust-container.sh order preferences preference_wait order_wait order_conflicts order_revocation preference_cleanup workspace_frames
bash scripts/verify-rust-container.sh order_receipts order_publication
bash scripts/verify-rust-container.sh --reference 9b68fa976d734ff71ae3ac42d74d9a41b14510c9 order_receipts order_publication
bwrap --unshare-net --ro-bind / / --tmpfs /tmp --dev /dev --proc /proc -- bash .local/verify/check order_sync
bwrap --unshare-net --ro-bind / / --tmpfs /tmp --dev /dev --proc /proc -- bash .local/verify/check node --test-concurrency=2 tests/workspace/session-selection.mjs tests/workspace/preferences-commands.mjs tests/session-list-store.mjs
```

Rust 10 + 6 + 2 + 8、Python 39、前端领域 66、schema 及依赖专项通过。三目标、阻塞提交和浏览器各校验 11、7、8 种 v2 操作。原始 `scripts/probe-browser-receipts.py -k test_session_order_between_mobile_and_desktop` 断网通过。格式、Ruff、Node 语法、Prettier、Git 差异核对通过。无库变动，回退点 `ffc6e33c`，回退后应主动重读偏好。实机和长稳未补证。

### 初次记录（保留原结果）

复核 F21-133。`test_rust_order.py --case order` 已验证多目标响应保持请求顺序、成功提交后各目标修订推进、并发失败不写入以及无原生副作用；Rust 通过 10 个 v2 HTTP 操作模型校验。`test_rust_workspace_presence.py --case layouts` 继续通过跨设备外观修订帧和回读。

限制：尚无精确注入第二个 `central_preferences` INSERT 失败并同时核对第一目标回滚、通知计数不增加的 Rust 专项；F21-126 的第二目标原生账号观测竞态及真实浏览器端到端排序 UI 仍待补。该阶段不把这些未执行场景记为通过。

<a id="p5-12"></a>
## 2026-12-29 · P5-12 P5 总验收与交接

### 逐项复验与同候选回归

- [P5 总验收及复现](backend-p5.md)列出构建摘要、每个 H 号双端状态码、原始失败、分组重跑和交叉平台证据。P5 已实现 150/150。累计复核 820/942，已实现 814，部分实现 6，未进入本轮 122，待收尾 128。
- `bdf8b596` 核对 F21-030、F21-031、F21-116，覆盖筛选可见行、键盘分区、延迟修订与已读取消，补充关停故障。构建和验证临时文件从 `3c70ecf8` 起使用选定私有目录。原生 CLI 固定入口由 `96324e10`、`27d2dac6` 仅在断网容器映射。正式核对使用原生 Unix 传输和回环代理两种方式。
- `788d24cd` 使用真正的 H114 写入、另一设备读取及真实旧程序的 405。`4fe6e774` 仅在同一操作、同一配置和已验证的旧连接刚记录传输丢失时允许所有者显式重连。撤权、换账号、手动断开和配置变化仍阻止连接，另补 H040 有效票据响应。
- 最终 Linux x64 优化单文件与所有采集摘要一致。196 组首次通过 195 组，重跑 Python 退避断连组后通过。P0 至 P5 双端 HTTP 检查为 45、25、16、26、24、14 项。358 项 Rust 单测、Python 998 通过另 9 项跳过、冻结工作台 397 项和主线独立副本 406 项。双客户端待审批、问题重放与完成同步通过。旧探针失败、H054 损坏批次差异、合成测试和实机缺证见报告。
- 以 P4 和个人库 7 分别验证升级、拒绝倒读与程序和数据同时回退。未发布、未接触维护服务。F01-029 需在接入观测后复跑。继续 [P6-01](backend.md#p6-01)，24 小时与 72 小时长测暂缓。

### 初次记录（保留原结果）

P5 总验收完成。断网容器 Rust 全量 341 项单测通过；P5 参考 Python `tests.test_offline_upgrade`、`tests.test_session_order`、`tests.test_personal_sync` 共 38 项通过；P5 Rust 专项覆盖偏好等待、菜单、排序、通知、清理、终端观察和槽位。全量首轮的 `listener::occupied_address_and_partial_bind_release` 为并行端口占用瞬态失败，隔离重跑全量后 341/341 通过；新增个人库 v8 旧版本升级测试同步覆盖 `chat_controls` 清理。

P5 保留风险：F21-133 第二个持久化 INSERT 失败后的通知计数专项、F21-126 第二目标原生账号观测竞态、Rust 服务驱动真实浏览器菜单/计划浮窗端到端刷新、Windows/Apple Silicon 实机，以及 24 小时基准和 72 小时长稳。未将 Python 参考结果或模拟浏览器结果记作 Rust 实机证据。

<a id="p6-01"></a>
## 2026-12-29 · P6-01 版本授权与更新控制面

### 逐项复验

实现 `2dd156b888c8a57d9f266e5d5617d26e3390562b`，Rust 0.0.4、原版 Web 0.0.5。累计复核 835/942，已实现 829，部分实现 6，未进入本轮 107，待收尾 113。15 个 F 号逐项附行号。[P5 总验收](backend-p5.md)保留之前所有失败。

- F24-004、025～027。H027 与 H006 复用同一策略和当前角色。两端原版 Chromium 实测管理员、名单内普通用户、删除授权三个场景。不触发检查或安装。H037 在无有效管理员时返回 503 和 unavailable。H029 只读可管理范围，验证双目标扫描、预算、账号变化与同代次重叠查询。最初未登录、API Key 的重叠请求会沿用旧统计。修复后连同已登录模式，较新观测失败时均隐藏旧数量。Python 三种场景仍能返回旧计数，保留差异。
- F24-030～032、043、050、056。显式版本、doctor 线上与停服、证书、回环双探针及超时，独立恢复密钥封套双向互通，密钥版本、剩余量与拒绝路径通过。仅全新 Rust 主库逐版执行结构 1～25。旧库拒绝接管。初次动态 PRAGMA 不能用于当前 SQLx 连接，改为逐版生成并与原版迁移对象对照。已有安装不自动迁移中央库。
- F24-094、106～108、127。试验容器最初缺用户变量，夹具也误发私钥路径不允许的 remember，修正后原版和 Rust 只读 SSH、StreamLocal、官方 CLI 0.180.0 代理验证通过，未创建任务。回执 6 个场景通过，独立投递探针核对就绪、缺帧、邻目标、账号隔离及回收。真实伪终端 SIGINT、SIGTERM 正常关闭，10 项异常分类拒绝。构建负例覆盖已有输出、脏索引、未暂存文件、错误模式及前版替换。
- 参考端 83 项通过，另跑原版投递探针。开发版本 20 组通过。第一轮并发单测在监听释放后重新绑定遇到 AddrInUse，串行保护相关测试的重新绑定区间后 374 项连续两次通过，新增迁移检查后 375 项通过。五种提交构建模式均通过。固定 Linux x64 程序 SHA-256 为 `53c53122b74c0fac6b42b055463ed7458e68c6046b4b4fa2cddb223ff98c01ff`，8 组重跑和只读原生探针通过。采集确认 H006、H027、H029、H036 和 H037 在两端实际通过。普通构建和内部打包的嵌入模式不同，不合并其摘要。
- 历史 `cffdbc99` 的 F24-004 三条路径缺行号，首次分批审计报错。`b47182a6` 只接受与 `7f405113` 原记录一致的追加补证。按原文件顺序补齐行号，仍对实际提交查路径、范围、依赖和排期。原状态、批次和证据未改。清单工具 11 项通过。
- `update` 使用 `4fe6e774` 的原程序和证据绑定前版，安装前分别验包，未启动真实更新器。回退使用该旧程序与其配套私有数据，勿直接倒读新数据。Windows 和 Apple Silicon 实机仍缺，24 小时与 72 小时未跑。

### 复现

在包含验收记录的副本运行台账审计。以下候选命令在干净的实现提交上分别运行，输出位置须不存在。`PREVIOUS` 指向前版候选目录的 `codex-rc`。每个服务都在独立私有目录和网络内使用合成数据。

```bash
set -euo pipefail
export TMPDIR=/builder/RAN TMP=/builder/RAN TEMP=/builder/RAN
scratch=$(mktemp -d)
trap 'rm -r -- "$scratch"' EXIT
bash scripts/verify-rust-container.sh cargo fmt clippy build all
bash scripts/verify-rust-container.sh schema
bash scripts/verify-rust-container.sh unit test_service_operations test_commercial_writes_storage test_web_accounts test_commercial_writes_diagnostics test_build_diagnostics test_registry_vault test_release_notices test_monitor
.venv/bin/python -B scripts/test_rust_build_source.py --previous "$PREVIOUS"
for mode in test dev build package update; do
  PREVIOUS_EXE="$PREVIOUS" OUT="$scratch/$mode" bash scripts/container-build-rust.sh "$mode"
done
RC="$scratch/build/codex-rc"
bash scripts/test-rust-native-clients.sh "$RC" --readonly
suites=(fleet_diagnostics update_access update_browser browser_receipts doctor service_exit key_status backup_keys installed startup diagnostics native_identity auth roles notice deployment cleanup_shutdown vault registration shared_reads)
args=()
for suite in "${suites[@]}"; do args+=(--suite "$suite"); done
.venv/bin/python -B scripts/rust_regression.py rust/target/debug/codex-rc --output "$scratch/dev-checks" --jobs 7 "${args[@]}"
.venv/bin/python -B scripts/rust_regression.py "$RC" --output "$scratch/fixed" --jobs 6 "${args[@]:0:16}"
.venv/bin/python -B scripts/rust_matrix.py report --phase P6 "$scratch"/fixed/*.json
```

在 [P5 隔离入口](backend-p5.md#复现)相同的私有命名空间执行 `PYTHONPATH=backend:tests:scripts .venv/bin/python -B scripts/probe-event-delivery.py`。在包含审计补正的提交执行 `PYTHONPATH=backend:tests:scripts .venv/bin/python -B -m unittest scripts.test_rust_inventory`。

### 初次记录（保留原结果）

移除 `rust/src/stubs.rs` 中管理员更新 GET/POST 占位，新增 `rust/src/updates.rs`。更新入口要求当前会话为平台管理员、会话二次核验通过，并且 Rust 私有 `update-policy.json` 明确启用且包含该管理员；未开通的管理员和普通账号均返回 403，不泄露状态。状态读取私有缓存和任务文件，配置使用修订 CAS；`check` 与已核验候选的 `install` 只写入原子持久邮箱，重复 `operationId` 幂等、活动任务互斥，服务进程不启动 updater、不连接 SSH/Codex、不把排队报告成完成。

验证：断网容器 Rust 全目标 Clippy 通过，Rust 全量 332 项单测通过，更新模块 2 项直接单测通过（默认状态不伪造成功、同一操作号持久排队幂等）。该阶段实际补齐 F24-004/F24-005 的入口和状态边界；GitHub 检查、下载、签名、原子换包、回退及浏览器端到端探针仍由 P6-02～P6-10 继续完成。Windows/Apple Silicon 实机、24 小时基准和 72 小时长稳仍未执行。

<a id="p6-02"></a>
## 2026-12-29 · P6-02 候选构建来源与离线边界

### 2026-12-29 第 76/84 阶段逐项复核

实现 `065b7eed26438fc4cac8b303b1f11af802b280a6`，测试夹具修正 `796a04b18a62b23e0cbed1248db6c17f5c76acd8`。复核 834～846 的 13 项，另为 F01-029 补齐监测任务退出和持久回执。本轮复核 **848/942**，已实现 **843**，部分实现 5，未进入本轮 94，待收尾 99。

- F24-005、016、062、063。私有目录按管理员清单、Web 会话、设备与工作区复核，校验登记版本、发布者、公钥和通道。并发投递两端各五选一，同号重试不新建任务。换发布者、撤权、重登记、遗留事务和占锁都已实测。只暂存用户单元并直接调用工作器，没有操作系统服务。工作器在旧检查中断时记录中断，不重复发送。安装切换、签名和实际唤醒由后续批次核验。
- F24-033、042、057。15 秒采集运行指标，模拟写失败后恢复，关停取消并等待最后一次发布。在线快照分别复制 Rust 主库 25 和个人库 8，对暂存镜像封装并演练恢复，再发布到新目录。两库快照各自一致，时刻可能不同。轮换 Web 密钥要求停服和原版本，旧设备与登录失效，重试不重复撤销。
- F24-058、097、098、100。Linux x64 构建版 SHA-256 `732a3bcedb8dfaa7af91a0e6e203bf2c772961c7fff1d729d503bb87d3111a06`，绑定原版 Web 0.0.5、Rust 0.0.4、SQLite 3.54.1，218 个文件的树摘要 `400ea4c51a7938c5df2b826c47a66d87de6152a938a72373c309ba295374a004`。预算与 114 份压缩表示核对通过。构建版列 348 个组件，更新包含前版共 389 个。5 个依赖的标准 Apache 文本仍需人工复核。以 `2dd156b8` 的独立单文件作为前版，更新版二进制 SHA-256 `d50bb73c2fef627219fe334b67b094711a89a87f0921e4a17fb780a2b65e6758`，内部归档解包和内外校验通过。两者均为私有候选。
- F24-142。只用停服的合成 Python 21～24 版副本。明确传入来源和全新目标，确认锁、备份、个人库及已提交 WAL、会话撤销和隔离，暂存主库升级至 25。当前版和损坏输入拒绝。该命令保留原格式，不能用作 Rust 服务目录。普通启动拒绝来源。后续另验显式导入。
- F24-103。固定实现的 34 组离线检查全部通过。Python 1007 项中跳过 10 项，另跑 tmux 4 项通过。原版 Web 145 项、授权三组、397 项工作台、浏览器、契约再生成与预算通过。缺两份依赖审计回执，质量门禁为 incomplete。门禁退出 2，不能充当完整供应链放行。

**实测与原始失败**　Rust 格式、Clippy 及 420 项单测通过，含 `dev`、`build` 和 `update`。隔离专项 22 组与同一固定程序的 31 组均通过。两批 Python 参考和工具测试各 66、94 项，其中质量门禁 22 项。组件和资源工具首次未指定程序，跳过 ELF 一项，补入候选后 18/18 通过。收紧私有文件权限后原有 383 项中 4 项使用宽权限夹具失败，改成私有目录和 0600 文件后重验通过。Windows 测试编译原报 E0603，改用平台测试专用目录。固定夹具修正提交 `796a04b1` 后 Windows x64 和 Apple Silicon 主程序、测试程序四次交叉链接均通过。Apple 保留找不到 xcrun 与 SDK 的警告，Zig 产物目标为 macOS 13。两平台均未运行实机。

**审计补证**　`9146340b04070686cafd01cad78149f05d24bd7a` 限定补入缺失的前端来源。归档实现 `a64b9670`、`b22d78f1` 与冻结产品 `ee625a36` 的前端 Git 树均为 `f2c3f41aa11a334a8166046c2051eee7f9a6f8d3`。F24-005、016 的旧记录原样保留，使用后续证据补入同树基线。12 项审计测试通过。

**复现**　在隔离开发副本先核对提交和 [Linux 构建入口](../rust-rc-server.md#开发与构建)。沿用 [P5 浏览器缓存及私有目录](backend-p5.md#复现)，`PREVIOUS` 为已核验的第 75 阶段程序，保留相邻包信息和构建凭据。以下调用的候选输出须使用空路径。

```bash
set -euo pipefail
umask 077
scratch=$(mktemp -d /builder/RAN/rc76.XXXXXXXX)
trap 'rm -r -- "$scratch"' EXIT
export TMPDIR="$scratch" TEMP="$scratch" TMP="$scratch"
bash scripts/verify-rust-container.sh cargo fmt clippy build all
bash scripts/verify-rust-container.sh schema
status=0
RUST_QUALITY_OUT="$scratch/quality" bash scripts/container-build-rust.sh test || status=$?
cat "$scratch/quality/quality.json"
if (( status == 1 )); then exit 1; fi
for mode in dev build update; do
  PREVIOUS_EXE="$PREVIOUS" OUT="$scratch/$mode" bash scripts/container-build-rust.sh "$mode"
done
RC="$scratch/build/codex-rc"
args=()
for suite in update_jobs runtime_metrics online_backup web_rotation prepare_upgrade upgrade_cli reconciliation managed_updates package_info key_status backup_keys doctor service_exit shutdown auth audit notice cleanup_shutdown workspace_frames update_access update_browser assets installed fleet_diagnostics startup tickets accounts device_switch bindings rotation scan_supervision; do
  args+=(--suite "$suite")
done
.venv/bin/python -B scripts/rust_regression.py "$RC" --output "$scratch/fixed" --jobs 7 "${args[@]}"
.venv/bin/python -B scripts/rust_matrix.py report --phase P6 "$scratch"/fixed/*.json
exit "$status"
```

回退保留原程序、配置、完整状态备份与独立恢复密钥。停服后只在新私有位置演练恢复、撤权对账和程序匹配，保留当前目录。旧程序不得直接接管新密钥或已升级副本。未部署、未发布。Windows x64 与 Apple Silicon 缺实机，24 小时基准与 72 小时长稳暂缓。

### 初次记录（保留原结果）

固定候选构建的 `--package-info` 现在可输出 `rustCommit`、`webCommit` 和 `buildProfile`；`container-build-rust.sh build` 将同一提交注入报告，并额外生成 `package-info.json`、`build-evidence.json` 和覆盖三者的 `SHA256SUMS`。未注入来源的开发构建字段保持 `null`，不作为候选来源证明。该改动只记录构建来源和摘要，不发布、不部署、不接触运行状态。

验证：脚本 `bash -n scripts/container-build-rust.sh` 通过；隔离容器用合成来源变量构建并读取 `--package-info`，得到预期提交/模式字段；全目标 Clippy 通过，Rust 全量 332 项单测通过，更新直接单测 2 项通过。

P6-02 其余快照、恢复密钥、离线升级准备、资源预算和许可证清单仍保留为未完成差距；尤其没有把 Python `prepare-upgrade` 或其备份结果折算为 Rust 证据。Windows/Apple Silicon 实机、24 小时基准和 72 小时长稳仍未执行。

<a id="p6-03"></a>
## 2026-12-29 · P6-03 更新候选基线与操作隔离

### 2026-12-29 第 77/84 阶段逐项复核

实现 `846aeb10a5b7f437ebbde4f0bea10c6c3c6b57e8`。复核 847～884 的 38 项，P6 累计 66/122。本轮复核 **886/942**，已实现 **881**，部分实现 5，未进入本轮 56，待收尾 61。 F24-006、064 的缺失 Web 基线按先前提交和产品源码树比对补证，保留旧记录。

- F24-006～012、017～019、060、061、064、065、070、071。两端浏览器各 8 个场景，覆盖跨设备修订冲突、明确同意、通道切换、忽略、手动检查、丢失回执、进度收展和重载。定期便携检查在后台按修订重算，关闭周期后仍允许手动检查。工作器使用原会话摘要再次核实登录和设备。离线向量覆盖 Atom 与 API 分页、限流、稳定标签冲突与 304。
- F24-034～039、044、045、059。只读告警报告核对 Linux 持锁人、快照、扫描、WSS 发送、证书、连接及未知写入。未改动数据库及伴随文件。预演不创建备份，独立恢复验证核验密钥和副本。只导出 218 个公开资源。
- F24-074、077、079、099、101、128。独立入口安装仅用临时前缀。Linux x64 新装程序 SHA-256 `9d05dd0e48e97588594507dcfb2d73c15d6991302c1e3d476fc5991bdf068b06`，前版 `065b7eed` 的更新候选程序 SHA-256 `678416fd1008eef1a3f07452ceb3a2153ab2cfe439cc7ba8c2208cce5c4f380b`。两来源各 102 个资源与 114 个压缩表示，匿名 HTTP 401、WSS 403。归档内外摘要、签名与独立复验通过，签名只用一次性私钥，未发布。另以本批工作器逻辑的两份临时源码提交构建独立程序，模拟 systemd 和 FRPC，真实服务和文件切换 8/8，含启用前后唤醒 0/1、排队及核验中撤权、签名变更、回退与成功。第 76 阶段旧程序没有本批的安装工作器，不将两组材料混记。
- F24-104。独立归档再生成 OpenAPI、事件和 TypeScript 类型，字节一致，兼容检查通过。94 路径、114 操作，声明成功状态 200、201、202 各 101、10、3 个。实测匿名 Python 4/54/56、Rust 4/101/9，顺序为 200/401/422，保持参数先验与鉴权顺序差异。双方均无漏路由或占位，H114 单和双目标非空序位写入回读正确。固定候选矩阵在两端均覆盖 H006、007、027、029、036、037、045、114。
- F24-109～111、143～145。短测 18.005 秒、目录和消息各 220 次、写 21 次、慢调用 22 次、故障和运行时重启各一次，投递 60/60。时间、规模、事件与配套基线校验另测。Linux 实跑 312 项资源、Chromium、HTTPS、WSS、SQLite 重开和 SSH，Windows 与 macOS 为代理模拟。合成旧库仅在副本升级，异常输入、实例锁、隔离标记与版本检查均在备份前完成。

**实测与原始失败**　Rust 格式、Clippy 与 429 项单测通过，单独调用默认忽略的签名驱动另过 14 项。`dev`、`build` 和 `update` 均通过。Python 参考 117 项、断网构建工具 67 项、发现及审计 36 项、原版资源保留 7 项、schema 和 35 组固定候选专项通过。预检中浏览器重载后提前销毁旧响应体，改为履行响应前先核对实际资源字节。SQLite 只读检查起初改变共享内存文件，改用只读映射并复查时间与摘要。缺少 `/sys/class/net` 的命名空间产生 11 个工具异常，改用固定断网容器通过。普通调试程序缺少发布标识，20 组中资源导出与托管登记失败，保留原断言并使用有构建凭据的候选复测。

**追加故障复验**　修正 `6b7462a59521e865665752b7b3fd24d0e11116f9`。从原有 8 项扩大到 19 项，第一次仅 17 项通过。备份在独立验证后受损仍换包，主库由 25 变成 26 且启动失败时未写回执。现在换包前核对同一备份摘要、恢复密钥和事务，无法验证回退则保留现场并写入人工核对提示。固定新装程序 SHA-256 `2fe8450d42e0a5d8f4cac903a5969d1a80cffd20eb96f9e28d132d6a251c3fbc`，合成后继签名程序 `b88f247b0ed4753b75427a091fc0f16df36017f1b6f091dea79c7602c6d59c06`。按单个场景分六组并行，全部 19 项通过。损坏备份时恢复旧程序，保留失效备份。主库、个人库结构变化及回退启动失败时保留未完成事务，任务标记失败。另过格式、Clippy、429 项单测、14 项签名互操作、16 组直接依赖回归。参考测试因入口未挂载许可证和服务模板有 5 项报错，补只读挂载后通过 119 项。

**复现**　沿用 [P5 隔离环境](backend-p5.md#复现) 和 [Linux 候选说明](../rust-rc-linux.md)。在本批实现的干净独立副本执行，`PREVIOUS` 指向第 76 阶段新装程序，保留同目录凭据。候选和旧服务都须有本批工作器才能演练切换，`BASE`、`SIGNED`、`PUB` 为另一对合成前版、绑定前版的签名目录与公钥。

```bash
set -euo pipefail
umask 077
scratch=$(mktemp -d /builder/RAN/rc77.XXXXXXXX)
trap 'rm -r -- "$scratch"' EXIT
export TMPDIR="$scratch" TEMP="$scratch" TMP="$scratch"
bash scripts/verify-rust-container.sh cargo fmt clippy build all release-vectors
bash scripts/verify-rust-container.sh schema
bash scripts/verify-rust-container.sh unit test_web_accounts test_portable_updates test_github_update test_monitor test_service_operations test_offline_upgrade test_binary_release test_linux_release test_soak_harness test_benchmark_metrics test_extensions test_rust_discovery
bash scripts/container-build-rust.sh dev
OUT="$scratch/new" bash scripts/container-build-rust.sh build
PREVIOUS_EXE="$PREVIOUS" OUT="$scratch/update" bash scripts/container-build-rust.sh update
RC="$scratch/new/codex-rc"
args=()
for suite in v2_contract public_assets monitor_report update_flows update_jobs update_access update_browser runtime_metrics online_backup web_rotation prepare_upgrade upgrade_cli managed_updates service_exit doctor backup_keys auth audit shutdown workspace_frames portable_updates package_info platform_package soak installed assets startup deployment notice lifecycle roles browser_receipts session_menus order order_receipts; do
  args+=(--suite "$suite")
done
.venv/bin/python -B scripts/rust_regression.py "$RC" --output "$scratch/fixed" --jobs 7 "${args[@]}"
.venv/bin/python -B scripts/rust_matrix.py report --phase P6 "$scratch"/fixed/*.json
.venv/bin/python -IB scripts/test_rust_switch.py "$BASE" "$SIGNED" "$PUB" --dist .local/verify/src/frontend/dist --case all
```

**限制与回退**　实际受管单元、系统授权和真实发布源未操作。远端签名包下载与自动切换见后续批次。切换失败保留未收尾事务，停服核对源、备用程序、数据库与恢复密钥，禁止直接将旧程序指向新格式。五项标准许可文本待复核，两份依赖审计回执缺失。实机与 24/72 小时测试均未补记。

### 初次记录（保留原结果）

补强 `rust/src/updates.rs` 的候选状态边界：私有缓存的 `channel` 与当前更新策略不一致时会被丢弃，不再把另一通道的 `latest` 或 `installable` 发布给当前管理员；同一 `operationId` 的幂等重放同时绑定原提交者、动作和目标，其他管理员或不同请求只能收到冲突，不会借用原任务。

验证：断网容器 Rust 全量 345 项单测通过，更新模块直接单测 4 项通过，Clippy 通过。该阶段只强化候选缓存和持久更新邮箱的安全基线；没有新增网络检查、下载、签名校验、原子换包、回退或发布器，P6-03 其余差距继续保留。Windows/Apple Silicon 实机、24 小时基准和 72 小时长稳仍未执行。

<a id="p6-04"></a>
## 2026-12-29 · P6-04 更新互斥与通道任务隔离

### 2026-12-29 第 78/84 阶段逐项复核

实现 `510d25b8254bc8c6b72a4ebc5a7010515a288a8d`。复核原序号 885～900 的 16 项，P6 累计 82/122。本轮复核 **902/942**，已实现 **897**，部分实现 5，未进入本轮 40，待收尾 45。 F24-081 补录可追溯的同树 Web 基线。F01-049 增补 Windows 临时目录修复，保留部分实现。

- F24-020、021。原版工作台在 Python 与 Rust 各跑 8 种计时及事件场景。检查、活动、等待及空闲阶段记录到 500、1200、3000 与 300000 毫秒，读失败后 30000 毫秒再试。轮询无额外写入。4001、1012、1008 分别验证网络、重启与撤权表现，计划更新恢复只提示一次。
- F24-040、041、046、117、146。只读报告跳过未来、权限不符、链接和缺件快照。健康退出 0，有告警或配置不可读退出 1，后者有独立类别。隔离目录只在完整复核后发布，预演和异常均不覆盖既有目标。凭据轮换验证离线锁、待生效批次、SSH 身份和三代备份。结构升级前拒绝提交中和待确认操作。Windows 恢复核验改用进程令牌定位本地应用数据目录，逐级核对归档和临时目录的文件身份。
- F24-066～069、072。托管调度保留后台限流时点，限流外的失败至少退避五分钟。并行发现签名候选，择高版本，同版本优先 GitHub。手动检查不自动安装。自动委托按策略与清单摘要去重，注销后仍能执行，撤销管理员则阻止执行。离线响应验证固定来源、身份和有界下载，受限回退只允许相同发行物。
- F24-078、080、081、102。只在无远端临时仓库核对受信调用者和本地源码提交。发布前和切换中复核互斥、遗留事务及权限，手动事件不发布。日志按旧新实例、窗口和读取预算聚合，读压力与其他告警分开。模拟用户单元、日志和 FRP 服务，实际文件、程序、SQLite、HTTPS 与 WSS 均位于断网容器。

**固定候选**　Linux x64 新装单文件 SHA-256 `dafe0ef0fe55ff9a209d175f63ccc16bb4ea1534e71abc0eff27ade0625fe7bc`。独立临时后继的程序摘要 `1d839ea0815c3ba15226e4cf96a15b865dfcfb2b0494fbb3b252047e35814405`，归档摘要 `b6fead50a1f8752d6bbc9663b3f5f8a935df065ed74cbfb71f3fcf76d2151947`。两套程序均验证两个隔离来源，每个来源 102 个资源、114 个压缩表示，匿名 HTTP 401、WSS 403。归档 9 个成员和离线签名四件套通过独立校验。

**实测与原始失败**　Rust 格式、Clippy 和固定源码开发构建的 470 项单测通过。三个默认忽略入口另跑签名、下载 16 项及日志 5 项。恢复和密钥检查增跑 21 项单测、5 组 CLI。Python 参考及发布工具 71 项、schema、14 组调试程序和 34 组固定候选专项通过。早期容器缺少合成 nobody 身份导致两项凭据重启失败，补齐隔离用户表后恢复。简化命名空间缺少 /sys/class/net 导致 11 个工具异常，改用只读断网容器。发布窗口缺少临时目录助手、Clippy 和 WSS 关闭队列问题均修复后重跑。两套交叉目标的主程序和测试程序均构建通过，Apple 工具链仍报告缺少 xcrun。

**切换与回退**　22/22 个场景通过。核对登记、手动及自动切换、登录与角色撤销、签名变更、在途写入、前驱身份、发布锁与未完成事务。停服后、备份失败或已验证备份又被改动时，确认旧版重新可用。无法验证旧服务或库结构已变化时，三种情形保留原始程序、事务及人工处理状态，未报告回退成功。实际系统单元、托管主线、真实发布均未触及。仍缺两份可信依赖审计回执、五项标准许可文本复核和原生平台证据，24 小时与 72 小时测试暂缓。

**复现**　按 [P5 隔离环境](backend-p5.md#复现)准备干净的实现提交与原版 Web。`SIGNED` 与 `PUB` 指向用一次性测试公钥、私钥和相同 `RC` 制作的离线更新四件套与公钥。临时后继提交只给配置示例增加隔离演练注释，不推送，不创建版本标签。

```bash
set -euo pipefail
umask 077
scratch=$(mktemp -d /builder/RAN/rc78.XXXXXXXX)
trap 'rm -r -- "$scratch"' EXIT
export TMPDIR="$scratch" TEMP="$scratch" TMP="$scratch"
bash scripts/verify-rust-container.sh cargo fmt clippy build all release-vectors release-journal
bash scripts/verify-rust-container.sh schema
bash scripts/verify-rust-container.sh unit test_rust_linux_gate test_rust_publish_source test_rust_publish_window test_github_update test_portable_updates test_monitor test_offline_upgrade
bash scripts/container-build-rust.sh dev
OUT="$scratch/new" bash scripts/container-build-rust.sh build
RC="$scratch/new/codex-rc"
args=()
for suite in stage_restore restore_cleanup online_backup backup_keys vault_rotation vault_restart web_rotation key_status prepare_upgrade upgrade_cli reconciliation service_exit monitor_report doctor update_polling managed_updates update_jobs update_flows update_browser update_access runtime_metrics shutdown package_info portable_updates v2_contract notice public_assets platform_package auth order_receipts soak vault dedicated credential_setup; do
  args+=(--suite "$suite")
done
.venv/bin/python -B scripts/rust_regression.py "$RC" --output "$scratch/fixed" --jobs 7 "${args[@]}"
.venv/bin/python -B scripts/rust_matrix.py report --phase P6 "$scratch"/fixed/*.json
bash scripts/verify-rust-cross.sh "$(git rev-parse HEAD)"
.venv/bin/python -IB scripts/test_rust_switch.py "$RC" "$SIGNED" "$PUB" --dist .local/verify/src/frontend/dist --case all
```

### 初次记录（保留原结果）

在更新策略写入前再次检查当前持久任务状态；`queued`、`checking`、`downloading`、`verifying`、`switching` 任一状态存在时，配置变更返回 409，不能在安装或检查途中改变策略。任务记录保存 channel，状态读取和幂等重放均拒绝旧通道任务，避免切换通道后继续展示或借用旧任务。

验证：断网容器 Rust 全量 346 项单测通过，更新模块直接单测 5 项通过，Clippy 通过。此次只补 Rust Web 更新邮箱的互斥和旧通道隔离；没有实现备份新鲜度、健康报告、恢复暂存目录、候选选择、签名下载、发布器、密钥轮换或离线操作拦截，P6-04 其余 15 项继续保留为未实现。Python 参考更新测试的通过结果不折算为 Rust 证据，Windows/Apple Silicon 实机、24 小时基准和 72 小时长稳仍未执行。

<a id="p6-05"></a>
## 2026-12-29 · P6-05 合成 Python 副本导入边界核对

### 2026-12-29 第 79/84 阶段逐项复核

实现 `045bbc01aab009a57c2334f5a11b32d596e4965b`。复核原序号 901～914 的 14 项，P6 累计 96/122。本轮复核 **916/942**，已实现 **911**，部分实现 5，未进入本轮 26，待收尾 31。 F24-049 增补产品源码树一致的 Web 锚点。原始记录保留。

- F24-047～049、051、052、147。[显式导入](../rust-rc-server.md#显式导入-python-合成副本)只处理已停服的合成 Python 副本。原始结构 21～25 逐份核对档案、设备、原库凭据和操作号。Python 逐份验证旧版中央快照并恢复。新 Rust 目录转换个人库和已提交的 WAL，缺少个人库时建立独立空库。隔离期间拒绝启动。源库仍可登录，副本旧登录、一次性授权和推送失效。结构 25 的未决操作转未知，21～24 的升级在提交中或待确认时中止。显式应用前两边持锁，重新计算撤权与账本差异。结构合法但排序或显示名称发生改变的副本无法放行。重新登录后核对 HTTPS、六个 v2 操作及原库没有被修改。
- 原有 `prepare-upgrade` 保持旧版格式，返回经验证的独立备份，升级只作用于新目录。另用后续 P6-08 演练夹具预验当前单文件，结构 25 不迁移、24 两份备份、21～23 各一份。跨版本均经隔离、再次预览与明确放行，源库不变。该夹具的固定入口和详证见 [P6-08](#p6-08)。
- F24-073、075、076、082～084、132。归档按写入量递增，末块在落盘及签名复查成功后报告。验证清单、归档、平台、来源、完整前驱和受测文件。仅文档变更不调用发布，Web 与运行源码变化才重建。合成用户计时器初次 10 秒、空闲 15 秒、精度 2 秒，工作器启停超时 15/5 分钟。限流中连续两次唤醒均未引起检查或安装，正常到期后按委托继续。真实计时器没有启用。
- F24-118。三类凭据按批续跑，单批后剩两条，替换候选密钥被拒。模拟持久化中断、Python 与 Rust 交替续跑、重新登录和三代备份。审计与密钥版本一致。

**固定程序和更新**　新装程序 SHA-256 `07eacd6d844bc8d4870c4fa201046220d8e2bd099c2ec1909d48327d12348b3d`。以第 78 阶段 `510d25b8` 新装单文件为前驱，在无远端、临时主线副本构建更新程序 `826ee8ca817be6572e8e02ba2b04406e89c8a1d3f0ca23c471ce48cd09ab4798`。归档 `ac2d48b6eab5862445c035034d100b571d13c0d8e2826d37b697f8e85d552d6b`，受测回执 `586949702c8dd9bb5283eedca39d96a6f88e6853087f4b7198d3bcab727f6511`。独立断网签名后逐字段比对回执，再用同档实测工作器 17 项全部通过。进程与配置漂移、签名故障、撤权、在途操作、待确认和个人库待迁移阻止换包。可恢复时复查旧程序，意外结构导致自动回退不安全时保持事务和两份文件并报告人工处理。前置演练另用第 77 至 78 阶段的固定程序复核了同一流程。

**验证及原始失败**　Rust 格式、Clippy、484 项单测、schema、开发构建和 Linux x64 单文件通过。4 个默认忽略入口分别运行签名及下载 16 项、日志 5 项和个人库导入驱动。Windows x64、Apple Silicon 的主程序及测试程序交叉构建通过，Apple 保留无 xcrun 提示。Python 参考与工具 204 项通过。第一次批量运行缺少只读锁文件且容器目录掩码不符，19 项失败、13 项错误，修正验证容器后原断言通过。导入原型把回退材料提前放入空目标导致恢复拒绝，改为独立暂存、验后移入。调试程序没有发布信息，换包脚本在 `--package-info` 处停止，已用固定候选复验。同一固定候选 36 组通过，另增 8 组通过。双端均覆盖 P6 的 H006、007、027、029、036、037、045、114。

**回退和限制**　保留 Python 原始副本与个人库，单独核验回退快照及密钥。明确放行不会自动切换路径。停用 Rust 后先核查离线期间新增操作和撤权，不将旧程序直接指向 Rust 状态。仅在合成环境演练，未使用真实配置、会话、推送设备或发布凭据。平台实机、依赖回执、许可文本及长稳缺项沿用上一批。

**复现**　按 [P5 隔离环境](backend-p5.md#复现)准备干净的实现提交与原版 Web。按[独立签名作业](../rust-rc-linux-verify.md#私有候选的构建与独立签名)在临时无远端仓库复现私有更新。`OLD` 是第 78 阶段新装程序，`SIGNED` 和 `PUB` 是绑定该程序的本批签名目录与一次性测试公钥。

```bash
set -euo pipefail
umask 077
scratch=$(mktemp -d /builder/RAN/rc79.XXXXXXXX)
trap 'rm -r -- "$scratch"' EXIT
export TMPDIR="$scratch" TEMP="$scratch" TMP="$scratch"
bash scripts/verify-rust-container.sh cargo fmt clippy build all release-vectors release-journal personal-import
bash scripts/verify-rust-container.sh schema
bash scripts/verify-rust-container.sh unit test_rust_publish_build test_rust_linux_gate test_rust_publish_source test_rust_publish_window test_rust_release_sign test_github_update test_portable_updates test_offline_upgrade test_monitor test_service_operations test_web_accounts test_registry_vault test_socket_ownership test_release_publisher test_release_source test_release_journal test_binary_release test_linux_release
bash scripts/container-build-rust.sh dev
OUT="$scratch/new" bash scripts/container-build-rust.sh build
RC="$scratch/new/codex-rc"
args=()
for suite in stage_restore restore_cleanup restore_reconciliation python_import prepare_upgrade upgrade_cli reconciliation online_backup backup_keys key_status web_rotation vault_rotation vault_restart vault dedicated credential_setup managed_updates update_jobs update_flows update_polling update_access update_browser package_info platform_package v2_contract auth audit monitor_report startup service_exit shutdown accounts recovery_proofs tickets reset_races restore_triggers order_receipts order target_policy bindings revocation active_catalog scan_supervision diagnostics; do
  args+=(--suite "$suite")
done
.venv/bin/python -B scripts/rust_regression.py "$RC" --output "$scratch/fixed" --jobs 7 "${args[@]}"
.venv/bin/python -B scripts/rust_matrix.py report --phase P6 "$scratch"/fixed/*.json
bash scripts/verify-rust-cross.sh "$(git rev-parse HEAD)"
for scenario in install rollback in-flight waiting personal-migration after-stop unsafe-schema unsafe-central revoke-running automatic automatic-revoked predecessor config-changed tampered check publish-lock unfinished; do
  .venv/bin/python -IB scripts/test_rust_switch.py "$OLD" "$SIGNED" "$PUB" --dist .local/verify/src/frontend/dist --case "$scenario"
done
```

### 初次记录（保留原结果）

核对 F24-047、F24-048、F24-049、F24-051、F24-052、F24-073、F24-075、F24-076、F24-082、F24-083、F24-084、F24-118、F24-132、F24-147。Rust 当前只接受自身标记的 schema 25 私有库；主库启动会检查 application id、结构版本、完整性、Vault 和恢复检查点，个人库严格校验 Rust DDL。Python schema 21–24、Python backup/key-envelope、授权对账、SSH 凭据分批迁移和正式发布包没有 Rust 导入器，不能把拒绝外来库或 Python 参考测试折算成迁移完成。

验证：隔离运行 Python 参考更新/发布/来源测试 52 项通过；其结果仅作为参考实现证据。Rust 容器全量 346 项通过，未新增跨实现导入能力。源库不写入、目标目录不创建的安全拒绝边界继续保留；P6-05 全部 14 项仍为未完成或部分实现。Windows/Apple Silicon 实机、24 小时基准和 72 小时长稳仍未执行。

<a id="p6-06"></a>
## 2026-12-29 · P6-06 授权撤权与回退准备复核

### 2026-12-29 第 80/84 阶段逐项复核

实现 `c68a4d41a568fc9bb9024e36be662e855a9d9889`。原序号 915～928 共 14 项，P6 累计 110/122。本轮复核 **930/942**，已实现 **925**，部分实现 5，未进入本轮 12，待收尾 17。

- F24-013、133。原版 Web 连接隔离的两端，分别在版本信息与系统设置验证可安装候选、错误提示、过期候选、便携模式与两个客户端竞争。每端 6 个场景。本地构建仅展示八位摘要，提交使用完整身份。签名交接仅写出验证时读取的清单、签名、归档和外部校验文件。交接文件逐一改动、另签一份未受测归档、替换暂存文件、错版及跨作业审批均做了反例。用一次性密钥与合成版本验证正式版、预览版、手动和分支路径，无远端发布或真实标签。保留原 Rust 0.0.4 和 Web 0.0.5 的独立版本。
- F24-053、054、121～124。跨旧结构升级时在保存点内核对冲突 SSH 端点和公钥、停用的目标、浏览器失效及所有者索引。结构 3 先到基线，结构 24 前的旧设备失效，结构 25 唯一性包含工作区和所有者。不完整的迁移整体撤销。恢复副本保留禁用与撤权。设备撤销时间早晚两组核对为 150.25 和 200.5。另见 [Python 对账](../../backend/codex_rc/recovery.py#L256)，先停用用户再合并时本地触发器可能推进时间。Rust 先取得两库的最大水位，再应用撤销和复核。实测既有用户水位 100.125 与较晚目标水位 9000000000.5 均保留。两端均未重新授予权限。
- F24-119、120、148、149。密钥过期后拒绝续跑，明确核对并延长后从剩余记录继续。文件切换后注入审计中断，重试不重复写，Python 和 Rust 交替续跑至第 4 版。个人库单独只读复制，已提交 WAL 可见，权限 0600。个人库缺失跳过，链接、损坏或配对不完整则拒绝且不发布。
- F24-085、086。第 79 阶段程序为前驱。独立更新程序 `a25e7956d352a264166edd9374750060f08a9847c611492b262f46da3979c317`，归档 `8905976ae7aca2307e3b9bd2556fafcf05b8159060edbad3a17531849275ad37`，受测回执 `d0315f5ab185b6b7df3be345642ec01d08f90717a6251016f7bbfba1aa72ac0f`。新装、升级及旧程序回退核对通过。独立签名后同档 24/24 项通过，含准备记录与旧程序硬链接、停服后新增操作、备份失败和验证后损坏、恢复验证、人工分流。真实系统服务和定时器未启用。

**验证和回退**　固定新装程序 `051aa5a1659e62055f3580bf97ea4f40f0efa78b4150431934c8416be23ff90a`。格式、Clippy、schema、开发与单文件构建通过。Rust 491 项通过。4 个默认忽略驱动另跑，签名与下载 16 项、日志 5 项、个人库转换及签名链 8 项均通过。参考和构建工具 159 项中 158 通过，1 个需要原生程序的入口已在上述签名链单独执行。43 组矩阵通过，两端分别覆盖 H006、007、027、029、036、037、045、114。Windows x64 及 Apple Silicon 主程序和测试程序交叉构建通过，Apple 缺 xcrun 的提示保留。平台实机与 24/72 小时测试仍无新证据。离线恢复继续使用未改动的源库及其原版程序，回退不可混配密钥版本。自动换包仅在结构兼容且旧程序与备份均通过复核时回退。

**复现**　按 [P5 隔离环境](backend-p5.md#复现)准备干净的实现提交与原版 Web。按[独立签名作业](../rust-rc-linux-verify.md#私有候选的构建与独立签名)在临时无远端仓库复现私有更新。`OLD` 是第 79 阶段的新装程序，`SIGNED` 和 `PUB` 是本批签名目录与一次性测试公钥。

```bash
set -euo pipefail
umask 077
scratch=$(mktemp -d /builder/RAN/rc80.XXXXXXXX)
trap 'rm -r -- "$scratch"' EXIT
export TMPDIR="$scratch" TEMP="$scratch" TMP="$scratch"
bash scripts/verify-rust-container.sh cargo fmt clippy build all release-vectors release-journal personal-import release-chain
bash scripts/verify-rust-container.sh schema
bash scripts/verify-rust-container.sh unit test_rust_publish_build test_rust_publish_source test_rust_linux_gate test_rust_release_sign test_linux_release test_binary_release test_release_publisher test_offline_upgrade test_web_accounts test_registry_vault test_service_operations test_rust_release_chain
bash scripts/container-build-rust.sh dev
OUT="$scratch/new" bash scripts/container-build-rust.sh build
RC="$scratch/new/codex-rc"
args=()
for suite in stage_restore restore_cleanup restore_reconciliation python_import prepare_upgrade upgrade_cli reconciliation online_backup backup_keys key_status web_rotation vault_rotation vault_restart vault dedicated credential_setup managed_updates update_jobs update_flows update_polling update_access update_browser package_info platform_package v2_contract auth audit monitor_report startup service_exit shutdown accounts recovery_proofs tickets reset_races restore_triggers legacy_auth update_binding diagnostics order_receipts target_policy bindings revocation; do
  args+=(--suite "$suite")
done
.venv/bin/python -B scripts/rust_regression.py "$RC" --output "$scratch/fixed" --jobs 7 "${args[@]}"
.venv/bin/python -B scripts/rust_matrix.py report --phase P6 "$scratch"/fixed/*.json
bash scripts/verify-rust-cross.sh "$(git rev-parse HEAD)"
for scenario in lifecycle enrollment check revoked revoke-running tampered rollback install in-flight config-changed predecessor publish-lock unfinished after-stop backup-failed backup-changed rollback-failed unsafe-schema unsafe-central automatic automatic-revoked journal waiting personal-migration; do
  .venv/bin/python -IB scripts/test_rust_switch.py "$OLD" "$SIGNED" "$PUB" --dist .local/verify/src/frontend/dist --case "$scenario"
done
```

### 初次记录（保留原结果）

复核 F24-013、F24-053、F24-054、F24-085、F24-086、F24-087、F24-088、F24-119、F24-120、F24-121、F24-122、F24-123、F24-124、F24-148。Rust 现有数据库触发器、设备/目标撤权、实例锁、WAL 完整性检查和启动时未决操作转 `unknown` 提供了安全底座；这些能力没有被扩展成离线授权对账、独立备份、原子换包或自动回退。

验证：Rust 断网容器全量 346 项单测通过；Python 参考的签名、授权撤销、备份和失败回退场景只作为参考，未折算为 Rust 证据。没有创建或修改真实状态、没有删除旧程序、没有执行发布切换。P6-06 的授权差异报告、独立回退点、个人库/WAL 复制和跨版本回退继续保留为未实现；Windows/Apple Silicon 实机、24 小时基准和 72 小时长稳仍未执行。

<a id="p6-07"></a>
## 2026-12-29 · P6-07 零差异预检与换包边界复核

### 2026-12-29 第 81/84 阶段逐项复核

实现 `61f67aaaf6dab3e904270f8f1535a3c697906e22`。原序号 929～934 共 6 项，P6 累计 116/122。本轮复核 **936/942**，已实现 **931**，部分实现 5，未进入本轮 6，待收尾 11。

- F24-014、015。更新状态校验与任务入队共用一份候选快照。按来源绑定发行版本或完整本地提交，同时固化所见签名清单。同操作号重试不覆盖原目标。原版 Web 分别接入两端，每端 6 例，覆盖过期、便携和两个客户端竞争。
- F24-055、150。准备升级和显式导入共用隔离及零差异预检。真实合成数据库分别验证已解除隔离、存在冲突、无冲突但尚有一项授权变更和全部为零。仅最后一种发布，发布后仍然隔离。结构 24 升级和 Rust 结构 25 恢复共 12 例，四进程竞争仅一方放行，授权变更在应用时重读。保留用户水位差异，Rust 保留既有最大值 100.125，Python 停用触发器将它推进至本次操作时间。设备水位分别为 150.25 和 200.5。两端撤权结果一致。
- F24-087、088。原始和候选程序在换包期间均持有只读句柄。准备态更换候选、回退前更换旧文件，即使字节相同也停止并留下事务，不把未知结果标为成功。正常路径只在验收后清理程序，备份继续保留。新程序失败时仅在备份与结构安全且旧程序身份相同时回退并再次验收。真实系统服务和发布目标未动用。

**验证和回退**　Linux x64 固定程序 `52e8b9543528ee3413028ea147e589ccce8145c53c89cfbe80a0b0427aa116cb`。离线副本上模拟下一版，私有更新程序 `f9a8d3aa38e02d1d82900bf0cd2ee25e89e0879182fbd1f7e32bec0e3dbe78ee`，归档 `d8ba57179ac5fca8515f9285e9b604f018a6f5f980a999eb2d7daf5f12b09583`，同档签名换包 26/26。首次 Clippy 指出多余借用，改后格式、Clippy、schema、开发和单文件构建通过。Rust 494 项通过，默认忽略的 4 个驱动另跑，签名与下载 16 项、日志 5 项、个人库转换和签名链 8 项均通过。Python 参考及工具 116 项中 115 通过，另一个签名链入口已单跑。固定程序 44 组全部通过。Windows x64 与 Apple Silicon 主程序和测试程序交叉构建通过，缺 xcrun 的提示保留。实机及 24/72 小时测试仍待补证。恢复验收使用互不覆盖的目录，回退保留原库、原程序和配套密钥。

**复现**　按 [P5 隔离环境](backend-p5.md#复现)准备干净的实现提交与原版 Web。在无远端的独立测试副本内用本批新装程序作为 `OLD`，只给副本的 `examples/rust-rc.toml` 追加一行注释并本地提交，模拟下一次更新。按[私有候选独立签名步骤](../rust-rc-linux-verify.md#私有候选的构建与独立签名)以 `PREVIOUS_EXE="$OLD"` 生成和校验更新归档。`SIGNED` 与 `PUB` 分别为签名目录和一次性公钥，使用本批分支脚本执行下列换包用例。

```bash
set -euo pipefail
umask 077
scratch=$(mktemp -d /builder/RAN/rc81.XXXXXXXX)
trap 'rm -r -- "$scratch"' EXIT
export TMPDIR="$scratch" TEMP="$scratch" TMP="$scratch"
bash scripts/verify-rust-container.sh cargo fmt clippy build all release-vectors release-journal personal-import release-chain
bash scripts/verify-rust-container.sh schema
bash scripts/verify-rust-container.sh unit test_rust_linux_gate test_rust_publish_build test_rust_release_sign test_offline_upgrade test_service_operations test_web_accounts test_release_publisher test_rust_release_chain
bash scripts/container-build-rust.sh dev
OUT="$scratch/new" bash scripts/container-build-rust.sh build
RC="$scratch/new/codex-rc"
args=()
for suite in stage_restore restore_cleanup restore_reconciliation python_import prepare_upgrade upgrade_cli reconciliation online_backup backup_keys key_status web_rotation vault_rotation vault_restart vault dedicated credential_setup managed_updates update_jobs update_flows update_polling update_access update_browser package_info platform_package v2_contract auth audit monitor_report startup service_exit shutdown accounts recovery_proofs tickets reset_races restore_triggers legacy_auth update_binding diagnostics order_receipts target_policy bindings revocation restore_race; do
  args+=(--suite "$suite")
done
.venv/bin/python -B scripts/rust_regression.py "$RC" --output "$scratch/fixed" --jobs 7 "${args[@]}"
.venv/bin/python -B scripts/rust_matrix.py report --phase P6 "$scratch"/fixed/*.json
bash scripts/verify-rust-cross.sh "$(git rev-parse HEAD)"
for scenario in lifecycle enrollment check revoked revoke-running tampered rollback install in-flight config-changed predecessor publish-lock unfinished after-stop backup-failed backup-changed rollback-failed unsafe-schema unsafe-central automatic automatic-revoked journal waiting personal-migration new-replaced old-replaced; do
  .venv/bin/python -IB scripts/test_rust_switch.py "$OLD" "$SIGNED" "$PUB" --dist .local/verify/src/frontend/dist --case "$scenario"
done
```

### 初次记录（保留原结果）

复核 F24-014、F24-015、F24-055、F24-087、F24-088、F24-150。Rust `update_notice` 能识别当前可执行文件、`.old` 硬链接和有限的 `publish-transaction.json` 是否组成已准备切换；实例锁能阻止同一状态目录并发运行，容器构建能生成固定提交来源和 SHA-256 完整性证据。它们不组成零差异授权预检，也不执行签名归档验证、原子换包、健康验收、数据库备份或自动回退。

验证：断网、非 root、只读源码挂载容器中 `installed`、`release_check`、`release_scan` 通过；`update_notice` 直接测试 5 项、平台锁测试 5 项通过。Python 发布器 52 项参考测试不折算为 Rust 证据。P6-07 六项仍保留为未实现或部分实现，Windows/Apple Silicon 实机、24 小时基准和 72 小时长稳仍未执行。

<a id="p6-08"></a>
## 2026-12-29 · P6-08 跨环境移交与准备报告边界复核

### 2026-12-29 第 82/84 阶段逐项复核

实现 `5a624319c55a7330c0704cef433befa7baac27e0`。原序号 935～938 共 4 项，P6 累计 120/122。本轮复核 **940/942**，已实现 **935**，部分实现 5，未进入本轮 2，待收尾 7。

- F24-112。源端用 Rust 命令建合成账号、续跑凭据轮换并备份两次。第二个断网容器只读接收移交包，单独校验发送回执的摘要及两个程序的完整提交，复核先后顺序、在线已提交内容、结构 25、个人库 8。源端 6 项、目标端 16 项检查通过，覆盖缺权威来源、活动写锁、冲突操作、旧登录与两代设备撤权、禁用目标、密钥可读、未决写入不重放和回退后二次对账。明确开启同系统演练，两个平台字段均为 Linux x64。
- F24-151、152。最后一次身份和摘要复核后以排他改名发布。准备报告一行 JSON 只包含前后结构、备份名、复制标记和对账结果。逐项检查字段类型、备份目录和独立检查点。重复准备拒绝覆盖，预览不变更授权。冲突、第二份备份损坏、原库改变、提前放行和假成功均有负例。
- F24-153。分别用原版维护 CLI 和原版 Python 单文件创建旧备份。原版参考 `ee625a36`，本批实际受测旧程序 `9df31ad3385f8f891f6720d9eabcad3d2ff15dad1ec49720711a100c0c5f4180`。25 只确认相同版本，24 先验证旧快照、预演，再准备并核验第二份独立备份及个人库。21～23 仅用无个人库的合成数据，从单份备份暂存升级。跨结构路径全部先预览隔离，再明确应用至放行。原主库版本和字节未变，TLS 文件用独立哨兵验证拷贝边界。

**验证和回退**　固定 Linux x64 单文件 `cd6c32cd454bb3f7c7b4e697cb27e4c88a04aac402249c5712d55a3bf6fcf13d`。格式、Clippy、schema、开发和单文件构建、Rust 494 项、4 个单独测试驱动（16、5、个人库、8）、Python 及构建参考 79 项均通过。固定程序 37 组矩阵全部通过。初次在导出树运行时解释器链接不可见，另一次在最小网络命名空间缺少 `/sys`，改用私有解释器目录与接口枚举验证仅有回环，重跑通过。PyPI 首次下载连接失败，重试后 5 个锁定 wheel 逐一核验公开摘要并在断网层复核，镜像 `sha256:a75a40c4d6db9136de276a0210133914fe32741e7d4c78a927b840131fe0b799`。两个验证容器的工作目录自动删除。回退使用保留的原程序、原库和配套密钥。没有切换服务。Windows x64 与 Apple Silicon 仍缺实机，24/72 小时未执行。

**复现**　按 [P5 隔离环境](backend-p5.md#复现)准备干净的实现提交与原版 Web。另按[旧程序与合成移交说明](../rust-rc-server.md#离线准备旧版副本)准备只含构建 wheel 的附加离线层。

```bash
set -euo pipefail
umask 077
scratch=$(mktemp -d /builder/RAN/rc82.XXXXXXXX)
trap 'rm -r -- "$scratch"' EXIT
export TMPDIR="$scratch" TEMP="$scratch" TMP="$scratch"
bash scripts/verify-rust-container.sh cargo fmt clippy build all release-vectors release-journal personal-import release-chain
bash scripts/verify-rust-container.sh schema
bash scripts/verify-rust-container.sh unit test_rust_upgrade_rehearsal test_service_operations test_offline_upgrade test_commercial_writes_storage test_commercial_runtime_recovery test_commercial_writes_recovery test_registry_vault
bash scripts/container-build-rust.sh dev
OUT="$scratch/new" bash scripts/container-build-rust.sh build
RC="$scratch/new/codex-rc"
args=()
for suite in transfer upgrade_rehearsal restore_race restore_reconciliation stage_restore restore_cleanup legacy_auth python_import prepare_upgrade upgrade_cli reconciliation online_backup backup_keys key_status web_rotation vault_rotation vault_restart vault dedicated credential_setup shutdown service_exit platform_package package_info v2_contract auth audit startup accounts recovery_proofs tickets reset_races restore_triggers diagnostics target_policy bindings revocation; do
  args+=(--suite "$suite")
done
.venv/bin/python -B scripts/rust_regression.py "$RC" --output "$scratch/fixed" --jobs 7 "${args[@]}"
.venv/bin/python -B scripts/rust_matrix.py report --phase P6 "$scratch"/fixed/*.json
bash scripts/verify-rust-container.sh --binary "$RC" transfer upgrade_rehearsal
bash scripts/verify-rust-transfer.sh "$RC" "$(git rev-parse HEAD)"
bash scripts/verify-rust-python-upgrade.sh verify "$RC"
```

### 初次记录（保留原结果）

复核 F24-112、F24-151、F24-152、F24-153。固定候选构建已经输出 `package-info.json`、`build-evidence.json` 和 `SHA256SUMS`，`--package-info` 可返回 Rust/Web 提交、schema、平台和构建模式；Rust 启动仍只接受自己的私有状态目录及已释放的恢复检查点。上述信息能支持来源和隔离边界核对，不能替代跨环境快照接收、授权撤销对账、离线升级准备报告、显式放行或按旧库版本选择候选包。

验证：隔离候选 `codex-rc --package-info` 输出 `version=0.0.4`、`schemaVersion=25`、Linux x86_64 和合成来源提交；构建脚本语法通过，前述 `installed`/`release_scan` 通过。未执行 Windows x64、Apple Silicon 实机、真实跨环境移交、真实快照导入或发布切换；P6-08 四项继续保留为未实现或部分实现，24 小时基准和 72 小时长稳仍未执行。

<a id="p6-09"></a>
## 2026-12-29 · P6-09 安装运行与升级回退最终盘点

### 2026-12-29 第 83/84 阶段逐项复核

实现 `9dd9113e2f51748cf96c20acf0741a46efd29a2d`。原序号 939，F24-154，P6 累计 121/122。本轮复核 **941/942**，已实现 **936**，部分实现 5，未进入本轮 1，待收尾 6。

- 完整工作流引用 `refs/tags/v0.0.5` 与 `refs/tags/v0.0.5-rc.2` 各用不同后备值，均取 0.0.5-rc.1 的 `91a7096a5f8d24a3277621ad53b84c1f2bfaa533`。核对祖先关系、Git 子树、原始归档和 326 个文件，历史标签仍按原工作流选择，普通分支才使用变量或缺省值。引用只作输入，未建标签。普通私有更新继续使用独立核实的前版程序。
- 原版参考实际结构为 25，前版 Web 锁文件 `a6cd4424da26c72d92ed1c5eaf3c813a0ae6f959623735d5932f497c989e096b`。以原锁 SHA-512 核验补齐 Vite 7.3.7 和 Terser 5.44.1 的独立缓存。前版断网构建 211 个文件，首页摘要 `16a1f8a651e9dd29036153cb6b06d4f5625b295396eb08df43664237aa1fd9f5`。用合成签名与维护构建 `b4df5dc8` 的前版关系交叉验收，拒绝混用。公开旧库升级仍参见 [P6-08](#p6-08) 的离线演练。
- 两个私有验收包分别组装、解包复核，内嵌 348 个文件，45 项保留和 47 项共享。两个来源的每个 HTTPS 地址分别检查 147 个静态资源、198 个压缩表示，匿名 API 和 WSS 返回 401、403。两包程序 `63e095ecdeb01e81842151ec7f23d46a103580b51d0d6c79930c512fae949f42`、包信息、389 个组件和许可报告逐字节相同。许可文本 253 份，5 处标准文本待人工复核。构建记录仅 `webBaseline.ref` 不同。按上列引用顺序，记录摘要为 `2c33b608767e8de8199a577305342225bc5dab6d0f449fe072df4ba54ab7e177`、`63faf1b2f4d2a448b34afe1619cf847fde5eddc0a113773a7ff9fd85cce1a5d8`，对应归档为 `7c44fe26be54a56934a04812d1011bc41c403ee8970a339bec84028cfb75c3ed`、`ff8bde533b4a5765e58bf247a1df979ccf0d232f70f4cdb8638ecfe6857f58a3`。
- 冻结 Web 0.0.5 和 Rust 0.0.4，独立普通安装候选 `ba751691885e613ec53bb502ebf08b06c99b3d2045a57ec9581a4759ecd74917`。格式、Clippy、schema、开发及离线单文件构建、494 项 Rust 测试和 4 个单独驱动（16、5、个人库、8）通过。首次 61 项有 1 项需显式程序，扩到 91 项出现 2 处并发失败提示不符、7 处缺少服务模板。恢复原错误判定，补齐只读挂载，91 项复跑通过。固定程序显式传入后，147 项无跳过，20 组专项全部通过。回退保留前版程序及同批报告，隔离打包不改现有状态。Windows x64 与 Apple Silicon 实机仍缺证，24/72 小时未执行。

**复现**　按 [P5 隔离环境](backend-p5.md#复现)准备干净的实现提交与原版 Web。另见[固定前版 Web](../rust-rc-server.md#固定前版-web-的私有验收)。

```bash
set -euo pipefail
umask 077
scratch=$(mktemp -d /builder/RAN/rc83.XXXXXXXX)
trap 'rm -r -- "$scratch"' EXIT
export TMPDIR="$scratch" TEMP="$scratch" TMP="$scratch"
bash scripts/verify-rust-container.sh cargo fmt clippy build all release-vectors release-journal personal-import release-chain
bash scripts/verify-rust-container.sh schema
bash scripts/container-build-rust.sh dev
OUT="$scratch/new" bash scripts/container-build-rust.sh build
RC="$scratch/new/codex-rc"
args=()
for suite in package_info platform_package installed public_assets portable_updates release_check release_scan assets v2_contract deployment update_binding managed_updates update_browser update_jobs update_flows update_access update_polling diagnostics transfer upgrade_rehearsal; do
  args+=(--suite "$suite")
done
.venv/bin/python -B scripts/rust_regression.py "$RC" --output "$scratch/fixed" --jobs 7 "${args[@]}"
.venv/bin/python -B scripts/rust_matrix.py report --phase P6 "$scratch"/fixed/*.json
bash scripts/verify-rust-container.sh --binary "$RC" unit test_rust_previous_commit test_rust_baseline_source test_rust_baseline_cache test_rust_retain_assets test_rust_linux_gate test_rust_publish_build test_rust_linux_candidate test_rust_candidate_inventory test_rust_candidate_assets test_rust_release_sign test_linux_release test_binary_release
image=$(docker image inspect --format '{{.Id}}' codex-rc-rust-builder:1.101.0-rc1)
test "$image" = sha256:86ef7e46f7ede4d7a86c6ce33e30519acf3cd050de65d41ca82d881d4adfa2a7
for tag in v0.0.5 v0.0.5-rc.2; do
  fallback=5a624319c55a7330c0704cef433befa7baac27e0
  if [[ $tag == v0.0.5-rc.2 ]]; then fallback=61f67aaaf6dab3e904270f8f1535a3c697906e22; fi
  RUST_WEB_REF="refs/tags/$tag" CODEX_RC_PREVIOUS_COMMIT="$fallback" RUST_BUILDER_IMAGE="$image" \
    OUT="$scratch/$tag" bash scripts/container-build-rust.sh package
  (cd "$scratch/$tag" && sha256sum -c SHA256SUMS && sha256sum -c codex-rc-rust-candidate.tar.gz.sha256)
done
for file in codex-rc package-info.json component-inventory.json notice-review.json; do
  cmp "$scratch/v0.0.5/$file" "$scratch/v0.0.5-rc.2/$file"
done
.venv/bin/python -IB - "$scratch" <<'PY'
import json, sys
from pathlib import Path
reports = []
for ref in ("v0.0.5", "v0.0.5-rc.2"):
    evidence = json.loads((Path(sys.argv[1]) / ref / "build-evidence.json").read_bytes())
    web = evidence["webBaseline"]
    assert web.pop("ref") == "refs/tags/" + ref
    assert web["previousWebCommit"] == "91a7096a5f8d24a3277621ad53b84c1f2bfaa533"
    assert web["archiveSha256"] == "5e712c90e397bd0a00dac3aec88c0390a35d6cdf641d07b2c78e8d69e2c027df"
    reports.append(evidence)
assert reports[0] == reports[1]
PY
(
private=$(mktemp -d)
trap 'rm -r -- "$private"' EXIT
mkdir -m700 "$private/ref" "$private/job"
git archive 91a7096a5f8d24a3277621ad53b84c1f2bfaa533 |tar -xf - -C "$private/ref"
docker run --rm --network none --pull never --cap-drop=ALL --security-opt=no-new-privileges --read-only --user "$(id -u):$(id -g)" \
 --mount "type=bind,src=$private/job,dst=/r" --mount "type=bind,src=$private/ref,dst=/ref,readonly" \
 --mount "type=bind,src=$PWD/scripts,dst=/work/src/scripts,readonly" \
 --mount "type=bind,src=$PWD/.venv/lib/python3.13/site-packages,dst=/deps,readonly" \
 -w /work/src -e HOME=/r -e TMPDIR=/r -e TEMP=/r -e TMP=/r -e PYTHONPATH=/deps:/work/src/scripts \
 sha256:86ef7e46f7ede4d7a86c6ce33e30519acf3cd050de65d41ca82d881d4adfa2a7 python -B scripts/test_rust_baseline_reference.py --reference /ref --npm-cache /opt/rc-npm
)
```

### 初次记录（保留原结果）

P6-09 实际批次只有 F24-154：要求两个发行标签选择同一固定前版并禁止仓库变量覆盖。Rust 当前构建固定检出提交并输出来源摘要，但没有标签解析、共同前版选择或标签级回归，因此 F24-154 继续为未实现。

最终隔离盘点：Rust 已有首次安装、显式私有状态目录、HTTPS/TLS/SAN、端口冲突拒绝、单实例锁、非交互重启、schema/权限/损坏检查，以及 `installed`、`maintenance`、`release_check`、`release_scan` 入口；更新控制面只写受保护邮箱。没有 Rust 侧签名下载、Python schema 21–24 导入、升级前备份、授权对账、原子替换、健康验收或故障回退。平台实机和 24 小时/72 小时长稳均缺证，未以短测替代。

Python 安装、签名、备份、迁移和发布器测试仅证明参考实现；不转移为 Rust 完成证据，也未操作真实部署或运行状态。

<a id="p6-10"></a>
## 2026-12-29 · P6-10 P6 总验收与最终交接

### 2026-12-29 第 84/84 阶段逐项复核

实现 `73ec75f62038539a9afc2e3a19261eace15e7481`。补测 `2453054dde42ea0749b603bed69be91cd1d13ad4`、`6e4e4fa4853868581fbb538a08a8fd90bfaedb0a`。原序号 940 为 F24-161，P6 已实现 122/122。本轮复核 **942/942**，已实现 **937**，部分实现 5，未进入本轮 0，待收尾 5。队列审计为 1,075 条增量、2,913 处源码定位。共对 23 个 F 号追加 26 条记录，含未在差距队列内的提示词补证。详见 [P6 总验收](backend-p6.md)、[双端状态表](backend-p6.md#接口设备和通信)和[复现命令](backend-p6.md#复现)。

- F24-161、154、083、099、100。两个完整标签引用固定使用 `91a7096a`。严格核验前版程序及其构建凭据，先逐字节比较两次 HTTPS 响应，再对必要的带标记首页核验包信息及完整导出。只在内存中去掉唯一精确标记。旧页经跨代重连、JS 和 CSS 冷加载及两个实际保存修订验证。程序及发行文件未被改写。
- F24-084、103、104、112、153。独立签名程序对 26/26 场景通过。真正在途的补充和待确认操作阻止工作器切换，释放后各确认一次。两台隔离 Linux 容器、独立 Python 单文件和显式导入分别复验。来源 21～25 全部保留，撤权及回退配套检查通过。
- F21-034、035、037～040。按当前主体读取与有序写入，去空白、去重、容量、Unicode 边界、冲突重读和丢回执不重放。两端浏览器均通过无 SSH 管理、独立会话粘贴、跨设备冲突和切账号迟到响应。F07-017、F09-010、078、082、F14-033、F19-008、F21-133 补齐并发及关闭时序证据。
- Linux x64 普通单文件 SHA-256 为 `74829cb31f9a8d85f8e2bc6d37d86d540aeedf976afbd405a12bdd26b0795731`。496 项 Rust 测试通过，4 个专门驱动另验。冻结 Python 全套 1,007 项含 9 个 Windows 跳过。原版 Web 类型、构建、三个身份检查、397 项工作台和浏览器全套通过。CLI 双客户端同线程重放和解决同步通过。初次 234 组有 4 组失败及额外日志异常，未借用其结果。正式 235 组首轮 234 组通过，`catalog_browser` 原脚本单独复测通过。严格汇总退出 3，双端 114/114 均核对成功模型。原始失败及差异见 [P6 记录](backend-p6.md#参考端和原始失败)。
- 交叉构建通过。缺 Windows x64、Apple Silicon 实机的 5 项维持部分实现。34 组离线步骤通过，独立 Python 和 npm 审计回执缺失，质量门禁退出 2。5 处许可文本待人工核验。24 小时和 72 小时未跑。退回 `9dd9113e` 需同时恢复配套状态副本，身份或备份不符保留事务并转人工恢复。未操作生产。

### 初次记录（保留原结果）

最终复核包含 F24-161 的前版首页/唯一构建标记差距，以及第 70～84 阶段的实现提交、专项结果和剩余风险。Linux x86_64 隔离 Rust 基础验收通过，但 P6 全量逐项审计没有通过：`rust_inventory.py --audit-through P6` 首个阻断为 `F21-001 尚无实施记录`。因此本报告只标记已执行的专项，不宣称 942 项全部核销。

最终候选的完整浏览器矩阵、最终双端差异矩阵、Windows x64/Apple Silicon 实机、真实快照移交、签名安装、原子换包、失败回退、24 小时基准和 72 小时长稳均缺证，按要求继续暂缓。

<a id="p5-07"></a>
## 2026-12-29 · P5-07 设置原子提交与排序复核

实现 `f0491a6f`。复核 781–788。本批新增或复验 8 条记录。累计复核 788/942，已实现 776 项，部分实现 12 项，未进入批次 154 项，待收尾 166 项。

修正首次保存先行导入旧文件的问题。GET 仍按需导入，PUT 取个人库写锁前只预读旧文件。进入事务后优先取最新存档，核验用户与修订后再原子写全部表。两端分别注入首次保存冲突、菜单、外观、计划顺序写入失败及提交失败。Python 以共享读锁阻止最终提交，Rust 使用延后外键。原 JSON、修订、菜单和阅读同步均保持，未发通知。重试成功只推进一版并通知一次。排序检查分别计入隐藏行和历史序位。合并后 2,000 行通过，2,001 行冲突。两种删除标记和第二目标读目录时第一目标换账号均整组拒绝。

新增独立终端观察任务。每个持久窗格串行探测，检查信号合并，回执送达后一秒冷却。探测未返回期间 PTY 仍能输入和回显。活动、空闲四秒轮询，未知八秒重试。仅状态变化或已知状态心跳更新，失败不推进确认时间。双端实测四秒和八秒，60 秒边界为单测。原版移动浏览器打开管理菜单不探测，点击后只发五字段检查并刷新原菜单，没有加载终端模拟器或新建 PTY。已接入窗格通过同一 WebSocket 刷新。

Linux x64 断网调试构建 SHA-256 为 `3a262c4473850702532a660f8d0373f06cb2c31ac6e47f422da5865ce00b5695`。Rust 格式、全目标 Clippy、偏好 10 项、终端 11 项、Python 基准 51 项、四个脚本 Ruff、浏览器脚本语法和 Prettier 通过。两组断网双后端脚本共 23 个场景，另用隔离 Chromium 在两个后端分别跑会话管理检查和已接入窗格刷新，两组均通过。该批未跑全量回归或新的完整差异矩阵。保留 P5-04 的 H016 已知 422 和已登记非零结果，P5-08 必须复测完整保存。

```bash
set -eu
export PYTHONPATH=backend:tests:scripts
RC="$PWD/rust/target/debug/codex-rc"
run=(bash scripts/verify-rust-container.sh --dist "$DIST")
"${run[@]}" cargo fmt clippy preference ssh::terminal build
"${run[@]}" session_menus order terminal_poll
"${run[@]}" preference_wait preferences terminal_slots terminal_input terminal_observations terminal_transport terminal
.venv/bin/python -B -m unittest test_session_order test_personal_sync test_terminal_mux test_terminal_status test_terminal
.venv/bin/python -B scripts/test_rust_terminal_browser.py "$RC" --dist "$DIST" --case inspect --case panes
```

`DIST` 指向原版前端构建目录。宿主专项使用临时 HOME、只读工作副本、原版模块和 Playwright 缓存。未验真实手机、Windows x64 与 Apple Silicon，按要求暂缓 24 小时基准、72 小时长稳。未改变库结构，回退使用 `225e0802` 程序和该批配套的完整隔离状态备份。

<a id="p5-06"></a>
## 2026-12-29 · P5-06 阶段顺序与多终端

实现 `225e0802`。复核 769–780。本批新增或复验 12 条记录。累计复核 780/942，已实现 768 项，部分实现 12 项，未进入批次 162 项，待收尾 174 项。

个人库从 6 升到 7，用同一组按顺序追加的表定义核对新库、旧库和只读检查。计划阶段顺序与菜单以主体和工作区为键独立保存，旧客户端缺省时保留，三种枚举值与变化通知均对齐。损坏的附表不自动覆盖。仅有旧行内值时先读出再在写入时迁走，删除勿扰也不会把布局字段写回旧 JSON。排序逐项区分陈旧修订、分区、授权目录与安全整数上限。已排序行重新归档或变成临时、子线程时，整组不写入。

持久终端的关闭、远端 EOF、显式结束分别处理。显式结束在新鲜账号证明及再次授权后只向本次已验证的 tmux 实例发令，丢失退出码返回 unknown，不自动重发。EOF 需要完整发现确认实例消失。特意推迟旧实例的成功回执至同槽替代实例出现，两个后端均保留新实例。原版移动工作台核对切换、收起、被动槽位、取消和确认，逐帧核对阅读、命令与系统键盘按键，最后用合成 SSH 实收字节复核。

Linux x64 离线调试构建 SHA-256 为 `2684a303e9189e72f9e324c2c578ec967f599c2ec34d93fecea9b009d0e78fb4`。格式、Clippy、中央库结构、Rust 个人库相关 4 项、偏好 10 项、终端 10 项通过。Python 基准运行 46 项，容器跳过一项，在宿主隔离重跑终端 14 项全过。双后端专项、原版 Chromium 两场景、原版前端领域 22 项、四个 Python 脚本 Ruff、浏览器脚本语法和 Prettier 均通过。首编传入多一层引用的迁移 SQL 被 SQLx 拒绝，改为解引用静态语句。首轮窗格联验发现工作台额外读取额度，合成 RPC 缺此响应。补齐固定测试额度后保留未知调用、接入次数和输入断言，双端均通过。

```bash
set -eu
export PYTHONPATH=backend:tests:scripts
RC="$PWD/rust/target/debug/codex-rc"
run=(bash scripts/verify-rust-container.sh --dist "$DIST")
"${run[@]}" cargo fmt clippy personal preference ssh::terminal build
"${run[@]}" schema
"${run[@]}" session_menus order preference_cleanup terminal_slots terminal_input terminal_observations
"${run[@]}" unit test_session_order test_personal_sync test_terminal_status test_terminal_mux
.venv/bin/python -B -m unittest test_terminal_mux test_terminal_status
(cd frontend && node --test tests/workspace/terminal.mjs tests/workspace/terminal-keyboard.mjs)
.venv/bin/python -B scripts/test_rust_terminal_browser.py "$RC" --dist "$DIST"
```

`DIST` 为原版构建目录，浏览器依赖原版前端模块及 Playwright 缓存。移动视口为 Linux Chromium，未验真实手机、Windows x64 与 Apple Silicon。24 小时基准和 72 小时长稳暂缓。回退时保留新版目录，切回 `8497d502` 和升级前完整的版本 6 个人库及配套状态。禁止手改库版本。

<a id="p5-05"></a>
## 2026-12-29 · P5-05 等待后复核与终端输入

实现 `8497d502`。复核 742–768。本批新增或复验 27 条记录。累计复核 768/942，已实现 756 项，部分实现 12 项，未进入批次 174 项，待收尾 186 项。

偏好和排序在等待原生身份复核后再次检查登录、连接及授权。两端复现删除标记、注销、账号切换和修订变化，旧请求不补写。损坏的菜单记录返回 503，拒绝用缺省菜单覆盖。并发替换推送订阅后，旧响应 404、410 不清除新订阅。使用容器回环 TLS 端点，不向真实设备发送。

活动和未归档目录按当前账号带出已知终端状态，临时身份只使用本连接的观察。个人库忙时目录仍可读，读取状态不发起原生恢复或 SSH 探测。按两百行分组重验存在性和删除标记。终端控制帧、首包、窗口尺寸、退化协议、审计和已保存认证的撤销用合成 SSH 双端核验，撤销后旧通道未送达输入。原版移动工作台通过临时 HTTPS 登录，逐字节比对输入法、组合键、粘贴取消与确认、手动恢复。只回显合成输入，未运行真实 Codex。空闲边界通过可控时钟核对 1,740、1,800 秒，没有等待半小时。

Linux x64 断网调试构建 SHA-256 为 `7d054e3de1ed4003c6e973508bf020b26886ba6c62abce92c654aac434126ae1`。格式、全目标 Clippy、六个 Python 脚本的 Ruff、浏览器脚本语法和 Prettier 通过。Rust 的偏好、终端、目录和通知筛选分别通过 10、10、1、9 项。下列双后端脚本及原版前端终端领域回归 22 项通过。Python 基准运行 69 项，容器缺少 tmux 等系统程序跳过 1 项，宿主隔离补验终端 19 项均通过。

初测的个人库关闭事件含 Python 权限检查额外打开的文件，改为核对打开次数及打开时序。活动页种子被原夹具清空，补齐原生扫描并逐次核对调用数。移动端首测在未接入会话上找不到终端且缺少 turnId，改为显式接入合成线程后核对恢复恰为一次。最后一次编译拒绝动态拼接 SQL，改为固定查询并复测目录与输入。未放宽主线断言。

```bash
set -eu
export PYTHONPATH=backend:tests:scripts
RC="$PWD/rust/target/debug/codex-rc"
run=(bash scripts/verify-rust-container.sh --dist "$DIST")
"${run[@]}" cargo fmt clippy preference ssh::terminal catalog::index notifications build
"${run[@]}" push
"${run[@]}" terminal_input terminal_transport terminal_observations terminal session_menus order preference_wait preferences
"${run[@]}" unit test_thread_store test_preference_slots test_session_order test_personal_sync test_notifications test_terminal test_terminal_mux test_terminal_status
.venv/bin/python -B -m unittest test_terminal_mux test_terminal_status test_terminal
(cd frontend && node --test tests/workspace/terminal.mjs tests/workspace/terminal-keyboard.mjs)
.venv/bin/python -B scripts/test_rust_terminal_browser.py "$RC" --dist "$DIST"
```

`DIST` 指向原版前端构建目录，浏览器需原版依赖和 Playwright 缓存，等待竞争夹具使用 Linux 文件监测。Windows x64 与 Apple Silicon 实机未验，24 小时基准和 72 小时长稳暂缓。本批未改库结构，可以回到 `ae19af4a` 程序及配套隔离状态备份。

<a id="p5-04"></a>
## 2026-12-29 · P5-04 排序分区与终端传输

实现 `ae19af4a`。复核 727–741。本批新增或复验 17 条记录。累计复核 741/942，已实现 729 项，部分实现 12 项，未进入批次 201 项，待收尾 213 项。

排序写入先完成可回滚的核验与暂存，20 秒总预算耗尽则退出。已派发的 SQLite 提交等待确切结果，成功后才推进计数并通知。两端验证百行置顶和取消、同名跨目标行、隐藏序位、旧格式更改以及只剩排序引用时的删除。两个目标各占用一个读名额再反向并发，恰有一个请求成功。个人库锁保持 150 毫秒时按 50、200 毫秒退避，复核三次账号但目录只读一组，释放后只提交一次。持续锁定返回 503，释放后不补写。菜单按用户与工作区隔离。

终端请求使用独立 SSH。会话目录以数据形式传递，等待随机标记后才转发输入，分片确认后保留同一包内的提示符。输入上限 65,536 字节，输出分片不超过 32,768 字节。区分未安装 tmux、无实例、探测失败。开启持久槽位前先核对现有实例。个人库从 5 升为 6，仅保存绑定、账号、槽位、实例、状态与时间等元数据。旧观察回包不得覆盖新实例，失败不推进确认时间。无稳定账号的观察保留在本次连接内。目录附带状态、精确结束及手动刷新留在后续批次。

F14-013 使用无外网的独立 Docker 网络，证书和服务名仅映射到容器回环。合成服务实际解密两端负载，确认 201 只发 Web Push，503 和 410 才尝试 Bark。展示与点击分开鉴权，前台页面仅抑制本设备，同一目标另一个后台设备仍可收到。中途静音撤销跳转并阻止备用发送。未向真实设备外发。F07-043 在删除清理被个人库锁阻塞时关闭自有进程，释放后重启只清理一次，原生删除、重连均为零。保留旧夹具 `--case keepalive` 退出 1，Python 空闲 HTTPS 关停约 4.44 秒且多认证一次，Rust 约 0.01 秒且无额外认证。

Linux x64 断网调试构建 SHA-256 为 `e8548dfc91d8e05172e41be26bf90f96f119746661ef75d3358ef6cae495764e`。格式、全目标 Clippy、中央库结构、8 个脚本 Ruff 均通过。Rust 六个筛选分别通过 10、4、9、5、7、2 个测试，筛选间可能重复。Python 原版 96 项、前端领域 17 项及下列双后端专项通过。初次编译修正异步回调 Send 与测试格式。新机首轮浏览器未找到隔离副本中的 Playwright，两端均失败。将原版前端依赖只读映射到测试命名空间后，`rust_diff.py` 退出 2，双方 `failures` 均空，唯一已知差距为 H016 完整设置 422。推送夹具首次运行缺少重定位的 Python 和 SQLite 动态库路径，后续修正测试证书扩展才通过，未关闭证书校验。

已有 Linux 构建镜像、仓库依赖虚拟环境与原版静态资源时，从仓库根目录复现。下列命令中 `DIST` 指向原版构建目录。浏览器使用带有原前端依赖和 Playwright 缓存的隔离工作副本。

```bash
set -eu
export PYTHONPATH=backend:tests:scripts
RC="$PWD/rust/target/debug/codex-rc"
run=(bash scripts/verify-rust-container.sh --dist "$DIST")
"${run[@]}" cargo fmt clippy preference personal notifications cleanup ssh::terminal runtime:: build
"${run[@]}" schema
"${run[@]}" push
"${run[@]}" terminal terminal_transport terminal_observations cleanup_shutdown session_menus preferences preference_cleanup order connection_stop
.venv/bin/python -B -m unittest test_thread_store test_thread_cleanup test_catalog_controls test_notifications test_session_order test_preference_slots test_personal_sync test_terminal_status test_terminal_mux test_terminal
(cd frontend && node --test tests/notification-worker.mjs tests/workspace/session-menu.mjs tests/workspace/session-preferences.mjs)
.venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

Windows 盘符、UNC、设备路径和 PowerShell 编码为 Linux 合成核验。Windows x64 和 Apple Silicon 均无实机结论。暂缓 24 小时基准和 72 小时长稳。回退时保留新版状态，使用 `fc100dc1` 程序及升级前完整专属状态备份。禁止只改个人库版本号或覆盖原库。

<a id="p5-03"></a>
## 2026-12-29 · P5-03 跨端冲突与终端认证

实现 `fc100dc1`。复核 711–726。本批新增或复验 18 条记录。累计复核 726/942，已实现 712 项，部分实现 14 项，未进入批次 216 项，待收尾 230 项。

原生账号检查前后均重验引用，等待后核对设备、授权、连接及修订。个人库只读连接关闭自动等待，只有 SQLite 返回的错误码恰为 5 时才让出中央库事务，分别等 50、200 毫秒后重试未提交的检查。避免重发目录请求和重复写入。H114 拒绝非对象及非连续排列。双端验证排队超时 429、等待中撤销设备 403、另一账号仍可读、持续锁定 503，修订不变。受限构造夹具验证 H074、H114 预检 409，补齐 F21-020 与 F21-022。

Rust 个人库升到 5，按主体、目标、会话和原生账号记录已核验的勿扰归属。停服前再登记延后任务。中断恢复只清理原账号，保留同名会话、损坏记录和无归属的离线勿扰，单独更新偏好和外观修订。重启夹具核对只有序位的引用、菜单和原生消息计数。H016 基础设置同一修订两次并发保存得到 200 和 409，旧客户端更新宽度不清空菜单。

通知展示再次检查前台和待办，点击已有提醒仍须当前设备和目标权限。离线解密、验签、撤权和票据淘汰通过。终端另建 SSH，历史通道继续使用。按原版算法核对命名空间，同账号换代及跨设备稳定，换线程或原生账号隔离。只使用合成 SSH，未连接外部推送服务。持久终端、真实设备接收及平台实机仍未验。

Linux x64 断网调试构建 SHA-256 为 `aa0444bccf2fcd93d71ce1b4a5f891cd5fee562b684ef80b37c56e77f67fab2d`。首次全目标 Clippy 报测试模块位置及显式解引用错误，调整后格式、Clippy、下列 Rust 专项、受影响脚本 Ruff 及中央库结构检查均通过。Python 基准 92 项、前端 17 项、双端 7 组及允许列表专项通过。原版命令见下，隔离环境用 [P4 复现步骤](backend-p4.md#复现)中的 Bash 数组 `runner`、`DIST` 及临时目录。小批次没有执行大阶段全量验收。

```bash
set -eu
export PYTHONPATH=backend:tests:scripts
RC="$PWD/rust/target/debug/codex-rc"
cargo fmt --manifest-path rust/Cargo.toml --check
cargo clippy --manifest-path rust/Cargo.toml --locked --all-targets -- -D warnings
for test in cleanup preference personal runtime:: notifications ssh::terminal reads::budget; do
  cargo test --manifest-path rust/Cargo.toml --locked "$test"
done
PYTHONPATH=backend .venv/bin/python -B scripts/export-rust-schema.py --check
"${runner[@]}" .venv/bin/python -B -m unittest test_thread_cleanup test_catalog_controls test_notifications test_session_order test_preference_slots test_personal_sync test_terminal_status test_terminal_mux test_terminal
(cd frontend && "${runner[@]}" node --test tests/notification-worker.mjs tests/workspace/session-menu.mjs tests/workspace/session-preferences.mjs)
for test in preferences terminal preference_cleanup session_menus notifications management scopes; do
  "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${test}.py" "$RC" --dist "$DIST"
done
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

P5-02 的匿名中断出现在携带正文的写入被提前拒绝后。HTTP/1.1 对这类 401、403 和 413 显式关闭连接，防止客户端继续复用可能未读完的请求流。复测 16 轮共 1,824 个匿名请求未见偏差。保留原始失败，不据此推断所有传输异常已消除。同候选差异脚本退出 2，双方 `failures` 均为空。H114 匿名 401、单目标及跨目标 200。唯一 `knownGaps` 为 H016 完整设置 422。以下命令单独复现匿名循环，复用上方环境。

```bash
"${runner[@]}" .venv/bin/python -B - "$RC" <<'PY'
import asyncio
from collections import Counter
from pathlib import Path
import ssl
import sys
import tempfile

import httpx

from rust_diff import anonymous, free_port, private_environment, start_rust
from rust_fixture import Fixture


async def repeat():
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp, private_environment(Path(tmp)):
        root = Path(tmp)
        host = Fixture(root / "left")
        async with host.listen():
            (root / "known_hosts").write_bytes((host.root / "known_hosts").read_bytes())
        (root / "known_hosts").chmod(0o600)
        port = free_port()
        url = f"https://127.0.0.1:{port}"
        with start_rust(root, port, Path(sys.argv[1])) as (_, cert, db):
            async with httpx.AsyncClient(
                base_url=url,
                headers={"Origin": url, "Accept-Encoding": "identity"},
                verify=ssl.create_default_context(cafile=str(cert)),
                trust_env=False,
                timeout=10,
            ) as c:
                r = Counter()
                for _ in range(16):
                    result = await anonymous(c, reference=False)
                    r.update(result["deviations"].keys())
                print(r)
                assert not r


asyncio.run(repeat())
PY
```

受限构造测试仅在新的临时目录修改构造参数，默认二进制没有允许列表环境变量入口。Python 基准覆盖 0、100、101 项，正常 Rust 候选覆盖 0 项，独立构造版覆盖 100、101 项。以下命令需普通用户具有 Docker 权限，构造版不作交付。

```bash
mkdir "$work/rust"
cp -r rust/src rust/Cargo.toml rust/Cargo.lock "$work/rust/"
.venv/bin/python -B - "$work/rust/src/connections.rs" <<'PY'
from pathlib import Path
import sys

p = Path(sys.argv[1])
s = p.read_text()
key = "catalog::ThreadScope::new(Default::default())"
assert s.count(key) == 1
p.write_text(
    s.replace(
        key,
        "catalog::ThreadScope::new(std::env::var(\"TEST_THREAD_SCOPE\").unwrap().split(',').map(str::to_owned).collect())",
    )
)
PY
docker run --rm --network none --user "$(id -u):$(id -g)" --cap-drop=ALL --security-opt=no-new-privileges -v "$work/rust:/work/src/rust" -v "$PWD/frontend/dist:/work/src/frontend/dist:ro" -e CARGO_BUILD_JOBS=8 codex-rc-rust-builder:1.101.0 bash -euc "cd rust && cargo build --locked --quiet"
"${runner[@]}" .venv/bin/python -B scripts/test_rust_catalog_allowlist.py "$RC" --dist "$DIST" --scoped-fixture "$work/rust/target/debug/codex-rc" > "$work/scope.log" 2>&1 || { tail -22 "$work/scope.log"; exit 1; }
grep 'PASS allowlist\|^Rust\|^Python' "$work/scope.log"
```

回退使用 `a773959a` 和升级前整套 Rust 状态副本，须同时恢复中央库、个人库、配置及密钥。旧程序拒绝个人库 5，禁止手改版本号。隔离验证覆盖旧 Rust 库升级及损坏拒绝，完整换包演练留待大阶段验收。

<a id="p5-02"></a>
## 2026-12-28 · P5-02 个人库初始化与通知渠道

实现 `a773959a`。复核 691–710。本批新增或复验 20 条记录。累计复核 710/942，已实现 694 项，部分实现 16 项，未进入批次 232 项，待收尾 248 项。

个人库首次建表采用单次立即写事务。旧外观只在 Rust 私有目录导入。删除意图先持久登记，再分别移除个人数据和中央偏好，服务启动和每分钟续查。H114 校验完整排列并按分区分配序位。通知增加固定 HTTPS 直连、设备票据、投递复核和加密载荷。终端 inspect 只读检查合成槽位，不打开 Shell。

断网构建、格式化、二进制 Clippy、Rust 清理 4 项、偏好与个人库 11 项、通知 5 项和终端解析通过。Python 对照 57 项通过。六组双后端专项通过。首次差异运行匿名 H054 出现 RemoteProtocolError，同候选复跑匿名 114 项符合预期，H114 单目标、跨目标均为 200，H016 仍为 422，退出 2。连续 16 轮匿名测试中另有一次 GET preferences 状态偏差，均在带请求体的未授权写入之后，下一批复核连接复用。 未向真实设备发送推送，未操作真实终端。

```bash
for test in cleanup preference personal notifications ssh::terminal; do
  cargo test --manifest-path rust/Cargo.toml --locked "$test" || exit 1
done
export PYTHONPATH=backend:tests:scripts
.venv/bin/python -B -m unittest test_session_order test_notifications test_personal_sync test_preference_slots test_terminal_status test_transport.TransportTests.test_terminal_separate_pty_ownership_and_shutdown
for test in management preferences notifications session_menus scopes terminal; do
  .venv/bin/python -B "scripts/test_rust_${test}.py" rust/target/debug/codex-rc --dist frontend/dist || exit 1
done
.venv/bin/python -B scripts/rust_diff.py rust/target/debug/codex-rc --dist frontend/dist
```

共用镜像已用缓存离线重建，锁文件匹配，归档校验与 docker load 通过。回退使用 `ce9f0ca2` 和该版完整快照，以免遗漏清理任务。

<a id="p5-01"></a>
## 2026-12-28 · P5-01 个人库、通知与终端入口

实现 `ce9f0ca2`。复核 671–690。本批新增或复验 21 条记录。累计复核 690/942，已实现 674 项，部分实现 16 项，未进入批次 252 项，待收尾 268 项。

新增独立偏好配额、新引用核验及序位投影。个人库 4 将两个菜单与外观在一次修订下提交。设备通知设置使用独立加密上下文，原生事件按目标、代次、会话、类别和请求标识去重。部署可显式启用独立 SSH 临时终端，默认关闭。隔离合成 SSH 只返回预设字节，不执行命令。

断网格式、偏好、通知、个人库及范围专项通过。Python 基准 30 项、原版菜单与偏好浏览器 16 项通过。双端验证通知、菜单、偏好目录、终端、作用域和阅读位置。未向任何外部设备发通知，未连接真实终端。仅构造器限制的允许列表用 Rust 单测验证。完整布局、阶段、持久终端、通知投递和跨目标排序尚待后续联验。

```bash
for test in preference notifications personal catalog::scope; do
  cargo test --manifest-path rust/Cargo.toml --locked "$test" || exit 1
done
PYTHONPATH=backend:tests .venv/bin/python -B -m unittest test_catalog_controls.CatalogControlTests.test_preferences_cas_target_account_and_revocation test_preference_slots test_personal_sync test_notifications test_transport.TransportTests.test_terminal_separate_pty_ownership_and_shutdown
for test in notifications session_menus preferences terminal scopes reading_position; do
  PYTHONPATH=backend:tests:scripts .venv/bin/python -B "scripts/test_rust_${test}.py" rust/target/debug/codex-rc --dist frontend/dist || exit 1
done
(cd frontend && node --test tests/workspace/session-menu.mjs tests/workspace/session-preferences.mjs)
```

回退使用 `ef5b9f3b` 和升级前完整快照。仅恢复主库会漏掉个人数据。

<a id="p4-10"></a>
## 2026-12-28 · P4-10 手动恢复与 P4 联验

实现 `ef5b9f3b`。复核 669–670。本批新增或复验 8 条记录。累计复核 670/942，已实现 656 项，部分实现 14 项，未进入批次 272 项，待收尾 286 项。

[P4 同候选报告](backend-p4.md)记录全量命令、162 组采集、24/24 双端 HTTP 成功模型、独立构建和回退。目录缺失期间维持退订限制。确认卸载后保留原线程定位，手动恢复不新开轮次。图片预览失败独立分类。计划写入排空后退出。Rust 313 项通过，Python 998 项通过、9 项平台跳过，原版工作台 397 项及完整浏览器回归通过。恢复可见轮询的隔离夹具修订为 `29481753`，未改工作台或断言。

F23-021、060、061、F08-021、F09-052 复核完成。F07-043 仍需偏好清理和空闲认证复核。完整设置 H016、会话排序 H114、两条旧探针的非零结果、Windows 与 Apple Silicon 实机缺口均保留。暂缓长稳测试。回退须使用 `e9fd10f3` 和升级前整套个人库 2 状态。

<a id="p4-09"></a>
## 2026-12-28 · P4-09 卸载等待与恢复

实现 `24848e10`。复核 667–668。本批新增或复验 2 条记录。累计复核 668/942，已实现 649 项，部分实现 19 项，未进入批次 274 项，待收尾 293 项。

[扫描](../../rust/src/catalog/scan.rs)保存开始时的暂停记录，按单调时间和新鲜目录决定是否恢复监控。等待中发生工作或审批只触发复核，未经授权的派生链不能参与重放。已接入会话的 canSend 表达原生直接输入能力，实际发送仍核对待办和当前轮次。

首轮子审批测试预期已恢复的父会话一定报告 canSend 为假，Python 实际随原生元数据返回真，Rust 原先按发送门禁返回假。已按主线区分能力与写入许可。保留禁止直接输入的断言，另测原生允许时两端均显示能力，同时确实拒绝写入，原生发送为零。断网格式和构建、4 项 Rust 扫描测试、36 项 Python 专项、3 项原版等待提示浏览器专项通过。双后端覆盖外部工作、子审批两种输入能力、控制、接入顺序、扫描监督与子审批重放。时钟边界通过注入时间验证。

```bash
cargo test --manifest-path rust/Cargo.toml --locked catalog::scan
PYTHONPATH=backend:tests .venv/bin/python -B -m unittest test_plan_release_scan test_plan_release_api
for test in release_scan approval_recovery scan_supervision control attachment_order; do
  PYTHONPATH=backend:tests:scripts .venv/bin/python -B "scripts/test_rust_${test}.py" rust/target/debug/codex-rc --dist frontend/dist || exit 1
done
(cd frontend && node --test --test-name-pattern="Plan release: (live wait|waiting|the open panel)" tests/workspace/plan-mode.mjs)
```

目录缺口和手动恢复留到 P4-10。回退使用 `66268f74` 与启动前快照，保留未知回执。

<a id="p4-08"></a>
## 2026-12-28 · P4-08 指定会话退订

实现 `c1b78977`。复核 665–666。本批新增或复验 7 条记录。累计复核 666/942，已实现 647 项，部分实现 19 项，未进入批次 276 项，待收尾 295 项。

[指定会话退订](../../rust/src/operations/plan_release.rs)通过现有操作日志，与配置写入互斥，派发前重新检查账号、目录、目标、队列、配置、消息预约和事件变化。只退订当前连接上的一个会话。结果未知时只查原操作，不重复执行。回执不表示原生已卸载。

首轮并发验证在构建完成前使用旧二进制，H100 返回 422 NOT_IMPLEMENTED。新候选去除该占位后，7 种回包分别在独立 Python 与 Rust 临时环境通过，含三种成功、两个明确错误、其他错误及无效状态。另通过配置和预检两组双后端、4 项互斥单测、6 项原版浏览器专项、脚本 Ruff 与断网格式编译检查。

```bash
cargo test --manifest-path rust/Cargo.toml --locked admission::plan
for test in plan_release release_check plan_tool; do
  PYTHONPATH=backend:tests:scripts .venv/bin/python -B "scripts/test_rust_${test}.py" rust/target/debug/codex-rc --dist frontend/dist || exit 1
done
(cd frontend && node --test --test-name-pattern="Plan release: (a right swipe|reopen|explicit|no confirmation|invalidating)" tests/workspace/plan-mode.mjs)
```

补验 5 项。当前暂停期间限制接入，等待到期、目录暂缺或新活动后的重新接入仍待下一批。回退使用 `e0cc984a` 及运行前状态快照，切换前核对在途和未知回执。

<a id="p4-07"></a>
## 2026-12-28 · P4-07 按方案启动与暂停订阅

实现 `e671629d`。复核 661–664。本批新增或复验 6 条记录。累计复核 664/942，已实现 640 项，部分实现 24 项，未进入批次 278 项，待收尾 302 项。

[协作模式](../../rust/src/sessions/collaboration.rs)在元数据变化时清除切换来源。原生通知前有其他活动时，保留最后观察到的模式限制，取消授权下一步的修订。双客户端分别确认模式、冻结方案、创建目标和独立启动消息，校验过期来源、他端先创建和同号重查。

Linux x64 断网编译、格式检查及两份脚本 Ruff 通过。Python 专项 34 项、四组双后端脚本和原版浏览器 26 项通过。Rust 单测按 collaboration 过滤未匹配测试，以上实际联测使用新二进制。

```bash
PYTHONPATH=backend:tests .venv/bin/python -B -m unittest test_collaboration test_plan_release_api
for test in adoption collaboration first_mode release_check; do
  PYTHONPATH=backend:tests:scripts .venv/bin/python -B "scripts/test_rust_${test}.py" rust/target/debug/codex-rc --dist frontend/dist || exit 1
done
(cd frontend && node --test --test-name-pattern="Goal creation|Plan release: explicit|Plan release: invalidating|Plan release: no confirmation|Plan: closing|Plan: explicit toggle|Plan: changes during|Plan: already default|Plan: attachment|Plan: unknown initial|Plan: three compact|Plan: a right swipe|Plan release: visible" tests/workspace/plan-mode.mjs)
```

补验 F18-029、039，F18-073 已验原版确认框，实际提交留到下一批。回退使用 `0cfba3a0` 与运行前状态快照，库版本未变。

<a id="p4-06"></a>
## 2026-12-28 · P4-06 创建并开始与目标重拟

实现 `1846fcc3`。复核 649–660。本批新增或复验 12 条记录。累计复核 660/942，已实现 635 项，部分实现 25 项，未进入批次 282 项，待收尾 307 项。

[空闲检查](../../rust/src/operations/idle.rs)在同一所有者、工作区、代次及会话内排除消息预约，持锁核对派发点，等待期间不占用同步锁。保留输入时间、设置、队列、目标和轮次变化点，启动消息在最终派发前再核对文件和原生状态。[预检](../../rust/src/catalog/plan_release.rs)遇到过期目录或接入缓冲停止。

Linux x64 断网构建、格式检查及消息单测 1 项通过。下列六组双端专项通过，含八种启动结果、同值设置通知、应答先到、竞争通知、长改长、读文件期间排队、同秒变更、末轮和游标异常。原工作台讨论与预检浏览器测试 19 项通过。

```bash
for test in goal_start goal_replace first_mode release_check collaboration adoption; do
  PYTHONPATH=backend:tests:scripts .venv/bin/python -B "scripts/test_rust_${test}.py" rust/target/debug/codex-rc --dist frontend/dist || exit 1
done
(cd frontend && node --test --test-name-pattern="Plan: update request|Plan: message preflight" tests/workspace/plan-mode.mjs)
```

F18-071、072 的 H100 提交校验待复验。回退使用 `823a13be` 与运行前状态快照，未变更表结构。

<a id="p4-05"></a>
## 2026-12-28 · P4-05 目标生命周期与模式切换

实现 `4ae79890`。复核 637–648。本批新增或复验 20 条记录。累计复核 648/942，已实现 625 项，部分实现 23 项，未进入批次 294 项，待收尾 317 项。

[启动](../../rust/src/operations/launch.rs)仅在明确请求首次创建并确认目标后生效。释放原目标操作后观察两秒，已出现原生轮次则不补发。否则用独立编号通过普通消息路径重新检查目标、附件、账号、输入版本、队列和末轮，重复查询不再次发送。[空闲重拟](../../rust/src/operations/idle.rs)监控活动、设置及队列事件，文件读写后重复核验。[预检](../../rust/src/catalog/plan_release.rs)按设备和目标签发确认版本，不主动退订。

Linux x64 断网容器通过 rustfmt 和 Rust 目标、计划专项各 5 项。Python 目标、重拟、预检、协作与计划流程共 87 项通过。原版工作台相同范围沿用 P4-04 的 111 项浏览器结果。下列双端专项通过，启动脚本分别测试正常发送、原生先启后停、输入排队、队列游标、末轮变化、目标回包未知和消息回包未知。

```bash
for test in goal_start goal_replace first_mode release_check collaboration goal_files goal_usage task_progress adoption plan_tool plan_review; do
  PYTHONPATH=backend:tests:scripts .venv/bin/python -B "scripts/test_rust_${test}.py" rust/target/debug/codex-rc --dist frontend/dist || exit 1
done
```

复验 8 项前批差距。按方案切换后启动仍待联测，H100 实际退订待接入。交接统计纳入两条无原始序号的 P5 扩展项，修正前一批分项少计两条，合计不变。回退以 `313e8d59` 和配套运行前快照为准，库版本未变化。

<a id="p4-04"></a>
## 2026-12-28 · P4-04 目标编辑与状态竞争

实现 `1fe404be`。复核 612–636。本批新增或复验 25 条记录。累计复核 636/942，已实现 605 项，部分实现 31 项，未进入批次 306 项，待收尾 337 项。

[计量](../../rust/src/sessions/goal_usage.rs)只保存目标修订、时间和一对有效计数。清除后丢弃旧候选。文件回读使用最后一次核对结果。[模式写入](../../rust/src/operations/collaboration.rs)复核目标、原生空闲、模型、权限和活动序号。仅收到匹配的原生设置通知才确认，超时保留未知回执，原修订失效。H084 第二页失败后可用原游标重试。跨父、重复游标和读取中关闭均未返回正文。计划工具回读版本不符后，原账号可人工复核，覆盖时保留用户值与生效值的区别。

Linux x64 断网容器通过 rustfmt、目标 5 项、设置 7 项 Rust 专项。Python 目标、协作、计划工具与管理相关 149 项和原版工作台 task-progress、plan-mode 的 111 项 Chromium 模拟测试通过。首次计量测试在 Python 通知到达途中立即读取，目标区暂不可用，测试解引用空值失败。改为先等控制版本到达再核对两项数值，原有并发失效断言保留。以下专项均双端通过。

```bash
for test in goal_usage task_progress plan_review goal_files collaboration models capabilities plan_tool; do
  PYTHONPATH=backend:tests:scripts .venv/bin/python -B "scripts/test_rust_${test}.py" rust/target/debug/codex-rc --dist frontend/dist || exit 1
done
```

本批保留 6 项部分实现。创建后观察、末轮、队列、重拟和实际退订分别随对应业务入口复验。无库变更，回退使用 `58f045df` 与升级前独立状态。全量及跨平台留 P4 末。

<a id="p4-03"></a>
## 2026-12-28 · P4-03 子代理、计划工具和额度

实现 `b1a1e7ae`，第 582–611 项。复核 30 项，28 项已实现，F18-080 和 F18-081 的模式写入联动留 P4-05。累计复核 611/942，已实现 586 项，部分实现 25 项，未进入批次 331 项，待收尾 356 项。

- [计划工具](../../rust/src/operations/plan_tool.rs)只接收明确确认的单键写入。独立读取通道排队后再查授权，提交原生版本并回读。冲突、相同值和不确定结果分别处理。权限只写允许的名称，发送前复查会话目录与设备。
- [长目标](../../rust/src/catalog/goal/files.rs)按受信原生主目录和操作回执派生唯一目录，核验空目录及完整回读。长正文和路径不进回执。目标未提交时可能留下已经写入的独立文件，不做自动删除。更换账号、超限、链接、内容改动、撤权及静默替换均有双端用例。
- [方案](../../rust/src/sessions/proposals.rs)按连续历史位置收集。默认模式可按核验的完整稿暂停创建目标。联合版本包括冻结稿，通知或读取确认目标已变就解除关联。切换模式后立即启动和空闲重拟仍待后续批次。验证忙库期间实时清单、模型、重路由、双设备额度缓存和权限目录五页上限。

**隔离验证**

Linux x64 断网构建。调整验收节奏前通过格式、严格 Clippy、308 个 Rust 测试、schema、Python 497 加 33 项、原版三项身份检查、领域 57、编辑器 23、工作台 124 加 28 和 Chromium 工作台套件。追加采纳逻辑后按新要求只跑相关检查，清单及目标各 4 个 Rust 单测通过。初次双端采纳测试以 HTTP 字段顺序计算摘要，在 Python 端失败，按原生投影顺序构造独立预期后两端均通过。未修改原版测试或接口。

```bash
for test in adoption goal_files task_progress proposal_pages plan_history usage plan_tool models capabilities; do
  PYTHONPATH=backend:tests:scripts .venv/bin/python -B "scripts/test_rust_${test}.py" rust/target/debug/codex-rc --dist frontend/dist || exit 1
done
```

以上脚本逐项使用隔离目录、设备和合成 SSH。P4 末再验同候选、浏览器、跨平台及完整回归。Windows 和 Apple Silicon 无新增实机证据。保留 H016、H114 与 F07-043。回退使用 `ff327502` 源码构建和运行前成套状态副本，本批无库升级，旧程序不能编辑本批创建的文件目标。

<a id="p4-02"></a>
## 2026-12-28 · P4-02 阶段、模型与活动分页

实现 `d3feafed`。第 545–581 项共 37 项，34 项已实现，3 项部分实现。累计复核 581/942，已实现 558 项，部分实现 23 项，未进入批次 361 项，待收尾 384 项。

- [接入事件](../../rust/src/sessions/attachment.rs)保留与当前轮匹配的步骤，原生终止后的迟到通知不改变进度。原生方案把增量、已完成条目和失败分开处理。丢失轮次开始通知时，首条完整结束事件仍可恢复终稿。摘要和截断历史不能授权采用。补测设备重试和换轮后拒绝旧指令。
- [清单持久化](../../rust/src/sessions/checklist/history.rs)按绑定、线程与稳定身份隔离，AES-256-GCM 的认证数据覆盖范围和确认时间。内存只留最近 32 个线程。单写队列合并同一范围，最多等待 128 项，繁忙时有限重试。临时身份只保存在连接内。后台失败或队列已满可能不能持久化，重连只将合法记录作为上次清单。验证合成密文解密、换账号、主动清空、删除后迟到写入及身份未稳定的行为。F07-043 的长时间关停和清理仍须复验。
- [账号与用量](../../rust/src/catalog/usage.rs)在同一连接缓存模型、模式、账号、活动与额度。模型按提供方隔离。双设备验证日桶筛选、令牌估算、动态窗口、旧式单组和拒绝回包。独立配置读取连接的账号不一致时，两端均在发出配置读取前返回 503。
- [设置回执](../../rust/src/operations.rs)按主线只包一层字段。两端直接核对合成库指纹，旧 Rust 双层指纹仅在授权命中后兼容读取，篡改不生效。验证连续两轮重路由刷新后分别保留。
- H109 混合轮包含聊天、命令、文件和 MCP。验证跨设备续页、错误归档范围、跨轮拒绝和未授权零原生读取。H094 交替读取 120001 字符的五页输出。原版工作台另验历史、执行、计划和模型权限面板。保留三项差距，F18-039 待完整目标正文与通知竞争，F18-054 待新建会话首次模式写入，F19-011 待权限和模式意图。长正文的 4000、4001、30000、30001 字符及显式附件开关已核对，实际文件操作由 P4-03 接续。

**验证与原始结果**

Linux x64 共用断网容器通过 rustfmt、严格 Clippy 和 307 项 Rust 测试。一次并行全套测试出现 `listener::occupied_address_and_partial_bind_release` 临时端口冲突，306 通过、1 失败。原样单独复跑及后续三轮完整运行通过，未修改监听逻辑或断言。六个 Rust 专属脚本通过 Ruff。schema、497 项 Python 和工具测试、另 33 项 Python 测试、三项身份检查、领域 57 项、编辑器 23 项、工作台 Node 汇总 124 和 28 项、Chromium 完整九段工作台旅程通过。Node 汇总中有只导出函数的文件，另以 `test:workspace` 实际调用，浏览器夹具与真实 HTTP 双端分开统计。

首轮挂起用量请求再换代，Python 为 503 `TARGET_READ_UNAVAILABLE`，Rust 为 409 `STALE_SCOPE`。原因为 Rust 先收到连接取消。调整为仅对已等待该原生回包的传输中断映射 503，保留派发前的失效判断。收紧断言后两端通过。台账初次检查先于本节写入，报缺少证据锚点，补齐后重新审计。

```bash
# RC、DIST、runner 采用 backend-p2.md 中的隔离配置
for name in plan_history usage models task_progress capabilities history_projection item_detail control history_overlay live_projection; do
  "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${name}.py" "$RC" --dist "$DIST"
done
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
"${runner[@]}" npm --prefix frontend run test:workspace
```

断网 Linux 单文件 SHA-256 为 `ad0d6c272cc39f8021e9e959c3121fe70071e67fb731cec1059479369f7a330f`，清单校验和上述十组双端专项通过。差异脚本退出 2，双方 failures 均为空，首页摘要一致。保留 H016 完整设置 422 及 H114 匿名、单目标、跨目标三处 405。累计审计 629 条批次记录及 1487 个源码位置。P0～P2 的 19 项差距仍保留。

按 [P3 回退脚本](backend-p3.md#隔离回退)在临时安装使用版本 2 和 3 重做升级回退。只读核验不升级，启动升级至 3，旧程序拒绝新版且未改动副本，恢复升级前备份后 HTTPS 首页、中央库和安装身份一致。中央库仍为 25，个人库从 0、1、2 升为 3。升级前先停对应测试实例并保留整套私有快照。回退使用 `19759d98` 与升级前配套目录，保留升级后的目录。Windows x64 与 Apple Silicon 本批没有实机证据。

<a id="p4-01"></a>
## 2026-12-28 · P4-01 活动、计划和账号读取

实现 `91c73be4`，匿名请求修正 `19759d98`。第 524–544 项已复核，20 项已实现，F18-029 部分实现。累计复核 544/942，已实现 524 项，部分实现 20 项，尚未进入批次 398 项，待收尾 418 项。

- [会话详情](../../rust/src/catalog/details.rs)分区读取。目标未设置与目标读取失败有不同结果。目标读取期间收到较新通知时，原有子会话结果仍可见。[子会话目录](../../rust/src/catalog/children.rs)只接纳当前原生账号、完整可见的派生链。H084 每页重新查链并核验根会话实例和子会话移除记录，不提供附加或写权限。
- [阶段清单](../../rust/src/sessions/checklist.rs)仅接收当前轮整表更新，空表清空，无效行拒绝整表。核对双设备看到的内容、修订和确认时间，以及完成后晚到清单、换轮与旧轮隔离。接入期缓冲、持久化和原生方案留 P4-02。
- [目标操作](../../rust/src/operations/goal.rs)支持创建、暂停创建、编辑、暂停、恢复和清除。沿用操作 ID、同会话互斥及未知结果核对。两设备并发验证参数不外传、同秒版本冲突、计数变化、通知抢先和回执丢失。长目标附件、按方案启动、明确启动及空闲重拟继续记在 F18-029。[目标路径](../../rust/src/catalog/goal.rs)验证 POSIX 与 Windows 原生地址，未绑定回执的引用不展示路径，不读文件。
- [权限与模式](../../rust/src/catalog/profiles.rs)按接入实例核对，两个目录分别制造分页循环，另一侧保持可用。账号只返回认证类型、套餐和时间。双设备同代次合并读取，重连重新核对。[计划工具](../../rust/src/catalog/plan_tool.rs)使用独立配置读取通道，区分继承、显式值、覆盖、配置档和版本不支持。普通失败不触发额度查询。
- [历史投影](../../rust/src/catalog/history/projection.rs)复测多问多答与普通文字、角色、命令和输出预算、耗时补算、错误过滤。H094 两个并发字符偏移互不影响。H109 验证归档参数及普通授权撤出。F23-060、F23-061、F08-021、F09-052 的子范围有新增证据，整体仍待后续批次补齐。

**隔离验证**

Linux x64 断网构建容器通过格式、严格 Clippy 和 300 个 Rust 测试。五个 Rust 验证脚本通过 Ruff。schema、两组 Python 与迁移工具测试（476、33）、身份预算 19 处引用与 17 个位置、协调器及 Chromium 基线、领域 57 项、编辑器 23 项和工作台 122 加 28 项通过。原版浏览器套件使用模拟接口。复现工作台使用 `node --test --test-concurrency=3`，第一组运行 `tests/workspace/{task-progress,plan-mode,history-activity,history-window,execution-search,interactions-settings}.mjs`，第二组运行 `tests/workspace/{chat-refresh,read-recovery,delivery,accessible-controls}.mjs`。双后端专项各用独立临时状态、合成 SSH、原生事件及 HTTPS 设备。

首个 Linux 候选 `91c73be4` 的 SHA-256 为 `5f8bf1b3c83b29052da46f5217a68e8cc34dba9539d870645ae26b34a01161b0`。八组专项通过。`rust_diff.py` 首轮退出 1，新增 `anonymous.status`。H089 匿名空对象在 Python 先做模型校验得到 422，Rust 原有匿名探针要求 401，首版复用消息校验顺序也返回 422。修正为沿用设置写入的认证顺序。保留原断言，新增合法目标请求体的匿名检查，双端均要求 401，且无目标查询或写入。

复测候选 `19759d98` 的 SHA-256 为 `1a2cc9869fe623e911653f25fd0ed13275d53679d1939152fbd1d25f669b2fe1`。八组专项全部通过，累计审计 592 条更新及 1,404 个源码位置。差异脚本退出 2，两端 failures 均为空，内嵌首页摘要一致，仅见 H016 以及 H114 匿名、单环境和跨环境三组既有差异。

```bash
# RC、DIST、runner 使用 backend-p2.md 中的隔离设置
for name in capabilities task_progress control models history_projection item_detail live_projection live_predecessors; do
  "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${name}.py" "$RC" --dist "$DIST"
done
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
# 以下专项使用开发构建
for name in history_anchors history_overlay history_merge history_continuation history_pages native_identity account_transition child_approvals management49 live_scope history_retry live_delta; do
  "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${name}.py" "$RC" --dist "$DIST"
done
```

构建脚本曾因有未提交的文档草稿而拒绝打包。尝试跨文件系统复制时硬链接失败，使用 `git clone --local --no-hardlinks` 创建干净的临时副本后构建成功。中央库 25、个人库 2 均未改动。回退在独立目录使用 `b143b747` 对应的程序和变更前私有状态副本。P3-01 的常驻预览未切换。无新增 Windows、Apple Silicon 实机或真实双客户端验收证据。下一阶段 P4-02 核对第 545–581 项。

<a id="p3-06"></a>
## 2026-12-28 · P3-06 附件改传与 P3 联验

实现 `e9fd10f3`，复测夹具 `bf63be1c`。第 521–523 项及 P0 的 F01-045 完成验证。P3 共 123 项，累计复核 523/942，已实现 504 项，部分实现 19 项，尚未进入实施 419 项，剩余 438 项。详见 [P3 独立验收报告](backend-p3.md)，含 146 组同候选采集、26 个 P3 HTTP 操作状态、原始异常、复现命令和回退演练。

- [工程上传](../../rust/src/operations/project.rs)沿用当前会话工作目录的 SFTP 核验。区分权限、目录消失、SFTP 不支持和传输错误。原版 Chromium 对真实 Python 与 Rust 服务分别执行直接上传、取消和确认改传。真实落盘后模拟错误长度和丢失回包，均提示核对目录且未自动重试。H101 无业务操作 ID，按原始契约修订了交接说明。
- [接入流程](../../rust/src/catalog.rs)在恢复和回放前核验关闭记录。无法读取时保留问题可见。两台设备核验同账号历史、实时重放、个人库锁、换账号和绑定修订。额外身份探测失败只舍弃偏好，已确认身份变化仍终止旧连接。
- 同一断网 Linux 单文件完成双端模型、原生双客户端和私有库回退验证。Rust 296 项、原版 Python 998 项通过，9 项平台测试跳过。前端八组、三项身份检查、schema 和 20 项迁移工具测试通过。Windows 及 Apple Silicon 已交叉编译并专项验证合成目标，实机和官方 Apple SDK 仍缺。H016、H114、空闲连接关停及旧冒烟差异继续保留。
- 修订 H054 与阅读位置夹具，分别复现损坏批次和授权移除。首轮浏览器失败及重试详见[原始记录](backend-p3.md#首轮失败及复测)。回退使用 `5385d29f` 配套升级前整套 Rust 私有快照，不覆盖新状态。常驻预览继续使用 P3-01。下一阶段为 P4-01。

<a id="p3-05"></a>
## 2026-12-28 · P3-05 混合输入和异步互斥

实现 `66205fee`。第 511–520 项与 13 项直接前置已复核，补齐第 424 项 F15-047。累计复核 520/942，已实现 500 项，部分实现 20 项，422 项尚未进入实施，剩余 442 项。

- [异步问题](../../rust/src/sessions/questions.rs)在同轮审批阻塞时提供与设备、题目和轮次绑定的排队版本。用户选择排队时内容留在原版工作台，服务端对阻塞期提交仍作拒绝。[派发](../../rust/src/operations/questions.rs)在写出前再次检查当前题目和阻塞状态。接受后按原生结果确认。两台设备同时关闭与回答，只有一方成功，两个客户端都保留其他题。改题后重取原关闭回执不会影响新题。拒绝、外部抢答和未知结果未自动重放。
- [关闭记录](../../rust/src/sessions/dismissals.rs)用密钥摘要区分所有者、SSH 绑定、账号、线程和有序选项。每个范围只保留最近 512 条。先取得个人库写入权，再锁定中央授权记录，提交成功后才更新卡片。验证合成写入异常、删除标记和不同范围的裁剪。未登录或 API Key 模式只在当前连接内记忆，实测 API Key 同代次重新接入过滤原题，换代次可再次看到。
- [个人库](../../rust/src/store.rs)仅在核对完整结构后将旧 Rust 版本 0 或 1 升至 2。只读检查不会升级。保留外观、阅读进度和删除记录，中央库仍为 25。拒绝未知版本和不完整结构。旧程序不识别新版个人库。回退在独立目录配套使用 `da461331` 的程序及升级前私有快照，保留本次环境。
- [保密提问](../../rust/src/interaction.rs)仅允许完整且匹配活动轮的题目应答。原版 Chromium 编辑器显示密码输入，同组改题后清空旧值且不能找回。双设备真实 HTTPS 验证旧版被拒、原生一次响应和回执无答案。另核对独立工程上传、混合输入及超限拒绝、确认后的合成批量删除与占用拒绝。未操作真实会话。

**验证与异常**

共用断网构建容器通过格式、严格 Clippy、296 项 Rust 测试及开发构建。schema 检查、5 个脚本 Ruff、300 项 Python 与迁移工具测试、三项身份检查、原版编辑器 23 项、工作台 82 项及保密题遮罩专项通过。编辑器和工作台使用模拟接口，双后端专项使用独立合成 SSH 与原生事件。

首次编译发现初始化函数改名后留有原调用，已修正。首次重连断言误以为改题会回到原位置。Python 保留现有题序，将之前已关闭而改版的题追加到末尾。Rust 已对齐并断言两张卡片的顺序和身份。修改夹具时有一次取错卡，首次保密题测试在编译完成前使用上次二进制得到空列表，均已用对应构建复测通过。

从实现提交断网构建 Linux x64 单文件，SHA-256 为 `83dd695d8c0d3a3b10bad0fb36c0c9ed337955fa4713256e464cd8badfe7ec9b`。下列前八组在同一单文件上复测，后两组使用开发构建。差异验证双端首页摘要一致，failures 均为空，退出 2 仅见已登记的 H016 与三种 H114 请求。逐号审计 567 条实施更新、1,351 个代码位置。Windows x64 主程序与测试交叉编译通过。Zig 首次因重复目标参数失败，随后因缺少 iconv 链接库失败。使用 Zig 的 macOS 13 目标并移除冗余链接参数后，主程序和测试均通过链接。编译器仍提示缺少官方 Apple SDK。

```bash
# RC、DIST 与隔离 runner 见 backend-p2.md
for name in reading_position async_cards pending_revisions management49 media49 project_boundary final_guard confirmation approval_recovery history_pressure; do
  "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${name}.py" "$RC" --dist "$DIST"
done
"${runner[@]}" node scripts/rust_secret_browser.mjs
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

P3-06 继续附件改传、重连读库故障和同候选联验。无新增 Windows、Apple Silicon 实机或真实原生双客户端验收结论。独立常驻预览仍为 P3-01。

<a id="p3-04"></a>
## 2026-12-28 · P3-04 管理写入与人工响应

实现 `5385d29f`。第 485–510 项共 26 项通过隔离验收。24 项直接前置中曾部分实现的 F15-043 本轮补齐。累计复核 510/942，已实现 489 项，部分实现 21 项，432 项尚未进入实施，剩余 453 项。台账按原编号核对 556 条更新、1,329 个代码位置。

- [创建目录](../../rust/src/directories.rs)区分无权限、结果未知和已创建但不能进入。分别模拟 SFTP 写入成功后丢失回包和明确拒绝，父目录回查仅见一个新子目录。正常返回后在两端的独立测试库各查到一条绑定设备与目标的成功审计。[工程上传](../../rust/src/operations/project.rs)在发布前检查取消，改名前发生同名竞争保留对方内容，断流只清理已确认创建的临时文件。
- [模型目录](../../rust/src/catalog/models.rs)按目标、线程、提供方和归档范围分页读取，过滤隐藏项及私有嵌套字段。未唤醒历史。首次命名与[设置提交](../../rust/src/operations/settings.rs)分离，按当前线程和原生支持范围逐字段校验，显式清空服务档位与省略字段分别登记。双设备同操作未重复派发，等待期间退出登录后不写出。权限配置和协作模式修改继续按 P4 实施。
- 合成删除、批量取消归档、四条连发容量、等待十秒后拒绝、计划气泡固定轮次、纯图片启动与追加均通过。未对真实会话执行操作。[审批](../../rust/src/interaction.rs)区分终端输入、人工确认、文件移动、权限、MCP 工具和正式提问。不同移动路径即使展示文字一致，旧版本仍失效。本轮权限仅返回原生申请中的文件系统和网络字段。显式空 MCP 展示列表时 Rust 保持隐藏底层参数，Python 可回落到底层参数，保留此差异。
- [异步问题](../../rust/src/sessions/questions.rs)将标准原生答案投影为可读历史与摘要。引用及无效数组不销题。关闭与回答各自绑定设备、轮次和完整题目。关闭一题无需向原生写入，旁边的审批保持待处理。当前关闭只保存在已接入线程内存。P3-05 继续验证账号持久化、同轮审批队列和并发互斥。F15-047 保留旧回执与修订后题卡的联验。

**验证与异常**

Linux x64 共用断网镜像通过格式检查、严格 Clippy、295 项 Rust 测试和开发构建。schema 和 8 个脚本的 Ruff 通过。原版 Python 与迁移工具测试 291 项、三项身份检查、Chromium 编辑器 23 项和工作台 156 项通过。工作台使用模拟接口，含目录、计划、投递、移动审批、设置和回执。

首次 Clippy 提示可用 unwrap_or，改用过滤后回退，保持未知类型不可批准。历史压力专项首次失败于切轮前后版本均为空。已将先于活动轮到达的完整命令或文件审批绑定到当时的展示快照，实际提交在预检和写出前仍须匹配活动轮。复测历史压力、缓存与待办修订通过。首次登记台账时实现提交变量尚未传入，提交一致性检查阻止了写入，审计报 F11-021 无记录。复核 HEAD 后登记并重新审计通过。

从实现提交断网构建 Linux x64 单文件，SHA-256 为 `61eb210d8d5d328711a7e41cce99dc74fb4ea6b6bbfdfc09d04e4e4c6c3e8648`，版本 0.0.4、API 2、中央库 25。以下前十个专项在同一单文件复跑通过，其余专项使用开发构建。双后端差异脚本在两次构建均退出 2，首页摘要一致，两侧 failures 为空，保留 H016 的 422 与 H114 三种请求的 405。

```bash
# 参数与临时隔离环境见 backend-p2.md 的复现章节
for name in serial_messages models pending_revisions project_boundary async_cards directory_admission media49 management49 child_approvals history_pressure preflight history_cache attachment_patches approval_recovery final_guard receipt_races confirmation management p3_writes control; do
  "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${name}.py" "$RC" --dist "$DIST"
done
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

未新增 Windows x64、Apple Silicon、真实原生双客户端或长稳证据。独立预览仍使用 P3-01。回退验证环境时使用 `f5f479e5` 的程序与配套私有快照，保留当前状态和复测记录。

<a id="p3-03"></a>
## 2026-12-28 · P3-03 创建、并发发送与子代理

实现 `7d0ec74f`。复核 458–484，新增 26 项已实现，F15-043 缺异步关闭与互斥联验。补齐 F15-002、F15-010、F09-055、F16-067。累计复核 484/942，已实现 462 项，部分实现 22 项，458 项尚未进入实施，剩余 480 项。台账核对 529 条更新和 1,269 个代码位置，P0～P2 仍有 20 项部分实现。

- [目录](../../rust/src/directories.rs)对签名父级下的单级名称采用与目录检索相同的 Unicode 折叠。每次分块写入后核对[工程文件](../../rust/src/operations/project.rs)偏移，短写不会被下一块掩盖。合成目标验证磁盘不足、首块后撤权和声明长度 3、4、5 字节的边界。
- [会话操作](../../rust/src/operations.rs)核对创建结果、外层模型及权限，区分未知回执和新建，防止重复派发。[管理操作](../../rust/src/operations/management.rs)验证取消归档、侧聊集合、批量归档和有界删除诊断。并发发送在写出前复核轮次和系统错误，额度状态区分等待、可继续和不可用。[图片](../../rust/src/raster.rs)验证 JPEG、PNG、WebP 方向校正，去除元数据，重编码仍超限时拒绝。
- [审批补读](../../rust/src/catalog/approvals.rs)走有界历史通道，回读时要求同一请求修订、轮次和条目。核实[子代理](../../rust/src/catalog/children/replay.rs)父链与等待状态后才重新附加，原生请求编号可在不同子代理上重合。终端已解决、父链改变或等待结束时均不发旧审批。隔离提示过期一并清理路径和重试。独立保存[异步提问](../../rust/src/sessions/questions.rs)和已答标记，释放历史缓存不复活已答题。

**验证与异常**

Linux x64 共用容器通过格式检查、严格 Clippy、287 项 Rust 测试和开发构建。schema 比对、8 个专项脚本的 Ruff、255 项 Python 与迁移工具测试、三项身份检查通过。原版 Chromium 模拟接口的编辑器 23 项及交互版本、投递、移动端审批、设置、回执和会话动作 82 项通过。

首次 Clippy 报嵌套判断可合并，流式分块实现因异步闭包的 Send 约束未通过编译，已提取独立读取方法。首次补读在主通道未得到条目，改走受控历史通道。首次在创建结果未知后再次创建，Python 返回 409 WRITE_REJECTED，补验人工复核后才继续。一次并发测试中监听地址占用用例报 AddrInUse，282 项中失败 1 项，单测及后续全套复跑通过。该次中断后使用旧开发程序的异步题专项超时，重新构建后通过。

首块后撤权的初始比较预期两端均为 403。Python 将 PermissionError 按 OSError 处理，实际返回 503。Rust 返回 403。两端只写入首个 128 字节块且未发布文件。非法子目录名称沿用既有 409 与 422 差异，根目录、无效签名和失效设备均为 409。 双后端差异脚本退出 2，两个 failures 均为空，首页摘要一致。保留 H016 完整设置 422 与 H114 匿名、单目标和跨目标排序 405。

**复现与回退**

从本轮实现提交在共用镜像断网构建 Linux x64 单文件，SHA-256 为 `6d5e086069827ee35bd00e383406894ddb2e47cab11d579ffc5105d89a0f9648`，包版本 0.0.4、API 2、schema 25。按 [P2 隔离步骤](backend-p2.md#复现)准备夹具。前八个专项及差异比较使用同一单文件，其余六个专项在开发构建复跑。

```bash
for name in async_cards child_approvals approval_recovery control media49 management49 directory_admission project_boundary serial_messages live_reconnect attachment_patches admission final_guard pending_revisions; do
  "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${name}.py" "$RC" --dist "$DIST"
done
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

未新增 Windows x64、Apple Silicon 实机、原生双客户端或长稳结论。删除只用合成目标。局域网预览仍运行 P3-01，本轮未替换程序。验证环境回退可用 `b072dbda` 及其配套隔离快照，保留新状态和原始结果。

<a id="p3-02"></a>
## 2026-12-28 · P3-02 目录签名与操作预检

实现 `7f5b22e6`。复核 425–457，32 项已实现，F15-002 的非阻塞提问仍需补齐。追加前批五条证据，F11-008、F10-001、F10-021、F23-058 已补齐，F15-010 仍需验证缺失上下文补读期间的解决事件。累计复核 457/942，已实现 432 项，部分实现 25 项，485 项尚未进入实施，剩余 510 项。

- [目录](../../rust/src/directories.rs)区分新建空白会话与已有项目，分页签名绑定主体和连接，有效性检查覆盖空目录及超量目录。专项在临时源码副本中构造受限线程集合，核对 100、101 和默认无限制三种情况，未向产品增加绕过授权的配置。[工程文件](../../rust/src/operations/project.rs)限制每个目标一个上传、全局四个。独占打开成功才拥有临时文件的清理权。模拟打开超时后由其他进程创建的同名文件未被误删。
- [管理写入](../../rust/src/operations/management.rs)支持普通及归档会话重命名。晚到回执不能覆盖较新的名称事件。归档和合成删除前再次验证账号与关联，区分明确占用、引用不明和结果未知。批次读取时按原顺序重算清单，交换完整成员行或删除已登记操作都返回 404。首项断线后回读为未知和跳过，未重复派发。[回执](../../rust/src/operations/receipts.rs)复用失联写入结算逻辑。
- 消息按轮次、模型、设备版本和字节预算复查。模型目录慢响应期间换为不支持图片的模型时未投递。历史图片按原位置读取，拒绝越权或错项。普通表单不会取得 MCP 同意按钮。
- [子代理](../../rust/src/catalog/children.rs)从受核验的活动父链投影命令、文件和权限审批。按来源隔离相同原生编号、上下文和解决事件，循环关系不产生可提交卡片。待办索引不完整时不暴露可操作键。缺请求重接、祖先变化、补丁竞争和异步问题继续按 P3-03 至 P3-06 联验。

**验证与异常**

在 Linux x64 的共用离线镜像内通过格式检查、Clippy 严格模式、280 项 Rust 测试和开发构建。整合中首次检查发现请求辅助方法缺失和 ICU 分类集合不能按位合并，补齐方法并分别判断类别后复跑通过。schema、七个专项脚本的 Ruff、213 项 Python 和迁移工具测试、三项身份检查通过。原版 Chromium 模拟接口的编辑器 23 项和交互版本、投递、回执、会话动作 77 项通过。双后端对照退出 2，两侧 failures 为空。保留 H016 完整设置 422 和 H114 匿名、单目标、跨目标排序 405。首次台账审计时本节锚点尚未写入，F23-058 证据链接校验失败，补入本节再审计。

以提交源码断网构建 Linux x64 单文件，SHA-256 为 `fafc4336a70ab001e2b81a4e68ebab5410948203928a8a027074b3de4639cde8`。包信息仍为 0.0.4、API 2、schema 25。下列前六组专项在同一候选上复跑通过。P2 及以前的 400 项中 378 项已实现，22 项部分实现。已复核范围的台账审计通过 457 项、498 条更新、1198 个代码位置。

按 [P2 隔离步骤](backend-p2.md#复现)分别准备两个临时状态目录和合成 SSH 目标。以下专项使用原版工作台，原生端由夹具模拟。

```bash
for name in preflight pending_revisions child_approvals directory_admission project_boundary p3_writes management storage_faults item_detail final_guard confirmation crash delivery receipt_races serial_messages live_reconnect approval_browser; do
  "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${name}.py" "$RC" --dist "$DIST"
done
```

本轮未增加 Windows x64、Apple Silicon、真实原生双客户端或长稳证据。单独授权的局域网 HTTPS 预览已在 P3-01 记录之后启用，仍使用 `b57cbc66`，独立状态、私有配置、仅管理员初始账户。部署机实测登录页和就绪 200，匿名目标接口 401。无生产变更。P3-02 验证环境可切回 `8c74edb9` 的构建与配套隔离快照，保留新库和测试结果。

<a id="p3-01"></a>
## 2026-12-28 · P3-01 会话准入、消息与待办

实现 `b57cbc66`，共用离线构建工具 `dd305b08`。复核清单 401–424，19 项已实现，5 项部分实现。追加 P0 的 F01-038、041～045 及 F23-058 证据，F01-041 至 F01-044 完成。本轮按 F 号去重后累计复核 424/942，已实现 396 项，部分实现 28 项，518 项尚未进入实施批次，剩余 546 项。

- [目录](../../rust/src/directories.rs)使用当前账号的原生目录与已核实空白会话。创建前区分本地盘符和 SFTP 表示，再核验目录、设备和授权。[工程上传](../../rust/src/operations/project.rs)复用授权 SSH 通道，核验工作目录、文件名和字节上限。H101 合法中文名 4096 字节返回 201，内容和 0600 权限一致。4097 字节为 413。同名、链接和目录改变均未写入。
- [管理操作](../../rust/src/operations/management.rs)复用现有操作回执和发送前授权检查。对已加载未附加的会话手动恢复只订阅一次。[删除诊断](../../rust/src/operations/management/inspection.rs)检查当前账户的已加载会话、祖先和关联引用。祖先关系不成立、次页损坏或游标循环时不披露标题，不给出零引用。合成删除的本地回执和原生事件都到达时仅清一次置顶。清理失败不会中断事件流。持久待清理标记的重启补偿、队列拥塞和关停留 F07-043 及 P5。
- [批次](../../rust/src/operations/batch.rs)先提交整批登记，再逐项验权。第二个成员写入失败时没有残留或原生派发。并发重复请求只看原清单，数据篡改后不返回成员。H054 合法读取 200，未知和跨主体批次 404。H054、H101 在 P2 的 422 占位结果保留在原阶段记录，专项现要求真实查询和文件回读。
- [消息](../../rust/src/operations/messages.rs)按设备和轮次复核意图。相同操作跨设备只投递一次，改正文复用 ID 报冲突。文字、图片和文本附件共用部署预算，支持三种声明格式的静态图片，仅在当前模型支持图片时发送。降低配置后验证三字符、三图、单图字节、一个文件和文件名加内容 17 字节同时到限可发送。多一个字符、图片或字节均拒绝。[栅格转换](../../rust/src/raster.rs)按声明解码并转换为 JPEG，历史位置保持，伪装 TIFF 不派发。
- [交互](../../rust/src/interaction.rs)将设备、连接、线程实例、原生参数及可见投影绑定至版本。重复通知不产生第二张卡，改版使旧响应失效。已提交的条目继续计入待办，但不再提供可提交键。未知后同 ID 重试不重复答复，迟到确认可结算。普通历史交互读取不会唤醒会话。

**验证与原始异常**

Linux x64 隔离环境。开发构建的格式、Clippy、277 项 Rust 单测、schema 对照、Ruff、162 项 Python 与迁移工具测试、三项身份检查、原版 Chromium 编辑器 23 项通过。编辑器测试用模拟接口。两个独立后端分别使用私有临时库、TLS、合成 SSH 和模拟原生协议。双工作台重连通过。Windows x64 与 Apple Silicon 沿用 P2 证据，本批未新增交叉构建、实机或真实原生双客户端结果。

首次编译的中断分支返回值类型不一致，已转为无正文的确认。首次配对退出 1，新增的五个写入口对匿名空请求返回 422。恢复 Rust 原有的先验身份 401，已登录的缺字段请求仍为 422。Python 对这类空请求先校验模型。未改差异脚本。复跑退出 2，两端均无未解释差异，保留 H016 完整设置 422 和 H114 匿名、单目标、跨目标排序 405。

新增夹具首次在初始扫描完成前检查索引，Python 报不完整，现显式完成一次扫描。置顶测试原夹具不接收归档目录查询，首次为 503，现模拟独立空归档集。首次模型测试直接切换同一模型能力，Python 仍使用 120 秒目录缓存，现使用同目录两种模型并保留成功和拒绝断言。Rust 当前实时读取模型目录，后续模型阶段复核缓存行为。单独排查匿名路由时漏建合成主机公钥文件，隔离 CLI 启动拒绝，使用标准合成 SSH 夹具后完成复测。

同一断网单文件重新运行 management、project_boundary、pending_revisions、p3_writes 四组专项，均通过。已复核范围的台账审计通过 424 项、460 条更新、1128 个代码位置。

**构建与复现**

[通用镜像](../rust-rc-server.md#共用离线构建镜像) `codex-rc-rust-builder:1.101.0` 使用已有工具链、370 个锁定 Cargo 包和 114 个 npm 包。镜像 ID `sha256:de210ed7a6b7c95da99f5b88aea66799dbbea6bd77315e3f2b5a62ce482fd17e`。本地导出包约 735 MiB，SHA-256 `07dbfd04c94ea2a0bbf136492ba7770090fb7af2dd79d27bbc2a0bba509ae90a`，校验、导入与断网运行通过。镜像和构建产物均不入库。开发模式和基于提交的断网全新构建通过，后者的 Linux x64 单文件 SHA-256 为 `19ac8f0015e2f0d441054819ab02692d9c34effdc547e08fcdeb16927a0253ef`，包信息为 0.0.4、API 2、schema 25。未部署。

独立副本按 [P2 隔离步骤](backend-p2.md#复现)准备 `runner`、`RC`、`DIST` 与宿主机开发依赖。原版工作台为 `ee625a36` 的 Web 0.0.5。以下命令在仓库根运行，构建候选时使用干净的已提交源码与未占用的输出路径。

```bash
bash scripts/container-build-rust.sh dev
bash scripts/container-build-rust.sh build
export PYTHONPATH=backend:tests:scripts
"${runner[@]}" .venv/bin/python -B scripts/export-rust-schema.py --check
.venv/bin/ruff check --no-cache scripts/test_rust_{management,p3_writes,project_boundary,pending_revisions,limits,p0_routes}.py
"${runner[@]}" .venv/bin/python -B -m unittest test_catalog_controls test_catalog_authorization test_catalog_lifecycle test_device_commands test_directory_tree test_project_upload_failures test_commercial_writes_batches test_commercial_writes_interactions test_delete_diagnostics test_config_file test_transport scripts.test_rust_inventory scripts.test_rust_diff scripts.test_rust_matrix
for name in auth-inventory auth-coordinator auth-baseline; do npm --prefix frontend run "test:$name" || exit 1; done
(cd frontend && "${runner[@]}" node --test tests/commercial-ui/composer.test.mjs)
for t in management project_boundary pending_revisions p3_writes p0_routes limits confirmation final_guard receipt_races intent serial_messages live_reconnect history_pressure item_detail control http approval_browser history_projection catalog_allowlist; do
  "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

**剩余与回退**

F11-008 仍缺受限构造的目录写读专项。F10-001、F10-021 继续重命名和发送排队期间增加关联引用。F15-010、F15-047 分别继续子代理路径和异步关闭。P0 保留终端能力、附件改传、批次遗留状态等未结项。下一批 P3-02 为 425–457。回退使用独立副本从 `1dd6da0b` 和相配锁文件构建，使用操作前的隔离备份，不能通过程序回退撤销已确认的原生操作或工程文件。未更改产品版本、库结构、原版代码、测试与接口契约。

<a id="p2-10"></a>
## 2026-12-28 · P2-10 有限补页与 P2 联验

`b8bea54` 对应 399–400，F16-056、F16-069 均已实现。另补 F07-043 在途历史和工作台停止证据，仍为部分实现。P2 共 110 项，101 项已实现、9 项部分实现。累计复核 400/942，373 项已实现、27 项部分实现、542 项未进入实施批次。按要求在第 46 阶段停止，P3-01 待开始。详见 [P2 隔离验收](backend-p2.md)。本批代码回退点为 `ad6abed`。若回到 P1，须配套使用个人库升级前的完整备份。

- 同一线程双设备阅读。工作台重连时，窗口重叠不补读，缺六轮时自动补读两次即停，用户明确操作后才读剩余两页。保留草稿和阅读锚点，切换线程后原设备与另一设备互不串流。未触发额外认证、重复附加或原生写入。
- 助手或计划收到合法增量后同步进行中状态。保留裁剪前缀，不拼接跨省略区的尾部。终态、类型和线程不符时拒绝迟到增量。原版前端在两段同时合并且同项被整体改写时可能暂留旧文字，后续增量采用新快照。
- 开发构建的格式、Clippy、269 项 Rust 测试、schema、Ruff、Prettier、20 项迁移工具测试、33 项关联 Python 测试、86 项原版前端测试、10 项模拟传输测试和三项身份检查通过。下列 58 组隔离专项按列明范围通过。Windows x64 和 Zig 辅助 Apple Silicon 主程序与测试交叉构建通过，缺两平台实机和官方 Apple SDK。
- 同候选 134 组采集通过，首轮异常和 `19695e0` 对 H094 测试时序的修正见验收报告。原版 Python 全套 998 通过、9 跳过。原版前端八项回归通过。断网原生双客户端通过 19 个 HTTP 操作。配对退出 2，仅 H016、H114 已登记差距。另保留原冒烟 403/409、原生离线时序、完整布局 422 和空闲 HTTPS 退出差异。未更改原版前端、Python 后端、主线测试或接口契约。

复现使用 [P2 隔离验收](backend-p2.md#复现)的私有目录、`runner`、`RC` 和 `DIST`。以下独立配对命令保留已知差异的退出码。


复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_history_cache test_live_transcript test_plan_proposals
for t in live_shutdown live_reconnect history_deltas live_predecessors history_cache history_pressure history_retry history_trim live_negotiation live_projection live_delta live_scope workspace_selection workspace_frames workspace_events history_merge history_overlay history_prefetch history_reader history_anchors history_projection history_warm history_continuation history_pages catalog_attachment attachment_patches attachment_order serial_messages reading_position online read_samples confirmation intent shared_reads history_channel account_transition bindings write_phases receipt_races control diagnostics reset_races revocation catalog_allowlist catalog_admission notice shutdown limits admission late final_guard p0_routes device_switch connection_retire; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
"${runner[@]}" .venv/bin/python -B scripts/test_rust_scan_supervision.py "$RC" --dist "$DIST" --case events --case created --case retire --case unsubscribe --diagnostics
"${runner[@]}" .venv/bin/python -B scripts/test_rust_workspace_presence.py "$RC" --dist "$DIST" --case visibility --case mutes --case browser
"${runner[@]}" .venv/bin/python -B scripts/test_rust_active_catalog.py "$RC" --dist "$DIST" --case isolation --case staging --case preview --case subscriptions --diagnostics
"${runner[@]}" .venv/bin/python -B scripts/test_rust_catalog_pages.py "$RC" --dist "$DIST" --case browser --case overview
(cd frontend && node --test --test-concurrency=3 --experimental-strip-types tests/domain.mjs tests/workspace/{reading,history-window,read-recovery}.mjs)
node --test --test-concurrency=3 scripts/rust_{history_bridge,history_trim,live_adapter}.mjs
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p2-09"></a>
## 2026-12-28 · P2-09 前驱与缺口识别

`7024c75` 对应 397–398，本批 2 项已实现。累计复核 398 项，371 项已实现，27 项部分实现，942 项还有 571 项未完整实现。回退点 `5044115`，使用对应的私有状态备份。

- 复现了旧 Rust 在 7 条长消息、长失败说明和 8 项执行输出并存时，单纯输出变化会挤掉一条聊天记录。原版 Python 在同样输入下保持正文序号。现在先独立选取最多 208 KiB 的正文条目，再按总帧余量分给执行预览。端到端逐条核对 8 次输出均保持 `baseSeq = seq = 1`，重新订阅仍含 7 条消息和 8 项预览。含外层元数据的事件不超过 256 KiB。单测另用 4096 个四字节字符的失败说明复核缩短预览后重置帧的总大小。
- 双端分别用两个独立设备登录同一账号，读取同一合成线程。一个设备重订阅、新序号从 1 开始，另一个沿用原前驱。切换到未加载历史时只收到空重置，再切回得到新流及完整尾段，整个场景只附加一次。另验活动和协作模式不推进正文序号，关闭后重新附加沿用本订阅的流号。
- 共同锚点按轮次和条目组合匹配。同轮滑动且有重合标为 `window`，同轮无共同条目、跨轮同名条目均标为 `gap`。原版适配器在模拟传输上验证重放仅出现一次、丢前驱只重订阅一次、错流和无法应用的增量不推进位置。自足重置跳号时，前端即使收到 `window` 也按缺口处理。迟到的旧订阅及不匹配的目标、代次和线程未混入当前正文。
- Linux x64 格式、Clippy、265 项 Rust 单测及构建、schema、Ruff、Prettier、20 项迁移工具测试、5 项原版 Python 测试、85 项原版前端及 4 项适配器测试、三项身份检查通过。下列 55 组隔离专项按列明范围通过。断网原生双客户端核验 19 个 HTTP 操作，配对退出 2，仅 H016、H114 已登记差距。Windows x64 与 Zig 辅助 Apple Silicon 主程序和测试交叉构建通过，缺两平台实机及官方 Apple SDK。下一批 P2-10 核验断线补页、已截断和已完成项及同候选联验。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_live_transcript
for t in live_predecessors history_cache history_pressure history_retry history_trim live_negotiation live_projection live_delta live_scope workspace_selection workspace_frames workspace_events history_merge history_overlay history_prefetch history_reader history_anchors history_projection history_warm history_continuation history_pages catalog_attachment attachment_patches attachment_order serial_messages reading_position online read_samples confirmation intent shared_reads history_channel account_transition bindings write_phases receipt_races control diagnostics reset_races revocation catalog_allowlist catalog_admission notice shutdown limits admission late final_guard p0_routes device_switch connection_retire; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
"${runner[@]}" .venv/bin/python -B scripts/test_rust_scan_supervision.py "$RC" --dist "$DIST" --case events --case created --case retire --case unsubscribe --diagnostics
"${runner[@]}" .venv/bin/python -B scripts/test_rust_workspace_presence.py "$RC" --dist "$DIST" --case visibility --case mutes --case browser
"${runner[@]}" .venv/bin/python -B scripts/test_rust_active_catalog.py "$RC" --dist "$DIST" --case isolation --case staging --case preview --case subscriptions --diagnostics
"${runner[@]}" .venv/bin/python -B scripts/test_rust_catalog_pages.py "$RC" --dist "$DIST" --case browser --case overview
(cd frontend && node --test --test-concurrency=3 --experimental-strip-types tests/domain.mjs tests/workspace/{reading,read-recovery}.mjs)
node --test --test-concurrency=3 scripts/rust_live_adapter.mjs
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p2-08"></a>
## 2026-12-28 · P2-08 增量协商与缓存回收

`5e86bd9` 对应 392–396，本批 4 项已实现，F16-067 部分实现。累计复核 396 项，369 项已实现，27 项部分实现，942 项还有 573 项未完整实现。回退点 `b9b8069`，使用对应的私有状态备份。

- 基线可复现未宣告 `transcriptRecoveryV1`、文件差异上下文不完整。现在每条 WSS 独立宣告能力，支持端点按订阅选择是否启用。仅在成功发出后提交序号与投影，旧订阅的取消不能清除当前流。原版适配器双连接模拟验证降级后先等新目标映射，再按对端能力订阅。普通订阅的帧不含恢复字段。
- 原版 Chromium 工作台打开合成账号的全部消息渲染选项，按 H108 的 256 KiB 页界读取 20 或 22 个旧页。展示量越过 4 MiB 后，顶部滚动和 WSS 推送都未自动补回。连续裁剪的中间页合为一个入口，手动点击只读原签名游标一页，下一缺口仍可手动读，锚点偏差小于 3 像素。网络断点单列 P2-10。
- 服务端逐层验证单轮 250 项、总计 1000 项与 2 MiB 编码预算。先移除无保护旧轮，再移除受保护轮中的可移除项。仅余受保护内容时缩短展示预览。13 个直接待办同时存在时，转义控制字符使预算溢出，核对命令、目录、文件原始差异和版本未被裁剪。修订使旧版本失效，已解除的待办不靠缓存复活。压力夹具不发送审批决定。异步问题已答状态、子代理审批引用及缺失依据补查留 P3 联验，F16-067 不计入已实现。
- 同一已核验实例在订阅被拒、冷却后重挂，按轮次、条目及类型补回缺失时间、客户端标识和已观察模型。不同轮次、空快照和替换实例不借用旧展示事实，保留待办与输入时钟，清除旧额度失败、重试和活动轮。
- Linux x64 格式、Clippy、262 项 Rust 单测及构建、schema、Ruff、Prettier、20 项工具测试、70 项原版 Python 测试、重建参考用例 1 项、86 项原版前端及补充 2 项、三项身份检查通过。下列 54 组隔离专项按列明范围通过。断网原生双客户端核验 19 个 HTTP 操作，配对退出 2，仅 H016、H114 已登记差距。Windows x64 与 Zig 辅助 Apple Silicon 主程序和测试交叉构建通过，缺两平台实机及官方 Apple SDK。下一批 P2-09 核对正文前驱、跳号与窗口缺口。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_commercial_runtime_events test_history_cache test_sessions
for t in history_cache history_pressure history_retry history_trim live_negotiation live_projection live_delta live_scope workspace_selection workspace_frames workspace_events history_merge history_overlay history_prefetch history_reader history_anchors history_projection history_warm history_continuation history_pages catalog_attachment attachment_patches attachment_order serial_messages reading_position online read_samples confirmation intent shared_reads history_channel account_transition bindings write_phases receipt_races control diagnostics reset_races revocation catalog_allowlist catalog_admission notice shutdown limits admission late final_guard p0_routes device_switch connection_retire; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
"${runner[@]}" .venv/bin/python -B scripts/test_rust_scan_supervision.py "$RC" --dist "$DIST" --case events --case created --case retire --case unsubscribe --diagnostics
"${runner[@]}" .venv/bin/python -B scripts/test_rust_workspace_presence.py "$RC" --dist "$DIST" --case visibility --case mutes --case browser
"${runner[@]}" .venv/bin/python -B scripts/test_rust_active_catalog.py "$RC" --dist "$DIST" --case isolation --case staging --case preview --case subscriptions --diagnostics
"${runner[@]}" .venv/bin/python -B scripts/test_rust_catalog_pages.py "$RC" --dist "$DIST" --case browser --case overview
.venv/bin/python -B -m unittest scripts.test_rust_history_rehydrate
(cd frontend && node --test --test-concurrency=3 --experimental-strip-types tests/domain.mjs tests/workspace/{reading,history-window,read-recovery}.mjs)
node --test --test-concurrency=3 scripts/rust_{history_trim,live_adapter}.mjs
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p2-07"></a>
## 2026-12-28 · P2-07 增量与落盘合并

`d97f0fc` 对应 386–391，本批 6 项已实现。累计复核 391 项，365 项已实现，26 项部分实现，942 项还有 577 项未完整实现。回退点 `c054c1b`，使用对应的私有状态备份。

- 基线可复现相同正文只改元数据却重发全文，以及历史读取丢失实际耗时。WSS 现按轮次和条目顺序生成补丁。前缀延长只发后缀，相同文字的时间或状态变化发空后缀，正文更正整体替换，移除或重排触发重置。用第二页面重选取得独立快照，以原版差分函数逐帧核验。两页各接收 100 段连续文本，分别重组后与重选结果一致。
- H108、H109 读取全部所需原生页后，再核验当前接入实例，一次合并同轮、同项、同类型的信息。两设备等待较旧的历史页时仍能收到实时增量，回包保留最新文字及链式版本。另验时钟、改用模型、活动延迟输出、归档与同名条目隔离。相同 ID 但类型冲突时保留持久项，防止跨通道混入工具输出。缺失的空失败尾轮仅在首页补一次，保留活动提示。
- 原版 Chromium 双端验证第二页仍阻塞时首屏已显示，自动预取仅一页，31 项的首轮未读完时不会自动切轮。设置页面可滚动区域到距顶部 40、39、32、28 像素，确认小于 40 才触发且忙时不重复，手动和自动前插后锚点偏差均小于 3 像素。预取失败保留手动重试，切换会话取消旧请求。未验证实体滚轮惯性。
- 服务端展示缓存分开维护顺序、按 ID 查找和每轮成本，正常增量只编码变化的条目。与完整紧凑 JSON 逐项核对转义、空轮、标点、192 步混合更新、回收及重建。45 个短轮仍能取首轮，WSS 仍限最近两轮。高压下的保护项和重建时保留事实在 P2-08 继续验证。
- Linux x64 格式、Clippy、251 项 Rust 单测及构建、schema、Ruff、Prettier、20 项工具测试、27 项原版 Python 测试、90 项原版前端及补充 1 项、三项身份检查通过。下列 45 组隔离专项按列明范围通过。并发时限额组 Python 实例一次启动失败，分开复跑限额、准入和最终守卫两端均通过。原生断网双客户端验证 19 个 HTTP 操作，配对退出 2，仅 H016、H114 已登记差距。Windows x64 与 Zig 辅助 Apple Silicon 主程序和测试交叉构建通过，缺两平台实机及官方 Apple SDK。下一批 P2-08 开展恢复协商与缓存压力专项。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_history_cache test_live_transcript test_session_history
for t in history_overlay history_merge history_prefetch live_delta live_projection history_reader item_detail history_anchors history_projection live_scope workspace_selection history_warm history_continuation history_pages catalog_attachment attachment_patches reading_position workspace_frames workspace_events serial_messages attachment_order catalog_blank catalog_allowlist shared_reads history_channel control diagnostics online read_samples limits admission intent final_guard late receipt_races notice shutdown account_transition bindings device_switch connection_retire; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
"${runner[@]}" .venv/bin/python -B scripts/test_rust_scan_supervision.py "$RC" --dist "$DIST" --case events --case created --case unsubscribe --diagnostics
"${runner[@]}" .venv/bin/python -B scripts/test_rust_workspace_presence.py "$RC" --dist "$DIST" --case visibility --case mutes --case browser
"${runner[@]}" .venv/bin/python -B scripts/test_rust_active_catalog.py "$RC" --dist "$DIST" --case isolation --case preview --case subscriptions --diagnostics
"${runner[@]}" .venv/bin/python -B scripts/test_rust_catalog_pages.py "$RC" --dist "$DIST" --case browser --case overview
(cd frontend && node --test --test-concurrency=3 --experimental-strip-types tests/domain.mjs tests/workspace/{execution-search,reading,history-window}.mjs)
node --test --test-concurrency=3 scripts/rust_history_scroll.mjs
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p2-06"></a>
## 2026-12-28 · P2-06 实时投影与阅读定位

`baa3456` 对应 374–385，本批 12 项已实现。累计复核 385 项，359 项已实现、26 项部分实现，942 项尚余 583 项未完整实现。回退点 `20642d9`，使用配套私有状态备份。

- 确认创建的空会话只新增排序提示，扫描、历史收录和首个输入分别复验。WSS 以接入实例区分同 ID 的重附加，失去接入时发空重置。取最近两轮合计最多 30 项，正文按 208 KiB 上限和整帧剩余空间取连续后缀。保留空活跃轮和失败原因，整帧不超过 256 KiB。
- 两个已认证订阅分别关闭和开启执行活动。仅开启方收到当前轮最近 8 项命令、文件和 MCP 活动，计划仍归入助手消息。空闲模式单独发送，模式修订仅供当前选择使用。联验发现目录刷新为 idle 会清掉正在重试的显示，已拆开显示状态和操作准入。最终错误剔除敏感字段、路径及诊断正文。对收到的事件按原版 v2 模型严格检查。
- 原生轮次插入后最多核对 3 个位置，丢失或游标不前进时拒绝。只读页跳过缺 ID 项，同名条目跨轮保留，接入快照仍严格核验。按 JSON 转义后字节数分摊预览，含游标响应超过 256 KiB 则失败。预取许可要求首轮完整、有下一轮且预算未耗尽。
- H094 实现文字与输出。原版 Chromium 在两端分别搜索预览外的命中，按 0、30000、60000 读取 63508 个码点。关闭后原聊天节点保留，滚动误差小于 3 像素，无额外聊天读取或书签写入，第二设备读回的位置与修订相同，未唤醒历史会话。切换预览取消旧请求、按保存深度加二且最多 32 页找回书签，以及失败和拒绝访问边界另用原版前端合成响应验证。图片仍明确拒绝，留 P3。
- Linux x64 格式、Clippy、240 项 Rust 单测和构建、schema、Ruff、Prettier、20 项工具测试、66 项原版 Python 测试、原版前端 85 项及补充 7 项、三项身份检查通过。下列 43 组隔离专项按列明范围通过。并发运行时 Python 参考端在恢复目标授权后回读记录一度返回 404，原断言独立复跑两端通过，未据此更改授权判定。断网原生双客户端验证 19 个 HTTP 操作。配对退出 2，只有 H016 和 H114 的已登记差距。Windows x64 与 Zig 辅助 Apple Silicon 主程序及测试交叉构建通过，缺两平台实机及官方 Apple SDK。下一批 P2-07 验证增量、落盘合并和缓存计量。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_catalog_events test_commercial_runtime_events test_live_transcript test_plan_proposals test_session_history
for t in live_projection catalog_blank history_anchors history_projection item_detail live_scope workspace_selection history_warm history_continuation history_pages catalog_attachment attachment_patches search_edges reading_position workspace_frames workspace_events serial_messages attachment_order catalog_allowlist catalog_admission shared_reads history_channel control diagnostics online read_samples limits admission intent final_guard late receipt_races notice shutdown account_transition bindings device_switch connection_retire history_reader; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
"${runner[@]}" .venv/bin/python -B scripts/test_rust_scan_supervision.py "$RC" --dist "$DIST" --case events --case created --diagnostics
"${runner[@]}" .venv/bin/python -B scripts/test_rust_workspace_presence.py "$RC" --dist "$DIST" --case visibility --case mutes --case browser
"${runner[@]}" .venv/bin/python -B scripts/test_rust_active_catalog.py "$RC" --dist "$DIST" --case preview --case subscriptions --diagnostics
"${runner[@]}" .venv/bin/python -B scripts/test_rust_catalog_pages.py "$RC" --dist "$DIST" --case browser --case overview
(cd frontend && node --test --test-concurrency=3 tests/session-list-store.mjs tests/workspace/{accessible-controls,catalog-refresh,history-window,read-recovery,reading}.mjs)
node --test --test-concurrency=3 scripts/rust_history_restore_browser.mjs
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p2-05"></a>
## 2026-12-28 · P2-05 接入快照与历史续读

`d66cb52` 对应 351–373。本批 21 项已实现，F09-052 和 F16-040 部分实现。累计复核 373 项，347 项已实现，26 项部分实现。942 项中还有 595 项未完整实现。回退点 `9a1bcae`，使用同版本的 Rust 私有状态快照。

- P2-04 的自动扫描可能在手动测试前先完成一次。把测试线程改成在首次扫描后才出现，再核对两端同一次接入。元数据和轮次按两次实际响应序号分界，重复消息仅展示一次。接入时，文件补丁和快照冲突或动作异常均禁用接受选项，合成测试只读取待办。常态补丁、目标及用量更新、最终方案和步骤仍需 P3、P4 联验。
- 只在最新原生页缺时钟时，按同轮的最近聊天和用户项批量补读，最多两个 ID。异常或缺失保持未知。已确认的页外置顶复用当前接入摘要，移除或隔离时不复用。WSS 选中会话仅取已核验主线程，发送前再次对照实例和版本。任务取消及异常断开均释放设备和前台可见状态，原生接入仍可复用。
- 历史预取最多补两轮，限制 12 次条目请求、2 MiB 和单次 2 秒。一次扫描共享 4 秒额度。合成 4 个慢会话只发出两次条目请求，四个会话均已接入。大帧重试保持原位置，单项失败按 4、2、1 停止。超时或断链保留可用后缀、实时增量和待办。缺失、错轮或重复数据不扩展到未核验的范围。
- H108 分别验证归档和普通入口。同一位置按投影和偏好修订合并，不接受无效游标借用结果。35 项先读 30 项，再补 5 项后才切轮。H090 和 H095 分别验证初始游标的空值与省略。修复连字及切罗基文大小写处理，合成时钟验证 900 秒搜索期限，实测 100 页、20 项和 8 秒上限。原版浏览器先搜 6 项再继续，慢目标不阻塞其他目标。未穷举 Unicode 版本差异或等长词命中锚点。
- H102、H103 验证普通与归档书签、重复追尾、丢回执及双设备同版并发。另一设备在原生核验期间关闭同步，旧请求收到 `READING_SYNC_DISABLED`，再开启后原位置仍在。旧页迟到和刷新用原版前端模拟，H016 仅受支持的设置子集可提交，全量菜单仍返回 422，保留给 P5。
- Linux x64 格式、Clippy、225 项 Rust 单测与构建、schema、Ruff、Prettier、20 项工具测试、146 项原版 Python 测试、原版前端 124 项及补充 7 项、三项身份检查通过。下列 38 组隔离脚本按列明场景通过，断网原生双客户端验证 19 个 HTTP 操作。配对检查退出 2，仅已登记的 H016 和 H114。Windows x64 与 Zig 辅助 Apple Silicon 主程序和测试交叉构建通过，两平台实机及官方 Apple SDK 仍缺。下一批 P2-06 核验实时窗口、活动、重试、单条原文和阅读锚点。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_catalog_events test_catalog_queries test_commercial_runtime_events test_history_channel test_history_loading test_personal_sync test_read_pressure test_reference_features test_session_history test_sessions
for t in catalog_attachment history_continuation history_warm attachment_patches live_scope workspace_selection search_edges search_bounds history_pages catalog_pages reading_position workspace_frames workspace_events serial_messages attachment_order catalog_allowlist catalog_admission shared_reads history_channel control diagnostics account_transition bindings intent final_guard limits admission online read_samples late receipt_races notice shutdown device_switch connection_retire; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
"${runner[@]}" .venv/bin/python -B scripts/test_rust_scan_supervision.py "$RC" --dist "$DIST" --case events --case retire --case unsubscribe --case created --diagnostics
"${runner[@]}" .venv/bin/python -B scripts/test_rust_workspace_presence.py "$RC" --dist "$DIST" --case visibility --case mutes --case browser
"${runner[@]}" .venv/bin/python -B scripts/test_rust_active_catalog.py "$RC" --dist "$DIST" --case isolation --case staging --case preview --case subscriptions --diagnostics
(cd frontend && node --test --test-concurrency=3 tests/{reading-positions,session-list-store}.mjs tests/workspace/{catalog-availability,catalog-search,personal-sync,reading}.mjs)
node --test --test-concurrency=3 scripts/rust_{history_search_browser,reading_reopen,history_demand}.mjs
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p2-04"></a>
## 2026-12-28 · P2-04 目录刷新与历史首屏

`74dbfe2` 对应 317–350。本批 33 项已实现，F09-055 部分实现。累计复核 350 项，326 项已实现、24 项部分实现，942 项尚余 616 项。回退点 `16dfe9a`，沿用 P2-03 的 Rust 私有状态格式和配套快照。本次按最新指示在 P2-10 完成联验后停止。

- H052、H070 和 H078 联验扫描、手动刷新与独立待办索引。实测五档退避为 1、2、5、10、20 秒，六次失败后诊断不再报告下一次重试，手动成功后恢复工作台发现。逐条扫描原先按 UUID 排序，可能让晚读结果覆盖同时到达的新名称。改为按原生顺序去重，固定最后一行 ID 更小的回归用例，验证关闭不复活、新名称保留、换账号不再接入以及手动与自动扫描串行。
- 接入期间按尝试分配缓冲，审批和解决事件先更新，普通通知最多 1024 条或 2 MiB。调试构建嵌套读取曾发生栈溢出，已将最新轮读取任务移至堆上，重跑缺页、拒绝、关闭、5 秒冷却和明确恢复。未接入前 Rust 不签发输入版本，发送保持禁用。原版自动接入中可能显示可发送。隔离中的待办只显示“会话待核验”和数量，旧题、标题和键均不可见。30 秒后提示消失。子代理映射和等待卸载清理仍需后续联验。
- H080、H111 的普通目录只核对当前页交集，实测 16 页各 100 条仍不完整、错 ID、冷置顶拒绝及 3 秒超时、按目标汇总及回包前撤权。原版 Chromium 实测双游标分别耗尽、概览本地时间。归档页不读取已加载列表。目录游标按 F09-014 继续校验设备，同一用户另一合法设备收到 409，Python 允许续页。单会话正文与活动游标按 F16-003 允许同一用户重新验证设备后续读。4096 字符目录与 3900 字符轮次游标两端通过。超长密文仅保留于连接内，至多 64 个共 1 MiB，超额旧引用失效。
- H108 最近一轮起读，向前最多两轮。聊天和 H109 工具活动分开，按原生 JSON 字节调节每批 1–16 个条目，2 MiB 用尽时保留位置。H090、H095、H102、H103 实测归档、时钟、搜索、跨设备读取及版本冲突。显式采用已有锁定的 ICU NFC 实现，无新增包。选定中英、组合字符和大小写样例通过，未证明所有 Unicode 规则等价。
- 工作台实测同代次补读、最后订阅失效、选择切换及无快照时的可见页面轮询。升级信号在页面内合成。原版前端 137 项和新增 6 项模拟工作台及阅读测试通过，包括两设备并发手动扫描、部分失败和归档只刷新。仅改变迁移分支夹具，H111 不再期待占位，原生双客户端额外检查空闲历史显式恢复后才打开只读通道，全程不自动开始新轮次。
- Linux x64 格式、Clippy、212 个 Rust 单测与构建、Ruff、20 个迁移工具测试、原版 Python 129 项、三项身份检查通过。断网原生双客户端 19 个 HTTP 操作通过。配对结果仅 H016 和 H114 有已登记差异。`--list-stubs` 返回 30 个整操作占位和 5 个部分实现，另列两项 WSS 边界。Windows x64 和 Zig 辅助 Apple Silicon 主程序及测试交叉构建通过，两种原生宿主和官方 Apple SDK 仍缺实测。下一批 P2-05 核查快照合并、历史续读和恢复。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_catalog_authorization test_catalog_queries test_commercial_runtime_events test_commercial_runtime_scan test_history_loading test_personal_sync test_session_history test_sessions
for t in history_pages search_bounds reading_position workspace_selection attachment_order catalog_pages serial_messages catalog_allowlist catalog_admission workspace_frames workspace_events device_switch control diagnostics shared_reads history_channel intent final_guard limits admission installed storage_faults online read_samples late receipt_races notice shutdown account_transition bindings connection_retire connection_status; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
"${runner[@]}" .venv/bin/python -B scripts/test_rust_active_catalog.py "$RC" --dist "$DIST" --diagnostics
"${runner[@]}" .venv/bin/python -B scripts/test_rust_scan_supervision.py "$RC" --dist "$DIST" --diagnostics
"${runner[@]}" .venv/bin/python -B scripts/test_rust_workspace_presence.py "$RC" --dist "$DIST" --case visibility --case mutes --case browser
"${runner[@]}" .venv/bin/python -B scripts/test_rust_startup.py "$RC"
(cd frontend && node --test --test-concurrency=3 tests/{reading-positions,session-list-store}.mjs tests/workspace/{accessible-controls,catalog-availability,catalog-paging,catalog-refresh,catalog-search,personal-sync,target-changes,reading}.mjs)
node --test --test-concurrency=3 scripts/rust_{history_search_browser,reading_reopen,scan_browser}.mjs
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p2-03"></a>
## 2026-12-28 · P2-03 活跃优先与阅读起点

`d9ba707` 对应 305–316，本批 10 项已实现，F14-013、014 部分实现。另复核 F23-044，F23-045 从部分实现转为已实现。累计复核 316 项，293 项已实现、23 项部分实现，942 项尚余 649 项。回退点 `73145dd`，需同时恢复原程序和与其配套的私有状态快照。

- 两端验证阻塞历史仍可先读活跃目录，首读 30 条后再读 7 条。按 1、100、0、101 核对页长边界。末条未回前不发布新扫描，单条错 ID 仅隔离该行，健康行可继续操作。20 秒整次超时、30 秒无新扫描及 30 秒旧关联到期分别实测，故障重试不续期。控制面和诊断按当前连接代次返回状态，已接入会话明确恢复时只确认一次。
- 初次发现后仅工作台订阅驱动周期及事件扫描。订阅按所有者与工作区共享，可见租约按设备及标签页独立维护。两个页面接收勿扰集合变更时只发送修订，另一所有者收不到。原版 Chromium 验证前台续报及隐藏。推送消费及 H016 完整布局留 P5，菜单次序提交 Python 成功、Rust 422。P2-02 慢写测试的阻塞和实际计时方式已据单测校正。
- 摘要使用已锁定的 blake2 依赖记录助手版本。验证标题、最近聊天、工具排除及用户续发后助手版本。已附加会话开放串行消息，双设备 10 个场景覆盖跟随、完成后再启动、模式切换、中途外部任务、错误设备、未知结果、同 ID、4 个名额、10 秒上限及其他会话独立发送。排队时不写回执，接续时不改原始指纹。
- 在线和未加载历史、读取标记等 10 组通过。未加载历史仅复核原生索引，同一会话移除拒绝旧响应，其他会话移除不再引发误拒。每个连接仅保存最近 1024 次移除，超过窗口按范围失效处理。关闭同步保留原标记，个人库删除记录阻断读取和保存。归档标记接口 Python 成功、Rust 422，P2-04 继续处理。
- Rust 个人库新增删除标记和版本 1。隔离核验原 Rust 版本 0 只在启动时升级，旧标记保留，`--check` 不写。丢表、超前版本、额外表及 Python 个人库拒绝。仅有合成库证据，未导入 Python 数据。旧程序不支持新版个人库。
- 早期设备切换专项假设没有工作台时仍扫描，未等到阻塞。改用已认证的活动工作台，保持扫描阻塞时让最后设备到期，双端均按期关闭。另测账号变更及时退役。Linux x64 格式、Clippy、195 个 Rust 单测和构建、Ruff、20 个迁移工具测试、schema、128 个 Python 用例、原版前端 162 项、双设备回执探针 6 项、三项身份检查通过。断网原生双客户端 19 个 HTTP 操作通过。配对只余 H016 和 H114。Windows x64 与 Zig 辅助 Apple Silicon 主程序和测试交叉构建通过，两平台实机和官方 Apple SDK 仍缺。下一批 P2-04 验证退避降级、目录交叉核实、归档和历史首屏。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_catalog_queries test_commercial_runtime_events test_commercial_runtime_scan test_personal_sync test_sessions test_thread_cleanup
for t in reading_position serial_messages catalog_allowlist catalog_admission workspace_frames workspace_events device_switch control diagnostics shared_reads history_channel intent final_guard limits admission installed storage_faults online read_samples late receipt_races notice shutdown account_transition bindings connection_retire connection_status; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
"${runner[@]}" .venv/bin/python -B scripts/test_rust_active_catalog.py "$RC" --dist "$DIST" --diagnostics
"${runner[@]}" .venv/bin/python -B scripts/test_rust_workspace_presence.py "$RC" --dist "$DIST" --case visibility --case mutes --case browser
"${runner[@]}" .venv/bin/python -B scripts/test_rust_startup.py "$RC"
.venv/bin/python -B -m unittest test_device_commands
(cd frontend && node --test --test-concurrency=3 tests/commercial-ui/domain.test.mjs tests/workspace/{catalog-availability,plan-mode,shared-preferences,task-progress,reading}.mjs)
"${runner[@]}" .venv/bin/python -B scripts/probe-browser-receipts.py
"${runner[@]}" .venv/bin/python -B scripts/test_rust_transport_start.py "$RC" --dist "$DIST" --case retire
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

以下是 P2-03 候选的已登记差异，菜单字段和归档操作在该版本仍会失败。

```bash
"${runner[@]}" .venv/bin/python -B scripts/test_rust_workspace_presence.py "$RC" --dist "$DIST" --case layouts
"${runner[@]}" .venv/bin/python -B scripts/test_rust_reading_position.py "$RC" --dist "$DIST" --case archived
```

<a id="p2-02"></a>
## 2026-12-28 · P2-02 允许列表与事件恢复

`f699b5e` 对应 298–304。本批 5 项已实现，F09-078、082 部分实现。累计复核 304 项，282 项已实现，22 项部分实现，942 项尚余 660 项。回退点为 `0ca90e2`。

- 沿用主线构造时提供允许集合的方式，正式服务默认空集。已加载目录、精确搜索、会话读取、恢复与偏好均受同一范围限制。空集使用普通程序，100 和 101 项用独立构造夹具验证，超过原生上限仍由本地裁剪。夹具不加入产品设置或正式候选。
- 同用户同工作区共享版本汇总，每个页面独立重新授权、订阅和发送。双端实测突发合并、暂停一个接收方、两页同步待办解决、断流重建正文、不重放恢复或写入、离线清理和第三方空版本。慢写以阻塞发送和 30 毫秒真实超时单测验证，没有据此推断系统套接字缓冲区耗尽。临时程序区分升级前显式提示后关闭与普通重启仅 1012。
- 原版 Chromium 分别保留手机和桌面显示方式。Python 按筛选提交、反向同步和刷新成功，Rust H114 仍为 405，真实请求回退。额外模拟成功仅核对前端分组。H016 完整外观和 H114 是配对中仅有的差距，P5 补齐。
- Linux x64 格式、Clippy、181 个 Rust 单测、构建、schema、Ruff、20 个迁移工具测试、49 个 Python 测试、三项身份检查、27 项原版前端测试和断网双原生客户端 19 个 HTTP 操作通过。Windows x64、Zig 辅助 Apple Silicon 主程序与测试交叉构建通过，官方 Apple SDK 及两平台实机仍缺。下一批 P2-03 按活跃优先、可见页面和阅读位置核验。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_catalog_events test_commercial_runtime_events test_commercial_runtime_scan test_service_notice
for t in catalog_allowlist workspace_events catalog_browser catalog_admission workspace_frames control scopes shared_reads reset_races online device_switch native_identity notice shutdown final_guard read_samples bindings; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
(cd frontend && node --test tests/commercial-ui/domain.test.mjs tests/workspace/chat-refresh.mjs tests/workspace/target-changes.mjs)
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

复现受限构造时，仅在第二份临时 Rust 源码中将 `rust/src/connections.rs` 中的 `catalog::ThreadScope::new(Default::default())` 替换为 `catalog::ThreadScope::new(std::env::var("TEST_THREAD_SCOPE").expect("test-only").split(',').map(str::to_owned).collect())`。沿用相同的独立构建工具链和原版静态资源，使用独立目标目录执行 `cargo build --frozen`，临时程序路径记作 `FIXTURE`。合并工作台监听前后分别验证了受限构造。

```bash
"${runner[@]}" .venv/bin/python -B scripts/test_rust_catalog_allowlist.py "$RC" --dist "$DIST" --scoped-fixture "$FIXTURE"
```

<a id="p2-01"></a>
## 2026-12-28 · P2-01 目录准入与 WSS 握手

`9df329f` 对应 291–297。本批 6 项已实现，F09-069 部分实现。累计复核 297 项，277 项已实现、20 项部分实现，942 项尚余 665 项。回退点为 `56b66b8`。

- 原 P1 候选在逐条回读返回错误 ID 时整次扫描失败。Rust 现先校验所有已加载页和每组当前账号目录，再读取各行。坏页使已验证投影暂时不可用，单条失败只隔离该行。保留原附加关联最多 30 秒，复验成功不重复接入。两端验证 100 加 1 分组、4096 个 Unicode 字符、1024 个后续游标，以及超长、空白、重复、成员混入、非法父子关系与错误时间。
- 工作台握手保留 64/12/4 并发，去掉与主线不符的每分钟 30 次握手限制。两端验证单设备连续 31 次正常重开、探活、可见性和限定订阅、2048 字符上限、非法帧 1008、限流 1013、身份失效和首帧前恢复。已就绪升级优先发送通知。未宣告增量恢复协议。
- 原版 Chromium 隐藏时处理多个通知不刷新，回前台只探活一次，重查同代次控制状态和两目标待办，保持草稿并阻止旧状态写入。排序单目标和跨目标各发一笔，Python 200，Rust 实际 405 后复原，另模拟 200 仅验证浏览器分组。H114 的持久化在 P5 补。
- Linux x64 格式、Clippy、Rust 176 个单测与构建、schema、Ruff、20 个迁移工具测试、70 个 Python 测试、三项身份检查和原版前端目录可用性 15 项通过。重设和历史副通道各一次并发启动 Python 失败，单独重跑均通过。断网原生双客户端 19 个操作通过。配对仅余 H016 和 H114。Windows x64 与 Zig 辅助 Apple Silicon 主程序和测试交叉构建通过，缺官方 Apple SDK 和两平台实机。下一批 P2-02 核对允许列表和工作台监听恢复。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_commercial_runtime_scan test_commercial_writes_batches test_live_transcript test_self_enrollment
for t in catalog_admission catalog_browser workspace_frames catalog_probe reset_races restore_triggers connection_status online native_identity account_transition connection_verify notice shutdown auth shared_reads final_guard receipt_races device_switch intent control history_channel saved_selection connection_retire; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
(cd frontend && node --test tests/workspace/catalog-availability.mjs)
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p1-11"></a>
## 2026-12-28 · P1-11 扩展恢复与 P1 联验

`5ad8777`、`56f4fb5` 对应 287–290，F07-037～040 已实现。P1 共 136 项，133 项已实现，3 项部分实现。累计复核 290 项，271 项已实现、19 项部分实现，942 项尚余 671 项。回退点为 `f084ab9`。候选摘要、逐接口结果、命令、失败复验、平台限制与样本见 [P1 隔离验收报告](backend-p1.md)。

- 扩展策略在重启后继续原期限和操作。五分钟内最多五次，两端均以实际时钟连续观察七次。第六次距第一次 Python 300.03 秒、Rust 300.02 秒。默认计划耗尽不继续，显式扩展遇限推迟，真实断线与正常停服分开判断。
- 首次实现后发现登录自然过期无法续接、稳定后停服可能重置启动占用、未提交的准入可能遮蔽上次操作、默认受限后仍会重试。修正后逐项复验。启动前后授权变化均终止，手动改用新原生身份不继承旧扩展授权，同一故障的启动结果未知时不重发。
- 94 组隔离脚本复验。P1 25 个 HTTP 操作和 P0 43 个操作均有非占位的双端成功样本，双客户端原生专项通过。原版冒烟的旧身份拒绝码、异步上线时序，以及 Python 空闲 HTTPS 关停多一次认证仍分别保留失败记录。H016、H114 差距未扩大。
- Windows x64、Apple Silicon 交叉构建通过，缺 Apple 官方 SDK 和两平台实机。保留 F05-033、F07-043、F08-021 三项待补。下一批 P2-01 核对完整分页、会话元数据与工作台 WSS。

<a id="p1-10"></a>
## 2026-12-28 · P1-10 持久化扩展恢复进度

`f43040a` 对应 286。F07-036 已实现。累计复核 286 项，267 项已实现、19 项部分实现，942 项尚余 675 项。回退点为 `eac1fcf`。

- 保存期限时不扣次数。登记恢复尝试时在同一事务检查当前登录、授权、原操作、故障代次、修订、步骤和到期时间，推进步骤并清除已领取期限。SSH 尚在核验时，独立读者已能看到新操作。上线不清除扩展轮次。重启时复用未到期的等待，已领取的操作只有仍属当前有效扩展授权时才能接续。
- 四个隔离目标双端实测，首步和第二步均约 3.02 秒、2.01 秒。暂缓原生初始化后核对首次尝试只登记一次，短暂上线再次掉线保留同一代次。替换代次、替换登记操作、推迟下一期限的目标均无额外认证。分开注入连接记录和步进写入故障，双端均无额外尝试、无进度消耗。解除故障后建立认证工作台，各自只推进一次。
- Linux x64 格式、Clippy、172 个 Rust 单测、构建、schema、Ruff、18 个工具测试、14 个 Python 测试、三项身份检查、原版前端连接域 14 项及断网原生双客户端 19 个 v2 操作通过。配对差异 H016、H114 未扩大。Windows x64 和 Zig 辅助 Apple Silicon 主程序及测试交叉构建通过，缺 Apple 官方 SDK 和两平台实机。
- P1-11 先行验证中，探测与启动之间的撤权均能阻止继续接入，但 Rust 将其中的 SSH 授权变化记为 `codex_verification`。下一批按 Python 记录为 `authorization_changed`，复验整轮退避、启动占用与重启。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_commercial_runtime_recovery
for t in durable_recovery recovery_transaction recovery_schedule extended_recovery retry_authority recovery_policy reconnect_browser recovery_start start_permission restore_triggers manual_stop connection_status saved_selection dedicated connection_verify account_transition saved connection_retire bindings revocation online shared_reads device_switch disconnect_browser connection_capacity shutdown roles; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
"${runner[@]}" .venv/bin/python -B scripts/test_rust_rotation.py "$RC" --dist "$DIST" --promote
"${runner[@]}" .venv/bin/python -B scripts/test_rust_connection_stop.py "$RC" --dist "$DIST" --case owner
(cd frontend && node --test tests/workspace/connections.mjs)
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p1-09"></a>
## 2026-12-28 · P1-09 恢复期间授权与预算

`583c1a7` 对应 281–285。5 项已实现。累计复核 285 项，266 项已实现、19 项部分实现，942 项尚余 676 项。回退点为 `7dafe26`。

- 等待前、醒来后比对原始授权，读取凭据前再次检查固定主机配置，登记事务复核最新目标、操作和错误。双端改变所有者权限、工作区成员关系、主机公钥、最近操作或错误、密码和专用密钥版本后均未发布旧连接。仍在线的同一所有者可换用有效设备，核验中最后一个登录失效则停止。
- 连续快速断开实测 Python 在 3.09、5.05、15.04、30.07、60.07 秒重试，Rust 为 3.19、5.19、15.19、30.19、60.18 秒。第五次再断均耗尽。连续在线至少 30 秒后，新的首步分别为 3.06、3.19 秒。
- 原生核验期间更新修订或操作会拒绝旧请求。双端验证两类已保存凭据、临时凭据、未知账号、关闭等待与在途自动握手、跨登录持久关闭、手动重连、切回默认并重新掉线。Rust 另验证原生核验期间变动密码元数据，以及审计写入失败返回 503 后原等待仍只恢复一次。最初在同一账号的第 5 次登记得到 429，独立数据库执行回滚组后完整复验通过。未更改限额。
- Linux x64 格式、Clippy、170 个 Rust 单测、构建、schema、Ruff、18 个工具测试、84 个 Python 测试、三项身份检查、原版前端连接域 14 项和断网原生双客户端 19 个 v2 操作通过。配对仅余 H016、H114。Windows x64 和 Zig 辅助 Apple Silicon 主程序及测试交叉构建通过，缺 Apple 官方 SDK 和两平台实机。
- P1-10 先行夹具在核验暂停时看到步骤仍为 0、到期时刻未清空。将连接尝试和进度领取放入同一事务，防止重启消费旧计划。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_commercial_runtime_recovery test_self_enrollment test_transport
for t in recovery_schedule retry_authority extended_recovery recovery_policy reconnect_browser recovery_start start_permission restore_triggers manual_stop connection_status saved_selection dedicated connection_verify account_transition saved connection_retire bindings revocation online shared_reads device_switch disconnect_browser connection_capacity shutdown roles; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
"${runner[@]}" .venv/bin/python -B scripts/test_rust_rotation.py "$RC" --dist "$DIST" --promote
"${runner[@]}" .venv/bin/python -B scripts/test_rust_connection_stop.py "$RC" --dist "$DIST" --case owner
(cd frontend && node --test tests/workspace/connections.mjs)
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p1-08"></a>
## 2026-12-28 · P1-08 默认恢复与策略

`5106f48` 对应 276–280。5 项已实现。累计复核 280 项，261 项已实现、19 项部分实现，942 项尚余 681 项。回退点为 `2bb249d`。

- 启动后 15 秒内，未发布的自动连接可供普通偏好 GET 有界等待。未发布等待每目标最多 4 个、全局 32 个，已在核验的自动代次可直接观察，合计上限 1.5 秒。三账号九目标验证容量、超时、之前与之后到达的请求；写操作不等待，断开后不跟随替换连接。刷新的设备只读授权信息和已经发生的验证，从不因 GET 新建 SSH。
- 刚拒绝认证的同一或更早设备重复工作台 WSS 不重拨，显式重连和新登录仍可尝试。主线 F07-025 在登录和认证工作台恢复时允许固定探测确认缺失后尝试一次启动。默认掉线恢复不传启动权限。以同一 Linux 合成目标核对四条路径，探测时注销阻止启动，全程未执行实际后台命令。
- 按首次断线时刻调度。早期 Rust 五次实测约 114 秒，改为绝对期限。开发中一次等待第五次认证超时，未确定单一原因。补记每次等待、错误状态，区分目录并发失联与明确失效。三次独立复验末次为 60.14、60.13、60.14 秒。合并版双端完整实测，Python 为 3.06、5.03、15.03、30.03、60.05 秒，Rust 为 3.19、5.10、15.17、30.17、60.14 秒。第五次快速再断均为 `codex_recovery_exhausted`，稳定 30 秒后 Rust 首次重试 3.15 秒。
- H076 核对本人、修订和连接代次，支持在线、手动核验、等待和离线变更。双设备并发只有一次成功，策略和审计原子提交。初始修订为 0。因原表仅允许正修订，Rust 用 Web 修订范围外的 `i64::MAX` 表示仅有默认凭据证明、尚未显式设置策略的行。显式修订原值入库，未改变共享 schema。真实原版 Chromium 三项选择均通过。失联时按同一操作重新读授权与设置，核验失败完成记录前保留在途状态。P1-09 继续逐轮验证授权、版本、关闭和切回默认。
- Linux x64 格式、Clippy、170 个 Rust 单测、构建、schema、Ruff、18 个工具测试、62 个 Python 测试、三项身份检查和原版前端连接域 14 项通过。首次并行压力下 Python 容量夹具启动失败，原样重跑通过。为避免 130 个 SSH 监听器重用早选的端口，改为最后分配 HTTPS 端口并再次通过。断网双客户端通过 19 个 v2 操作，配对仅有 H016 和 H114。Windows x64 和 Zig 辅助 Apple Silicon 主程序及测试交叉构建通过，缺 Apple 官方 SDK 和两平台实机。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_commercial_runtime_recovery test_connection_policy test_preference_slots test_self_enrollment
for t in recovery_schedule recovery_start recovery_policy reconnect_browser start_permission restore_triggers saved_selection dedicated manual_stop connection_status connection_verify account_transition connection_retire saved device_switch online shared_reads bindings credential_setup connection_reuse connection_capacity transport_start disconnect_browser target_browser revocation shutdown; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
"${runner[@]}" .venv/bin/python -B scripts/test_rust_rotation.py "$RC" --dist "$DIST" --promote
"${runner[@]}" .venv/bin/python -B scripts/test_rust_connection_stop.py "$RC" --dist "$DIST" --case owner
(cd frontend && node --test tests/workspace/connections.mjs)
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p1-07"></a>
## 2026-12-28 · P1-07 密钥切换与恢复触发

`1bdb7b3` 对应 267–275。9 项已实现，并补齐 F04-010 的候选密钥联验。累计复核 275 项，256 项已实现、19 项部分实现，942 项尚余 686 项。回退点为 `7b2a62d`。

- H055/H058 以候选标识、版本、目标和操作标识验证。对端尚未授权、错版、等待时更换密钥、认证或目录核验失败均不会发布新版本。Rust 同事务复核凭据、写成功记录、提升、删除候选并审计，故障整笔回滚。另一设备可取消正在核验的候选，删除提交后只取消匹配的操作。重复核验共用一次连接，旧标识、旧密钥不能复用。提升后撤销凭据版本，当前请求及在线连接均失效。原有 `rust_stubs.py` 的 H055/H058 占位断言未改。
- H075 双端原版 Chromium 一键重连仅发送操作标识。缺少已保存凭据时，390 像素视口返回对应详情，关闭后焦点回到卡片。普通 HTTP 409 的对照组由浏览器拦截模拟。H055、H075 在恢复等待时可手动接替。拒绝、旧操作和注入的事务回滚保留原等待，登记成功后取消同一主体和前次操作的定时器，恢复先登记则复用已有核验。用固定顺序单测和真实延时双端测试交叉核对。
- 登录、首次改密、设备 WSS 和 GET 分开实测，覆盖其他用户、未核验新密钥、已在线、已在核验、手动断开和错误设备。首轮发现慢目标会阻塞后续连接，修正后第一个目标的目录仍暂停时第二个已上线。已验证 127 个在线目标加一个在验名额，满额时两次拒绝均未拨号。首次自动认证失败后超过第一个退避期限无新尝试，历史成功记录未被改写。五次期限、登录失败后的新设备和恢复偏好版本由 P1-08 继续联验。
- Linux x64 格式、Clippy、166 个 Rust 单测、构建、schema、Ruff、18 个工具测试、87 个 Python 测试、三项身份检查和原版前端连接域 14 项通过。断网原生双客户端通过 19 个 v2 操作，配对仅余 H016 和 H114。Windows x64 和 Zig 辅助 Apple Silicon 主程序及测试交叉构建通过，缺 Apple 官方 SDK 和两平台实机。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_commercial_runtime_recovery test_connection_policy test_self_enrollment test_transport
for t in restore_triggers reconnect_browser connection_reuse saved_selection dedicated manual_stop connection_status rotation vault key_limits credential_setup saved connection_verify connection_retire account_transition bindings revocation online shared_reads device_switch disconnect_browser connection_capacity target_admission target_browser target_claim final_guard receipt_races shutdown roles; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
"${runner[@]}" .venv/bin/python -B scripts/test_rust_rotation.py "$RC" --dist "$DIST" --promote
"${runner[@]}" .venv/bin/python -B scripts/test_rust_connection_stop.py "$RC" --dist "$DIST" --case owner
(cd frontend && node --test tests/workspace/connections.mjs)
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p1-06"></a>
## 2026-12-28 · P1-06 直接登记与轮换准备

`4b6bc8a` 对应 261–266。6 项已实现，并补齐 F05-042。累计复核 266 项，246 项已实现、20 项部分实现，942 项尚余 696 项。回退点为 `5acdff4`。

- H030/H031 双端在 Linux 合成主机实际进行 SSH 认证。核对固定公钥、离线启用独立 Socket 后的别名与跨用户占位、失败释放、旧部署 pin 变化、个人模式同用户跨设备互斥。单账号四次及主机十二次用真实请求验证，服务 120 次、错开限流和 300 秒释放边界用注入时钟单测。Windows 只接受本地用户名与固定代理，拒绝额外 Linux 字段、域账号、命令或路径，不发起 SSH。
- H044/H075 在内部网络验证 Windows 首次确认后重启、范围收窄为仅 Linux、独立确认、混合策略和恢复自动识别。原平台记录保留，两平台同值及异值均通过。Rust 持实例锁载入信任，使用时重新核对文件、平台和网段，拒绝孤立、篡改、同平台冲突或容量超限。公钥冲突时只有密钥交换，未发送用户认证，恢复固定公钥后同一目标成功换代。
- H059 双端核对重复与并发准备、错版、无现用密钥。Rust 在复用前额外验证候选及密文可用性，审计失败回滚，重启后仍能用原密钥。候选提升和取消留在 P1-07。H075、登录与实际断线选择最近验证前的保存密码或合格专用密钥。密码优先且损坏时不再试拨，刚生成的专用密钥不会激活恢复。初测的活跃目录发生自动订阅，改用全部未加载的合成目录复测，未发生恢复历史、任务派发或审批。
- Linux x64 格式、Clippy、164 个 Rust 单测、构建、schema、Ruff、18 个工具测试、84 个 Python 测试、三项身份检查和原版前端连接域 14 项通过。双客户端断网 CLI 覆盖 19 个 v2 操作。双端配对仅余 H016 与 H114，退出 2。Windows x64 和 Zig 辅助 Apple Silicon 测试及主程序交叉构建通过，缺 Apple 官方 SDK 和两平台实机。下一轮 P1-07 验证候选提升和取消、手动接替、Web 登录与设备 WSS 恢复。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_connection_policy test_self_enrollment test_ssh_access test_transport
for t in saved_selection dedicated target_enrollment target_admission rotation vault key_limits saved credential_setup target_claim target_sources connection_reuse connection_verify connection_retire manual_stop connection_status online shared_reads device_switch bindings revocation disconnect_browser target_browser final_guard receipt_races roles shutdown; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
.venv/bin/python -B scripts/test_rust_first_use.py "$RC" --dist "$DIST"
.venv/bin/python -B scripts/test_rust_first_use.py "$RC" --dist "$DIST" --reload
.venv/bin/python -B scripts/test_rust_first_use.py "$RC" --dist "$DIST" --confirm
.venv/bin/python -B scripts/test_rust_windows_fixture.py "$RC" --dist "$DIST"
.venv/bin/python -B scripts/test_rust_self_socket.py "$RC" --dist "$DIST"
"${runner[@]}" .venv/bin/python -B scripts/test_rust_target_policy.py "$RC" --dist "$DIST" --claim
(cd frontend && node --test tests/workspace/connections.mjs)
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p1-05"></a>
## 2026-12-28 · P1-05 认领与健康复用

`bde9f95` 对应 255–260。6 项中 5 项已实现，F05-042 部分实现。补齐 F05-016、F05-022、F05-061，补充 F04-010 的专用密钥版本证据，候选切换留给 P1-07。累计复核 260 项，239 项已实现，21 项部分实现。942 项尚余 703 项。回退点为 `30b503d`。

- H046 认领仅使用不可更改的本人批准标识。四路并发创建单个目标，成功操作各有审计，Rust 审计故障整笔回滚。清单别名指向同一离线目标，达到 128 个授权仍可重复认领，第 129 个新目标拒绝。原版 Chromium 点击已批准项、提交匹配现有批准的登记两条路径均只发送批准标识，不触及 SSH。直接模式隐藏入口。Linux 非直接且没有配置任何平台固定主机文件时可验证独立批准的公钥，错误公钥未投递密码。直接模式缺失或变更部署固定公钥返回冲突。
- 原版连接域 14 项含未知平台、取消、人工选择和字段验证。内部网络双端 H044 两台合成主机验证确认绑定、同键并发、写入失败、SSH 认证前的私有文件及重启后复用。H031 同一所有者同主机不同 Windows 账号无额外认证。下轮提前测试发现更改为仅 Linux 网段后，原有 Windows 记录使 Rust H044 返回 403，Python 另发 Linux 确认。两端均拒绝用原记录重连，P1-06 处理重新探测和两平台记录隔离。
- H055 授权专用公钥后完成实际合成 SSH 签名验证及重启再连。错版、公钥无私钥、远端拒绝、验证中换版、撤权及注销均有专项。在线客户端按建立连接时的版本及公钥检查，密码连接期间生成密钥不影响现有代次。当前操作与早期操作、验证中和在线复用均无额外认证。合法候选与健康专用连接冲突返回 409，不试拨。离线候选验证尚未开通。原始 `rust_stubs.py` 仍把这些操作硬编码为占位，保留原样。
- 预检中一次 Chromium 连接登记未等到响应，增加表单有效性、派发和同一请求响应的逐步检查。重跑原场景以及合并后回归均通过，未确定最初超时原因。Linux x64 格式、Clippy、160 个 Rust 单测、构建、schema、Ruff、18 个工具测试、Python 120 项、三项身份检查通过。断网 CLI 双客户端通过 19 个 v2 操作，配对差异仍为 H016 与 H114。Windows x64 和 Zig 辅助 Apple Silicon 主程序及测试交叉构建通过，缺 Apple 官方 SDK 和两平台实机。下一轮 P1-06 核对登记预算、重载、密钥轮换准备和恢复凭据选择。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_registry_vault test_self_enrollment test_ssh_access test_transport test_web_accounts
for t in dedicated vault key_limits target_claim target_sources saved credential_setup connection_status connection_reuse connection_verify connection_retire bindings revocation target_admission online shared_reads device_switch disconnect_browser target_browser manual_stop account_transition final_guard receipt_races roles shutdown; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
(cd frontend && node --test tests/workspace/connections.mjs)
"${runner[@]}" .venv/bin/python -B scripts/test_rust_approval_browser.py "$RC" --dist "$DIST" --claim
"${runner[@]}" .venv/bin/python -B scripts/test_rust_target_policy.py "$RC" --dist "$DIST" --claim
"${runner[@]}" .venv/bin/python -B scripts/test_rust_target_requests.py "$RC" --dist "$DIST" --handoff
.venv/bin/python -B scripts/test_rust_first_use.py "$RC" --dist "$DIST" --confirm
.venv/bin/python -B scripts/test_rust_windows_fixture.py "$RC" --dist "$DIST"
.venv/bin/python -B scripts/test_rust_self_socket.py "$RC" --dist "$DIST"
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p1-04"></a>
## 2026-12-28 · P1-04 撤权、保存密码和单次启动

`781afcf` 对应 234–254。21 项中 19 项已实现。F05-016 和 F05-022 的批准、限额及归属已验，重复认领须等 P1-05 的 H046。累计复核 254 项，231 项已实现，23 项部分实现。942 项尚余 711 项。回退点为 `69f814e`。

- 两端核准只清除同所有者和端点的申请。128 份批准和 128 个目标授权分别测到上限与超限。撤销一项不影响其他目标。原版 Chromium 用同一未领取批准核对直接模式隐藏入口、普通模式显示指纹和添加按钮，无自动拨号。Linux 服务同账号专项使用独立网络、合成用户和临时文件，两端各测既有与延迟原生别名。主副通道均经 SSH 抵达核准物理路径，错误权限、缺失、改指拒绝。只在密钥交换期间判断平台，5 种版本标识、确认作用域、120 秒模拟时钟、单次并发领取均有专项。
- 密码保存、版本更新、显式使用和忘记均按绑定检查。健康链路忘记密码后保留原代次和策略，清除依赖该版本的计划。H057 可登记仅公钥类型，无私钥不能认证。Rust 在登记、注册公钥、忘记密码三处注入审计失败，均无部分提交。H055 发现旧操作号携带过期密码版本时原先错返 202。修复后与 Python 一致返回 409，当前操作重试保留原状态，四个同号并发仅一次认证。
- 原版 Chromium 的连接详情先用错误密码，再选择保存版本，两个操作各一次 202，分别看到认证错误和在线。手动断开意图按最近成功验证或断开的插入顺序判断。两端默认与扩展模式均覆盖登录、WSS、失败重连、清理超过 24 小时的合成记录、重启及显式成功。Rust 单测另验早期验证晚到。此处修改夹具时间不作长稳证据。
- 修复 Linux 启动后已重新打开 Socket 的握手失败分类，及扫描阻塞时原生账号变化延迟退役。双端各跑 20 组传输、10 组目录探针，含 30 秒心跳、目录空页三态、停权和固定启动。Windows 合成代理每端 5 组启动、8 组缺失探测、8 组诊断，另验双所有者。保留原版协议与界面。断网 CLI 双客户端 19 个 v2 操作通过。
- 首次并行执行旧确认框在 Rust 超时，补充阶段诊断并单独重跑通过。扩展 Python 隔离启动参数期间，旧测试父进程调用新夹具导致启动失败，已保留默认直接模式并从头重跑传输全套。配对差异仅 H016、H114，退出 2。Linux 格式、Clippy、160 个 Rust 单测、构建、schema、Ruff、18 个工具测试、Python 201 项、前端身份三项及原版连接管理 14 项通过。Windows x64 和 Zig 辅助 Apple Silicon 程序和测试交叉构建通过，缺 Apple 官方 SDK、两平台实机。下一轮 P1-05 联验认领、首次信任持久化、专用密钥和健康复用。

复现沿用 P1-03 的私有目录、`runner`、`RC` 和 `DIST`。同账号脚本自行创建断网命名空间。Windows 代理与首次确认使用内部容器网络。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_commercial_runtime_recovery test_commercial_runtime_scan test_daemon_start test_registry_vault test_security test_self_enrollment test_sessions test_socket_ownership test_ssh_access test_transport test_web_accounts
(cd frontend && node --test tests/workspace/connections.mjs)
for t in target_policy target_sources approval_browser target_admission target_browser saved vault key_limits credential_setup connection_reuse connection_verify connection_retire disconnect_browser manual_stop connection_status transport_start account_transition catalog_probe native_identity device_switch online shared_reads connection_stop shutdown final_guard receipt_races revocation roles bindings; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
"${runner[@]}" .venv/bin/python -B scripts/test_rust_target_requests.py "$RC" --dist "$DIST" --handoff
"${runner[@]}" .venv/bin/python -B scripts/test_rust_disconnect_browser.py "$RC" --dist "$DIST" --details
.venv/bin/python -B scripts/test_rust_self_socket.py "$RC" --dist "$DIST"
.venv/bin/python -B scripts/test_rust_first_use.py "$RC" --dist "$DIST"
.venv/bin/python -B scripts/test_rust_windows_fixture.py "$RC" --dist "$DIST"
for arg in --probe --diagnose --startup; do
    .venv/bin/python -B scripts/test_rust_windows_fixture.py "$RC" --dist "$DIST" "$arg" || exit 1
done
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p1-03"></a>
## 2026-12-28 · P1-03 审批、凭据和历史隔离

`5d9be2d` 对应 200–233。本轮 34 项中 32 项已实现，F05-061、F07-043 部分实现。补齐 F05-027，补充 F08-021 主副通道对照，实际写入的版本门槛仍待验。累计复核 233 项，212 项已实现，21 项部分实现。942 项尚余 730 项。回退点为 `49b1ff9`。

- 双端验证待办、本人撤回、批准复用、离线核准和清单激活。Rust 另验实例锁、审计失败回滚和冲突禁用。隔离用户文件和合成系统公钥覆盖精确、哈希、撤销、冲突和回环检查。更换部署公钥后 H055 与 H075 均冲突且未认证。P1-05 还需补独立离线批准、无部署固定记录的非直接模式。H044 在内部网络两个临时容器以合成主机密钥完成一次握手，两端指纹一致，停止在确认前，没有 SSH 认证或目标。
- H056 只返回本人凭据元信息，H057 默认和明确选择 dedicated 均可创建专用密钥，并发仅一次成功。Python 可解开合成 Rust 密文，重启、错绑定、版本不符、篡改和公钥不符均有专项。密钥实际连接与轮换留给后续轮次。没有使用真实凭据或主机。
- 原版 Chromium 双端验证取消、换代冲突和最新确认。验证中取消后新连接仍可用。账号变化只结算原操作，撤权取消对应所有者的登记、在线、在验和等待，不影响其他人或复权后的新连接。普通关停两端都无重拨。额外保留空闲 HTTPS 连接时，Python 在 4.28 秒退出等待中对一个目标多尝试一次，Rust 约 0.02 秒退出且没有重拨。单独保留 `--case keepalive` 的失败以便复现。Rust 另验阻塞登记时关停。会话清理与计划持久化排空待 P2、P4。
- 原生账号初始变更一次可重读，连续三次拒绝发布。工作区路由就绪、活动账号补查、模糊身份拒写、已有回执隔离通过。普通读取可复用 30 秒以内的正向证据，写入和回执单独核验。历史副通道按枚举与固定参数限制方法，串行开通及读取。内存 WS 验证配置与单项队列探针的目录及版本限制。模拟 1009 只导致副通道退役与历史缩页。未测实机大帧上限。
- 首次回归发现读取中改显示名称使 Rust 错返 409。已修复为再次确认相同实例、设备和授权，普通读取不因改名丢失。原场景及撤权、代次切换、共享读取、历史开通超时、写入排队和回执竞态回归通过。断网双客户端 CLI 0.180.0 复验通过 19 个 v2 操作，原生客户端保留访问。
- Linux x64 格式、Clippy、152 个 Rust 单测、构建、schema、Ruff、18 个工具测试、Python 247 项、前端三项身份检查均通过。Windows x64 交叉构建和 Zig 辅助的 Apple Silicon 主程序与测试链接通过，缺官方 Apple SDK 与两平台实机。配对运行器退出 2，仅 H016 和 H114。下一轮 P1-04 核验撤权、保存密码、两分钟设备确认和单次启动，包括启动成功后重新握手失败的分类。

复现沿用 [P0 隔离方法](backend-p0.md) 和 P1-01 编译检查。使用 Linux 私有临时 HOME，隐藏宿主 SSH 文件。容器夹具在隔离网络中单独运行。最后两条分别保留已登记差距和 Python 关停差异。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_commercial_runtime_recovery test_commercial_writes_diagnostics test_commercial_writes_receipts test_connection_policy test_daemon_start test_history_channel test_history_transport test_management test_registry_vault test_self_enrollment test_sessions test_socket_ownership test_ssh_access test_transport test_web_accounts
runner=(bwrap --ro-bind / / --bind /tmp /tmp --tmpfs /etc/ssh --dev /dev --proc /proc --setenv PLAYWRIGHT_BROWSERS_PATH "${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}" --setenv HOME "$(mktemp -d)" --)
for t in target_sources target_admission target_browser connection_verify catalog_probe vault key_limits credential_setup disconnect_browser connection_retire connection_stop account_transition native_identity history_channel transport_start online shared_reads final_guard receipt_races shutdown device_switch roles write_queue connection_capacity revocation; do
    "${runner[@]}" .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
"${runner[@]}" .venv/bin/python -B scripts/test_rust_reads.py "$RC"
"${runner[@]}" .venv/bin/python -B scripts/test_rust_target_requests.py "$RC" --dist "$DIST" --handoff
.venv/bin/python -B scripts/test_rust_first_use.py "$RC" --dist "$DIST"
.venv/bin/python -B scripts/test_rust_windows_fixture.py "$RC" --dist "$DIST"
.venv/bin/python -B scripts/test_rust_windows_fixture.py "$RC" --dist "$DIST" --probe
bash scripts/test-rust-native-clients.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
"${runner[@]}" .venv/bin/python -B scripts/test_rust_connection_stop.py "$RC" --dist "$DIST" --case keepalive
```

<a id="p1-02"></a>
## 2026-12-28 · P1-02 申请、通道与账号识别

`1f02256` 对应 180–199。20 项中 19 项已实现，F05-033 的 Windows 宿主例外仍缺实机证据。累计复核 199 项，179 项已实现，20 项部分实现。942 项尚余 763 项。前一回退点为 `6f3aa11`。

- H034 只登记所有者的 Linux 待批申请。双端验证重复提交、100 条限制、跨账号隔离和直接登记限制，Rust 另验审计失败回滚。只读归属评估区分未知主机、路径、所有者不符及重复绑定。原版 Chromium 可从在线目标查看会话和详情。Windows 宿主检查系统公钥与权限，保留 Q09 中固定回环、显式所有者和启动用户例外，另需 SSH 后 SID 核对。
- 密钥缺失与待完成轮换使保存不可用。等长错密钥或损坏标记的能力显示遵循主线文件形态检查，实际读取与保存重新核验密钥、版本及绑定。Rust 认证后版本切换未发布，没有覆盖旧记录。临时私钥限制封装与解密开销，每账号 8 次、全局 64 次，两个解析许可都占用时撤权，排队请求未继续。
- 两目标状态、失败隔离、验证中进度、恢复等待、手动断开与旧代次拒绝两端一致。轮询无新拨号。复验 127 个在线加 1 个验证中的容量。原生目录探针每端 10 组，含固定和自定义 Linux 路径、错误页、断线及 7 秒、20 秒截止期。首次快照共享 1 秒等待。Windows 代理诊断每端 8 类模拟，另验两个所有者使用不同凭据。传输专项首次并发启动 Python 服务失败，单独完整重跑每端 15 项通过。
- 内存 WS 校验在预检中读取同一客户端及发送等待期间撤权，识别 9 类原生拒绝和相似但未知的错误。序号 4 后收到 3 或再次收到 4 均不会回退设置。双端合成 SSH 与 WSS 确认路由就绪不退役代次，文本事件推进最近序号但保持控制序号。工作区切换后旧操作不可见，切回原工作区后同一回执可读。
- 原样复跑 `test-rust-native.sh` 在重连 202 后立即查询交互得到 409。历史夹具还按两次登录仅两条原生通道计数。保留失败记录。独立[双客户端验证](../../scripts/test_rust_native_clients.py)在断网容器使用官方 CLI 0.180.0、合成提供方及独立配置，按操作和代次等到在线，逐次断开验证 SSH 释放。两次实际 SSH 登录各一条主通道和一条只读历史通道。原客户端仍可读原会话。重连审批重放、答复和取消同步、消息与补充指令各一次、实时正文及历史显式恢复通过，校验 19 个 v2 操作。
- Linux x64 的格式、Clippy、141 个 Rust 单测、构建、schema、Ruff、18 个工具测试以及三项前端身份验证通过。Python 18 模块 278 项中 269 项通过、9 项跳过。Windows x64 交叉构建含测试，Apple Silicon 用 Zig 补充链接主程序和测试，均为 arm64 且无动态查找，缺 xcrun、官方 SDK 和两平台实机。配对运行器退出 2，仅 H016 与 H114 已知差异。H054 批次读取差距仍在。未更改原版程序、原始测试、接口或发布。下一轮 P1-03 核验撤回、离线核准、专用密钥和历史隔离。

复现依照 [P0 隔离方法](backend-p0.md) 及 P1-01 的 Rust 检查步骤，`RC` 指向本轮程序，`DIST` 是原版工作台隔离构建。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_collaboration test_commercial_writes_receipts test_commercial_writes_transactions test_daemon_start test_history_channel test_history_transport test_live_transcript test_management test_plan_tool test_registry_vault test_self_enrollment test_sessions test_socket_ownership test_ssh_access test_transport test_web_accounts test_windows_platform test_windows_remote_policy
for t in native_identity p0_routes connection_status connection_verify key_limits credential_setup target_requests target_admission target_browser shared_reads connection_capacity diagnostics online revocation device_switch roles bindings transport_start catalog_probe windows_fixture final_guard delivery write_queue write_phases shutdown crash control intent; do
    .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
.venv/bin/python -B scripts/test_rust_reads.py "$RC"
.venv/bin/python -B scripts/test_rust_windows_fixture.py "$RC" --dist "$DIST" --diagnose
bash scripts/test-rust-native-clients.sh "$RC"
.venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p1-01"></a>
## 2026-12-28 · P1-01 环境准入与连接容量

`8fb266e` 对应 155–179，25 项中 23 项已实现。F05-027 还需申请和离线核准自定义路径，F08-021 还需敏感读取的主目录与版本门槛。累计复核 179 项，160 项已实现，19 项部分实现。942 项尚余 782 项。前一回退点为 `9766dcb`。

- 原版 Chromium 在两端登记合成 SSH，端口改变后清空密码与记住选择。刷新、查看会话、详情指纹和在线改名成功，连接代次不变。取消移除未发送删除，确认后只发送一次并清除保存的密码。申请和批准面板按所有者读取，含未认领批准。只读 Socket 清单检查与 Python 对照，冲突和不安全文件均拒绝。H044 公钥核验预算由 Python 模拟和 Rust 单测覆盖。
- 普通验证与恢复分别使用每目标五分钟 4 和 5 次预算。5 条合成恢复历史不占普通名额，手动断开与最后核验跨清理保留。重复请求只认已有操作。两端均通过 127 个在线目标另加 1 个登记中目标，另一用户新登记和连接均 429、零拨号，释放后接入。阻塞初始化或目录读取时撤销设备、绑定或授权，未发布旧结果。
- 临时密码、明文与口令保护的 OpenSSH Ed25519 私钥均实测。错口令、错算法和超限参数不会拨号。按两端 CLI 实测，`init-vault` 独立初始化已有私有状态目录中的空凭据库，缺少状态库的裸目录需先完成首启。已有标记或密文不允许替换丢失的原密钥。
- 原生传输每端 15 个场景，含心跳 15 秒及 Pong 截止 15 秒、畸形帧、反序回复、固定探测和启动前后撤权。历史条目副通道共用已认证 SSH，凭据只验证一次，副通道失败不触发启动。修复停机退出超时及主动断开时 503 竞态后复跑，4 个在途和 1 个排队请求均 409。1009 超大回复两端均 409，Python 请求页长 4、2、1，Rust 当前直接以 16 请求，缩页留 F08-042。
- Linux x64 离线开发构建通过 132 项 Rust 单测、格式、Clippy、schema、18 项工具测试、Ruff 及三项前端身份检查。关联 Python 15 个模块 237 项通过。Windows x64 交叉构建通过，另以内部双容器验证 H031 两次 201、重复 409、指定路径 422、Linux 错用公钥 403。Apple Silicon 校验及 Zig 补充链接通过，主程序与测试均为 arm64、最低 macOS 13，无动态查找补符号。缺官方 Apple SDK 和两平台实机。配对运行器退出 2，仅原 H016、H114 已知差距。H054、H101 仍为已登记占位。
- 复现沿用 [P0 隔离方法](backend-p0.md)。在 `rust/` 内执行 `cargo fmt --check`、`cargo clippy --frozen --all-targets -- -D warnings`、`cargo test --frozen`、`cargo build --frozen`。根目录使用下列命令，`RC` 指向本轮程序，`DIST` 指向独立构建的原版工作台。下一轮 P1-02 核验申请、通道与账号识别。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_catalog_authorization test_commercial_runtime_recovery test_config_file test_connection_policy test_daemon_start test_history_channel test_history_transport test_plan_tool_api test_registry_vault test_self_enrollment test_service_operations test_socket_ownership test_ssh_access test_transport test_web_accounts
for t in target_admission target_browser credential_setup connection_capacity connection_verify transport_start windows_fixture shared_reads roles bindings revocation device_switch online offboard p0_routes control diagnostics read_samples; do
    .venv/bin/python -B "scripts/test_rust_${t}.py" "$RC" --dist "$DIST" || exit 1
done
.venv/bin/python -B scripts/test_rust_reads.py "$RC"
.venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p0-08"></a>
## 2026-12-28 · P0-08 密码重设与阶段验收

`7a58831` 对应第 154 项 F03-046。P0 的 154 项均有实施与验证结论，137 项已实现，17 项保留部分实现。942 项中剩余 805 项，含 P1 至 P6 原队列的 788 项。见[阶段报告与复现方法](backend-p0.md)及[逐项实施记录](backend.jsonl)。

- 自助重设只允许同一凭据消费一次，重新加盐、并发、超时、审计回滚和已消费凭据重放均已验证。两台设备和原主 SSH 失效，另一所有者保持在线。工作台对已撤销设备发出关闭码 1008，重连在握手时拒绝 403。重新登录须重新设置找回方式。
- 同一 Linux x64 断网候选通过 52 组专项。45 个 HTTP 操作均有运行记录，42 个在主进程通过双端成功模型检查，H031 在隔离双容器单列通过。H054、H101 仍为 Rust 占位。两组静态资源有 312 项成对检查。402 个交互是主线关联数量，实际浏览器补证和未验证范围见报告。
- 回归包括 116 项 Rust 单测、Clippy、格式、schema、18 项清单与差异工具测试及三项身份检查。Python 主线共 1,007 项，998 项通过，7 项 NTFS 与 2 项 Winsock 在 Linux 跳过。Windows x64 交叉构建、Apple Silicon 交叉检查与 Zig 补充链接均含测试程序。缺 Apple SDK 和两平台实机运行。
- 原版前端类型检查、构建、交互性能与延迟、领域、操作、397 项工作台分域及完整 Chromium 流程通过。独立重建的入口摘要与嵌入候选的工作台一致。下一批 P1-01 验证环境准入和共享连接名额。
- 未完成项由后续阶段继续核验。F04-010 与 F23-061 随专用凭据和独立读取通道，F23-045 随会话控制，F01-041 至 045 随附件和文件投递，F23-021、058、060 随计划工具、批次和操作指纹，F01-029、038 随后台服务和终端，F01-010、049、050、051 保留平台实机缺证。

使用 `.venv/bin/python -B scripts/rust_inventory.py --audit-through P0` 核对 172 条实施记录的提交、387 处当时源码位置、主线依赖和证据锚点。该命令不执行动态验收。原版冒烟、H016、H114 等差异详见[接口结果](backend-p0.md#接口结果)。隔离回退点为 `8c69f0c`，未连接生产数据或部署服务。

<a id="p0-07"></a>
## 2026-12-28 · P0-07 自助注册与找回核验

`83440cf` 对应 151–153，补验 F02-003 和 F03-001。前 153 项中 136 项已实现，17 项部分实现。942 项尚余 806 项。下一批 P0-08 复核找回消费竞争、设备失效与阶段总验收。

- F03-038、039 在注册默认关闭、配置开启、环境变量开启三种情形核验入口。注册仅产生普通账号、空工作区及恢复码摘要，保留定向邀请预留。容量第 1,000 人成功，下一人拒绝。审计触发器拒绝写入无残留。成功页仅展示一次恢复码，返回登录时未签发会话。
- F03-045 允许恢复码、单问题或二者联合，管理员必须含码。合成普通账号、管理员及四种配置在两个后端验证，联合方式分别漏一项均 403。身份未知或问题错误仍走一次替代摘要验证。新密码与旧密码、用户名或答案相同时拒绝。用同一密码工作许可完成核验与编码，在排他事务复读原记录后才消费。完整 H023 使登录与资料页能够展示实际找回能力。
- 原版 Chromium 双端实测注册、找回、重新配置、二次找回、设备退出和账号切换。可选能力缺省另用合成浏览器响应。预验发现已失效工作台连接被关闭时，Rust 缺少关闭码且重连返回 401，Python 为 1008 和 403。两端均拒绝旧凭据，P0-08 跟进。

### P0-07 验证证据

Linux x64 调试程序 `83440cf58b3b8830dc8dccb21fd2e06b6fd878db` 的 SHA-256 为 `78305e5089c63be8c92f3eb5aaac1ffaf9635adf91e74e51a5b608f07b8b0fd4`。Rust 格式、Clippy、116 项单测、40 项主线 Python、13 项清单与差异单测、schema、Ruff、三项前端身份检查及隔离 CLI 双客户端通过。独立差异运行器仅 H016、H114 既有差距，退出 2。Windows x64 交叉构建和 Apple Silicon 交叉检查、Zig 补充链接含测试程序通过，两平台缺实机，未使用 Apple SDK。隔离回退点 `a8d6465`。

```bash
export PYTHONPATH=backend:tests
for t in registration recovery_proofs recovery_browser account_budgets login login_guards auth; do
  .venv/bin/python -B "scripts/test_rust_$t.py" "$RC" --dist "$DIST"
done
for t in accounts tickets; do
  .venv/bin/python -B "scripts/test_rust_$t.py" --binary "$RC" --dist "$DIST"
done
bash scripts/test-rust-native.sh "$RC"
.venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p0-06"></a>
## 2026-12-28 · P0-06 取消、设备切换与迟到确认

`a8d6465` 对应 145–150。前 150 项中 131 项已实现，19 项部分实现。942 项尚有 811 项未完成，P0 剩 4 项未进入批次。下一批验证自助注册与个人找回方式。

- F03-040 注册按来源、找回按来源与规范化账号分别限制每分钟 5 次，各自全局 20 次。格式错误不扣减，一组拒绝不消耗其他组。五个合成回环来源，两个后端各 55 次请求，等 61 秒后恢复，八表快照不变。单测验证 60 秒整与下一纳秒。P0-06 找回仅开放格式和限流校验。无因子拒绝 403，凭据交换仍明确拒绝，未宣告匿名找回能力。
- F04-011 验证阶段发起设备失效即中止。上线后优先原设备，失效时只选同账号同工作区签发时间最新的合法登录。设备退出后其他设备保持原代次，不另建登录或 SSH。最后一台失效关闭通道。Rust 另测目录查询挂起。显式连接仍有响应时序差异，Python 可先回 202，Rust 验证阶段撤权可直接回 403，两端均未建立越权连接。异步连接状态留 P1。
- F23-025、032、041、059 复用已有写通道。取消后回滚完毕才执行下一事务，两个并发关闭等待工作线程和许可归还。核对前、写锁排队、已提交而首个 HTTP 响应未返回三处交错原生解决事件。即使旧游标锚点退出未知列表，也能连续读回同时间记录与相邻浮点时间记录。双设备与重复请求只记首次核对，迟到确认和同库重启保留原审计编号、设备及时间，没有重发。

### P0-06 验证证据

Linux x64 调试程序 `a8d646521b91ad57b9de639c46d006e8ac155408` 的 SHA-256 为 `e3bd0eada587ffbb50949aac418ca1388d8cd6a73aca689f001c641502e32d2c`。格式、Clippy、114 项 Rust 单测、103 项 Python 主线、13 项清单与差异单测、schema、三项前端身份检查与隔离 CLI 双客户端通过。差异运行器仅 H016、H114 已知差距，返回 2。Windows x64 交叉构建和 Apple Silicon 交叉检查、Zig 补充链接均含测试程序，缺官方 Apple SDK 和两平台实机。隔离回退点为 `8c69f0c`。

```bash
export PYTHONPATH=backend:tests
for t in device_switch online registration login_guards write_queue shutdown receipt_races confirmation history revocation final_guard; do
  .venv/bin/python -B "scripts/test_rust_$t.py" "$RC" --dist "$DIST"
done
.venv/bin/python -B scripts/test_rust_account_budgets.py "$RC" --dist "$DIST" --expiry
.venv/bin/python -B scripts/test_rust_tickets.py --binary "$RC" --dist "$DIST"
bash scripts/test-rust-native.sh "$RC"
.venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

实际 61 秒释放在账号改动的独立构建上验证，合入设备选择后复跑相同脚本的快速模式。

<a id="p0-05d"></a>
## 2026-12-28 · P0-05D 确认与故障结算

`8c69f0c` 对应 138–144。回填 F01-029 和 F01-054。前 144 项中 125 项已实现，19 项部分实现。942 项尚有 817 项未完成，P0 剩 10 项未进入批次。下一批核验多设备、取消、稳定续页、迟到确认与独立限流。

- F23-039、040 发送前把操作、执行器和代次绑定到原请求。重复原请求保留提交信息，改写同键请求保留公开键及已提交标志，失效原确认依据。错误类型、错线程、缺 threadId、移除、改写、执行器和代次替换均不误确认。双端各 8 次合成拒绝应答。用合成时间戳验证 59 秒仍等待、60 秒起可结算。断线单看数据库在 3 秒内变为未知。真实匹配的迟到确认保留核对时间。事件先于 HTTP 终态落库的顺序由单测固定，网络测试未假设 HTTP 到达顺序。
- F23-042 结算任务先于连接恢复启动，接到证据即唤醒，空闲每 10 秒检查。断开目标后不发查询，只读临时库，Python 8.15 秒、Rust 9.36 秒内各分 64、64、1 处理 129 项，未接纳批次成员跳过，保留新鲜或活跃记录，未产生原生流量。旧快照不覆盖新代次、执行器或新状态。
- F23-043、058 SQLite 触发器模拟终态更新和审计插入失败。故障登记先于写通道放行。其他目标连已开始查目录的创建也被阻止，原生创建次数为零。故障仍在时写入与查询返回 503，读取不带投递阶段。恢复后精确、近期、历史、离线受限查询或新操作入场可核对，原生仅发一次。初始登记失败单独回滚。F23-058 保留部分实现，批次查询待接通。未模拟物理磁盘损坏。
- F23-044 诊断统计按目标计容量，按当前原生账号过滤三种未决分类与最早等待。离线、身份限时或读取预算用尽时，存在未决则不填零。双端检查末次撤权、流计数、同设备第 5 条拒绝。工作台全局、所有者、设备上限为 64、12、4。诊断不触发核对或恢复。扫描健康仍为 null，已在占位清单单列。
- F23-056 分离排队、锁、事务和调用方唤回时间，最近 64 个样本不含业务数据。候选程序持锁时 16 个在途、第 17 个拒绝，读取与心跳 0.237 秒内完成，首个超时 1.511 秒。多次关闭等待取消事务回滚、释放许可。
- F01-054 补齐认证、对象、交互版本、批次标识、冲突与存储故障的脱敏错误和独立请求标识。F01-029 补证结算任务退出及最后排空，通知和指标任务仍待业务接通。

### P0-05 独立构建和复验

Linux x64 候选 `8c69f0c1a2b7080e27e3f427fa8c5db59866b6ad` 使用相同原版静态资源，断网构建 SHA-256 为 `9446c3cb468511e7da11f147f6e2ff4f29f047962a8a83a7bb11ada461809397`。格式、Clippy、112 项 Rust 单测、69 项 Python 主线、13 项清单与差异单测、schema、三项身份检查通过。Windows x64 交叉构建和 Apple Silicon 交叉检查及 Zig 补充链接包含测试程序，缺 Apple SDK 与两平台实机。隔离候选回退点为 `f95ebfb`，切换前核对未知操作并保留状态副本。

```bash
export PYTHONPATH=backend:tests
for t in confirmation maintenance history diagnostics storage_faults write_queue write_phases admission http limits crash delivery final_guard online registration login_guards shutdown notice; do
  .venv/bin/python -B "scripts/test_rust_$t.py" "$RC" --dist "$DIST"
done
bash scripts/test-rust-native.sh "$RC"
.venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
.venv/bin/python -B scripts/test-rust-server.py "$RC" --browser --native --proxies
```

上述 18 套专项及隔离 CLI 双客户端通过。独立差异运行器返回 2，仅 H016 和 H114。未改原始冒烟，其匿名空票据请求仍期待 401，实得 422 后中止，后继用例不计通过。主线同请求为 422。

<a id="p0-05c"></a>
## 2026-12-28 · P0-05C 回执查询与人工核对

`bbd03b1` 对应 132–137。前 137 项中 118 项已实现，19 项部分实现。942 项尚有 824 项未完成，P0 剩 17 项未进入批次。

- F23-021 在登记事务内检查计划工具设置与解除订阅。合成适配器验证两个提交顺序、相同账号待核对设置、其他账号、历史已结束与已核对状态。入口仍待后续业务接入，保留部分实现。
- F23-027 双端各 18 条错误断言。创建、恢复、消息、交互的空请求体按模型返回 422，合法匿名请求均 401。仅明确未发送才允许更正，ID 冲突、身份不明或回执不可查均要求核对。交互上下文变化后保留拒绝回执，原 ID 改内容返回冲突。原始试用夹具对此仍期待可重用，未修改该夹具。
- F23-029、030、031 离线精确查询只显示允许的未知操作，不暴露线程。近期列表省略 threadId 仅取创建，指定线程取最近 30 条。历史按更新时间和操作 ID 降序，签名绑定授权作用域及筛选。双端验证 Python 游标签名、切换账号和代次、不同设备续页、并发插入和同时间记录。启用已有 JSON 库的精确浮点解析修复时间戳漂移，3,000 个相邻时间值往返通过。
- F23-035 双设备并发核对只记一次审计，仍保留 unknown 及 reviewed，允许新操作，同 ID 无重发。竞争专项归 P0-06。

### P0-05C 验证证据

Linux x64 调试程序 `bbd03b12f404501b9a055bb7b3fe6a0e9c386bd3` 的 SHA-256 为 `e1b2e6b2143e9f2538d1709ee53425fc6947860dd2f74be969c5de6f892ed91f`。格式、Clippy、104 项 Rust 单测、57 项 Python 基准、13 项清单与差异单测、schema、前端身份三项和原版回执领域测试 24 项通过。隔离 Codex CLI 双客户端专项通过。差异运行器 114 项仅 H016、H114 已知差距，返回 2。Windows x64 交叉构建和 Apple Silicon 交叉检查与 Zig 补充链接均含测试程序，缺 Apple SDK 与两平台实机。隔离环境可回退至 `0c34bbf`，回退前先核对未决操作。

```bash
export PYTHONPATH=backend:tests
for t in write_phases history admission intent delivery crash write_queue final_guard control limits registration http shutdown; do
  .venv/bin/python -B "scripts/test_rust_$t.py" "$RC" --dist "$DIST"
done
bash scripts/test-rust-native.sh "$RC"
.venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p0-05b"></a>
## 2026-12-28 · P0-05B 登录保护、公开注册与在线授权

`0c34bbf` 对应 125–131。前 131 项中 113 项已实现，18 项部分实现。942 项尚有 829 项未完成，P0 剩 23 项未进入批次。

- F02-009、010 登录进入口令计算名额后才取用户记录，持有至签发。两个阻塞线程饱和时后续请求等待，取消不会提前交还计算名额。合成回环验证每分钟用户名 8、来源 20、全局 40 的上限。超限请求不计入另一维度。固定时间单测验证恰好 60 秒仍在窗口内，下一纳秒退出。
- F02-011、013 签发时重查启用状态与摘要，同事务升级旧摘要，提交后回读本次用户及设备。升级写失败 503 时保留旧摘要，重复成功登录不再改写。持锁期间停用、改密，已验证旧值的两项返回 409，两个排队者随后用新记录验证并拒绝旧口令。新设备提交后立即失效返回 401，未写成功审计、不下发登录 Cookie，保留另一设备。
- F03-037 原版 Chromium 访问默认关闭和显式开启的登录页。直达参数清除、邀请优先、恢复码仅展示一次、无自动登录、普通空工作区和保留名拒绝均与主线一致。环境变量和 TOML 均可配置。注册凭据后续核销、竞争和找回另归 P0-06～08。匿名空注册请求改用主线模型校验的 422 作为差异断言。
- F04-010、014 读取正文和工作台推送前检查活跃设备、当前授权绑定、原连接对象及代次。挂起正文期间撤设备或批准后不返回正文。非归档聚合接口在慢目标回复后重新筛掉早先完成但已撤权的目标，另一合法设备仍可读。最初仅标签更新会令在途请求返回 409。按主线改为匹配当前授权及原连接，双端相同代次均返回 200，换代和撤权继续拒绝。专用和候选密钥留 P1 验证，F04-010 部分实现。归档查询仍明确拒绝。

### P0-05B 验证证据

Linux x64 隔离调试程序 `0c34bbf94685113bf8fa5eeb36d145118e36676d` 的 SHA-256 为 `de6aeaad811b525cf667acd73341dc662b540f95eeb976e84e3b8c94639f17ff`。格式、Clippy、98 项 Rust 单测、51 项 Python 基准、13 项清单与差异单测、schema、三项前端身份检查和隔离 Codex CLI 双客户端通过。差异运行器仅 H016、H114，返回 2。Windows x64 交叉构建和 Apple Silicon 交叉检查与 Zig 补充链接均含测试程序，未使用 Apple SDK，缺两平台实机。可在独立合成目录回退至 P0-05A 的 `241055b`，回退前移除公开注册开关。

```bash
export PYTHONPATH=backend:tests
for t in login_guards registration online shared_reads visible final_guard auth revocation roles offboard login deployment; do
  .venv/bin/python -B "scripts/test_rust_$t.py" "$RC" --dist "$DIST"
done
for t in accounts tickets; do .venv/bin/python -B "scripts/test_rust_$t.py" --binary "$RC" --dist "$DIST"; done
.venv/bin/python -B scripts/test_rust_reads.py "$RC"
bash scripts/test-rust-native.sh "$RC"
.venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p0-05a"></a>
## 2026-12-28 · P0-05A 受控关停与更新通知

`241055b` 对应 122–124。前 124 项中 107 项已实现，17 项部分实现，942 项尚有 835 项未完成。P0 还有 30 项未进入批次。

- F01-029 启动和监听错误均经过统一清理。模拟恢复查询失败后原端口可重新绑定。监听器失败时仍然排空已接收的请求，停止连接任务，完成最后的结算，关闭写入器和两个连接池。尚未接入的操作恢复维护、通知、指标和清理任务分别随 P0-05D 及后续业务复核，此项部分实现。
- F01-030 同一预算覆盖全部监听器。残缺 TLS 和不应答的空闲连接在本轮 Python 4.22 秒、Rust 0.01 秒内退出。在关停后 4.25 秒补齐已收到 100 Continue 的请求，两个实例均在 5 秒内返回 200 和正确的修订，退出耗时 4.53 与 4.28 秒。此处使用已支持的外观子集。真实回环 SSH 上的合成原生端收到消息后先等服务停止接受新连接再回复，重启后精确查询和原 ID 重试均为 confirmed，原生调用总计一次。
- F01-055 仅在启动文件与旧文件标识一致、普通文件事务处于 prepared 且最多 4096 字节时通知。原版 Python 子进程模拟打包标志与路径，Rust 使用私有程序副本。双端各 15 组，包含两身份三路 WSS、慢读端、撤权、软链接、管道和异常事务。合法工作台收到 service.updating 和 1012。停滞写入的 350 毫秒预算另有 Rust 单测。未执行真实发布。

### P0-05A 验证证据

Linux x64 隔离调试程序 `241055bb1055ce34fd941999851015fcdc58433b` 的 SHA-256 为 `4e64b2bacb0eda4e4eb2995e530ba5ed6c6c6119df3618128d7f9fd05009b518`。格式、Clippy、95 项 Rust 单测、11 项 Python 基准、13 项清单及差异单测、schema、三项原版前端身份检查和隔离 Codex CLI 双客户端通过。差异运行器仅 H016、H114，退出 2。Windows x64 交叉构建、Apple Silicon 交叉检查及 Zig 补充链接均含测试程序，缺 Apple SDK 和两平台实机执行。可回退至 P0-04E 单文件，在独立合成目录重验。

```bash
export PYTHONPATH=backend:tests
.venv/bin/python -B -m unittest test_service_graph test_service_notice
for t in shutdown notice write_queue delivery crash shared_reads final_guard offboard lifecycle; do
  .venv/bin/python -B "scripts/test_rust_$t.py" "$RC" --dist "$DIST"
done
for t in startup installed; do .venv/bin/python -B "scripts/test_rust_$t.py" "$RC"; done
bash scripts/test-rust-native.sh "$RC"
.venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p0-04e"></a>
## 2026-12-28 · P0-04E 读取合并和发送前复核

`f95ebfb` 对应 115–121。前 121 项中 105 项已实现，16 项部分实现，942 项中尚有 837 项未完成。P0 剩 33 项未进入批次，尚未放行。

- F23-050、051 原生和快照各自限制目标 4、所有者 12、进程 32 项。快照不排队。四个不同搜索挂起时仍能读已核验快照。Linux 单文件的第五个搜索等待 1.511 秒后收到 429 和一秒提示。验证交接前后取消、过期不接手、换代时已派发及等候中的旧请求失效。
- F23-052 首轮登录刷新可能重新发起目录加载。专项等待原版工作台首次读取结束再点分页，连续三轮 Chromium 每轮的 1 秒、5 秒、无提示及 HTTP 日期场景分别收到 3、1、1、2 个同设备 GET。未发生交互或会话管理写入。浏览器使用原版模拟 API，服务端响应另验。
- F23-053、054 限同一连接、账号、配置与目录修订、查询及页位置。两台设备各自授权、计额和签发游标。目录和消息同页只发一次原生请求。取消一方不影响另一方，全部取消不发中断。撤权不返回正文，相同故障仍有各自的请求 ID。
- F23-057、060 目录核验后有意延迟最终账号读取，另一写任务可用同一连接完成。撤权、查询错误和真实 5 秒超时均阻止第一项派发，迟到结果不触发重发。账号变化作废连接。旧消息空附件、图文和交互历史回执按原意图核对。设置字段省略和显式清空、删除参数、长目标使用主线模型指纹向量验证。F23-060 保留部分实现，P3、P4 补实际附件、设置、删除与目标业务派发。

### P0-04E 验证证据

Linux x64 单文件 `f95ebfbf95fe99fb4b853ec667c20a0647472de1` 断网构建，SHA-256 为 `e49a3c0f2b18babc271911347cbadafa239d0c22648c153c01c1d48e14c141db`。通过格式、Clippy、85 项 Rust 单测、48 项 Python 基准、13 项清单和差异测试、schema、三项前端身份检查。Windows x64 和 Apple Silicon 交叉编译并链接程序及测试程序，后者为 Zig 补充链接，未使用 Apple SDK。两平台均无实机执行证据。

原版 `scripts/test-rust-server.py --browser --native --proxies` 停在匿名空对象消费账号票据，旧断言期望 401，双端均为 422。保留旧脚本和失败结果。独立 `scripts/rust_diff.py` 对照原版 Web 和 114 个 HTTP 操作，差异仍仅 H016、H114，返回 2。独立隔离 Codex CLI 0.180.0 双客户端专项通过，覆盖 18 个 v2 路由模型。回退到 P0-04D 的 `d773467` 使用单独构建和该版本合成状态，不复用本轮实例目录。

```bash
export PYTHONPATH=backend:tests
RC=".local/artifacts/f95ebfbf95fe99fb4b853ec667c20a0647472de1/rust/codex-rc"
for t in shared_reads final_guard intent control write_queue limits admission delivery crash offboard admin_cli bindings scopes; do
  .venv/bin/python -B "scripts/test_rust_$t.py" "$RC" --dist "$DIST"
done
.venv/bin/python -B scripts/test_rust_reads.py "$RC"
node scripts/rust_read_retry.mjs "${DIST%/dist}"
.venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
bash scripts/test-rust-native.sh "$RC"
```

<a id="p0-04d"></a>
## 2026-12-28 · P0-04D 专用写入、精确回执和崩溃恢复

`d773467` 对应 111–114。前 114 项中 99 项已实现，15 项部分实现，942 项中尚有 843 项未完成。P0 还剩 40 项未进入批次，P0 未放行。

- F23-024 单一写入队列最多 16 项，按先后顺序接入，队列和 SQLite 锁分别限等 1.5 秒。使用独立读写连接，取消时等 SQLite 确认回滚并关闭后再交还名额。5 个合成身份、17 个回环 SSH 目标下，持锁时第 17 个写入立即拒绝。该拒绝、合法 GET、控制查询和认证 WSS 心跳本轮总耗时 Python 0.232 秒、Rust 0.275 秒。首个超时分别为 1.515 秒和 1.518 秒。最后一项分别在 3.026 秒和 1.533 秒内结束，取决于等候者能否在截止前接手。未以样本代替长期性能证据。
- F23-026、028 持锁撤销设备后无派发。原生预检时断流为 rejected，原生已收而回复丢失或畸形为 unknown，仅 HTTP 客户端放弃且原生结果有效为 confirmed。精确 GET 及同意图重提按原所有者、账号和设备权限核验。离线未知只给受限状态，不露会话定位。计划操作和双空作用域的历史行用合成记录验证。已识别账号的历史记录离线不能标记已核对。写后结算故障仍需 P0-05D。
- F23-038 在合成原生端收到请求后强制终止该测试服务。下次独占启动将提交中和等待确认的记录转为 unknown，未接纳的 pending 成员转为 skipped。已核对和终态不变。批次结算失败时整体回滚，检查模式不应用恢复，二次重启及同 ID 重试无重放。等待确认及批次由夹具预置。

### P0-04D 验证证据

`d773467e1e7295d9b5e5ecaad6cf7ea76b7da210` Linux x64 隔离调试程序 SHA-256 为 `f5b1870787894e6007f3eadd2568d38383b5843d3621a7cdaf43355a17c87b0b`。格式、Clippy、75 项 Rust 单测、66 项 Python 基准、schema、三项前端身份检查、隔离 Codex CLI 0.180.0 双客户端专项通过。Windows x64 交叉构建和 Apple Silicon 交叉检查及 Zig 补充链接均含测试程序。后者无 Apple SDK，均未实机执行。差异运行器仅已知 H016 和 H114，返回 2。

```bash
export PYTHONPATH=backend:tests
for t in write_queue delivery crash admission intent control limits bindings offboard scopes; do
  .venv/bin/python -B "scripts/test_rust_$t.py" "$RC" --dist "$DIST"
done
for t in startup installed audit; do .venv/bin/python -B "scripts/test_rust_$t.py" "$RC"; done
bash scripts/test-rust-native.sh "$RC"
.venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p0-04c"></a>
## 2026-12-28 · P0-04C 操作登记、并行限制与执行标识

`c6fed11` 对应 105–110。前 110 项中 95 项已实现，15 项部分实现。942 项中尚有 847 项未完成，P0 还有 44 项未进入批次。P0 未放行。

- F23-017、018 以合成 SSH 环境实际断开重连。旧代次与原意图可查原回执，新 ID 拒绝且无投递。未开始的批次和成员预留优先于旧代次判定，跨原生账号不显示回执。批次使用合成预留，实际批量动作随 P3 验证。
- F23-019 累计普通操作及未接纳成员。第 10000 项成功，下一项返回 503 `WRITE_CAPACITY`。同一 ID 的已登记时间前后调整 35 天均不发生重复投递。另一个目标可独立登记。
- F23-020、022 在四个会话同时等待合成原生回复时，旧 ID 可读，冲突会话 409，其他会话新 ID 429 `WRITE_BUSY`。另一目标仍正常。等待确认和未核对的未知结果跨原生账号保持互斥。原账号明确核对后保留未知结果并放行新 ID。
- F23-023 登记、发送前及结算使用同一执行标识。注入发送前和回复前换标识，孤立执行转为未知，未覆盖其他执行的终态或写入新会话 ID。回执核对先于输入版本检查，跨设备新 ID 使用错误版本时两端均持久拒绝，原设备重试仍无投递。旧测试中期待 409 的分支仅在此次新增的迁移专项中更新，主线与原有冒烟脚本保持不变。

### P0-04C 验证证据

Linux x64 隔离调试程序 `c6fed11e16d14f51c86ba5f640fc504f6af9cabe` 通过格式、Clippy、66 项 Rust 单测、52 项 Python 基准、schema 和三项前端身份检查。Windows x64 和 Apple Silicon 交叉构建及测试程序链接通过，后者使用 Zig 补充链接，未使用 Apple SDK。两平台缺实机。原版 Chromium、合成 App Server 和隔离 Codex CLI 0.180.0 双客户端回归通过。差异运行器仅报告既有 H016 与 H114，返回 2。已登记的新写操作仍需 P0-04D 核验数据库锁和崩溃恢复。

```bash
export PYTHONPATH=backend:tests
for t in admission intent control bindings offboard scopes late input_browser limits; do
  .venv/bin/python -B "scripts/test_rust_$t.py" "$RC" --dist "$DIST"
done
.venv/bin/python -B scripts/test_rust_reads.py "$RC"
bash scripts/test-rust-native.sh "$RC"
.venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p0-04b"></a>
## 2026-12-28 · P0-04B 登录、离职、离线管理和绑定归属

`d45431f` 覆盖 096–104。前 104 项中 89 项已实现，15 项部分实现，942 项中尚有 853 项未完成。P0 余 50 项尚未进入批次，另有上述 15 项待补。P0 未放行。

- F02-003 仍为部分实现。原版 Chromium 验证保持登录 0、7、30 天及管理员恢复码入口。Rust 尚未开放匿名自助找回和注册，留 P0-07～08。F02-008、022 核对用户名归一化、等价拒绝、超长口令、默认初始口令的可信监听入口。保持 33 个超龄活跃设备，清理过期会话以及无会话的旧设备和旧浏览器版本。故障回滚不影响原登录和推送。
- F03-017 模拟延迟外键导致 COMMIT 失败，重试一次完成回收，重复调用无重复审计。关闭用户时封存未决操作、取消在途申请，保留同一 SSH 账号的其他 Web 连接。专用及候选密钥由夹具预置，未实测发钥。
- F03-018～020 已提供[三条离线管理员命令](../rust-rc-server.md#离线管理-web-管理员)。Linux 伪终端验证手动双输、取消恢复回显、随机密码一次可见、独占锁、交接后双方重新登录、应急账号改密及整笔回滚。原有初始化中断恢复保留自选管理员。
- F04-008、009 在已激活的合成清单上验证固定绑定、所有者、目录和归属记录。空目录查询或自动附着前撤权，不发布目标及密文。共享同一 SSH 账号时两名用户分别通过 SSH 认证，偏好、凭据和断开互不干扰。128 项已满时 Rust 在 SSH 之前拒绝，Python 可在 SSH 之后拒绝。无请求体断开 Python 200、Rust 422，原版带代次请求均成功，列入 P1 F07-018。清单激活、独立审批认领和完整并发限制留 P1。

### P0-04B 验证证据

Linux x64 使用隔离构建的 `d45431fb3d665c968523f7932002948c0ab5abd2` 调试程序和原版 Web，正式单文件随 P0-04E 里程碑再验。格式、Clippy、58 项 Rust 单测、96 项 Python 基准、13 项清单与差异运行器测试、schema 和三项前端身份检查通过。Windows x64 交叉编译、Apple Silicon 交叉检查和 Zig 补充链接含测试程序通过。未使用 Apple SDK，缺两平台实机运行。隔离 Codex CLI 0.180.0 双客户端专项通过，114 个 HTTP 操作的差异运行器仅报告既有 H016 和 H114，返回 2。F23 旧设备输入版本仍有 409 与 rejected 回执差异，进入 P0-04C 处理。

以下 `RC` 和 `DIST` 分别指向该构建和原版隔离 Web 目录。

```bash
export PYTHONPATH=backend:tests
for t in login admin_cli offboard bindings visible lifecycle roles revocation scopes intent control; do
  .venv/bin/python -B "scripts/test_rust_$t.py" "$RC" --dist "$DIST"
done
bash scripts/test-rust-native.sh "$RC"
.venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

<a id="p0-04a"></a>
## 2026-12-28 · P0-04A 服务预检、原版工作台与部署限额

`f60956b` 对应 085–095。942 项差距中前 95 项已核对，81 项已实现，14 项部分实现，合计仍有 861 项未完成。P0 共 154 项，其中 59 项尚未进入批次，另有上述 14 项需补齐。P0 未放行。

- F01-028 将认证、目标和操作处理绑定到同一应用状态，启动恢复前检查两个读取预算是否独立。合成库分别改名认证、目标和操作记录的依赖列，检查模式和正常启动均拒绝，原库不变。
- F01-032～035 逐字节核对 312 组 HTTPS 响应，包括旧入口、清单、图标、缓存、协商及无压缩回退。原版 Chromium 从旧登录地址安装两条工作线程，执行同版更新检查并离线读取公开登录页。缓存列表无 API 请求。保留直接访问 `.br`、`.gz` 时 Rust 404、Python 200 的差异。未验证跨版本替换、Range 和条件请求。
- F01-040 已实现。配置、环境、部署信息和服务端处理使用一致的预算。原版浏览器验证去空白后的 12/13 字符边界。双端合成会话等额正文准确投递一次，超限没有投递。F01-054 补测模型校验与部署限额两种 422 的错误阶段和后续动作。
- F01-041～045 保留部分实现。原版 Chromium 验证满额替换、源图 510/511 字节、图片与文本分别计数、含文件名 20/21 字节和直接上传或转存 4096/4097 字节。合法附件请求在浏览器拦截核对。独立 HTTP 直提验证模型、部署预算、413 和零派发。等额附件可进入连接代次核验，实际投递和工程写入仍关闭。没有向真实目标发送消息或写文件。
- 复核 F01-038、F03-001 的遗留项。终端仍关闭，匿名自助找回未开放。下一批 P0-04B 的 9 项直接依赖已具备。优先复用已实现的登录、离职和目标授权，补查过期记录、离线管理及同一 SSH 账号的多身份隔离。

### P0-04A 验证证据

Linux x64 以 `f60956bf340037fd6fa7b9d078a649f579cfa7bb` 断网构建，SHA-256 为 `e3733d168a8e5950c7a2a9ad63543503807e89444528f6cb7da0e2c7f525957e`。Rust 格式、Clippy、55 项单测、schema、三项前端身份检查、70 项 Python 基准及 13 项清单和差异运行器单测通过。Windows x64 交叉编译及链接通过。Apple Silicon 使用 Zig 补充链接程序和测试程序，未使用 Apple SDK。两平台均缺实机验收。

以下命令使用相同的原版 Web 构建目录 `DIST`。每个脚本单独创建私有测试状态。该 Linux 候选通过 14 组专项与隔离 Codex CLI 0.180.0 双客户端原生回归。

```bash
export PYTHONPATH=backend:tests
RC=.local/artifacts/f60956bf340037fd6fa7b9d078a649f579cfa7bb/rust/codex-rc
for t in installed audit reads; do .venv/bin/python -B "scripts/test_rust_$t.py" "$RC"; done
for t in assets input_browser http limits scopes intent deployment lifecycle control; do
  .venv/bin/python -B "scripts/test_rust_$t.py" "$RC" --dist "$DIST"
done
for t in tickets accounts; do
  .venv/bin/python -B "scripts/test_rust_$t.py" --binary "$RC" --dist "$DIST"
done
bash scripts/test-rust-native.sh "$RC"
.venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

差异运行器对两端各探测 114 个匿名 HTTP 入口，原版工作台入口摘要一致。返回值为 2，仅报告 H016 和 H114 的已知差距。匿名探测不代表业务成功。原冒烟停在 `POST /api/v2/auth/account-tickets/consume` 预期 401、实际 422。另核对旧探针的空文件对象、缺输入版本的串行消息，两者按主线模型拒绝为 `INVALID_REQUEST`，不再走旧占位分支。原脚本保持不变。

<a id="p0-03c"></a>
## 2026-12-28 · P0-03C 操作去重、控制摘要和读取预算

`f2eb28f` 对应 079–084。942 项中前 84 项已逐项核对，75 项已实现、9 项部分实现，剩余 867 项。F23-045、F23-061 仍部分实现。P0 尚未放行。

- F23-007 在私有副本核验导出检查点，错流、未来序号、同序号事件键变化均失败，保留期外起点明确报告缺口。F23-016 的四类意图指纹与 Python 模型逐字节比对。已有回执允许本人跨设备核对，改正文或改动作冲突，并发同意图只有一次派发。批次与成员编号不可被单次操作占用。
- F23-045 的历史控制查询只查目录。模拟原生接入回包延迟，完成前无输入权限，外部轮次开始后旧版本无法派发。连续查询额度提示只触发一次只读额度请求。Python 首次扫描未完成也可能提示接入中。Rust 暂不声明串行输入能力，旧输入版本的新写入返回 409，Python 保存 rejected 回执。按 P0-04 后续写入批次复核。
- F23-049 的原生读取、内存快照两套独立预算各按目标 4、用户 12、进程 32 限制。检查取消释放、429 重试提示、迟到结果和断开后在途及排队请求 409。F23-055 的日志分组只保留静态路由分类、请求标识和有限诊断信息，连续故障核对采样数。F23-061 已测正文超时、方法缺失、异常分页、传输故障、单独翻页 1009。共享连接并发 1009 无法单独归因。独立历史通道占用、Windows 代理打开故障及其他资源提示尚缺证。
- Rust 格式、Clippy、51 项单测和构建通过。schema、前端三项身份检查、Python 基准 85 项、清单与差异运行器 13 项通过。Windows x64 交叉构建及测试程序链接通过，Apple Silicon 通过 Zig 补充链接核对 Mach-O，未使用 Apple SDK。两平台均未实机运行。

本批复验命令沿用私有构建的 `RC`、原版构建的 `DIST` 和独立临时状态。

```bash
export PYTHONPATH=backend:tests
for t in audit reads; do .venv/bin/python -B "scripts/test_rust_$t.py" "$RC"; done
for t in control intent; do .venv/bin/python -B "scripts/test_rust_$t.py" "$RC" --dist "$DIST"; done
```

### P0-03 Linux x64 独立构建复验

`f2eb28fc6f179a3ed14776cc07d4b08c2a413b05` 断网构建，二进制 SHA-256 为 `121049f154afc2ae01fd42d103556499092a119afd71da5d327365322620ef85`。同一文件通过上述 4 组、installed、deployment、startup、revocation、visible、scopes、roles 共 11 组专项。隔离 Codex CLI 0.180.0 与合成模型双客户端验证审批重放、取消、轮次、文本和显式恢复，核验 18 个 v2 HTTP 操作。原版 Chromium 双端差异运行器仅报告 H016、H114 已知差距，退出 2。原冒烟在匿名领取账号票据时预期 401，实际两端均 422，后续用例未执行。下一批 P0-04A 覆盖服务预检、静态资源及部署限额。

<a id="p0-03b"></a>
## 2026-12-28 · P0-03B 角色变更与目标授权

`bb2d540` 对应 073–078。队列剩 871 项。用 `PYTHONPATH=backend:tests .venv/bin/python -B scripts/test_rust_roles.py "$RC" --dist "$DIST"` 及同参数的 `test_rust_visible.py`、`test_rust_revocation.py` 核对 16、8、9 个 v2 操作，重跑 scopes 及 tickets。

- 真实 Chromium 在合成环境中完成定向、开放邀请及管理员恢复码操作，再显式登录。匿名自助找回未开放，Rust 页面直接进入管理员码流程，Python 展示选择页。角色不变不清理授权，升降后两台旧设备、签发与领取的票据、自助凭据和本人连接均失效，重新登录仍只能访问原目标。
- 列表按名称和编号排序，上限 128。仅读授权、已撤销批准、禁用及缺归属的目标无在线状态和核验时间，状态、凭据与连接操作均拒绝，其他账号无法枚举。有 Socket 策略时已有目标核验归属，新登记在 SSH 前拒绝，等待 F05 的清单签发。
- 审计执行故障会回滚账号、设备、批准、目标及连接状态。Rust 离线 `revoke-target` 在独占目录锁下操作，重复执行无重复事件。按 F04-015 对齐 Python 仓储事务。主线 Python CLI 包装层另写一次审计，与单次记录要求有差异，未修改原版。
- Rust 40 项单测、格式、Clippy、构建、schema、三项前端身份检查通过。Python 91 项中 90 项首次通过，1 项临时 Unix 路径超长，改用更短的私有临时目录后该模块 11 项全部通过。双端差异仍为 H016、H114，退出 2。两平台交叉检查与链接通过，Apple 仍用补充链接方式，未实机运行。

<a id="p0-03a"></a>
## 2026-12-28 · P0-03A 首启与状态保护

`ecad482` 对应 063–072。新增 7 项已实现，F01-038、050、051 保留部分实现。队列剩 877。执行 `PYTHONPATH=backend:tests .venv/bin/python -B scripts/test_rust_installed.py "$RC" --dist "$DIST"` 和同参数的 `test_rust_deployment.py`。重跑启动、HTTP、只读审计、双端比较。

- 首启中断用持久快照和输出故障模拟，包含密钥写入、只写证书私钥、收据已提交、两份库分次发布、清理标记中断。续作不替换密钥和已提交账号。只向本次新建口令的终端显示一次，若显示前中断须待离线管理员恢复能力。无真实断电实测。
- Linux 隔离进程覆盖无终端、半终端、同目录争锁、多地址监听失败回收、入口与原 HTML 一致、可信回环证书有效期和重启指纹。截断、缺表、应用标识、旧库和超前结构、主密钥错误、私有文件替换及未放行副本均拒绝。正常服务仍只接受 Rust 私有结构 25。
- 原版 Chromium 在两端均拒绝四类不兼容部署响应。六项限制可发现，配置 12 字符时中文与表情合计 12 可提交，超出部署及协议上限均拒绝且无原生派发。终端只支持关闭，附件另计。
- 40 项 Rust 单测、格式、Clippy、构建、schema、三项前端身份检查通过。Python 运行 62 项，53 项通过、9 项跳过。配对退出 2，仍为 H016、H114。Windows x64 与 Apple Silicon 均交叉完成检查、Clippy、单测编译和构建，Apple 仍为 02D 所述补充链接。缺 Windows 文件权限、大小写别名锁、Winsock 实机及 Apple 官方 SDK 与实机。

## 2026-12-28 · P0-02 独立构建复验

- 从 `0fd2e91b4ad441b76841d30755aa99e035ee872c` 在独立副本运行 `bash scripts/container-build-rust.sh build`，Linux x64 单文件 SHA-256 为 `0cbfc4bbc3a22ae66ae31a0a910c0a855f918e1b5924157923234d33be57bda4`。只在隔离目录验证，无部署。
- 重跑 startup、http、auth、accounts、lifecycle、tickets、late、scopes、audit 九组专项。auth 和 accounts 首次运行中测试父进程与子进程读取了不同时点的隔离启动脚本，切至同一提交的副本后全量重跑通过。配对运行退出 2，遗留 H016 设置保存及 H114 排序四个差异点，无新差异。
- 用 `bash scripts/test-rust-native.sh "$RC"` 在无网络的合成配置运行 Codex CLI 0.180.0。双客户端同一会话、审批重放和完成、原生文本事件、显式历史恢复通过，验证 18 个 v2 操作模型。
- 原 `scripts/test-rust-server.py "$RC" --browser --native --proxies` 在匿名路由清点提前退出。历史脚本要求空票据消费返回 401，当前 Python 和 Rust 均为 422，旧退出断言也有相同差异。未修改历史脚本，未将其后续项目计为通过。

<a id="p0-02d"></a>
## 2026-12-28 · P0-02D 事务授权与审计分页

`0fd2e91` 对应 056–062。补证 F03-030。首 62 项中已实现 58，仍部分实现 F01-010、049、054、F03-001，942 项队列剩 884。运行 `PYTHONPATH=backend:tests .venv/bin/python -B scripts/test_rust_scopes.py "$RC" --dist "$DIST"`，同参数运行 `test_rust_late.py`，另运行 `test_rust_audit.py "$RC"` 和认证专项。

- Python、Rust 双端工作区和授权场景通过 17 个 v2 操作模型检查。身份读取后更换角色、设备、签发时间或成员关系，旧请求均被拒。合成 SSH 查询中重新确认身份，原请求 403 且无 turn 派发，新请求仅执行一次。同一 WSS 确认后心跳可用，退出后断开。
- 两端 Chromium 验证账号票据显示、隐藏、关窗重开、身份检查超时、退出和切换后响应迟到。用共享 Cookie 的真实请求模拟另一页，延迟实际 201 响应，观察 DOM 未短暂显示凭据。签发期间原版面板禁用手动关闭。
- 只读导出用同一私有合成库和 Python 逐页核对。验证年龄与数量裁剪、整页边界、匿名化、WAL 并发、未知操作保留及风险阈值。旧结构 15、21 只测试合成快照，服务和 `--check` 仍要求 25。
- Rust 30 项单测、格式、Clippy、构建、schema 与三项前端身份检查通过。相关 Python 基准 25 项通过。双端差异仍为 H016、H114，退出 2。Windows x64 GNU 交叉构建与单测编译通过。Apple Silicon 断网交叉检查、Clippy、服务及单测链接通过。使用 Zig 0.15.2 补充链接，省略未引用的 `-liconv`，Mach-O 仅导入 libSystem，未使用动态延后解析。缺 Apple SDK 原生构建和两平台实机结果。

<a id="p0-02c"></a>
## 2026-12-28 · P0-02C 邀请与找回设置

`74cfa84` 对应 046–055，并用真实签发流程复核 F03-023、027、028。队列剩 892 项。执行 `PYTHONPATH=backend:tests .venv/bin/python -B scripts/test_rust_tickets.py --binary "$RC" --dist "$DIST"`，重跑账号和生命周期专项。

- 双端同票并发领取一次 200、一次 403，错误用途、错误姓名、已撤销及重放均拒绝。签发和消费失败的事务不产生半成品。验证 300 秒到 30 天的整数边界、1000 张上限及过期重发。原版 Chromium 验证两种邀请片段清除和用户名锁定。
- 管理员恢复码固定 900 秒。重设后原设备与本人的合成 SSH 断开，保留签发人登录。个人可保存和轮换恢复码、问题或联合方式。离线复核摘要、答案哈希及写审计失败回滚。匿名自助找回接口未开放，旧码与新码实际重设仍待该接口联验，F03-001、030 的专项继续跟踪。
- 30 项 Rust 单测通过，格式、Clippy、构建、schema、前端三项身份检查通过。共用 02B 的 38 项 Python 参考测试。配对差异仍为 H016、H114，退出 2。

<a id="p0-02b"></a>
## 2026-12-28 · P0-02B 账号生命周期

`7b6ad7e` 对应 035–045，另补齐 F03-005、F03-011，队列剩 903 项。执行 `PYTHONPATH=backend:tests .venv/bin/python -B scripts/test_rust_lifecycle.py "$RC" --dist "$DIST"`，重跑 01B 的认证专项。主线 `test_account_tickets` 和 `test_web_accounts` 合计 38 项通过。

- 两端在手工与随机策略下测过 13 个 v2 操作。Chromium 验证取消管理员创建及离职确认名不符不会产生写请求。生成密码仅在创建响应可见。
- 升降级、停用、启用、强制重设与关闭账号均核对权限和可用管理员。撤权后原设备无法继续使用。离职事务故障时连接及授权仍在，成功关闭后仅目标用户断开，另一账号保持连接，未中断原生任务。
- 29 项 Rust 单测、格式、Clippy、schema、前端身份检查通过。双端比较仍有 H016、H114，退出 2。浏览器取消专项使用无目标账号，SSH 多所有者专项独立运行。下一批对照邀请和找回设置。

<a id="p0-02a"></a>
## 2026-12-28 · P0-02A 配置和 HTTP 防护

`05b3a5f` 对应 023–034，十项已实现，F01-049 和 F01-054 保留部分实现。队列剩 916 项。另回填 01A 的 Host 拒绝状态。运行 `PYTHONPATH=backend:tests .venv/bin/python -B scripts/test_rust_http.py "$RC" --dist "$DIST"` 和启动、审计专项。

- 交叉核对命令行、配置文件和环境目录。拒绝链接、冲突、旧模式和敏感配置。私有文件分阶段独占写入、同步和无覆盖发布。Linux 覆盖中断、权限和对象替换。
- 双端验证 HSTS 以外的响应保护头、401/403/405/413/422/503 及请求标识。Rust 另外验证 HSTS 默认关闭、上限、配置覆盖，以及 Host 400。用声明长度验证大消息和项目文件的拒绝路径，未上传真实文件。注入缺表故障，错误不回显 SQL，未创建账号。早期完整性冲突探针在 Python 命中重名 409，改以数据库执行故障验证 503。
- 28 项 Rust 单测通过。主线 39 项 Python 测试换短临时目录重跑，30 项通过、9 项跳过。格式、Clippy、schema 和前端三项身份检查通过，配对运行仍为 H016 与 H114，退出 2。
- Windows x64 GNU 目标集成源码断网完成全目标检查、Clippy、测试程序编译和服务构建，PE x64 已核对，未在 Windows 运行。Apple Silicon 平台模块及单测类型检查通过，完整工程原生依赖编译受限。下一批 P0-02B 处理账号生命周期。

## 2026-12-28 · P0-01 Linux x64 独立复验

在独立克隆检出 `a7aa66d`，通过 `bash scripts/container-build-rust.sh build` 断网重建，使用原版前端和锁定工具链。Rust 0.0.4、schema 25，可执行文件 SHA-256 为 `0eb81cfe3561234f973bc78c76231a47c8a4822fe6e7ceccc6a9c2eb2daac193`，校验通过。使用该程序重新运行 01A 至 01D 下方四组专项，全部通过。双端配对 `rust_diff.py` 退出 2，四处已知差异为 H016 和 H114 匿名、单目标、双目标，未出现额外失败。

- `bash scripts/test-rust-native.sh "$RC"` 断网双客户端专项通过，校验 18 个 v2 操作，原生程序 0.180.0。
- 原版 `scripts/test-rust-server.py "$RC" --browser --native --proxies` 首次因夹具 Unix Socket 路径过长失败，改用短路径私有临时目录重跑，停在 H021 缺设备头的历史 401 断言。Python 与 Rust 同为 422，详见 01B。未执行该脚本的剩余场景。
- 仅针对 01A 的 `760625d` 完成 Windows GNU 目标全项目静态类型检查和 Windows 平台模块独立链接。原生实机验证仍缺证。

<a id="p0-01d"></a>
## 2026-12-28 · P0-01D 工作区归属和审计

`a7aa66d` 对应 020–022，三项已实现。执行 `PYTHONPATH=backend:tests .venv/bin/python -B scripts/test_rust_audit.py "$RC"`，并运行主线 `test_audit_export` 和 `test_web_accounts.WebTests.test_isolation_and_v2_boundary`。

- 工作区名称从本人的工作区读取。伪造请求头、额外的他人成员关系不能替换工作区；本人关系撤销、设备头不匹配或重复均拒绝访问。
- 服务启动提交审计保留策略并裁剪，检查模式不写库。在线、离线只读导出与 Python 的 `export_page` 逐字段相等，主库字节和修改时间不变。权限过宽、标记缺失、符号链接、数据库缺失均拒绝。详见[本机审计](../rust-rc-server.md#本机审计)。
- 23 项 Rust、4 项 Python 用例、格式、Clippy、schema 与三项前端身份检查通过。配对运行仍有 H016、H114 的四个差异，退出 2。

P0-01 已逐条登记 22 项。16 项达到实现要求，6 项保留部分实现，942 项队列剩 926 项。实现数量与验收覆盖分开，票据查询仍为合成数据，Windows 和 macOS 实机缺证。下一批 P0-02A 核对路径、环境覆盖、原子发布和 HTTP 防护。

<a id="p0-01c"></a>
## 2026-12-28 · P0-01C 账号与邀请基础

`22bb1fe` 对应 012–019。用户名单和两类票据查询已实现，其余五项保留部分状态，队列剩 929 项。执行 `PYTHONPATH=backend:tests .venv/bin/python -B scripts/test_rust_accounts.py --binary "$RC" --dist "$DIST"`。两端各启动三次，按原版模型校验 12 个操作，其中票据签发和撤销成功只在 Python 侧发生。

- 管理员创建账号后，普通用户工作区为空且须先改密，越权与旧设备不能读取资料。两名管理员并发停用自己只允许一个成功，最后仍有一个已完成改密的管理员。审计写入失败回滚，正常停用关闭合成 SSH 通道。
- 停服后填入合成数据，验证两种票据按签发人、类型和过期时间过滤。用户数和票据数各达 1000 后拒绝新增。两端均拒绝非法期限，合法期限 Rust 仍不签发。真实签发、竞争消费及晚到凭据显示保留给后续批次。
- 23 项 Rust 单测、6 项 Python 基准、Clippy、格式、schema、前端三项身份检查均通过。配对运行退出 2，差异仍为 H016 与 H114。下一批整合工作区及审计。

<a id="p0-01b"></a>
## 2026-12-28 · P0-01B 个人认证与审计

`ff43a8d` 对应 006–011，六项已实现，队列尚余 932 项。执行 `PYTHONPATH=backend:tests .venv/bin/python -B scripts/test_rust_auth.py "$RC" --dist "$DIST"`。在双方各自的全新临时目录跑四组测试，数据库完整性与外键正常。

- 错误口令、长度、初始限制、旧设备拒绝。确认仅改变本设备签发时间。超过五分钟后四次并发读取只更新一次。重复退出不覆盖 Cookie，不影响另一设备。
- 审计写入故障时事务回滚。改密提交后模拟浏览器版本冲突，签发返回 409，保留原设备成功审计和新密码，旧设备都失效。基线的多余登录审计已消失，差异工具将其再次出现视为失败。
- 同账号四设备和另一账号分别验证 600/1800 滚动窗口、HTTP 429、工作台 WSS 1013、其他用户可用。逐次替换伪造代理头仍在同一来源的第 21 次登录被拒。设备与账号限额共用临界区。
- 22 项 Rust、13 项工具、9 项主线 Python 测试、Clippy、格式、schema 与三项前端身份检查均通过。配对运行只余 H016 和 H114 四处已知偏差，退出 2。主线对 H021 缺设备头返回 422，保留原试用脚本的历史 401 预期。下一批处理账号管理与邀请。

<a id="p0-01a"></a>
## 2026-12-28 · P0-01A 启动边界

`760625d` 追加 001–005 五条进度，四项达到 Linux 实现要求，F01-010 保留平台缺证。队列尚余 938 项。后续批次沿用 P0-00 的隔离副本、原版资源和双后端命令。`RC` 指向所测 Rust 二进制，`DIST` 指向本轮独立构建的原版工作台。小批次先用断网开发构建，阶段放行另验已提交源码的独立构建。回退时在独立克隆检出上一批提交并重新生成夹具，不复用旧库。

```bash
PYTHONPATH=backend:tests .venv/bin/python -B scripts/test_rust_startup.py "$RC"
PYTHONPATH=backend:tests .venv/bin/python -B -m unittest test_portable test_config_file test_lan test_windows_platform
```

- Linux x64 的配置优先级、私有文件、合成 LAN 证书对和 IP SAN、外部 HTTPS 来源、重复来源与伪造代理头均按预期。只读断网容器中以 UID 0 运行拒绝启动。主线 Python 用例通过 25 项，跳过 9 项。
- `ss` 实读积压 128。127 个 HTTPS 加一个 WSS 后再建立 TLS 被拒，关闭单个连接后可恢复。128 KiB 未结束的分片仍能处理控制帧，超限关闭。工作台按主线另限 2048 字符。带未读完请求的 SIGINT 至退出 5.03 秒。
- Rust 格式、Clippy、20 项单测、schema、前端身份清单、协调器和固定性能夹具通过。双后端仍命中 P0-00 的五个已知差异，退出 2。主线禁止 LAN 自动生成证书，原试用 `rust_cli.lan_check` 的预期与此冲突，保留原脚本。尚未验证真实多网卡与 Windows、macOS 原生运行。下一批核对设备、用户与审计。

## 2026-12-28 · P0-00 隔离基线

准备批次完成，未核销产品功能。基准为主线产品 `ee625a36`、清单 `96bfb982` 和后端 `e568f091`。下方迁入时的数量与证据保留，当前待补数量由[检查工具](../../scripts/rust_inventory.py)按各行最新状态统计。下一批从 P0-01A（001–005）开始。

### 复现与判定

使用含上述提交的完整 Git 历史、Python 3.13 开发环境、Node.js 22 和 Playwright Chromium。在独立副本按[试用指南](../rust-rc-server.md#开发与构建)先构建工作台与 Rust，确保两端配对同一份 `frontend/dist`。仅传本次构建的本地程序和资源目录，不接受远程服务地址。

```bash
.venv/bin/python -B scripts/rust_inventory.py
.venv/bin/python -B scripts/rust_inventory.py --p0
.venv/bin/python -B scripts/rust_inventory.py --tasks
PYTHONPATH=backend:scripts .venv/bin/python -B -m unittest scripts.test_rust_inventory scripts.test_rust_diff
PYTHONPATH=backend:tests .venv/bin/python -B scripts/rust_diff.py rust/target/release/codex-rc --dist frontend/dist
```

- 前三个命令分别输出汇总、154 行 P0 场景、942 行迁移任务。场景含主线条件、流程、失败保护和验收预期，执行结论另记。校验 1,442 个编号、1,497 条前置和 137 条联验引用。F01-052、F02-009、F23-022 缺常规测试定位。
- [差异运行器](../../scripts/rust_diff.py)隔离两套 HOME、CODEX_HOME、证书、状态库、浏览器和各自两个合成 SSH 目标。对每端分别启动、首次改密、重启和回读。退出码 0 表示本次对照场景通过，2 表示仍命中列明的差距，1 表示出现其他失败或执行异常。按 JSON 的 `failures`、`errors`、`knownGaps` 分开查阅。成功范围不包含全部功能。

### Linux x64 实测

在临时克隆复用锁定依赖缓存，断网构建 Rust 1.101.0、原版工作台 0.0.5 与 Rust 0.0.4。Rust 可执行文件 SHA-256 为 `98ceb2608e0665ae3bb87c7555f2779cbe2b4dc20331ae51deda6665fd07b9c6`，两端实际首页均为 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79`。未使用工作树中旧的静态构建。

| 路径 | Python | Rust |
| --- | --- | --- |
| 114 个 HTTP 操作匿名探测 | 合法 H114 返回 401。55 个其他空输入先触发模型或参数校验，422 仅证明拒绝 | H114 返回 405，其他符合原版冒烟的入口期望 |
| 首次改密、旧设备与工作台 | 旧设备 401，收到快照与心跳回复 | 同左 |
| H016 通过原版工作台改主题，提交全部 16 个字段 | 200，修订 0→1，重启后为 1 | 422，界面提示未保存，重启后仍为 0 |
| H114 合法单目标、跨目标请求 | 均 200，修订分别增加 1 和 1+1 | 均 405，修订无变化 |
| 两次登录与一次改密，重启前的 login 审计数 | 2 | 3，改密重新签发多记一次，跟进 F02-041 |

完整对照退出 2，未出现额外失败。两端 SQLite 完整性和外键检查通过，合成目标只出现初始化、账号及目录读取，原生写入、交互回答和操作登记均为零。初次浏览器探针误拦截回环地址，修正后重跑全部场景。早期 H114 空请求在 Python 返回 422，改用通过输入模型的匿名请求后确认 401。

格式、Clippy、18 项 Rust 单测、空库 schema 25 比对、12 项检查工具单测以及原版身份调用预算、协调器、Chromium 固定夹具通过。原版 `test-rust-server.py --browser --native --proxies` 在匿名 H114 失败，后续用例未执行。独立 `scripts/test-rust-native.sh` 使用断网容器与 Codex CLI 0.180.0，双客户端同线程、提问重放、解决同步、重连审批取消、WSS 正文、历史手动恢复通过。Windows、macOS 原生实机和长稳未验。

**940 项原有任务，另有 2 项分支补充。** [先看新增的左滑和按钮偏好](#new-tasks)，再查[原任务顺序](#queue)。

[逐项进度](backend.jsonl) · [按域定位](#domains) · [按编号筛选](#query) · [组合验证](#paired) · [维护步骤](#upkeep) · [历史复验](#history)

`feature/rust-rc-backend` 按 F 号维护 Rust 实现、源码、差距、技术评审、依赖与专项验证。产品定义和验收要求统一从[主线清单](../product-inventory/README.md)读取。本页和进度文件保留迁入时的证据，后续进展按编号追加到 `updates`。

| 版本 | 核对对象 |
| --- | --- |
| 产品实现 | `ee625a36f66970bac240df47b4d9909e194d5e2a` |
| 清单提交 | `96bfb9827022a14cb3f346e90b5b1b418ddf2cd9` |
| 本分支核对版本 | `afe94fd98328178391e20cd119140586253b0c93` |
| 原始盘点提交 | `76d85e7015d7fe3f1f1fc74097223794e509abca` |

2026-12-27 首次迁移。前一次产品核对是 `014c2f5e`，对应清单 `1c5abab0`。`259a3a1e` 修正实例锁观测，`ee625a36` 调整阶段排序和聊天偏好。`b9857121` 同步产品清单，`0851b444` 更新部署交接，`96bfb982` 校正验收汇总。后三笔只涉及文档。

每个编号一行，共 **1,442 行**。`definition` 相对本目录指向定义，`inventoryCommit` 固定导入版本。`changes` 和 `issues` 分别查[定义变更](../product-inventory/changes/definitions.jsonl)与[已知问题](../product-inventory/gaps/observed.jsonl)。[基线表](../product-inventory/baseline.json)列出各批源码和验证记录对应的版本。

`acceptance` 仅保存主线[逐项验收](../product-inventory/acceptance/feature.jsonl)的快照。先看 `scope` 和 `revision`。带 `delta` 的条目按[本次增量](../product-inventory/changes/verification.jsonl)核对，`previous` 保存旧结论。其余证据按[原始运行批次](../product-inventory/evidence/runtime/runs.jsonl)复查。分支验收另记。

<a id="new-tasks"></a>

## 两项新增偏好如何排期

以下保留初次复核，当前实现和浏览器验收见 [P5-08](#p5-08)。

[主线 Rust 快照](../product-inventory/gaps/rust-snapshot.jsonl)保留两项“待核对”。本次联验确认两项均**部分实现**。共享工作台已有控件，Rust 缺少字段解析、持久化与修订同步。`implementation` 保留历史值，当前结论在 `updates` 末项。原有 940 个任务保留序号，分支补充两项，按功能编号统计共 **942 项待补齐**，其中部分实现 376 项、占位实现 223 项、未实现 343 项。

建议把两项安排在 P5 第 8 轮，与 [F21-136](../product-inventory/features/F21.md#f21-136) 一起联验。先处理 [F21-006](../product-inventory/features/F21.md#f21-006) 的冲突保护、[F21-138](../product-inventory/features/F21.md#f21-138) 的独立存储和 [F21-106](../product-inventory/features/F21.md#f21-106) 的整笔提交。两项可以并行，完成后合并核对 [F14-014](../product-inventory/features/F14.md#f14-014)、[F21-091](../product-inventory/features/F21.md#f21-091)、[F21-139](../product-inventory/features/F21.md#f21-139) 的同主体通知。具体决策和后续证据写入对应行。

<a id="f21-140"></a>

### [F21-140](../product-inventory/features/F21.md#f21-140) 手机会话左滑目标

- 复查 `rust/src/preferences.rs` 的设置解析、读回和写入，及 `rust/src/store.rs` 的个人库。字段、默认值与省略规则见[聊天偏好契约](../product-inventory/contracts/chat-controls.jsonl)。
- 先验证旧数据、变更为菜单、并发冲突与重登读回，再与 [F22-035](../product-inventory/features/F22.md#f22-035) 联验。覆盖 [W07-428](../product-inventory/interactions/W07-05.md#w07-428)、[W07-429](../product-inventory/interactions/W07-05.md#w07-429) 及 [W24-789](../product-inventory/interactions/W24-08.md#w24-789)。

<a id="f21-141"></a>

### [F21-141](../product-inventory/features/F21.md#f21-141) 聊天快捷控件显隐

- 区分旧客户端省略、明确空数组、单项选择和恢复默认。与 [F20-001](../product-inventory/features/F20.md#f20-001) 核对终端能力关闭时的隐藏和已有偏好保留。控件显示不授予操作权限。
- 复验 [W24-790](../product-inventory/interactions/W24-08.md#w24-790) 至 [W24-794](../product-inventory/interactions/W24-08.md#w24-794)。两项都要验证另一个设备按新修订回读、其他用户隔离、异常不产生部分写入。

<a id="scope-review"></a>

## 本次复核范围

[主线增量](../product-inventory/reports/verification.md#preferences-delta)的 15 个 F 均已对照现有实现，连同排序、外观保存等联验对象共 28 项留有分支记录。`updates[].evidence.method` 区分实测、合成阶段、前置受阻和静态检查。[F24-035](../product-inventory/features/F24.md#f24-035) 的修复证据对应 `259a3a1e`，原 Rust 快照仍缺独立部署监测入口。浏览器复用范围和新偏好能否成功写入分别判断。

<a id="queue"></a>

## 原始判定和 940 项任务

`implementation` 取自[同步时的 Rust 判定](../product-inventory/gaps/rust-snapshot.jsonl)。其 `commit` 指后端版本，Rust 树与 `f4d78516` 相同。`locations` 列出实现或查缺位置，`difference` 说明能力边界，`origin` 记录判定来源。仅有源码指针不能确认路径已打通。已实现只覆盖原审计范围，前端直接复用只覆盖浏览器负责的部分。

| 判定 | 原始 | 增加 | 主线快照 | 入队 |
| --- | --- | --- | --- | --- |
| 已实现 | 111 | 0 | 111 | 否 |
| 部分实现 | 371 | 3 | 374 | 是 |
| 占位实现 | 223 | 0 | 223 | 是 |
| 未实现 | 341 | 2 | 343 | 是 |
| 前端直接复用 | 360 | 11 | 371 | 否 |
| 不适用 | 18 | 0 | 18 | 否 |
| 待核对 | 0 | 2 | 2 | 否 |

[开发队列](../product-inventory/exports/development.csv)保留 [935 项原始差距](../product-inventory/gaps/original-935.jsonl)。新增 5 项中，[F18-112](../product-inventory/features/F18.md#f18-112)、[F18-113](../product-inventory/features/F18.md#f18-113)、[F21-136](../product-inventory/features/F21.md#f21-136) 部分实现，[F21-138](../product-inventory/features/F21.md#f21-138)、[F21-139](../product-inventory/features/F21.md#f21-139) 未实现。合计 **940 项**。其余编号的 `queue` 为 `null`，仍须按功能范围判断是否需要联验。

| 优先组 | 前置组 | 项数 | 全局顺序 | 组内轮数 |
| --- | --- | --- | --- | --- |
| [P0 启动、身份与写入安全](../product-inventory/gaps/P0.md) | 起点 | 154 | 1–154 | 8 |
| [P1 连接与原生账号](../product-inventory/gaps/P1.md) | P0 | 136 | 155–290 | 11 |
| [P2 发现、阅读与实时订阅](../product-inventory/gaps/P2.md) | P1 | 110 | 291–400 | 10 |
| [P3 会话操作与人工响应](../product-inventory/gaps/P3.md) | P2 | 123 | 401–523 | 6 |
| [P4 计划、账户与内容展示](../product-inventory/gaps/P4.md) | P3 | 147 | 524–670 | 10 |
| [P5 个人协同、移动端与终端](../product-inventory/gaps/P5.md) | P2,P3 | 148 | 671–818 | 12 |
| [P6 安装、恢复与发布验收](../product-inventory/gaps/P6.md) | P4,P5 | 122 | 819–940 | 10 |

从 [P0 第一轮](../product-inventory/gaps/P0.md#wave-1) 选题。`priority` 为优先组，`queue.origin` 区分原始与新增。`order` 和 `wave` 给出建议顺序与组内轮次，`depends` 列出前置功能，`joint` 列出联验对象。`queue.task` 到达[具体任务](../product-inventory/gaps/tasks.jsonl)对应的阅读页。`technicalReview` 保留原 [1,424 项建议](../product-inventory/gaps/recommendations.jsonl)的动作、关系、[外部证据编号](../product-inventory/gaps/reference-evidence.jsonl)和关联[专题](../product-inventory/gaps/focus.jsonl)。新增编号没有旧评审，选型参考[八个项目的技术评审](../product-inventory/reports/references.md)。

## 历史、主线和 Rust 证据

- `history` 保留[原始实现](../product-inventory/gaps/initial-rust.jsonl)及[旧测试判定](../product-inventory/evidence/initial-verdicts.jsonl)。`priorRust` 有 25 项用例通过、119 项仅套件通过、13 项仅间接关联、1,267 项无直接测试。`priorMain` 和 `priorOverall` 分别指原主线和当时的汇总结论。`special` 留下专项要求，`pending` 对应[旧待验证记录](../product-inventory/gaps/historical-checks.jsonl)中的类别。新增 18 个 F 的 `history` 为空。
- 主线 `acceptance` 有 1,332 项部分验证、101 项仅静态核对、9 项环境受限。其中 32 个 F 的 `rust` 引用[具体 Rust 用例](../product-inventory/evidence/runtime/rust.jsonl)，通过范围限于所测路径。
- `rustEvidence` 单列 Rust 观察。67 项关联运行批次，其中 48 项有 `limitedToEntry`，所列操作在入口即被阻断。与主线复测分开查阅。无记录的项不能推断为通过。
- [OBS-01](../product-inventory/reports/gaps.md#obs-01) 关联 [F21-031](../product-inventory/features/F21.md#f21-031) 等功能。排序 [H114](../product-inventory/reports/protocols.md#h114) 返回 405，回读还原，未写入。复验需区分单目标和跨目标。

<a id="paired"></a>

## 2026-12-27 组合验证

Linux x86_64 隔离容器使用 Rust 1.101.0，断网构建当前工作台与 Rust 试用版。Rust 实现核对版本 `afe94fd98328178391e20cd119140586253b0c93`。构建输入取自 `76d85e70` 的 Rust 和 `ee625a36` 的共享产品，两部分分别与分支核对版本逐对象一致。格式、Clippy 和 18 项 Rust 单测通过。浏览器使用 Chromium、临时账号、本机回环 HTTPS 和合成数据，涉及目标时使用隔离 SSH 夹具。未操作生产服务、真实会话或实机手机。

<a id="session-order"></a>

### 会话列表排序

[H114](../product-inventory/reports/protocols.md#h114) 涉及的两行分别置于单目标与跨目标。每组执行键盘上移、下移以及两种视口的鼠标拖动。八次请求均返回 **405**。客户端按涉及目标回读一次，顺序恢复，服务记录不变。窄屏拖动使用鼠标事件，触屏手势另验。基础用例见[排序探针](../../scripts/feature-inventory/probe_order.py)，补测另换上移键和宽屏拖动。

<a id="preferences"></a>

### 左滑、快捷按钮和设置写入

[H015 回读](../product-inventory/reports/protocols.md#h015)、[H016 保存](../product-inventory/reports/protocols.md#h016)与 [E08 通知](../product-inventory/reports/protocols.md#e08)按以下顺序联验。

1. 在全新账号上逐一修改设置。选择左滑打开菜单、分别隐藏工作计划按钮和 Plan 模式开关，以及主题等共 12 次页面写入，全部返回 **422**，重新打开设置时修订仍为 0。试用版未启用交互终端，终端相关开关和两项粘贴控件没有执行界面验收。
2. 以浏览器提交的设置为基础，对 `sessionMenuActions`、`sessionMenuOrder`、`planStageOrder`、`chatSwipeLeft` 和 `chatButtons` 五个字段逐一组合。31 种非空组合都返回 422。另测空按钮列表、只保留 Plan 模式、左滑打开菜单、未完成优先、正序，各以仅带该新字段及完整设置提交一次。10 次请求都符合主线输入模型，均被 Rust 拒绝。两个设备读回设置为空、修订为 0。
3. 同时省略五个字段才写入成功，返回 200，修订升至 1。随后用旧修订提交完整设置返回 422，提交旧格式返回 409。用修订 1 同时提交菜单及空列表仍为 422。两端读回一致。省略字段只用于诊断。新偏好无法预先保存，旧客户端保留非默认值的情形仍待复核。
4. 第二个设备的工作台 WSS 心跳正常。拒绝路径和旧格式写入后两秒的观察窗口内均未见 `mutes.changed`。当前 Rust 设置结构拒绝未知字段，成功写入新偏好后的跨设备通知无法验证。不能从失败请求推断成功路径的通知行为。

<a id="stages"></a>

### 工作计划阶段排序

打开已接入的合成会话，Rust 返回的 `plan` 和 `lastPlan` 均为空，选择器没有出现。第二次仅向计划详情补入合成的上次阶段，设置接口仍直连同一个 Rust 服务。选择正序和未完成优先后，各发一次 PUT、收到 422、回读一次并恢复倒序，界面显示失败提示。没有额外恢复会话、启动或追加任务。

[旧验证记录](../product-inventory/reports/gaps.md#obs-02)对应旧工作台的三个字段。此次按[当前控件](../product-inventory/contracts/chat-controls.jsonl)与[阶段排序](../product-inventory/contracts/plan-order.jsonl)调整隔离用例。第一次排序夹具的临时套接字路径过长，缩短后重跑。阶段用例将初次连接自动接入的会话单独计数，修正异步等待后完整重跑。上述结果只取完整批次。

<a id="domains"></a>

## 按域定位

表中行号从 1 开始，指首次迁移的 [backend.jsonl](backend.jsonl)。域名跳到主线分册。跨版本定位请使用编号。这里列主线快照的状态，最新分支判定包含上文两项补充。

| 业务域 | 行号 | 已实现 | 部分 | 占位 | 未实现 | 前端复用 | 不适用 | 待核对 | 入队 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [F01 服务启动与配置](../product-inventory/features/F01.md#f01-001) | 1–55 | 11 | 30 | 0 | 11 | 2 | 1 | 0 | 41 |
| [F02 Web 身份认证](../product-inventory/features/F02.md#f02-001) | 56–96 | 11 | 12 | 1 | 2 | 14 | 1 | 0 | 15 |
| [F03 账号管理](../product-inventory/features/F03.md#f03-001) | 97–146 | 2 | 9 | 28 | 4 | 7 | 0 | 0 | 41 |
| [F04 工作区与授权](../product-inventory/features/F04.md#f04-001) | 147–161 | 3 | 9 | 2 | 0 | 1 | 0 | 0 | 11 |
| [F05 SSH 环境管理](../product-inventory/features/F05.md#f05-001) | 162–227 | 2 | 36 | 5 | 8 | 14 | 1 | 0 | 49 |
| [F06 SSH 凭据管理](../product-inventory/features/F06.md#f06-001) | 228–252 | 0 | 14 | 7 | 1 | 3 | 0 | 0 | 22 |
| [F07 SSH 连接生命周期](../product-inventory/features/F07.md#f07-001) | 253–297 | 4 | 33 | 0 | 1 | 7 | 0 | 0 | 34 |
| [F08 Codex 后台接入](../product-inventory/features/F08.md#f08-001) | 298–340 | 12 | 22 | 0 | 9 | 0 | 0 | 0 | 31 |
| [F09 会话发现与目录](../product-inventory/features/F09.md#f09-001) | 341–425 | 4 | 24 | 3 | 12 | 42 | 0 | 0 | 39 |
| [F10 会话生命周期](../product-inventory/features/F10.md#f10-001) | 426–466 | 4 | 3 | 20 | 4 | 10 | 0 | 0 | 27 |
| [F11 目录与文件管理](../product-inventory/features/F11.md#f11-001) | 467–505 | 7 | 9 | 11 | 2 | 10 | 0 | 0 | 22 |
| [F12 消息发送](../product-inventory/features/F12.md#f12-001) | 506–538 | 6 | 10 | 4 | 2 | 11 | 0 | 0 | 16 |
| [F13 附件与图片](../product-inventory/features/F13.md#f13-001) | 539–567 | 0 | 2 | 12 | 0 | 15 | 0 | 0 | 14 |
| [F14 实时监控](../product-inventory/features/F14.md#f14-001) | 568–600 | 6 | 15 | 1 | 9 | 2 | 0 | 0 | 25 |
| [F15 人工交互](../product-inventory/features/F15.md#f15-001) | 601–671 | 9 | 19 | 4 | 21 | 18 | 0 | 0 | 44 |
| [F16 历史与阅读](../product-inventory/features/F16.md#f16-001) | 672–744 | 0 | 30 | 9 | 7 | 27 | 0 | 0 | 46 |
| [F17 内容展示](../product-inventory/features/F17.md#f17-001) | 745–796 | 1 | 6 | 11 | 4 | 30 | 0 | 0 | 21 |
| [F18 计划与目标](../product-inventory/features/F18.md#f18-001) | 797–911 | 0 | 6 | 55 | 37 | 17 | 0 | 0 | 98 |
| [F19 模型与账户](../product-inventory/features/F19.md#f19-001) | 912–945 | 0 | 4 | 18 | 6 | 6 | 0 | 0 | 28 |
| [F20 SSH 交互终端](../product-inventory/features/F20.md#f20-001) | 946–1020 | 0 | 1 | 0 | 42 | 32 | 0 | 0 | 43 |
| [F21 个人设置与多端协同](../product-inventory/features/F21.md#f21-001) | 1021–1161 | 11 | 24 | 0 | 51 | 53 | 0 | 2 | 75 |
| [F22 通知与移动端](../product-inventory/features/F22.md#f22-001) | 1162–1220 | 1 | 7 | 13 | 10 | 28 | 0 | 0 | 30 |
| [F23 操作可靠性与安全](../product-inventory/features/F23.md#f23-001) | 1221–1281 | 5 | 29 | 1 | 16 | 10 | 0 | 0 | 46 |
| [F24 运维与发布](../product-inventory/features/F24.md#f24-001) | 1282–1442 | 12 | 20 | 18 | 84 | 12 | 15 | 0 | 122 |

<a id="query"></a>

## 按编号筛选

在本分支仓库根目录运行。用 F 号查看最新分支记录，再按首次迁移顺序筛出 P0 第一轮的任务，并列出分支新增任务。是否已关闭要结合最新记录判断。

```bash
python3 -B - <<'PY'
import json
from pathlib import Path

with Path("docs/progress/backend.jsonl").open(encoding="utf-8") as stream:
    data = {r["id"]: r for r in map(json.loads, stream)}

def current(row):
    return row["updates"][-1] if row["updates"] else row["implementation"]

print(current(data["F21-031"]))
tasks = [r for r in data.values() if r["queue"] and r["priority"] == "P0" and r["queue"]["wave"] == 1]
for r in sorted(tasks, key=lambda x: x["queue"]["order"]):
    print(r["id"], current(r)["status"], r["queue"]["depends"], r["queue"]["task"])
for r in data.values():
    if not r["queue"] and current(r).get("plan"):
        print(r["id"], current(r)["status"], current(r)["plan"]["task"])
PY
```

<a id="upkeep"></a>

## 继续维护

1. 从编号进入 `definition`，核对[验收范围和版本](../product-inventory/MAINTENANCE.md)。变更涉及占位、复用或不适用时重新查责任边界。主线行为变化先回主线登记，再按新清单提交核对受影响的编号。
2. 在对应行的 `updates` 数组末尾追加一次完整进度记录。填写 `date`、`inventoryCommit`、分支代码提交 `commit`、当前实现状态 `status`、源码或组件位置 `locations`、差距变化 `difference` 和未完成项 `remaining`。保留导入字段及以前记录。数组为空时以 `implementation` 为起点，之后读最后一条。
3. 每次更新在 `evidence` 中记录命令或用例、版本、环境、范围、实测结果和证据位置。无实测时注明未验证及原因。用 `plan` 记优先组、前置项、迁移轮次和联验变化。用 `decision` 记候选方案、采纳理由、限制及评审出处。测试写清 Rust 版本、配对前端、账号与平台条件、成功及拒绝路径、持久化和回滚结果。仅命中占位或拒绝路径时保留相应差距。
4. 同步下一版清单时按编号比较[定义增量](../product-inventory/changes/definitions.jsonl)及关联契约。新号单独加行，只填有来源的记录。保留旧号和旧版本的证据，在本页另记新增范围与迁移日期。复核每个编号只有一行，提交、源码、测试和定义均可查回。

<a id="history"></a>

## 历史清单复验

[原始后端清单](../feature-inventory/README.md)固定主线 `d2af81d9` 和 Rust `f4d78516`。[原编写规则](../feature-inventory/AUTHORING.md)仅用于历史复验。保留原目录、原始证据与脚本，停止在该目录新增产品定义。旧工具依赖固定路径和文件内容，产品或测试变化后，旧结果只适用于原版本。

[构建检查](../../scripts/feature-inventory/build.py)比对原始产物。[反查](../../scripts/feature-inventory/reverse_check.py)还核对检出目录中的产品，直接在同步后的目录使用会报告 `working product drift`。复验使用完整 Git 历史、Python 3.13 和 Node.js 22。下面的命令在新副本按锁文件安装 TypeScript、Vue 编译器等依赖，需要 npm 缓存或可用的包源。该检查不重跑产品测试。

```bash
set -eu
mkdir -p .local
audit=$(mktemp -d .local/rust-inventory.XXXXXXXX)
git clone --local --no-checkout . "$audit"
git -C "$audit" checkout --detach 76d85e7015d7fe3f1f1fc74097223794e509abca
(cd "$audit" && npm --prefix frontend ci --ignore-scripts --no-audit --no-fund)
(cd "$audit" && python3 -B scripts/feature-inventory/build.py --check)
(cd "$audit" && python3 -B scripts/feature-inventory/reverse_check.py)
```

本次在全新副本中安装锁定依赖后，50 项产物逐字节一致，127,542 个静态单元均已分类，独立反查核对了 44,714 个源码位置。
