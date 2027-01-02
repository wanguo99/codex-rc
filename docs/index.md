# 文档索引

[返回项目首页](../README.md)

本索引将对外使用说明与开发、发布历史分开。若历史记录与当前实现有差异，以实际源码、配置模板及最新验收记录为准。

## 安装与使用

- [快速开始与部署指南](getting-started.md)：Linux 单文件发行候选、源码开发、systemd、HTTPS、Linux / Windows 接入、日常使用。
- [FRP 与 Tailscale 远程访问指南](remote-access-guide.md)：官方下载安装、HTTPS、配置示例与连接验证。
- [前后端并行开发交接](rust-parallel-handoff.md)保留分支开发阶段的分工和接口核对记录。
- [前端重构进度](progress/frontend.md)按[统一清单](product-inventory/README.md)的 W 号查组件进度、业务归属与专项验证。
- [历史基线 · 主线 Web 功能清单](web-feature-inventory/README.md)仅供复验，收录主线 `6b5d8622` 的 24 个功能域、7,118 条记录。可按[版本变化](web-feature-inventory/changes.md)、[会话菜单](web-feature-inventory/menu.md)、[接口](web-feature-inventory/api-mapping.md)或[验证证据](web-feature-inventory/verification.md)查阅。
- [历史增量 · 工作计划改动补充清单](web-feature-inventory/post-6b5d8622.md)单列截至 `4f89a7cf` 的计划操作、目标确认、阶段排序与卸载等待。
- [Rust 后端进度](progress/backend.md)按[统一清单](product-inventory/README.md)的 F 号查实现差距、迁移顺序、技术评审与专项验证。
  隔离验收报告分为 [P0 账号与操作](progress/backend-p0.md)、[P1 SSH 连接与恢复](progress/backend-p1.md)、[P2 会话、阅读与实时订阅](progress/backend-p2.md)、[P3 会话操作与人工响应](progress/backend-p3.md)和 [P4 计划、目标与账号](progress/backend-p4.md)。
- [Rust 后端开发交接](progress/backend-handoff.md)列出当前产品、后续联验与历史交接点。[023 后端复核](progress/backend-023.md)记录模型分页、额度、导入恢复及浏览器实测结果。[023 后端固定候选](progress/backend-023-final.md)列出更新轮询、重启恢复、已读复验和 C/D 交接条件。
- [Rust 命令行服务试用指南](rust-rc-server.md)介绍三平台构建、独立状态目录、本机 SSH、Mac 多账号和隔离验证。
- [历史基线 · 主线全功能盘点与 Rust 对照](feature-inventory/README.md)仅供复验，包含[离线网页](feature-inventory/index.html)、[功能表](feature-inventory/features.csv)、[差距与依赖顺序](feature-inventory/gaps.md)、[代码核销](feature-inventory/coverage.md)和[验证边界](feature-inventory/crosscheck.md)。
- [历史增量 · 主线 7fa96714 至 d2af81d9 的功能变化](feature-inventory/updates/d2af81d9.md)覆盖手机全屏菜单、跨账号排序、离线升级、Linux 0.0.5 发布和前版首页核验，附[逐文件审查](feature-inventory/updates/d2af81d9-files.csv)、[逐功能变化](feature-inventory/updates/d2af81d9-features.csv)与 [Rust 接口验证结果](feature-inventory/crosscheck.md#会话排序与原版接口回归)。
- [历史增量 · 主线 427337c0 至 7fa96714 的功能变化](feature-inventory/updates/7fa96714.md)按提交说明移动终端、菜单同步、目标重拟与外观保存兼容性，附[逐文件审查](feature-inventory/updates/7fa96714-files.csv)和[逐功能变化](feature-inventory/updates/7fa96714-features.csv)。
- [历史评审 · Codex Gateway 等八个项目的逐项方案对照](feature-inventory/comparison/README.md)按相同功能编号分析现有取舍，附[建议表](feature-inventory/comparison/recommendations.csv)、[源码证据](feature-inventory/comparison/evidence.csv)和建议验证的场景。
- [Windows 目标接入](getting-started.md#windows-原生目标)说明如何从 Linux 服务接入 Windows 上的 Codex。
- [用户功能手册](user-guide.md)：工作台、交互、会话与账号完整操作行为。
- [部署与运维参考](deployment-reference.md)：配置字段、可信主机、备份和恢复。
- [统一发布入口](shared-release.md)：多账号签名发布、GitHub 更新配置、完整更新与回退。
- [Web 用户与环境设计](central-account-environments.md)、[本机 SSH 接入与直连退役](central-local-target.md)。
- [运维手册](central-m7-operations.md)、[运行诊断](operational-monitoring.md)。
- [项目反馈与旧工单说明](support-tickets.md)。
- [测试体系与分域执行](testing.md)：独立夹具、浏览器场景、后端分域和回归命令。

## 架构与接口

- [017 后续整改与决策记录](issues/017-decisions.md)汇总产品规则、分支分工、复验顺序和收录条件。可按编号查阅[60 项未销号问题](issues/017-open-items.md)。
- [联调工作计划与全量验收方案](progress/frontend-fe13-integration.md)列出四个源码目录的来源、新旧前后端的四组组合、问题复验和收录条件。见[联调 01～10 执行进度](progress/integration.md)。
- [新版前端 017 复核](progress/frontend-017.md)记录新规则与复验范围。
- [FE13 前端交付与联调条件](progress/frontend-fe13-delivery.md)列出固定候选、四组结论、目录错投等阻塞项和收录条件。可[按编号查证](progress/frontend-fe13-evidence/README.md)或查看[未关闭问题及复验条件](progress/frontend-fe13-open.tsv)。
- [FE13 前端开发计划](progress/frontend-fe13.md)列出新旧目录隔离、构建参数和功能验收的 16 个阶段。[前端原始交接稿](https://github.com/wanguo99/codex-rc/blob/90e3a952/docs/progress/frontend-fe13-integration.md)保留当时的四组合验收要求。[FE13 迁移记录](progress/frontend-fe13-baseline.md)和[双前端构建记录](progress/frontend-fe13-build16.md)供历史复验。
- [FE13 联调反馈与前端复验](progress/frontend-fe13-feedback.md)按联调问题号记录责任、版本、原始失败与复验命令，包含首条消息刷新、工程文件目的地和验收边界。
- [前端工作台架构与代码入口](progress/frontend-architecture.md)说明启动装配、会话选择、失效清理及 v2 适配器迁移。复测命令见[前端测试](testing.md#前端)。
- [联调 019 至 023 主线修复与固定候选](progress/main-023.md)记录 Python 和原版工作台的修复、回归结果、单文件摘要及待复验范围。

- [联调 017 主线整改与历次交接](progress/integration-fixes.md)汇总主线修复、公共契约、分支依赖和复验条件。
- [024、025 独立验收与后续分工](issues/024-handoff.md)区分同一 Python 的 [A/B 准入意见](acceptance/024/assessment.md)与 [Rust BASE-12 的 C/D 结果](acceptance/025/README.md)，另见[逐项核对](issues/024-review.tsv)及[继承节点](progress/integration-024.tsv)。
- [017～023 独立复核](issues/023-handoff.md)包含首败分查、工具缺陷、分组证据、收录建议和后续条件。
- [023 第一阶段独立交接](acceptance/023/assessment.md)汇总固定候选、问题证据、分步收录建议和待验范围。另见[最新专项](acceptance/023/README.md)及[逐项对照](comparison/023/README.md)。
- [018 独立评估](acceptance/018/README.md)分开记录新版 Web 与 Rust 的收录条件、[019](acceptance/019/README.md) 和 [020](acceptance/020/README.md) 增量核验、[逐组覆盖](comparison/018/README.md)及[问题复验](issues/018-review.md)。另见 [021 新版 Web 增量](acceptance/021/README.md)、[022 交接核验](acceptance/022/README.md)和 [INT-069 与 INT-070 追加决定](issues/019-decisions.md)。
- [独立联调验收](acceptance/001/A.md)从原版基准查阅九类场景、历史回放和按编号核对的证据。[问题分派与复验](issues/review.md)列出优先问题、各分支复验条件和[全部原报](issues/README.md)。
- [手机会话管理七阶段开发与验收](mobile-session-development.md)记录消息恢复、大历史窗口、跨设备终端、计划和目标的开发进度及验证范围。
- [手机远程会话管理需求确认](mobile-session-decisions.md)涵盖对话、持久终端、子智能体、任务目标、工作计划和连接诊断。

- [从讨论到开发的手机工作流](mobile-plan-goal-flow.md)介绍原生 Plan 模式、方案修订、Goal 启动、[按阶段跟踪进度](mobile-plan-goal-flow.md#按阶段跟踪进度)和[将计划工具设置应用到原会话](user-guide.md#应用到原会话)，附手机视口截图、Gateway 对照和隔离验证结果。

- [消息时间线与阅读体验开发设计](conversation-timeline-design.md)涵盖 Gateway 源码分析、已实现的发送回显、历史补读和切换缓存，以及后续恢复方案与分阶段验收。

- [浏览器共享登录与会话内 SSH 终端设计及开发计划](browser-login-and-ssh-terminal-plan.md)（设计稿）涵盖认证迁移、独立 SSH 浮窗、Windows 与手机适配、验收矩阵和回退。
- [Codex RC 工作台体验与多设备协同开发计划](multi-device-coordination-plan.md) 包含[交付顺序](multi-device-coordination-plan.md#delivery)、[首个 PR 的每轮执行记录实施卡](multi-device-coordination-plan.md#turn-activity)、多端一致性与[发布验收门槛](multi-device-coordination-plan.md#quality)。
- [架构与协议参考](architecture-overview.md)、[系统设计](design.md)、[多环境架构决策（历史）](central-m0-adr.md)。
- Linux 与 Windows 跨平台从 P0 原生单文件打包试验开始，涵盖单服务宿主适配、首启、在线备份、跨机接替和旧聊天页升级验收。[跨平台系统抽象方案](os-platform-abstraction-plan.md)
- [会话工作台设计](ui-workspace-design.md)、[共享前端重构方案](frontend-unification-plan.md)、[多环境工作台（历史）](central-m6-workspace.md)。
- [主题管理与移动浏览器配色适配方案](theme-browser-compatibility-plan.md)：深浅色、跟随系统、首次渲染、Safari 视口边缘取色、实施记录及真机验收。
- [持久认证上下文与工作台请求调度重构](session-authentication-refactor.md)记录 AUTH-P0 专项，涵盖一次登录、复用 SSH 长连接、请求范围与身份失效、A0–A5 及性能/安全验收。
- [AUTH-P0 A0 审计与性能基线](auth-p0-a0-audit.md)：现有调用预算、HTTP/WSS 安全门槛、固定合成夹具、实测数据及 A1 迁移条件。
- [AUTH-P0 A1 页面级身份协调器](auth-p0-a1-coordinator.md)：身份快照、设备及代次、合并读取、替换阻断和固定夹具对照。
- [AUTH-P0 A2 读取路径与身份恢复分离](auth-p0-a2-read-path.md)：健康普通读取零额外身份查询，恢复合并、作用域及性能对照。
- [AUTH-P0 A3 写路径与待交互](auth-p0-a3-write-path.md)：普通写入零额外身份查询、未就绪禁止发送、审批/幂等保护及性能对照。
- [AUTH-P0 A4 首屏及多目标调度](auth-p0-a4-startup.md)：统一启动壳、目标独立加载、慢设备隔离和性能对照。
- [AUTH-P0 A5 综合验收及活跃优先分页](auth-p0-a5-final.md)：最终身份入口、历史限量与滚动、回归、协议及发布验收边界。
- [SSH 传输](central-m2-transport.md)、[目标授权与基础数据](central-m3-foundation.md)。
- API 契约：[HTTP v2](api-v2.json)；事件契约：[v2](events-v2.json)。旧 v1 契约保留于 Git 历史。

## 开发与验收

- [四组合收录与联调验收](progress/integration-four-builds.md)记录 `main` 合并提交 `e0e7dad6` 和待验事项。默认发行组合仍为原版 Web 与 Python。[九次运行与四组产物摘要](progress/integration-four-builds-results.json)对应合并前的 `a290702f`。
- [Devtool 构建指南](build-framework.md)涵盖首次构建、任务与产物、断网缓存、候选和[四种前后端构建组合](build-framework.md#four-builds)。固定来源和验证步骤见[四组联调](progress/build-matrix.md)。
- [构建框架专项](progress/build-framework.md)记录原生 Devtool 入口的实施顺序、固定来源和分阶段验收。
- [统一产品功能清单](product-inventory/README.md)按业务、页面、接口和验收条件检索，附[开发队列](product-inventory/reports/gaps.md)、[验证证据](product-inventory/reports/verification.md)与[维护规范](product-inventory/MAINTENANCE.md)。
- [单一服务实施与验证](single-service-implementation.md)记录当前改动、接口调整、保留的存储格式和发布状态。
- [单一服务代码审查与清理清单](single-service-code-review.md)（2026-12-26）列出 Local 退役残留、Central 去名边界、前后端一致性、架构及工作台体验问题，附复现步骤和验收建议。
- [商用交付评估](commercial-readiness-assessment.md)汇总优化前的风险、故障复现、性能基线与证据限制。[目录选择上线前的评估存档](commercial-readiness-review.md)保留早期数据。
- [商用优化并行开发计划](commercial-optimization-plan.md)列出文件归属、共同约定和验收顺序。首轮 [P0 验证记录](commercial-p0-verification.md)列出已完成工作、升级条件和限制。其余任务见[暂停待办](commercial-optimization-plan.md#paused)。四份任务书分别是 [A 后端写入与操作核对](commercial-plan-a-writes.md)、[B 原生状态与目录读取](commercial-plan-b-runtime.md)、[C 前端工作台与交互](commercial-plan-c-workspace.md)、[D 验证、运维与交付](commercial-plan-d-delivery.md)。
- [开发约束](../AGENTS.md)、[CI 工作流](../.github/workflows/ci.yml)。
- [开发计划](development-plan.md)、[扩展计划](extension-development-plan.md)、[中心服务化计划](centralized-server-development-plan.md)。
- [架构、模块解耦与数据一致性重构计划](architecture-quality-roadmap.md)整理 AQ0–AQ8 的改造范围、测试基线、验收和回退条件。
- [单一服务架构精简与重构开发计划](maintenance-refactor-plan.md)：Local/combined 和本机直连退役、SSH 统一接入、单一工作台、v2 API、测试及发布产物治理。
- [模块解耦与状态管理开发方案](module-decoupling-development-plan.md)涵盖身份与账户、SSH 连接、状态失效、操作复用、分阶段验收和交接。
- [企业级重构设计](enterprise-refactor-design.md)、[实施与交接](enterprise-refactor-work-plan.md)、[前端实施记录](frontend-unification-progress.md)。
- [功能矩阵](central-feature-matrix.md)、[数据一致性](data-consistency-audit.md)、[性能验证](enterprise-performance.md)。
- [发布验收清单](release-checklist.md)、[安全复核](security-review.md)、[基础验证](validation.md)、[扩展验证](extension-validation.md)、[中心开发验证](central-development-validation.md)、[rc.5 候选验收](central-m8-candidate.md)。
- [参考项目](reference-projects.md)、[功能参考分析](reference-feature-analysis.md)。

## 版本与运维历史

- [CHANGELOG](../CHANGELOG.md)、[版本演进与验证记录](release-history.md)。
- [Windows 桌面控制台历史候选](windows-desktop.md)保留已停发的 Windows 服务端安装和构建记录。
- [当前交接与发布记录](frontend-unification-progress.md#当前交接)、[部署交接与目录规划](usr-local-deployment-handoff.md)。

历史开发环境、端口、测试结论只用于追溯，不作为新的默认部署配置。
