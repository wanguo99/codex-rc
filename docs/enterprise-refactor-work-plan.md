# Codex RC 优化重构开发工作计划

> 2026-12-26 基于 `f28febc` 的部署候选。手机会话管理首批实现包含历史保留与缺口补读、普通消息串行提交、任务进度、连接分层诊断和独立 SSH 终端接回。后端全套 701 项中跳过 10 项，其余通过，另有隔离 tmux 测试。接口兼容及 Ruff 检查通过。限制见[用户指南](user-guide.md)，后续缓存、回放和虚拟列表仍待评估。由所有者切换账号后部署验收，本轮未操作 7002 或真实 Codex 会话，未做长稳验证。

> 2026-12-26 发送消息后历史短暂消失的修复已推送（`896f2a8`，测试补充 `246f975`）。见[前端验证记录](frontend-unification-progress.md)。离线单文件构建（`896f2a8`）通过，从 `d3a47be` 升级及回退、HTTPS/WSS 和归档校验通过，后端 678 项中跳过 9 项，其余通过。声明复核仍缺 `http_ece==1.2.1` 文本。当前账号未通过 7002 发布权限预检，本次未操作线上服务。

- [ ] **待办 · Pillow 安全更新（2026-12-26）**。CI 的 `pip-audit` 报告 Pillow 13.0.0 命中 [CVE-2026-137940](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9)。待官方修复版 13.1.0 或更高兼容版本可用后，同步更新 [requirements.txt](../requirements.txt) 和 [requirements.lock](../requirements.lock)，核对 CPython 3.13 Linux x86-64 wheel 链接与 SHA-256。保留完整审计，确认 [CI 依赖检查](../scripts/container-job.sh#L41)、图片上传与历史预览回归、Linux 单文件构建通过后再勾选。

> 2026-12-26 7002 已切换到 `d3a47be`，包含下述单一服务和历史分轮读取改动。见[上线验证](usr-local-deployment-handoff.md#release-d3a47be)。

> 2026-12-26 [历史分轮读取](architecture-overview.md#按轮次和数据量读取历史)已在隔离的 Codex 0.180.0 与回环 SSH 上复核。5 轮共约 35.5 MB 的合成会话可完整翻页，单项 34 MB 超限后主连接仍在线。生产账号的实际关闭码尚未取得。

> 2026-12-26 [单一服务实施与验证](single-service-implementation.md)对应 `86c8b77`。本地已完成后端、三引擎工作台、单文件升级与回退验证。主分支 CI 停在依赖审计，发布账号预检未通过，7002 未切换。见[未完成项及验证边界](single-service-implementation.md#尚未完成的工作)。

> 2026-12-21 [7002 本地签名构建 abec169](usr-local-deployment-handoff.md#managed-abec169)已通过两轮入口验收。GitHub 在线升级测试超时，未完成在线切换。

> 2026-12-21 [此前运行 7be4d14](usr-local-deployment-handoff.md#chat-7be4d14)。原生异常后可手动继续，新建支持模型和推理强度，重连核验后恢复聊天窗口。

> 此前 [7002 运行 6a43629](usr-local-deployment-handoff.md#compact-6a43629)。系统设置改为纵向分类，项目反馈入口在「更新」。手机附件预览优先让出输入空间，精简会话菜单与手机抽屉。

> 此前 [7002 运行 1bdeb12](usr-local-deployment-handoff.md#feedback-1bdeb12)。内置工单入口与接口已撤下，旧数据保留。设置中的「更新与反馈」对全部登录用户开放，升级仍需管理员授权。

> 此前 [7002 运行 dc00e08](usr-local-deployment-handoff.md#updates-dc00e08)。设置使用子标签页，管理员可手动检查版本。未启用生产自动安装。终端最大化和聊天全屏独立。

> 2026-12-20 [7002 已运行 52f5935](usr-local-deployment-handoff.md#session-menu-52f5935)。手机增加会话横滑、列表下拉刷新和常驻搜索，账号移至抽屉底部。双引擎及线上入口通过，切换日志 19 行诊断待定位。

> 2026-12-20 [7002 已运行 1939a56](usr-local-deployment-handoff.md#terminal-settings-1939a56)。系统设置新增「终端」分组，粘贴确认与自动回车独立配置，均默认开启。仅影响终端粘贴按钮。

> 2026-12-20 [7002 已运行 6219973](usr-local-deployment-handoff.md#paste-6219973)。手机终端辅助行提供粘贴，单行不补回车，含换行先预览。

> 2026-12-20 [7002 已运行 db03925](usr-local-deployment-handoff.md#terminal-db03925)。手机终端点击正文直接使用系统输入法，右上角 × 收起并保留原连接，底部无悬浮条。双引擎合成和隔离 SSH 通过，iPhone 真机待验。

> 2026-12-20 [7002 已运行 c84c74b](usr-local-deployment-handoff.md#shared-terminal-c84c74b)，schema 24，共享浏览器登录和独立 SSH 终端已启用。生产匿名与资源检查通过，独立复查累计 122 行无诊断。后续 `a5742c4` 更新 CI、测试及事件契约生成说明，无运行行为变更。原生 Windows 终端、iPhone Safari 仍待真机验证。

> 2026-12-20 7002 已运行 [9ba21a3](usr-local-deployment-handoff.md#journal-9ba21a3)。首次自动核验切换窗口，复查累计 29 行无诊断。四入口两轮通过，后端最终全量 550 项通过、9 项仅限 Windows。PR-14 高级设置仍关闭。

> 2026-12-20 公式字体构建只保留同字面的 WOFF2，省去 816,780 字节重复字体，旧首页所需资源仍按原策略保留一代。干净构建目录 2,452,489 字节，JS/CSS 1,355,836 字节，预算未放宽。恢复旧构建可恢复兼容字体。Chromium、WebKit 各通过工作台 46 项、历史流程图等专项 5 项，覆盖公式字体、MathML、不可信链接和语法错误回退。各 7 个无障碍扫描场景未报告违规，工具无法判断的对比度及名称匹配仍需人工检查。身份、交互性能、延迟、格式、类型和构建预算通过。

> 2026-12-20 [切换日志自动核验](shared-release.md#签名制品切换日志核验)随受管单文件探测执行。只汇总本次发布对应的服务日志，无需增加发布账号权限。模拟覆盖切换、复查、超时、截断、错序、隐私及非受管程序。后端全量 558 项含 9 项跳过，细化未核验阶段后发布专项 28 项通过。生产结果另记。

> 2026-12-20 7002 已运行 [d59505b](usr-local-deployment-handoff.md#tls-d59505b)。后端全量 552 项中 543 通过、9 跳过。单文件已验证保留未完成 TLS 握手的退出路径，未额外重启生产服务测试退出。

> 7002 退出诊断。隔离 HTTPS 监听器在握手不完整及对端未回应 TLS 关闭时分别复现 Uvicorn 超时并取消 0 个任务，线上日志无法区分具体原因。修复后两个场景、在途请求正常完成和真实阻塞任务仍报错均通过。服务更新、事件、读取、发布、传输共 71 项通过。回退程序将恢复旧监听器退出行为。

> 2026-12-20 7002 已运行 [2bd93b9](usr-local-deployment-handoff.md#composer-2bd93b9)。浏览器多设备专项 Chromium 和 WebKit 各 42 项通过。构建与发布复查无异常，私有日志中旧进程退出超时，未取消运行中的任务。新进程 24 行无诊断。

> QA-02。[核验矩阵](architecture-overview.md#protocol-evidence)区分协议声明和运行证据。核验脚本跟随条目引用，0.179.0 实验性 schema 通过，普通 schema 按预期拒绝两项缺失方法。全量后端 548 项中 539 通过、9 跳过。可单独回退开发工具和测试，无需更新服务。

> PR-08 输入框停止按钮改用次要操作样式，取代先前的红色提示。Chromium、WebKit 各 8 项通过，含 1280、850、390、320 像素的深浅主题、悬停、焦点、取消和换轮保护。主题检查与自动无障碍扫描通过，仍有需人工判断的对比度和名称检查。只调整样式，回退不改变中断逻辑。

> PR-05 A7。针对目录响应慢于前台授权拒绝的情况，立即移除被拒绝目标的内容。Chromium 和 WebKit 各 14 项、列表 23 项、领域 20 项、类型、格式、构建、资源、性能与身份检查通过。仅前端，回退会恢复延迟清理问题。

> PR-05 A8 双设备取消和限流组合。专项后端 41 项、Chromium 与 WebKit 各 5 项通过。仅测试与记录，回退不影响运行逻辑。

> QA-03 构建优化。移除禁用的裸网址匹配器，保留原 Markdown 解析器。Chromium、WebKit 各 5 项通过，另通过类型、构建、体积、资源、格式、领域、列表、交互性能、延迟和身份检查。若切换解析器或开放自动链接，先撤回 Vite 的专用规则并复核体积。

> 2026-12-20 7002 已运行 [PR-05 列表时间修复](usr-local-deployment-handoff.md#clock-ecaa881) `ecaa881`，切换窗口私有日志 29 行无诊断命中。更新时复用消息读取的暂停条件。Chromium 与 WebKit 各 13 项通过，含 375 和 1280 像素在途取消、迟到结果、按新版本恢复及零写入。列表 23 项、领域 20 项、身份预算、启动基线、资源、格式、类型及构建通过。前端可独立回退，保留服务端冲突诊断。

> 2026-12-20 7002 已运行 [PR-05 更新读取修复](usr-local-deployment-handoff.md#transcript-df3dc7d) `df3dc7d`，[GitHub CI](https://github.com/wanguo99/codex-rc/actions/runs/50601492018) 通过。后端全量 544 项中 535 通过、9 跳过。多设备与创建专项后端 40 项、Chromium 和 WebKit 各 37 项通过，扩展回归各 22 项通过，两组存在重叠。构建和发布日志检查通过，服务私有日志出现 1 条消息时间读取 409。前端资源距离预算上限仅余 105 字节。

> PR-05 服务切换。收到更新通知后取消旧消息页读取，等替代事件流提供有效版本。Chromium 与 WebKit 分别 3 项通过，类型、构建、体积、格式、领域、身份预算及协调器通过。客户端修改可独立回退，不修改鉴权、数据库、操作日志或服务端错误分类。

> PR-15 DA01。登记取消、晚到结果和失败重试的桌面及移动端合成用例通过，复测命令见[多设备与创建专项](testing.md#多设备与创建专项回归)。仅测试，回退不影响已登记设备。

> 2026-12-20 7002 已运行 PR-15 `366abbd`，见[部署交接](usr-local-deployment-handoff.md#onboarding-366abbd)。DA05 就绪主操作在 Chromium、WebKit 各 5 项通过，含桌面和手机空目录、非空目录及缺字段。后续测试可独立回退。

> PR-12 回环 SSH 及历史分段复测。后端 47 项、Chromium 与 WebKit 各 2 项通过。仅合成基线与回归，未引入缓存，可独立回退测试。

> PR-01 归档、搜索、完整渲染、分块追加和失败重试。Chromium、WebKit 各 6 项通过，含原 EX15。仅增加独立用例，可单独撤回。

> PR-03 MR06。Chromium、WebKit 分别通过 8 项重发回归，覆盖 375 和 1280 像素的撤权、离线和换代，另测同文及换轮。合成夹具可单独回退，不改运行时。

> PR-15 DA05。已验证的空目录优先新建。v2 契约、兼容检查、构建预算、领域、身份预算、格式和双引擎桌面及窄屏通过。仅开发验证，部署见后续交接。

> 2026-12-20 7002 已运行 `ef50602`，主动关闭 RPC 时先停发和取消读取。隔离四路、五路并发关闭均无告警，意外断线仍告警。生产切换旧进程退出有 5 条告警，新进程启动未见告警，修复版生产退出待下次更新核验。见[部署与回退记录](usr-local-deployment-handoff.md#rpc-close-ef50602)。

> 2026-12-20 构建与部署告警核查。7002 已更新至 `455cf78`，schema 23 不变。后端 530 通过、9 跳过，部署和复查各四入口通过。原程序准备阶段的 DSA 告警及修复后的完整复测见[部署交接](usr-local-deployment-handoff.md#clean-455cf78)。

> 2026-12-20 后续授权切换。7002 已运行固定候选 `4b805c2` 和 schema 23，保留原 v22 库和匹配旧程序。四入口独立复查通过。见[制品摘要、演练和回退限制](usr-local-deployment-handoff.md#schema23-deployment)。下方未切换记录对应此前开发阶段。

> 2026-12-20 多设备开发复核 `70452c1..8c4d6da`。后端 524 通过、9 跳过，双引擎工作台九阶段、专项各 16 项和 API 兼容检查通过。详见[开发计划](multi-device-coordination-plan.md)及[复测入口](testing.md#多设备与创建专项回归)。未切换 7002。候选前核对 CI，单独演练 v23 离线升级和备份回退，禁止旧二进制直接打开新库。

> 2026-12-20 PR-01 EX16。Chromium、WebKit 工作台通过 catalog-chat。夹具按新轮返回空持久页并通过实时帧送达新输出。仅测试和文档，独立回退。

> 2026-12-20 PR-13 NS05。Chromium 和 WebKit 均复现分页时 Esc 失效。修复后桌面和 375px Windows 路径合成均通过，类型、构建、资源、格式、领域和身份预算通过。可独立回退焦点处理。未部署。

> 2026-12-20 PR-16 DB01 恢复模块 14 项通过，Ruff 通过。可控时钟仅覆盖模拟调度，无长稳结论，仅测试可独立回退。

> 2026-12-20 NS12–14 隔离原生核验。Linux 0.179.0 的空白命名、模型创建返回、只读模式和推理事件见开发计划。无消息、无真实账号、无生产变动。回退仅撤销记录。

> 2026-12-20 PR-16 恢复发布前复核。隔离恢复、连接、传输、启动和登记共 81 项通过，Ruff 通过。单独回退前先关闭扩展恢复，保留 v23 和断开意图。未部署。

> 2026-12-20 PR-14 默认路径。后端生命周期 7 项通过，Chromium、WebKit 各通过 14 项命名、刷新、移动创建和导航场景。类型、构建预算、格式、领域、身份预算和 Ruff 通过。仅展示默认范围，回退摘要不影响服务端拒绝覆盖。未操作真实会话，未部署。

> 2026-12-20 PR-03 状态表达。合成浏览器桌面与窄屏分别通过服务更新、前台修复、部分离线与全离线，双引擎工作台通过 recovery-markers。类型、体积、格式、领域和身份预算通过。回退本提交恢复原有提示，投递语义不变。未部署。

> 2026-12-20 A1 接续 e874668。双设备相反审批、设备写入与读取压力共 25 项模拟测试通过，Ruff 通过。仅测试及记录，回退本提交即可。

> 2026-12-20 PR-01 EX15。双引擎分别通过两个宽度的阅读锚点测试及长回复跟随回归。仅夹具和记录，独立回退，不涉及生产。

> 2026-12-20 PR-13 NS15。接续 87dc979，Chromium 和 WebKit 各通过 NS07、NS15 共 10 项。仅夹具及记录，可单独撤回，无部署。

> 2026-12-20 PR-16 接续 a374568。后端全套当时 524 项，跳过 9 项，其余通过。补充在途取消、手动接续和备份差异后，相关 101 项通过。Chromium、WebKit 各通过 8 项连接、DB02 和 A12 场景。OpenAPI 生成与兼容、类型、Ruff、格式、身份预算及构建体积通过。为控制体积，生产 Vue 作用域保留五位 36 进制并在冲突时停止构建。未部署，禁止用旧版忽略已保存的关闭策略。跨库回退先核对停写点与目标意图。

> 2026-12-20 PR-16 存储。schema 23 离线升级及回退点、备份恢复、发布保护和设备登记共 66 项通过，Ruff 通过。未部署，7002 仍用原库。跨版本先停写并验证新副本，未接收新写入时可按离线流程切回旧程序及原库。

> 2026-12-20 PR-09 接续 94580ee。双引擎分别通过横屏触控流程和输入区 15 项，领域、类型、构建体积与格式通过。回退本提交恢复旧选区处理，不涉及持久数据。未部署。

> 2026-12-20 PR-11。执行输出与 Diff 复用同一模板，详情不额外读取。双引擎历史执行专项通过，类型、构建和体积通过。Vue 生产作用域标识改为 36 进制，保留原 32 位。回退本提交恢复原位展示，无数据变更。未部署。

> 2026-12-20 PR-08。双引擎各 6 项主题、停止、布局和协同用例，类型、格式、体积通过。修正 WebKit 悬停样式遮盖警示色。回退主题样式即可。d0bcc13 对应后端全套 518 项，跳过 9 项，其他通过。未部署。

> 2026-12-20 PR-16 断开意图。复现另一设备登录自动连接刚断开的目标后修正。38 项登记、策略和恢复测试及 Ruff 通过。回退本提交恢复旧登录策略，旧版可能重新连接已手动断开的目标，无需降级数据库。未部署。

> 2026-12-20 PR-15 接续 52ecc35。设备登记、启动及传输 66 项通过。Chromium、WebKit 合成工作台通过 account-devices，连接及断开 7 项通过。无障碍扫描发现版本按钮名称与可见文字冲突，改用按钮文本后两引擎 7 个页面均无自动违规，仍有需人工检查项。类型、构建体积、格式及身份预算通过。回退前端提交可恢复原表单，已登记设备保留。未部署。

> 2026-12-20 PR-06 接续 PR-05 8bcc2f8。新增双设备合成写入测试，相关后端 29 项通过。双引擎各通过 6 项发送、停止与重发场景，A9 通过在预检时切换夹具版本复测。领域、格式、身份预算、构建体积、OpenAPI 兼容与类型生成通过。回退需整组撤回前后端字段，保留操作日志，禁止重发待核对操作。未部署。

> 2026-12-20 PR-05 探测期写入保护。双引擎各 10 项定向测试分批通过。目录、授权、事件、命令和日志 35 项，前端事件等 7 项、身份协调 8 项、会话列表 23 项、身份预算和 Chromium 固定基线通过。类型、格式、构建及体积通过。可回退本提交，恢复旧探测策略，无协议或库表变更。未部署。

> 2026-12-20 QA-01 接续 28559f3。统一断开夹具的三个状态来源，并等待历史图按需渲染。Chromium 和 WebKit 均通过 A12、历史图及工作台至 recovery-markers。仅测试与记录，回退本提交即可。

> 2026-12-20 PR-13 选择器 3336404 双引擎完整工作台通过 lifecycle。PR-03 手动重发沿用命令预检与日志。后端操作、回执与崩溃恢复 29 项、领域 20 项、身份预算、类型构建及体积检查通过。双引擎分别通过投递与附件 8 项、同文与换轮 2 项、输入区 15 项。回退重发提交恢复原草稿行为，不影响日志。未部署。

> 2026-12-20 PR-13 命名 fcda6a8 后增加独立目录选择。目录、传输及写入回执 41 项通过。双引擎分别通过目录、命名与列表导航 9 项、回执 7 项及 Windows 路径合成流程。类型、构建、体积、格式及身份预算通过。回退本提交恢复原内嵌目录，保留命名与已创建目录。未部署。

> 2026-12-20 PR-13 可选名称沿用原命名接口，双引擎各通过 NS07 四种合成场景，类型、格式、构建和体积检查通过。回退本提交即可取消创建后命名，既有线程不变。未部署。

> 2026-12-20 开发交接。以 70452c1 为起点，QA-01 复核见 c37ee1f。PR-01 首个子阶段的范围和缺口见[实施卡](multi-device-coordination-plan.md#turn-activity)。领域 19 项、列表 23 项、资源、身份预算、格式、类型与构建、双引擎 catalog-chat 通过。执行面板按需加载，生产 CSS 作用域标识缩短并在构建时检查冲突，JS/CSS 合计 1,369,312 字节，原预算 1,370,000 字节。未更新 7002，未做真机或长稳验证。

> 2026-12-20 续。PR-01 追加测试 ffc1f94。PR-14 静态协议核对 c26c5e0。PR-13 回执子阶段通过领域 20 项、后端目录与写入恢复等 34 项、格式、构建和体积预算，Chromium 与 WebKit 工作台均通过 lifecycle 阶段。可独立回退该前端提交，无数据库变更。未部署。

> 2026-12-20 交互。PR-02 c12bc45 在两引擎分别通过 11 项交互版本与 8 项问题卡片和并发审批测试。PR-04 基线 13600d3 与 MD1 红点投影的测量见[双端记录](multi-device-coordination-plan.md#md0-接手记录)。身份预算维持 14 处 16 个引用。未部署。

> 2026-12-20 续。PR-12 d586560，PR-07 a847a1c，QA-01 38525a4，PR-04 262977d 保留没有对应请求键的警告。PR-10 的 58 项传输及设备测试、41 项 Central 与身份路由测试、恢复取消专项、两引擎各 7 项连接场景和工作台至 account-devices 通过。已导出 v2、生成前端类型并通过兼容检查。前端原构建超出总预算 665 字节，改用开发依赖 Terser，恢复 Vue 默认作用域和分块命名，未提高预算。以上均为开发验证，未更新 7002。

> 历史设计/实施记录：2026-12-07 已进一步决定 Central 所有目标仅通过 SSH，旧本机 Unix Socket 直连及独立 Local/combined 均已退役。当前规范以 [README](../README.md)、[维护重构计划](maintenance-refactor-plan.md) 及[本机 SSH 接入](central-local-target.md)为准。

编制日期为 2026-12-05，原始基线为 `main@d24e834`。设计决策和数据归属见[架构方案](enterprise-refactor-design.md)。U5b–U7 和旧共享登录的完成证据见[前端实施记录](frontend-unification-progress.md)。各子任务的实际验收、上线和回退证据见本文[交接记录](#交接记录)。

## 当前接手点

- **2026-12-26 单一服务调整**。服务与浏览器使用 v2 能力探测。源码初始化、回执核对、跨设备设置、阅读进度和删除清理已调整。契约差异、保留格式和部署限制见[单一服务实施与验证](single-service-implementation.md)。后续上线前应重新核实已安装程序和授权发布账号。

- **2026-12-20 额度恢复**。7002 已上线 `c2839fc`，后续更新以该单文件为前序。已接入会话的最近一轮因额度耗尽失败时，核验额度后恢复手动发送。见[部署交接第 153 节](usr-local-deployment-handoff.md#quota-recovery-deploy)。

- **2026-12-20 交互自动刷新**。7002 已上线 `326f2ec`，下次以该单文件为更新前序。浮窗与会话内交互自动更新，旧回复不重放。见[部署交接第 152 节](usr-local-deployment-handoff.md#interaction-auto-refresh)。

- **2026-12-20 交互提示**。7002 已上线 `75674a9`，下次以该单文件为更新前序。签名刷新与可见内容变化分别处理，继续拒绝过期提交。见[部署交接第 151 节](usr-local-deployment-handoff.md#interaction-notice)。

- **2026-12-20 会话列表空状态**。7002 已上线 `bc5b77d`，下次以该单文件为更新前序。按筛选后的可见会话和待处理交互统一判断空状态，单个连接没有结果不会单独显示提示。见[部署交接第 150 节](usr-local-deployment-handoff.md#catalog-empty)。

- **2026-12-20 手机会话快捷操作**。7002 已切换至 `89abf93`，下次以该单文件为更新前序。手机端新建、搜索和扫描/刷新移至会话标题右侧，桌面位置保持不变。见[部署交接第 149 节](usr-local-deployment-handoff.md#mobile-quick-actions)。

- **2026-12-20 侧栏导航**。7002 已切换至 `c07e9ce`，下次更新以前述单文件为前序。展开侧栏后点击左上角版本号查看版本信息和获授权的升级操作，系统设置直接展示分组。手机点击会话列表左上角三横线打开侧栏，头像保留在抽屉内。详见[部署交接第 148 节](usr-local-deployment-handoff.md#brand-version)。

- **2026-12-20 登录与通知清理**。7002 已上线 `273c4cd`，后续以该单文件为更新前序。浏览器仅保留独立账号标签页，系统设置仅保留界面设置和关于。实时审批与问答继续通过设备绑定 WSS 提供。验证与历史数据边界见[部署交接第 147 节](usr-local-deployment-handoff.md#tab-only)。

- **2026-12-20 工作目录和自助 SSH**。`1e58e39` 已上线。浏览即选中，可创建并进入一级子目录，点击「创建会话」直接使用当前路径。自助添加新 SSH 连接不再重复确认 Web 密码，保留目标认证、首次指纹核对及已有凭据修改保护。见[部署与验收记录](usr-local-deployment-handoff.md#mkdir-enrollment)。

- **2026-12-20 Linux 候选与双端收尾**。`40b7ec6` 的 [CI](https://github.com/wanguo99/codex-rc/actions/runs/50507828269) 和[手动候选](https://github.com/wanguo99/codex-rc/actions/runs/50510236969) 均通过，未正式发行。隔离会话实测两条消息，网页读取历史、网页发送后已打开的 CLI 实时同步及只读复核通过。三引擎共 114 项、后端专项 29 项和双浏览器回执探针通过。见[发布清单](release-checklist.md#linux-live-sync)。7002 仍为 `02b5fc4`，与候选的 backend 和 frontend/src 无差异，四入口就绪、匿名 HTTP/WSS 边界及每入口 41 项静态资源核验通过，未重启。真机全流程、人工无障碍、独立安全及正式发行许可复核仍待安排。长稳、Windows 专项、生产发行签名与定时更新继续暂缓。
- **2026-12-19 发行准备**。[手动云端候选](https://github.com/wanguo99/codex-rc/actions/runs/50505136699) 在 `78c941c` 成功。后续增加公开源码校验、组件与声明复核材料、发行公钥校验。见[发布清单](release-checklist.md#linux-单文件发行候选)。现有业务程序、生产密钥和定时任务均未变动。后续候选构建结果见上，第三方声明与对应源码仍需在实际发行时复核。真机完整流程和独立安全复核仍待安排。
- **2026-12-19 Linux 双端历史复核**。通过原生 CLI 代理和 RC 的 SSH StreamLocal 通道分别只读核对先前获准创建的隔离会话。双方返回相同的两轮已完成记录，逐项核对轮次 ID、顺序、问题标记及回答，未再发送消息。CLI 0.179.0，共享后台 0.175.0。独立隔离 SSH 脚本和 25 项传输测试通过，见[验收范围](release-checklist.md#linux-dual-history)。7002 的前序程序以[第 145 节](usr-local-deployment-handoff.md#145-常用提示词自适应列数2026-12-19) 的 `02b5fc4` 为准。下列旧构建只作历史记录。
- **窗口内全屏（2026-12-19 21:23 UTC+8）**。7002 当前版本及下次发布前序为 `18d8b6622c31a996de99a8023600cedd35e40018`。聊天区铺满网页，保留桌面分屏和输入区。三引擎分屏回归及四入口上线检查通过。
- **7002 首次独立签名制品上线（2026-12-19 20:58 UTC+8）**。线上前后端及下次构建前序为 `272c4a6aace18cd4273c0b2f39e7c96ad55d6609`。委托账号独立构建和签名，备份、四入口上线验收及两引擎移动视口登录页核对通过。详见[部署交接第 142 节](usr-local-deployment-handoff.md#142-7002-首次独立签名制品上线2026-12-19)。真实双端写入另行授权，真机、人工无障碍及独立安全复核仍待验。按要求暂缓 GitHub 发行签名、定时检查及长稳。
- **7002 上线（2026-12-19 20:17 UTC+8）**。877520342988 已包含旧设备管理 API 退役及签名更新入口。四入口、私有备份、页面摘要及匿名访问限制通过。两个 Linux 发布账号均已切换至独立签名模式，GitHub 发行签名和定时检查按要求暂缓。详见[部署交接第 140 节](usr-local-deployment-handoff.md#140-7002-首次部署支持签名更新的程序2026-12-19)。
- **多账号发布与 GitHub 更新（2026-12-19，实施记录）**。3c88705 完成独立二进制验签，2889bff 按 Linux 发布者隔离密钥。可选 Web 更新接入独立计时器和管理员白名单。隔离签名、模拟下载、撤权、回退及 Chromium 确认交互通过。7002 已按[部署说明](shared-release.md)启用两个 Linux 发布账号。未创建发行或做长稳压测。
- **移除旧设备管理 API（已随 8775203 部署）**。退役 GET /api/v2/devices、PATCH 与 DELETE /api/v2/devices/{device_id}，同步 OpenAPI、前端类型、兼容性退役清单及 404 测试。保留登录 Cookie、标签页、设备身份校验、退出、密码重置与账号撤权。未变更数据库结构，不删除历史登录记录。旧客户端应改用当前登录查询和退出接口，不再提供跨设备列表与编辑操作。后端 485 项收录，476 通过、9 项 Windows 专用测试跳过。契约兼容检查、类型构建、体积预算、身份调用预算及 Ruff 通过。
- **简化网页登录（2026-12-19，已上线）**。移除可信设备页面、登录时长选项及 32 个网页登录上限，保留服务端鉴权、限流、退出和标签页隔离。旧登录自然到期，兼容 API 保留。新网页登录使用会话 Cookie，密码由浏览器管理。13 项后端用例、Chromium 工作台与退出、Chromium/WebKit 模拟填充和标签页隔离、类型构建及资源预算通过。19:28（UTC+8）7002 已切换至 e1f039839473，前后端使用同一单文件，数据库仍为 v22。私有备份及四个 HTTPS 入口的就绪、匿名 HTTP/WSS 和各 41 项静态资源检查通过。线上 Chromium 390×844 验证登录页无时长选项、用户名及密码自动填充属性正确。未在真实手机验证系统密码选择器。
- **网页登录名额（2026-12-19）**。同账号有效 Cookie 的替换与新登录在一次事务中完成，保留 32 个上限，区分满额与账号变化。隔离功能验证通过。2026-12-19 19:15（UTC+8）按授权将 7002 前后端更新至 c81094e42dd8，私有备份校验通过，数据库仍为 v22。四个 HTTPS 入口均通过就绪、匿名 HTTP/WSS 边界及 41 项静态资源检查。未用真实账户复现满额登录。
- **架构质量 AQ8 短测及候选回退通过，按要求停止长稳，7002 已随 c81094e 更新**。[执行计划](architecture-quality-roadmap.md) · [基线与缺口](architecture-quality-baseline.md)。本轮编号独立于既有专项，按模块补证后再转移状态所有权。

- **Linux 首次连接与无 ChatGPT 登录的会话操作（2026-12-19）**。个人部署按已配置私有网段启用网页首次 SSH 指纹确认，普通账号可确认后连接。App Server 明确返回未登录或 API Key 时，可使用会话操作，写记录限定于当前连接代次。后端 463 项收录，454 通过、9 跳过。隔离 SSH 握手、三引擎首次接入、7 项 Chromium 连接与额度专项、Chromium 全套工作台、类型、体积预算和 API 契约检查通过。 [部署配置](deployment-reference.md#私有网段内首次连接-linux) · [候选验收与发布状态](usr-local-deployment-handoff.md#first-use-ssh-candidate)

- **文件粘贴与额度星期（2026-12-18）**。7002 使用 `e918b68b8b52`，版本保持 0.0.2。[部署记录](usr-local-deployment-handoff.md#weekday-file-paste)。
- **额度重置倒计时（2026-12-18）**。7002 使用 `840449e43951`，版本保持 0.0.2。[部署记录](usr-local-deployment-handoff.md#quota-countdown)。

- **阅读按钮自动隐藏（2026-12-17）**。7002 使用 `33730962a13a`，版本保持 0.0.2。[部署记录](usr-local-deployment-handoff.md#reply-jump-idle)。
- **阅读按钮位置与透明度（2026-12-17）**。7002 使用 `9b6e46d599c9`，版本保持 0.0.2。[部署记录](usr-local-deployment-handoff.md#reply-jump-style)。

- **长回复阅读跳转（2026-12-17）**。7002 使用 `c8180de3461b`，版本保持 0.0.2。[部署记录](usr-local-deployment-handoff.md#reply-jumps)。

- **会话图片预览（2026-12-17）**。7002 使用 `af2e98b2cb43`，版本保持 0.0.2。[部署记录](usr-local-deployment-handoff.md#history-images)。

- **登录账号选择（2026-12-17）**。7002 使用 `9a03fe29fc4b`，版本保持 0.0.2。[部署记录](usr-local-deployment-handoff.md#saved-logins)。

- **纯图片发送（2026-12-17）**。7002 使用 `0f2dd0d8bbe9`，版本保持 0.0.2。[部署记录](usr-local-deployment-handoff.md#image-only)。

- **附件与工程上传（2026-12-17）**。7002 使用 `68afbd3a888f`，版本保持 0.0.2。[使用说明](user-guide.md#message-attachments)和[部署记录](usr-local-deployment-handoff.md#attachment-upload-offer)。

- **重连后自动刷新（2026-12-16）**。7002 使用 `ca688918d02a`，版本保持 0.0.2。[部署记录](usr-local-deployment-handoff.md#asset-refresh)。

- **折叠设置（2026-12-16）**。7002 使用 `6af53a5657c7`，版本仍为 0.0.2。[部署记录](usr-local-deployment-handoff.md#appearance-fold)。

- **版本信息（2026-12-16）**。7002 已更新到本地 `04b145ee6f68`（0.0.2），「系统设置 → 关于」显示当前网页版本。[部署记录](usr-local-deployment-handoff.md#about-002)。

- **更新横幅（2026-12-16）**。本地 `d1209d14430e` 已部署至 7002。更新使用浅橙色横幅，恢复后自动收起。[部署记录](usr-local-deployment-handoff.md#update-banner-deployment)

- **全屏阅读（2026-12-16）**。本地 `27b1c8d8191c` 已部署。会话管理单独展示完整工作目录，聊天标题下保留状态和设备。[验证记录](usr-local-deployment-handoff.md#fullscreen-deployment)

- **工作台更新通知（2026-12-16）**。7002 已运行本地 `41bd04e99ec0`。发布切换前发送服务更新通知。工作台保留输入，确认实时连接与网页读取恢复后自动收起提示。旧页面需先加载新版。[专项验证](frontend-unification-progress.md#service-notice-verification) · [部署记录](usr-local-deployment-handoff.md#service-notice-deployment)

- **子代理审批（2026-12-16）**。7002 已运行本地 `94b43f9496de`。已核验的子代理审批在所属主会话显示，保留原生请求归属和终端处理同步。[专项验证](frontend-unification-progress.md#child-approval-verification) · [部署记录](usr-local-deployment-handoff.md#child-approval-deployment)

- **待处理列表与慢读取（2026-12-16）**。7002 已更新至本地 `35734d52149e`。历史查询不再占用活跃和待处理快照的并发名额，账号核验超时可恢复。暂时读取失败时保留草稿、暂停提交，连续失败显示具体设备和原因。[专项验证](frontend-unification-progress.md#pending-read-pressure) · [部署记录](usr-local-deployment-handoff.md#pending-read-deployment)

- **轮末完成时间（2026-12-16）**。7002 已更新至本地 `43e9ddbed403`。实时消息和历史记录统一以浏览器本地 24 小时制显示完成时间，保留原始耗时。[显示验证](frontend-unification-progress.md#turn-clock-verification) · [部署记录](usr-local-deployment-handoff.md#turn-clock-deployment)

- **普通消息保留待答问题（2026-12-15）**。7002 已更新至本地 `03d73c798666`。撤回 `800407c4f8cc` 对普通文本的自动收起行为，保留「关闭」、多题独立卡片和按题号答复。[交互验证](frontend-unification-progress.md#manual-question-verification) · [部署记录](usr-local-deployment-handoff.md#manual-question-deployment)

- **多题独立卡片（2026-12-15）**。7002 已更新至本地 `be8609780131`。异步问题可逐题答复。原生要求合并回复的问题逐题确认，最后一次提交。[交互验证](frontend-unification-progress.md#question-card-verification) · [部署记录](usr-local-deployment-handoff.md#question-card-deployment)

- **终端文字回复与手动关闭交互（2026-12-15）**。7002 已更新至本地 `800407c4f8cc`。当时会用后续纯文字收起最近一组异步提问，此行为已撤回。手动「关闭」保留待办，可从列表重新打开。[交互验证](frontend-unification-progress.md#terminal-reply-verification) · [部署记录](usr-local-deployment-handoff.md#terminal-reply-deployment)

- **会话更多菜单（2026-12-14）**。7002 已更新至本地 `fb06d698d9d9`。未归档会话的首项改为复制终端恢复命令，复制 ID 移至下方工具区。[前端验证](frontend-unification-progress.md#resume-menu-verification) · [部署记录](usr-local-deployment-handoff.md#resume-menu-deployment)

- **实时执行记录位置稳定性（2026-12-14）**。7002 已更新至本地 `84d96cdccb11`。状态栏重新测量时保留原高度，避免上下文、额度等字段更新带动聊天区跳动。已有页面刷新一次获取新版。[前端验证](frontend-unification-progress.md#status-measurement-validation) · [发布记录](usr-local-deployment-handoff.md#status-measurement-deployment)

- **即时消息与发送状态（2026-12-13）**。7002 已运行本地 `be6aa138c37e`。发送消息和提交异步答复后，气泡立即显示在所属会话，分别标识排队、发送中、失败和待核对。已有页面刷新一次获取新版。[使用说明](user-guide.md#message-delivery) · [验证](frontend-unification-progress.md#delivery-validation) · [部署记录](usr-local-deployment-handoff.md#delivery-deployment)

- **Mermaid 流程图（2026-12-13）**。7002 已运行本地 `d4adc137be58`。历史和流式回复中的流程图可在浏览器内预览、缩放和复制源码。刷新已有标签页即可使用。[使用说明](user-guide.md#flowcharts) · [验证](frontend-unification-progress.md#flowchart-validation) · [发布记录](usr-local-deployment-handoff.md#flowchart-deployment)

- **审批详情布局（2026-12-12）**。7002 已更新到本地 `6f4406e9393a`。浮窗和会话内的审批详情可单独滚动，按钮留在详情下方。已有页面刷新一次获取新版。[交互与验证](frontend-unification-progress.md#approval-details-validation) · [部署记录](usr-local-deployment-handoff.md#approval-details-deployment)

- **本地发布与会话排序（2026-12-12）**。7002 已运行本地 `c1dd3251f75d`，包含 `b00595bf00e3` 的未加载会话时间排序修复。后续通过本地测试并提交到服务账号指定的 `main` 后，直接执行 `/usr/local/sbin/codex-rc-release`。日常发布不拉取或推送 GitHub。旧的远端发布说明只反映当时操作。[本地流程](shared-release.md) · [排序验收](frontend-unification-progress.md#session-time-validation) · [上线证据](usr-local-deployment-handoff.md#local-build-deployment)

- **连接详情弹窗（2026-12-12）**。7002 已运行 `cf129c99c5d7`。点击连接卡片上的「详情」或在缺少保存凭据时点击「连接」会打开独立弹窗。现有标签页刷新一次即可更新。[交互回归](frontend-unification-progress.md#connection-detail-modal) · [部署记录](usr-local-deployment-handoff.md#connection-detail-deployment)。[暂停待办](commercial-optimization-plan.md#paused)不变。

- **返回前台自动重连（2026-12-12）**。7002 已更新到 `b41787a2d2bf`，数据库仍为 22。已打开的旧页面刷新一次即可加载新逻辑。工作台在返回前台和网络恢复时检查 WSS，仅在失效时重建连接，核验原会话期间保留草稿。遇到目标账号更新仍由用户核对后显式重连。[回归记录](frontend-unification-progress.md#foreground-restore) · [部署记录](usr-local-deployment-handoff.md#foreground-deployment)。其余[低优先级工作](commercial-optimization-plan.md#paused)继续暂停。

- **P0 上线（2026-12-12）**　7002 已运行 `4e42a91f5ec6`，前后端来自同一提交，数据库经离线副本升级至 22。原库及前后快照保留。需重新登录并重新配置曾使用的自助找回方式。四个 HTTPS 入口均通过验收。[部署记录](usr-local-deployment-handoff.md#schema22-deployment) · [暂停待办](commercial-optimization-plan.md#paused)。

- **商用优化 P0（2026-12-12，隔离验证）**　四组从 `0049715c8903` 开工，在 `85510c92f931` 集成运行代码。已处理写后核对、批次幂等、审批版本、扫描故障恢复、草稿隔离及验收工具。参见[当前验证记录](commercial-p0-verification.md)和[暂停待办](commercial-optimization-plan.md#paused)。新程序要求 schema 22，现有 21 必须[离线升级副本](central-m7-operations.md#offline-schema-22)。该阶段仅作隔离验证，后续部署单列于上方。

- **新建会话浏览设备目录（2026-12-12）**。7002 已更新到 `172fe6c8ac69`。用户可选常用目录或通过当前 SSH 连接逐层浏览设备目录，创建前再次核验选择和目录。隔离 Linux Codex CLI 0.175.0 已验证无历史创建及重复提交，Windows 盘符为合成验收，真机待验证。此前的[商用交付评估](commercial-readiness-review.md)已暂存，建议尚未排入本次开发。[部署交接](usr-local-deployment-handoff.md#106-新建会话浏览设备目录2026-12-12)

- **Windows 后台按需启动（2026-12-12）**。7002 更新到 `305324aeb366`。连接失败且标准 Socket 确认缺失时，经同一 SSH 连接复核授权、尝试一次官方启动，再验证代理、初始化和目录。63 项 SSH 专项、310 项后端收录（301 通过、9 跳过）、完整 Chromium 工作台和四个 HTTPS Origin 通过。Windows 真机冷启动待验证。 [部署交接](usr-local-deployment-handoff.md#105-windows-默认后台按需启动2026-12-12)

- **手机横屏单会话（2026-12-11）**。7002 更新到 `40074a079836`；手机横竖屏使用同一单窗口状态，桌面及空间足够的平板维持多栏。三引擎触控专项、29 项分域、固定身份性能夹具、307 项后端收录（298 通过、9 跳过）、完整 Chromium 工作台和四 HTTPS Origin 验收通过。仅重启 RC。[部署交接](usr-local-deployment-handoff.md#104-手机横屏保持单会话窗口2026-12-11)

- **首屏加载提示布局（2026-12-11）**。7002 更新到 `85c72fb247df`，公共 HTML 与异步身份/工作台加载共用内联居中样式，保留失败重试入口。三引擎 390px 专项、固定身份性能夹具、307 项后端收录（298 通过、9 跳过）、完整 Chromium 工作台和四 HTTPS Origin 验收通过。仅重启 RC。[部署交接](usr-local-deployment-handoff.md#103-首屏加载提示布局统一2026-12-11)

- **交互摘要标题（2026-12-11）**。7002 更新到 `1d6d77889cdf`。最前方交互摘要以「会话名 · 设备」为标题。三引擎专项、29 项分域及四个 HTTPS Origin 通过。 [部署交接](usr-local-deployment-handoff.md#102-交互摘要标题2026-12-11)

- **会话列表状态和设备（2026-12-11）**。7002 更新到 `c239e87f2613`。会话行的第二行与该行悬停提示显示状态和设备。三引擎专项、29 项分域和四个 HTTPS Origin 通过。 [部署交接](usr-local-deployment-handoff.md#101-会话列表状态和设备2026-12-11)

- **弹窗跨边界拖选（2026-12-11）**。7002 更新到 `bd6d502b4767`。重命名在点遮罩时保留输入，其他支持遮罩关闭的弹窗仅在同一次指针操作的按下和松开都位于遮罩时关闭。三引擎专项、29 项分域及四个 HTTPS Origin 通过。 [部署交接](usr-local-deployment-handoff.md#100-弹窗跨边界拖选2026-12-11)

- **SSH 掉线自动恢复（2026-12-11）**。7002 更新到 `99839399009a`。掉线后的第 3、5、15、30、60 秒依次重连，前一次仍在验证时顺延。隔离回环 SSH 在第五次成功恢复，验证重新认证及新连接代次。快速连续掉线共用重试额度，手动断开、授权或凭据失效会阻止后续尝试。四个 HTTPS Origin 通过验收。 [使用说明](user-guide.md#ssh-reconnect) · [部署交接](usr-local-deployment-handoff.md#99-ssh-掉线自动重连2026-12-11)

- **流式 Markdown 与表格折行（2026-12-11）**。7002 更新至 `1336d3ca7491`。流式输出同步排版，表格按列宽折行，表格、代码块和执行内容提供独立复制。三引擎专项、28 项工作台分域、主线 CI 和四个 HTTPS Origin 均通过。 [部署交接](usr-local-deployment-handoff.md#98-流式-markdown-与表格折行2026-12-11)

- **已提交消息自动同步（2026-12-10）**。7002 已更新到 `e494f69b497a`，当前会话自动补读历史及输出，原生记录迟到时保留消息气泡。三引擎合成专项、完整 Chromium 工作台、发送基准及四个 HTTPS Origin 均通过。 [部署交接](usr-local-deployment-handoff.md#97-已提交消息自动同步2026-12-10)

- **停止任务确认框（2026-12-10）**。7002 已更新到 `f9aa4f281d5c`。桌面居中、手机靠近底部，取消和确认通过三引擎合成会话专项。完整 Chromium 工作台、四个 HTTPS Origin 和私有备份核验通过。 [部署交接](usr-local-deployment-handoff.md#96-停止任务确认框2026-12-10)

- **独立使用教程（2026-12-10）**。7002 更新为 `d1c7de1b0f80`，侧栏同级教程保留 Linux/Windows 并增加 FRP/Tailscale 下载、安装、配置、访问验证。三浏览器专项、独立生产构建、305 项后端收录（296 通过、9 跳过）、完整 Chromium 工作台、四 HTTPS Origin 与私有备份验证通过；没有改变真实网络配置或公开发行。[远程访问指南](remote-access-guide.md) · [部署交接](usr-local-deployment-handoff.md#93-独立使用教程与远程访问指南2026-12-10)

- **公开开发发行恢复（2026-12-10）**。按所有者授权重新发布 `v0.0.1`，标签对应 `50e6f801082e`。主线 CI 与 Linux 发行工作流通过，公开 Linux x86_64 归档及校验清单已独立下载核对。 [GitHub Release](https://github.com/wanguo99/codex-rc/releases/tag/v0.0.1) · [重新发行验收](release-checklist.md#001-linux-重新发行2026-12-10)

- **未加载会话时间（2026-12-10）**。7002 使用 `62a27fe622d2`，在可视未加载/归档会话行补齐原生最后用户消息或回复时间。隔离三浏览器、305 项后端收录（296 通过、9 跳过）、25 项分域、身份预算及四入口发布验收通过；主线修正 `v0.0.1` 发行时旧审批异步时序基准断言，实际 UI 行为不变。[部署交接](usr-local-deployment-handoff.md#92-未加载会话的真实消息时间2026-12-10)

- **0.0.1 Linux 首次发行（2026-12-10，历史记录）**。此前撤下的发行对应 `02d29c341fbf`。Ubuntu 22.04 构建、固定 SQLite 全量回归、Ubuntu 24.04 再验及发布工作流成功，当时的常规 CI 在审批后台提交时序断言失败，后续由 `62a27fe622d2` 修订。 [首次发行验收](release-checklist.md#001-linux-发行2026-12-10历史记录已撤下)

- **Linux 单文件统一生产部署（2026-12-10）**。主线终止 Windows 服务端构建，Windows SSH 目标接入仍保留。7002 已迁移为固定 `codex-rc` 可执行程序 `d4076f057811`，同一包内前后端；发布器临时保留新旧程序，验收通过后清理，失败自动验证回退。304 项后端收录（295 通过、9 跳过）、隔离真实包、二进制切换/回退及四 HTTPS Origin 通过。旧构建树已清理，私有配置与 v21 数据、备份、FRPC 和发布授权保留。当前 Linux 单文件独立 Ubuntu 工作流未在本轮执行。[部署交接](usr-local-deployment-handoff.md#91-linux-单文件统一部署2026-12-10) · [发布入口](shared-release.md)

- **Linux 单文件主发行候选（2026-12-10）**。`df54081d9015` 引入独立 Linux 出包工作流、公开配置与 systemd 用户服务模板及双层校验。Debian 13 x86_64 本地实际打包 `codex-rc-linux-amd64.tar.gz`（41,463,510 字节），从声明起点 `ab8f5199dc56` 升级/回退和解包后 `-c` 启动、`--check`、HTTPS/WSS、首次改密、重启均通过；Chromium 旧标签页升级通过，300 项后端收录（291 通过、9 跳过）、Ruff 和 API 契约通过。Ubuntu 22.04/24.04 新工作流仍待实际运行，保留先前 P5 的历史验收，不创建正式发布或迁移 7002。 [安装与发行指南](getting-started.md#单文件候选) · [独立构建](../.github/workflows/linux-release.yml)

- **发送反馈提速（2026-12-09）**。7002 的静态前端已更新到 `f1ea375`，后端版本为 `683730d`。前端并行复核会话状态、操作记录和连接列表，并在点击后显示「发送中」。三浏览器在每次请求增加 120 ms 的隔离场景中，中位气泡回显约 160 ms，发送前仍核对三项结果。[性能验证](auth-p0-a3-write-path.md#发送反馈回归2026-12-09) · [部署交接](usr-local-deployment-handoff.md#81-发送反馈提速上线2026-12-09)
- **仓库管理（2026-12-09）**。当时的发布入口从远端获取 `main`，已由 2026-12-12 的本地发布流程取代。[统一发布入口](shared-release.md)
- **当前开发重心（2026-12-09）**。主线纳入跨平台候选 `45701f9`。后续开发和日常发布优先 Linux Central 与 7002。Windows 11 实机安装和 GUI、Windows 宿主接入授权远端、原生 CLI 恢复会话及 Windows 目标 SFTP 写入暂缓。Windows 同机 SSH 与 SCM 托管保留设计，仍待实现及实机验收。[跨平台交接](os-platform-abstraction-plan.md#79-主线集成与-linux-开发接手点) · [桌面控制台指南](windows-desktop.md)
- **主线同步（2026-12-09）**。本地、局域网 GitLab 与 GitHub 的主线合并保留跨平台候选、Linux 工程文件上传及共享后台按需启动。现网构建 `683730d770f8` 已进入统一主线的历史，源码分叉的预检结果见交接。[发布与同步记录](usr-local-deployment-handoff.md#80-跨平台候选合入及-linux-发布预检2026-12-09)
- **Linux 共享后台按需启动（2026-12-09）**。已授权 SSH 标准目标在确认默认控制 Socket 缺失时，可由同一已认证连接调用一次原生后台启动命令并重试，已有后台不重启。保持主机、目标、路径、权限、连接限流和操作隔离，非标准路径或未知失败仍按原诊断处理。隔离 SSH 及后端专项验收通过，已合并并发布 `683730d770f8`；真实设备缺失后台的恢复待自然故障或隔离设备专项验证。[连接说明](getting-started.md) · [部署交接](usr-local-deployment-handoff.md#79-合并工程文件上传与-linux-共享后台按需启动2026-12-09)
- **工程文件上传（2026-12-09）**。Linux 7002 的 `683730d770f8` 包含此功能。已接入的会话可经原有 SSH 连接的 SFTP 子系统上传单文件至工程目录。隔离 SSH/App Server 验收覆盖 1 GiB 流式上传及 SHA-256 校验、会话代次、文件名、同名拒绝、链接目录拒绝和取消清理。Chromium 夹具验证进度入口、上传结果和草稿保留。Windows 真机 SFTP 和真实工程写入保留专项验证。[功能说明](user-guide.md) · [Linux 7002 部署交接](usr-local-deployment-handoff.md#79-linux-工程文件上传上线2026-12-09)
- **候选构建历史（2026-12-09）**。`45701f9` 的前端和 Linux 单文件构建已通过。Windows Runner 在 EXE 打包前的 21 项测试中遇到 15 项状态目录上级 ACL 错误，Windows 候选出包暂缓。[流水线 #110](http://192.168.10.246:8080/ssdc/bsp/codex-rc/-/pipelines/110)
- **2026-12-07：SSH-L1 已上线、[A0 审计](auth-p0-a0-audit.md)、[A1 协调器](auth-p0-a1-coordinator.md)、[A2 读路径](auth-p0-a2-read-path.md)、[A3 写路径](auth-p0-a3-write-path.md)、[A4 首屏](auth-p0-a4-startup.md)及 [A5 工程验收](auth-p0-a5-final.md)已完成，M6.1a 会话列表和 M6.1b 剩余控制逻辑均已完成，M6.2 综合测试模块化已完成，M6.3 非 CI 质量与性能治理已完成并上线（所有者明确暂缓 CI），M5 只读盘点复核与 M7 本地综合验收已通过，下一接手点为 M7 实际长稳/真实设备/人工复核和另行授权的 M5 回收**，按 [持久认证上下文与工作台请求调度专项](session-authentication-refactor.md) 的 A0–A5 顺序实施。普通认证、读写、首屏与活跃优先分页已通过工程和隔离验收；真实用户设备只读、真机长稳等仍单列 M7；阶段验收后提交推送和自动更新 7002。保留服务端逐请求授权及敏感操作近期确认，健康普通读写已不重复发起独立身份请求；身份恢复及敏感动作仍保留专门核验。
- 0.1 至 6.3 已有隔离或开发验收记录。现网 `7002` 采用单一 Central HTTPS 入口与 v21 数据库，部署于 `/usr/local/codex-rc` 下，实际后端与静态版本见部署交接。独立 Local、combined 和本机 Unix Socket 直连已经退役，保留原明确授权的同账号 SSH 及远程设备，原独立 `7003` 已退役。[部署交接](usr-local-deployment-handoff.md)
- Windows 实机已完成共享后台连接、目录读取和后台账户登录后的重连。设备所有者确认新会话与额度均可见。诊断脚本随 `65c3d8e` 提交。该结果覆盖已授权环境的只读访问，真实写入验收另列。
- **主题专项已完成**。候选 `0c26443` 统一主题、同标签页首屏和移动端真实边缘，账户头像移至会话列表右上角。7002 已部署静态构建 `9c94cb8629c0`，2026-12-08 所有者确认 iPhone Safari 与主屏幕 Web App 的主题真机验收通过。[主题方案与验证记录](theme-browser-compatibility-plan.md#45-theme-4-集成记录与接手点)
- **后续浏览器复查三阶段已上线**。手机视口与弹窗焦点、长会话消息定位、首屏样式失败时的配色恢复均经合成浏览器回归和 7002 三入口验收。2026-12-08 所有者确认手机横屏软键盘专项通过。[前端实施记录](frontend-unification-progress.md#浏览器复查第三阶段2026-12-08)
- **6.3 运行诊断和告警已上线**：[运行诊断与告警](operational-monitoring.md) 记录私有聚合报告、检查阈值、隔离探针及恢复责任。阶段 7 候选与发布暂排在 AUTH-P0 与其余 M6 治理之后；此轮仅设计，不启动新的长稳任务。继续时固定最终 Central-only 候选提交，完成三浏览器、实际 24/72 小时、获准真机及独立安全复核，较早构建的长稳不能替代最终候选。真实写入、证书切换与正式发布保留各自授权记录，永久删除只做模拟。

## 1. 里程碑与依赖

> 以下历史任务涉及的已退役 Local、combined 及其测试工具，源码链接固定在退役前的 `3de0629`，仅供追溯。

2026-12-05 决定将 Central 作为统一入口，把 Local 纳入运行环境。6.2 通过后先完成本机目标接入，6.3 和阶段 7 以统一部署为候选。旧 Local 及 combined 流程用于迁移期兼容和回退。[统一工作台本机接入](central-local-target.md)

下表为单名熟悉项目的全栈开发者的初步净开发估算，包含对应的合成验收和文档。长稳运行、真实设备、外部评审和授权等待单独排期。0.1 完成后按实际差距调整估算。按子任务交付，数据库版本号在实现时从实际主分支顺延。

| 阶段 | 可验收的结果 | 前置 | 建议顺序与估算 |
| --- | --- | --- | --- |
| 0 基线与发布入口 | 能复现当前界面、隔离边界和单实例 7002 升降级 | 现有 main | 首先，2–4 人日 |
| 1 Socket 所有权 | 可信登记覆盖自助、人工核准、重连与 Local 预留 | 0 | 优先，4–7 人日 |
| 2 数据作用域与事务 | 操作按账户归类，未知操作可核对，审计与实际状态一致 | 0、1 | 优先，5–8 人日 |
| 3 凭据与恢复 | Local 推送安全迁移，双库整包加密并可恢复 | 0。联调恢复使用 2 的新库 | 4–7 人日 |
| 4 开户、停用与离职 | 企业邀请开户，离职后的授权无法随旧备份恢复 | 1、2、3 | 4–7 人日 |
| 5 契约和工作台解耦 | 弱网退出及审批共用业务流程，旧 API 和 Local 视觉回归通过 | 退出依赖 0，操作核对依赖 2，各接口随功能补文档 | 4–7 人日 |
| 6 并发与观测 | 在相同负载上证明性能改动有效且撤权及时 | 基线采样在 0。优化在 1、2、5 后 | 4–7 人日 |
| 7 候选与交付 | 从干净环境恢复，验证正式候选并记录剩余授权 | 0–6 | 2–4 人日，另计完整 24/72 小时时窗 |

单人执行建议先完成 0，再解决弱网退出（5.1），依次推进 1、2、3、4、5 余项、6、7。Local 已启用推送的部署可在 0.2 后提早进行 3.1 的隔离迁移演练。首次公司试点优先验收 Socket 归属、操作一致性和恢复。组织共享、公众注册、独立身份提供方及集群部署按架构方案第 8 节的需求触发。

## 2. 子任务与交付标准

### 阶段 0　冻结对照样本与建立可恢复入口

| 子任务 | 改动位置与输出 | 通过条件 |
| --- | --- | --- |
| 0.1 复用现有夹具，补齐组合场景 | 从 [Central 目录](../tests/test_catalog_queries.py)、[自助登记](../tests/test_self_enrollment.py)、[共享登录](https://github.com/wanguo99/codex-rc/blob/3de0629c710c5016c95f3ba212c0bd19cadbc10d/tests/test_combined.py) 和 [Unix 传输](../tests/test_transport.py) 提取最少共用数据。添加“绑定的 Local 所有者＋普通用户＋未绑定管理员、相同线程及请求 ID、两个独立模拟上游”的 combined 验收。记录已覆盖项、差距和已有 Local 截图。 | 现有成功流程继续通过。两个上游各有可检查的 RPC 调用记录。无目标的新用户上游调用为零，管理员开户后也无法读取他人的目录。基线能单独运行，后续步骤只新增缺失断言。 |
| 0.2 实例互斥与 combined 运维 | 扩展 [CLI](../backend/codex_rc/cli.py)、[启动器](../backend/codex_rc/__main__.py)、[双模式验证](https://github.com/wanguo99/codex-rc/blob/3de0629c710c5016c95f3ba212c0bd19cadbc10d/scripts/verify-dual-mode.py)。覆盖 install、doctor、update、rollback、双 readiness 和绑定配置。启动锁覆盖 Local/Central 单模式与 combined 并发使用相同私有数据的情形。为旧版进程无锁的首次升级建立受控交接。 | 临时私有目录可干净安装、升级、回退。两个实例误用同一状态目录时，后者在迁移或改写在途状态前退出。只读诊断不会把操作改成 unknown。不同私有目录下两种独立部署照常并行。 |

阶段基准记录构建提交、v1/v2 契约、数据库版本、两套前端入口、同负载样本、恢复耗时及上一可运行构建。误用保护在启动前核对。端口、数据目录或实例锁冲突均需明确提示。

### 阶段 1　Socket 身份与环境所有权

| 子任务 | 改动位置与输出 | 通过条件 |
| --- | --- | --- |
| 1.1 定义可信归属与兼容迁移 | 扩展 [TargetRegistry](../backend/codex_rc/server/registry.py)、[可信主机配置](../backend/codex_rc/server/trusted_hosts.py)、[Central 迁移](../backend/codex_rc/server/repository.py)。定义部署侧的主机标识、已核验别名、用户/路径及绑定所有者。盘点旧环境为已确认、明确冲突、待核验。支持只读预检。 | 两个不同 Linux 用户的独立 Socket 可登记。同一已核验 Socket 的两个别名不能分配给不同 Web 用户。归属不明条目保留数据及可核对原因。预检不发起 SSH、不改旧库。 |
| 1.2 预留 Local 并覆盖全部登记入口 | 在 [combined](https://github.com/wanguo99/codex-rc/blob/3de0629c710c5016c95f3ba212c0bd19cadbc10d/backend/codex_rc/combined.py) 传入本机预留关系。[人工核准](../backend/codex_rc/server/provision.py)、[自助登记](../backend/codex_rc/server/environments.py)、[目标连接](../backend/codex_rc/server/runtime.py) 共用检查。多用户公司策略以受信部署配置显式启用。登记、连接、恢复到新机都检查归属。 | 其他用户认领本机已预留 Socket 时模拟拨号次数为零。并发登记只产生一份有效绑定。同一所有者的合法回访及原 Local 模式正常。主机公钥变更停止该连接并提示复核，其他环境仍可用。 |
| 1.3 贯通 HTTP、WSS、通知与审批 | 复核 [目录](../backend/codex_rc/server/catalog.py)、[审批和原生操作](../backend/codex_rc/server/controls.py)、[推送（历史）](https://github.com/wanguo99/codex-rc/blob/c2e63a564a4b083813d7f1af856a0dc41d610cc4/backend/codex_rc/central/notifications.py) 的调用方授权。在新策略启用时用同一已核验绑定。保留读后及发送前复核。 | 矩阵 A–D 通过。旧代次的读取、游标及通知不能出现在新环境。被撤权前已发出的写入能核对。终端侧已完成的请求不会被再次回答。 |

部署策略先报告当前配置差异，再对已确认环境启用。曾明确冲突的授权在回退时仍应保持禁用。根据撤权记录选用兼容构建或前向修复。

### 阶段 2　操作记录、数据归属与审计

| 子任务 | 改动位置与输出 | 通过条件 |
| --- | --- | --- |
| 2.1 增量迁移和授权查询 | 修改 [Central 数据仓库](../backend/codex_rc/server/repository.py)、[操作日志](../backend/codex_rc/server/controls.py)，复用 [账户识别](../backend/codex_rc/usage.py)。增加账户作用域、发起设备、发起代次和相应索引。逐项核对 history、recent、record、review、blocked 检查和游标签名。 | v11 副本升级保留全部旧记录及旧未知操作保护。同账户换设备或重连仍可按既有权限核对。同目标换 Codex 账号后新列表不混入旧记录。未知账户、无稳定账户标识、离线和迁移中断均有回归。 |
| 2.2 单事务状态及审计 | 调整 Central 的 begin、finish、confirmed_interaction、connection_lost、review。Local 的 [Operations](https://github.com/wanguo99/codex-rc/blob/3de0629c710c5016c95f3ba212c0bd19cadbc10d/backend/codex_rc/operations.py) 和 [写请求收尾](https://github.com/wanguo99/codex-rc/blob/3de0629c710c5016c95f3ba212c0bd19cadbc10d/backend/codex_rc/web.py) 映射同一状态规则。在 1.2 确认两个入口指向同一真实环境时，对同一原生待办在发送前认领并持久标记在途结果，覆盖换模式与重启。给账号创建、停用和目标撤权补齐业务事务内的审计事件。记录实际状态、内部主体、设备及关联操作 ID。 | 快速原生确认、重复完成、断线和服务重启下，实际状态与审计相符，同一次迁移有且只有一条有效记录。成功写入上游后本地失败时保持可核对，自动重发次数为零。 |
| 2.3 核对、保留与审计导出 | 为用户保留受授权的历史未知操作核对入口。设置可配置审计保留时长和容量告警。按事件序号支持脱敏、可重试的增量导出。审计访问权与会话访问权分别校验。 | 同一请求重复导出可去重。恢复或清理不会删除未核对状态。临界容量有诊断。审计、错误与导出内不含口令、SSH 密钥、问题答案、正文或终端输出。 |

先在隔离副本比对数量、外键和作用域分布，再做老客户端读写与回退。迁移后新增操作、撤权记录必须纳入回退方案。测试中人工核对不会把 unknown 改报为 confirmed。

### 阶段 3　凭据与备份

| 子任务 | 改动位置与输出 | 通过条件 |
| --- | --- | --- |
| 3.1 加密现有 Local 推送资料 | 修改 [Local 通知（历史）](https://github.com/wanguo99/codex-rc/blob/c2e63a564a4b083813d7f1af856a0dc41d610cc4/backend/codex_rc/notifications.py)、私有配置及迁移。参考 [Central 通知（历史）](https://github.com/wanguo99/codex-rc/blob/c2e63a564a4b083813d7f1af856a0dc41d610cc4/backend/codex_rc/central/notifications.py) 的认证加密和对象绑定。对迁移前快照、SQLite 临时/日志文件及旧备份制定受控留存和清理办法。 | 使用合成旧库，迁移前后 VAPID 公钥一致，订阅和静音设置可用，新持久化记录不含原 PEM 或订阅秘密。缺密钥、错密钥、只迁移一部分、重复运行均不会覆盖可恢复数据。推送未配置的安装仍可启动。 |
| 3.2 密钥版本和轮换 | 扩展 [凭据库](../backend/codex_rc/server/vault.py) 和 [密钥检查](../backend/codex_rc/server/config.py)。将 SSH 目标密钥、凭据库主密钥、会话摘要密钥、备份恢复密钥的用途和轮换影响分别记录。对凭据库主密钥实现有版本的分批迁移，旧版本解密范围和到期由密钥清单控制。 | 错误密钥和绑定变更验证失败。轮换中断后按版本续做，候选 SSH 密钥和保存的密码仍归原所有者。会话摘要密钥的变更有显式设备失效及关联数据处置流程。 |
| 3.3 combined 双库备份与恢复 | 扩展 [Central 备份](../backend/codex_rc/server/backup.py) 与 [部署工具](../backend/codex_rc/cli.py)。可短暂暂停 RC 新变更、收敛在途操作后取双库一致快照。清单登记配置引用、密钥版本和授权水位。支持完整归档认证加密，恢复密钥独立保管，旧格式只在私有目录读取迁移。 | 中断或错密钥不会发布半成品。在新目录恢复不会改动活动实例。新实例保留目标、提示词和原绑定，旧设备失效、未知操作不重放。核对恢复时间、允许的最大数据丢失窗口和快照之后的撤权。 |

### 阶段 4　多用户开户和离职

| 子任务 | 改动位置与输出 | 通过条件 |
| --- | --- | --- |
| 4.1 定向邀请和账号恢复 | 扩展 [Central 认证](../backend/codex_rc/server/auth.py)、[用户 API](../backend/codex_rc/server/web.py)、[用户管理界面](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/app/CentralTools.vue)。沿用管理员开户。新增限时、单次、可撤销邀请，用户自行设密。管理员发起恢复时使用独立用途的一次性凭据及审计。提供公司配置的随机初始口令策略、记住登录策略、哈希参数升级和设备名称/活动时间。 | 并发消费同一邀请只创建一个用户与一个空工作区。过期、撤销、已占用名均保持状态一致。注册后无 Local 授权、无目标连接。恢复或改密撤销旧设备及相关投递。现有账号、Cookie 策略和旧开户 API 按其配置工作。 |
| 4.2 暂停、离职与移交 | 在账号、绑定、运行时及通知模块增加可重入的离职处理和持久撤权记录。覆盖已在线连接、正在核验的登记、未决操作、待投递通知及已保存凭据。平台管理员的接替与最后一个管理员保护需有独立的应急恢复步骤。 | 暂停后原设备立即失权。离职流程在任一步中断均可续办。接手人以新目标和新凭据登记，只看到授权数据。同机其他用户的连接保持可用。模拟 Daemon 未收到中断、归档或删除。 |
| 4.3 恢复后对账 | 给 3.3 的恢复增加独立撤权记录或受信最新身份清单的核对。新实例只在授权对齐后才开放相应目标。将未解决冲突展示给部署维护者，留最少元数据。 | 快照之后离职、撤设备、撤目标三类变化均不会被恢复成有效授权。重复对账幂等，缺失撤权资料时恢复副本保持隔离，仍可完成脱敏诊断。 |

### 阶段 5　API 契约与前端分层

| 子任务 | 改动位置与输出 | 通过条件 |
| --- | --- | --- |
| 5.1 优先统一退出 | 从 [LocalWorkspace](https://github.com/wanguo99/codex-rc/blob/3de0629c710c5016c95f3ba212c0bd19cadbc10d/frontend/src/LocalWorkspace.vue) 和 [RcApp](../frontend/src/app/RcApp.vue) 提取同一退出流程。区分界面已锁定、后台撤销已确认及需重试。两个模式沿用一次登录。 | 断网前后分别模拟“服务端已收到、响应丢失”和“服务端未收到”。两边不能把未确认显示为成功，重连能验证。另一标签页已换身份时不会撤销新设备。 |
| 5.2 明确 HTTP/WSS 合同 | 更新后端声明、[契约导出](../scripts/export-openapi.py)、[错误处理](../frontend/src/api.ts) 及生成类型。补 Cookie、设备头、Origin、授权范围、作用域和错误码。单列 WSS 事件结构、版本及快照/增量恢复。CI 对比上一发布的契约再核对当前生成文件。 | 老客户端保留可用路径、字段、返回类型。公开端点显式标记。新客户端能区分过期身份、旧代次、未知写入和单目标暂时离线，分别使用请求 ID 与操作 ID 排障。 |
| 5.3 共用审批、核对及数据清理 | 按身份、读取、命令收窄 [适配器接口](../frontend/src/adapters/ports.ts)。复用 [命令状态](../frontend/src/workspace/commandStore.ts)、[草稿](../frontend/src/workspace/draftsStore.ts) 和已验收 Local 组件。将标签和已读关联迁入身份作用域缓存，支持清理本设备数据。以提示词 CAS 作为后端业务异常与 HTTP 映射解耦的样例。 | Local 与 Central 复用同一行为测试。多请求叠窗只关闭已解决项，控制器不拼业务 URL，换用户不继承旧标签和草稿。桌面及 320px 截图与认可基准核对，Central 环境管理仍可达。 |

### 阶段 6　并发与运行指标

| 子任务 | 改动位置与输出 | 通过条件 |
| --- | --- | --- |
| 6.1 建立端到端测量 | 在 [Local 负载](https://github.com/wanguo99/codex-rc/blob/3de0629c710c5016c95f3ba212c0bd19cadbc10d/scripts/soak.py)、[Central 负载](../scripts/soak-asgi.py) 和隔离浏览器中分别测真实观察点。收集目录首屏、审批事件到浏览器可见的 P50/P95/P99、数据库等待、事件循环延迟、429、重连时间、未核对操作数、CPU 和 RSS。 | 每次记录构建、硬件、负载、样本数、时长及故障时间。提供单位、分母和原始脱敏结果。浏览器测得的可见时间与 ASGI 模拟响应分开记录。 |
| 6.2 只优化已测热点 | 重点核对 [目录聚合与 WSS](../backend/codex_rc/server/catalog.py)、[读预算](../backend/codex_rc/server/budget.py) 和 SQLite 临界区。按所有者合并变更计算，单设备发送前核权。正常目标优先呈现，慢目标稍后完成。测量后决定批量查询、索引或把完整事务移出事件循环。 | 同协议、负载及硬件下比较至少三轮基准和候选。正常目标首屏不等待人为延迟的目标。有界预算、设备撤权及异常后配额释放仍通过。按第 3 节目标记录改善或撤回无收益改动。 |
| 6.3 运行诊断和告警 | 保留 live/ready 语义，增加受限的聚合指标与隔离只读探针。监测目标连通、WSS 断线、备份新鲜度、未知操作积压、证书有效期和单实例锁异常。记录负责人及恢复步骤。 | 单目标离线不会使整站失去 ready。探针能发现“首页可用但隔离目标事件持续未送达”，诊断不泄露其他用户对象、路径、正文或凭据。 |

### 阶段 7　候选与发布

1. 固定提交、依赖锁、构建指纹、配置格式、数据库与密钥版本。在干净环境用仓库命令安装 3 种启动配置。检查升级、回退、整包恢复和恢复后撤权对账。
2. 在同一候选上完成三浏览器、双客户端、隔离 SSH/FRP 网络故障与真实时长长稳。按正式计划做 24 小时基准、最终候选实际 72 小时。中途修复后记录受影响场景和重新起算的验收。保留真实 Android/iOS、独立安全复核和已授权真实目标验收单。
3. 根据当前部署授权更新本账号的 `7002` 用户服务，验证回环、LAN、FRP HTTPS、Central readiness、HTTP/WSS 认证、统一首页、管理员的本机目标权限和普通用户的远程目标隔离。旧 Local 与 combined 的 readiness、模式切换和回退使用隔离环境验证。现网保留单入口，`7003` 维持已退役状态。真实测试账号与获授权目标另行登记。正式稳定版、许可证、真实迁移和证书切换依原发布门槛决定。[原计划第 11.5 节](frontend-unification-plan.md#115-候选版本到正式版本的剩余验收) · [正式发布清单](release-checklist.md)

## 3. 核心验收矩阵

| 场景 | 观察点和预期结果 | 主要阶段 |
| --- | --- | --- |
| A 两用户、两 Socket、相同原生 threadId 和 requestId | 分别断言 HTTP 目录、消息、WSS、推送接收者和两份模拟 RPC 记录。一次明确审批只投递给对应上游一次。另一用户和平台管理员查不到该目标数据。 | 0、1、5 |
| B 同物理机、两个 Linux 用户。同 Socket 的已核验别名 | 前者可各自登记，后者在其他所有者认领时被拒绝。包含 combined 的本机预留、人工批准、自助登记、重连、两请求竞争及原所有者回访。 | 1 |
| C 同 Socket 换 Codex 账户、同账户正常重连 | 换账户作废旧代次、草稿、待办及分页，操作元数据不混入新账号。正常重连仍可核对原操作。缺乏稳定标识时只有安全的临时视图。 | 1、2、5 |
| D 撤权与慢读取/发送竞争 | 读取中撤授权，迟到正文被丢弃。发送前撤权则上游写入为零。发送后失联保留 unknown。慢客户端不影响其他用户。 | 1、2、6 |
| E 多设备与原终端同时处理 | 模拟终端先回答及 Web 先回答两种顺序。增加同一所有者从 Local 与 Central 对同一已核实上游的待办并发提交，检查该 RC 对同一请求只投递一次，重启遇未知结果先核对。红点只在该请求结束后清除，操作状态和审计一致。 | 1、2、5 |
| F 开户、换身份与弱网退出 | 邀请消费一次，初始工作区空。验证绑定用户单次登录、普通用户和未绑定管理员隔离、断网退出、同浏览器换人后旧通知和标签不出现。 | 4、5 |
| G 旧库升级、恢复及凭据轮换 | 夹具包含旧设备、无账户范围操作、旧推送密钥、移交后目标、停用账号、未知操作。从旧库和旧备份恢复，核对授权水位、未知记录与密文可用性。 | 0、2、3、4 |
| H 容量、长稳和故障 | 复用历史样本的 5 用户、10 环境、1,000 条目录元数据、10 个逻辑客户端。追加同用户多设备、阶梯增载、一个慢 SSH 目标和隔离网络中断。区分模拟客户端与实际浏览器。 | 6、7 |

容量评审先使用同机三轮对照。既有 U7.3 的约 20 秒样本中，Central 目录 P95 约 563 ms，仅作历史参考。建议在 0.1/6.1 固定实验预算：未注入故障时隔离错误、重复写入和非预期失败均为零。目录与审批 P95 相对基线回归超过 10% 时复测并解释。P99、空载/峰值内存及恢复时间一并报告。最终容量承诺、恢复时间目标和数据丢失目标，由实测结果和业务要求确定。[历史性能记录](frontend-unification-progress.md)

## 4. 每次交付的检查与交接

1. 从第一个未完成子任务接手，核对分支和工作区。选择矩阵对应行，先运行已有夹具。对新增失败场景增加最小回归测试，修复后重跑该场景及受影响的双模式测试。协议变化用目标 Codex 实际生成的 schema 核对。[协议检查](../scripts/verify-protocol.py)
2. 按改动面使用下列仓库命令。完整候选按 CI 执行所有检查，包括锁定依赖审查、OpenAPI 和 TypeScript 重新生成校验、前端格式、三浏览器和生产构建。涉及迁移、权限及操作状态的变更，增加从最近发布版本制作的合成旧库往返验收。

   ```sh
   PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -v
   .venv/bin/ruff check backend tests scripts
   .venv/bin/ruff format --check backend tests scripts
   PYTHONPATH=backend .venv/bin/python -B scripts/export-openapi.py
   npm --prefix frontend run api:generate
   npm --prefix frontend run test:domain
   npm --prefix frontend run format:check
   npm --prefix frontend run build
   PLAYWRIGHT_BROWSER=chromium npm --prefix frontend run test:browser
   PLAYWRIGHT_BROWSER=firefox npm --prefix frontend run test:browser
   PLAYWRIGHT_BROWSER=webkit npm --prefix frontend run test:browser
   ```

3. 在当前计划末尾追加交接记录，写明通过与未通过的场景、构建、脱敏证据和下一项。验收通过后提交到本地 `main`。需要更新服务时使用[本地发布入口](shared-release.md)直接构建单文件、备份、切换和验收，补记部署与回退点。远端同步只在用户另行要求时执行。仅测试或文档的子任务记录其与已部署构建的关系。出现失败时修复并重新验证当前子阶段。
4. 真实验收分开登记账号所有者、目标、允许动作和时间窗。隔离测试会话中的真实写入、真实密钥/授权迁移、切换生产备份恢复点、真实公网证书及正式发布需相应授权。永久删除只模拟。所有验证保持其他 Linux 账号、真实会话文件和共享 Codex Daemon 的既有运行状态。

### 按失败类型选择回退

| 观察到的故障 | 恢复动作与复核 |
| --- | --- |
| 前端或契约回归，数据库未变化 | 恢复上一已测静态构建及对应的指纹资源。用旧客户端与当前后端验证 Central 登录、按授权读取本机或远程会话和已知操作查询。 |
| 实例启动失败或端口冲突 | 恢复之前的 RC 启动配置和兼容构建，校验数据目录、所有者映射、单实例锁和对应启动模式的 readiness。保留当前用户已授权的 FRP 映射。 |
| 库或密钥迁移失败 | 暂停相关写入与投递，保留失败副本并核对迁移检查点及密钥清单。使用能读取新格式的回退构建或前向修复，恢复快照前按授权水位及进行中的操作对账。 |
| 归属变化或权限核验失败 | 隔离有疑问的绑定并保留其记录，其他目标继续服务。部署者验证新绑定后重新接入，再用两个用户核对目录、通知和模拟上游写入次数。 |
| 性能超预算 | 还原本次查询、缓存或事件分发改动，保持逐设备授权和投递前复核，重复同一负载确认指标恢复。 |

### 交接记录

| 日期 | 子任务与状态 | 证据、发布与回退点 | 下一步 |
| --- | --- | --- | --- |
| 2026-12-05 | 设计与排期已编制，实施待开始 | 源码基线 `d24e834`，现网发布依据见[共享登录交接](frontend-unification-progress.md)。原有专项测试与候选记录仅作对照。 | 0.1 先复用两用户和 shared-login 夹具，补齐同一用例中的两个模拟上游及投递计数。 |
| 2026-12-05 | 0.1 已验收 | [组合入口基线](https://github.com/wanguo99/codex-rc/blob/3de0629c710c5016c95f3ba212c0bd19cadbc10d/tests/test_combined_isolation.py)通过实际 ASGI 登录、开户、首次改密、目录、消息、WSS、手工审批与重试。两个用户各有一个模拟上游，原始 threadId 和请求 ID 相同；两侧答复计数分别为 1 和 0。无目标新用户访问时创建的上游连接为 0，未绑定管理员仅有开户权限和自己的目录。全量 Python 213 项、Ruff 检查和格式校验通过。仅增加测试，7002 运行构建仍为 `a3ab2c9`。 | 0.2 实例互斥、诊断与 combined 发布回退。 |

0.1 可单独运行 `PYTHONPATH=backend:tests .venv/bin/python -B -m unittest test_combined_isolation`。沿用 [U7 的 Local 截图对照与短时负载数据](frontend-unification-progress.md#u73-性能和可维护性对照2026-12-05)，视觉基准为用户确认的 `6fdc465`。本次两个上游使用独立的内存协议传输，Unix Socket 帧和连接生命周期另由 [传输测试](../tests/test_transport.py)覆盖。物理 Socket 别名、跨模式同一原生请求认领、真实推送投递与长稳将在对应阶段验收。

| 日期 | 子任务与状态 | 证据、发布与回退点 | 下一步 |
| --- | --- | --- | --- |
| 2026-12-05 | 0.2 开发与隔离验收通过 | 三种启动模式在打开数据库前取得私有目录锁，HTTPS 先绑定全部地址。[管理测试](https://github.com/wanguo99/codex-rc/blob/3de0629c710c5016c95f3ba212c0bd19cadbc10d/tests/test_combined_management.py)在临时 Home 验证独立注册、双库备份、升级、失败后的指针恢复及回退，systemd 调用使用替身。[进程演练](https://github.com/wanguo99/codex-rc/blob/3de0629c710c5016c95f3ba212c0bd19cadbc10d/scripts/verify-dual-mode.py)启动真实 HTTPS 与模拟 Unix Socket，验证新旧 combined 构建及两套独立模式、双 readiness、同数据不同端口冲突、旧版监听冲突。冲突时 submitting 保留；诊断中 awaiting_confirmation 保留；真正接手后遗留操作进入 unknown。独立登录与共享登录各用自己的浏览器 Cookie 容器，修正早期混用所致的回退断言失败后通过。全量后端 216 项及 Ruff 通过。基于 `a3ab2c9` 的现网回退路径已在隔离目录验证。 | 先更新当前账号 7002 并复核，再处理 5.1 弱网退出。 |
| 2026-12-05 | 0.2 已发布到当前账号的 7002 | `ce6bbb7` 独立构建、类型检查、216 项后端回归及用户单元校验通过。确认两个操作库无在途写入且 RC 无活动出站 TCP 连接后，备份双库，沿用已有 combined 单元及固定账号绑定升级。回环、LAN 和 FRP 的 v1/v2 readiness、两入口首页构建、认证边界及 WSS 拒绝均通过；LAN/FRP 浏览器验证未登录访问 Local 会进入 Central 登录页。7003 已退役，FRPC 与原 Codex Daemon 的进程号连续。回退点 `a3ab2c9`。 | 5.1 共享弱网退出流程。 |
| 2026-12-05 | 5.1 弱网退出开发与隔离验收通过 | 两个工作台共用设备限定的退出流程。在结果未确认时立即锁屏，刷新后保持锁定；网络恢复先查询，原设备仍在线时只能手动重试。另一标签页更换身份后需用户选择继续，迟到的退出响应不会清除新 Cookie。v1/v2 OpenAPI 与前端类型已同步。[浏览器夹具](../frontend/tests/logout.mjs)覆盖“请求未到”“回包丢失”和换身份，[后端测试](https://github.com/wanguo99/codex-rc/blob/3de0629c710c5016c95f3ba212c0bd19cadbc10d/tests/test_combined.py)覆盖独立 Local、共享 Local 和 Central。217 项后端测试、契约生成、7 项领域测试、格式、类型检查及生产构建通过。Chromium、Firefox、WebKit 的弱网、原 Local 与 Central 完整交互、独立 HTTPS 共享登录回归均通过。 | 发布至 7002，然后实施 1.1 的可信归属清单与只读预检。 |
| 2026-12-05 | 5.1 已发布到当前账号的 7002 | `1b53e57` 独立发布树复跑 217 项测试，保留旧指纹静态资源。备份后按原单元串行切换，回环、LAN/FRP 双 readiness、首页资源、HTTP/WSS 边界与浏览器登录入口均通过。回退点 `ce6bbb7`。退出与换账号的写入验收均采用合成账号，线上验收仅使用公开入口和未认证边界。 | 1.1；现网两个原有待核准申请的真实归属需部署者核验，记录与模拟验收分开。 |
| 2026-12-05 | 1.1 可信归属定义与迁移前盘点已验收 | 新增部署者私有清单、固定 SSH 主机身份和路径别名校验、`check-socket-owners` 只读命令。[回归测试](../tests/test_socket_ownership.py)核对同机两用户、跨地址及路径别名的重复认领、主机密钥变化、待核准申请和逐字节不变的旧库；夹具按正式可信主机文件权限修正后通过。全量后端 220 项及 Ruff 通过。按用户确认，现网仅使用只读快照预检，得到 2 条待核验申请、0 个有效绑定，库文件修改时间相同。没有主机归属清单时保持待核验。此步交付运维 CLI，无需切换 7002 进程。 | 1.2 在隔离库验证明确启用的归属检查、Local 预留与全部登记入口；真实绑定另行授权。 |
| 2026-12-05 | 1.2 严格归属与 Local 预留已在隔离环境验收 | 操作者可离线、原子启用清单；默认 v11 数据库沿用原格式。只有显式启用才升级至 v12。人工核准、自助登记、握手后登记、已有目标连接及 combined 启动使用同一份归属。独立连接并发从两个已核验别名只认领一份绑定；普通用户尝试登记预留的 Local 目标时模拟拨号数为零；同机另一 Linux 用户仍可登记。用故意不匹配的工作区验证事务失败不升级，用临时私有备份验证 v12 恢复后仍拒绝跨用户核准。全量 224 项测试、Ruff 与格式通过。真实绑定保持待授权。 | 发布兼容代码，保持现网 v11 和两个待核准申请，然后进行 1.3。 |
| 2026-12-05 | 1.2 兼容代码已发布，真实归属仅预检 | 7002 使用发布 `b4223c3`，回退点为 `1b53e57`。独立构建与 224 项测试通过。发布前后逐行对照现网申请和绑定，两个待核准申请内容相同，数据库仍为 v11。回环、LAN、FRP 的双 readiness、首页、认证、WSS 边界和退役端口均通过，FRPC 和共享 Daemon 进程连续。启用真实策略及目标连接需单独授权。 | 1.3 读写边界、推送、旧代次与授权撤销的模拟验收。 |
| 2026-12-05 | 1.3 端到端授权已在隔离环境验收 | Central 目录中的管理权限反映实际 Socket 认领。读取同时核对连接所有者和工作区；推送投递复核连接与同步状态，离线通知关联原始连接操作。将 [Central 目录、审批、WSS 与推送套件](../tests/test_catalog_queries.py)放在已启用严格归属的隔离库中运行。慢读取中换账户丢弃正文，重连后旧游标和旧通知失效，另一目标继续工作。两用户分别订阅时仅匹配设备收到模拟推送。原有撤权前后读取与发送、原生终端已解决请求、组合隔离基线共同通过。全量 226 项后端测试及 Ruff 通过。 | 发布兼容代码后推进 2.1；真实 SSH 与推送端到端验收仍按授权单独安排。 |
| 2026-12-05 | 1.3 已发布到当前账号的 7002 | 版本 `1836449` 独立构建和 226 项后端测试通过；回环、LAN、FRP 的双 readiness、HTTP/WSS 和登录入口通过。与发布前逐行比对确认真实申请、绑定和库版本一致，回退点为 `b4223c3`。 | 2.1 先在 v11/v12 隔离副本验收账户作用域迁移。涉及真实数据迁移和回退的发布另行登记。 |
| 2026-12-05 | 2.1 操作归属迁移及隔离验收通过 | 使用线上构建 `1836449` 在临时目录生成 v11 合成库，升级到 v13 后原未知记录及外键完整，旧构建明确拒绝打开 v13。另从 v11/v12 在迁移中途注入失败后逐列核对原记录并重试成功。[迁移测试](../tests/test_web_accounts.py)和[双模式后端套件](../tests/test_catalog_queries.py)覆盖更换设备、重连、切换账号、分页、无稳定标识、离线核对和禁止自动重发。229 项后端测试和 Ruff 通过。7002 仍运行 `1836449`，真实环境申请仅做只读预检。 | 2.2 开发单事务审计和跨模式的原生待办认领。v13 上线涉及切换生产数据库恢复点，单独授权后发布。 |
| 2026-12-05 | 2.2 状态审计及双入口待办认领隔离验收通过 | Local 和 Central 的操作状态与审计同事务提交。开户、停用和目标撤权的审计失败会撤销对应业务修改。使用上一构建 `c884d38` 制作 v13 夹具升级到 v14，两次启动仅生成一条未知状态审计。模拟上游已收件而本地审计失败、原生确认早于 HTTP 返回和重复核对均通过。[共享入口测试](https://github.com/wanguo99/codex-rc/blob/3de0629c710c5016c95f3ba212c0bd19cadbc10d/tests/test_shared_interactions.py)覆盖 Local 先提交、Central 先提交、并发与重启，两个 RPC 客户端使用不同请求 ID，合计仅首次提交能发送。缺少可关联的原生项目 ID 时提示回原终端处理。全量 234 项后端测试、Ruff 通过。7002 维持 `1836449`。 | 2.3 实施脱敏审计增量导出、保留和容量诊断。生产库恢复点、真实 Socket 绑定继续分开登记。 |
| 2026-12-05 | 2.2 补齐 Web 撤权入口 | 再次对照各撤权入口时，发现 Web 删除环境单独处理目标授权。现将其审计也放入撤权事务。专项 ASGI 回归验证审计失败仍能读取该模拟环境，恢复后撤权生效并只产生一条事件。 | 2.3。 |
| 2026-12-05 | 2.3 审计保留、导出和历史核对已在隔离环境验收 | 部署账号从当前用户的私有数据库只读导出，事件有序且可按流、事件 ID 去重，恢复点冲突和已清理区间可识别。两个模式均可配置保留天数和容量，诊断列出未知操作与临界容量。使用 `cfedfb4` 制作的两份合成旧库连续两次升级，事件 ID 和脱敏导出一致。Central 面板支持按 ID 查询与核对旧未知操作。未取得稳定身份的记录在同一连接后来取得身份时也从普通列表隐藏。237 项后端测试、7 项前端领域测试、契约再生成、格式、生产构建及三浏览器 Local/Central 测试通过。Firefox 回归中的按钮被浮窗遮挡，夹具将按钮滚入可点击区域后通过。HTTPS 进程演练使用模拟上游。 | 3.1 加密 Local 推送私钥及订阅，先在合成旧库验证快照、升级和恢复。7002 维持 `1836449`，真实申请和生产恢复点均未变更。 |
| 2026-12-05 | 3.1 Local 推送加密与离线迁移隔离验收通过 | 使用上一版 `312c605` 创建含真实格式 VAPID 和模拟浏览器订阅的私有旧库。离线迁移后公钥、订阅与静音设置一致，重复迁移只复核。夹具覆盖实例锁、迁移前私有快照、事务中断、WAL 清理、错密钥、缺密钥、跨设备密文替换、部分迁移和在新私有目录使用原密钥恢复。数据库与已检查的 SQLite 日志中未找到原 PEM、订阅地址与认证字段。240 项后端测试、Ruff 通过。操作说明见 [README](../README.md)，现网推送密钥和数据库未迁移。 | 3.2 分批轮换 Central 凭据库主密钥并演练中断恢复。真实密钥轮换另行授权。 |
| 2026-12-05 | 2.1 生产数据库升级已获授权并发布 | 7002 从 `1836449` 升级到 `c884d38`，Central v11 → v13。使用该提交的独立构建和 229 项后端测试。迁移前制作私有双库快照并在副本演练，停写窗口内逐表比对全部既有列，升级后行内容一致。实际两条待核准申请保留、有效绑定为零。回环、局域网、公网 FRP 的 HTTPS、双 readiness、匿名 HTTP/WSS 拒绝和登录入口均通过，独立 7003 仍已退役。共享 Daemon 和 FRPC 进程号前后一致。快照索引在部署账号私有的 `release-checkpoints/pre-v13-1796416710318318540`。 | 现网恢复点由 v11 快照和旧构建组成；v13 产生新写入后优先前向修复，不能直接将旧程序指向新库。其余隔离开发继续。真实绑定、真实密钥迁移、后续生产版本按各自范围处理。 |
| 2026-12-05 | 3.2 密钥版本及轮换隔离验收通过 | v16 记录凭据密钥版本与旧版解密期限。以 `9d6056c` 生成含当前 SSH 私钥、候选和已保存口令的 v15 库，分批中断并续做后仅原所有者可解密。测试覆盖候选或原密钥错误、清单过期和续期、换文件后提交前失败、幂等完成及下一次轮换。Web 会话摘要轮换在同一事务撤销设备、会话和关联订阅，保留用于持久业务数据的原根密钥；备份还原后新摘要仍可验证。只读 `key-status` 及运维说明见 [README](../README.md)。243 项后端测试、Ruff 和格式检查通过。 | 3.3 组合双库一致备份、整包加密和新目录恢复。生产 7002 为经授权的 v13 构建，生产密钥未轮换。 |
| 2026-12-05 | 3.3 双库加密备份与新目录恢复通过隔离验收 | 同时持有两个应用库的写预留后取快照；存在待确认操作即退出。整包认证后发布，独立恢复密钥可在没有运行配置的新目录验证、恢复。上版 `5942993` 产生的 Local v5、Central v16 夹具往返成功。覆盖错误密钥、密文损坏、备份中断、快照后撤权、原设备失效、未知操作与原绑定保留。246 项后端测试、Ruff 及格式通过。小夹具归档 399414 字节，创建并回读 0.013 秒，独立验证 0.005 秒，恢复 0.007 秒；生产 RPO 还取决于备份频率和撤权对账，尚无生产 RTO 承诺。 | 4.1 定向邀请、恢复及登录策略。7002 继续运行已验收的 v13；本阶段使用隔离恢复目录。 |
| 2026-12-05 | 4.1 定向邀请、账号恢复及登录策略通过隔离验收 | Central v17 提供按用途核验的一次性邀请和恢复码。并发消费只产生一个用户、一个空工作区；过期、占名、撤销、跨用途均拒绝。恢复使原设备与其推送失效，新账号无 Local 或目标权限。管理员可生成随机初始密码，部署者可配置记住登录时长。用 `fb0190a` 生成弱参数哈希和真实格式的 v16 Cookie，升级后原工作区和 Cookie 保留、再次登录升级哈希。交互终端随机初始化管理员、设备命名和最近活动均已验证。249 项后端测试、7 项前端领域测试、契约生成、Ruff、格式、构建、三浏览器邀请签发/撤销/设密、隔离 HTTPS 和共享认证通过。 | 已获授权备份并升级当前用户 7002 至 4.1，单独记录切换结果；两条真实申请继续只读。下一开发项 4.2。 |
| 2026-12-05 | 7002 已按授权上线 4.1，Central v13→v17 | 当前账号独立发布目录从 `c884d38` 切换到 `8fda420`，保留原用户服务和 7002 双模式入口。发布产物单独构建并通过 249 项后端测试。生产双库加密恢复点 `pre-v17-1796418278984463744` 已校验，在私有副本先演练后切换。迁移前后按原列核对账号、设备、绑定、申请及操作记录；Local 无待加密的 VAPID 或订阅。两条申请保持待审批，已核准绑定仍为零。回环/LAN/FRP 的 HTTPS、两个 readiness、未登录 HTTP/WSS 边界及 7003 退役状态通过。LAN 和 FRP 浏览器打开新版邀请表单后返回，写请求为零。共享 Daemon 与 FRPC PID 均保持原值。 | 下一项 4.2。v13 回退须使用配套的双库恢复点并先核对切换后写入；真实 Socket 绑定、真实账号邀请和操作验收继续单独登记。 |
| 2026-12-05 | 4.2 账号暂停、离职和平台角色交接通过隔离验收 | v18 增加持久撤权记录。模拟在离职事务中途失败，原设备和连接保持有效；重试完整收回目标、密钥、候选、保存口令、设备及投递授权，未决操作进入 unknown。核验中的登记返回 403，另一所有者继续在线；接手人重新登记得到全新目标 ID。模拟上游未收到中断、归档或删除。覆盖最后管理员保护、离线交接、应急新账号和实例锁；上版 `8fda420` 的合成数据库升级后保留账号和设备。251 项后端测试、7 项前端领域测试、Ruff、格式、契约、构建及三浏览器管理页确认与取消路径通过。 | 4.3 恢复后按可信当前授权对账。7002 的已授权部署为 4.1/v17。 |
| 2026-12-05 | 4.3 恢复后授权对账通过隔离验收 | Central 及 combined 新暂存库携带隔离标记。缺少可信当前授权时，应用在连接上游前拒绝启动，维护者可从 CLI 获取脱敏状态。预览报告变化数量及冲突类别；实际解除隔离须持有源和副本实例锁，在同一事务完成双库核对。模拟了备份后离职、撤目标和撤设备，验证新副本收回旧授权、未知操作仍可核对、再次执行零变更。操作水位冲突时两库保持隔离。以前一版 `2235f85` 创建的旧格式 Central 归档完成还原、对账及解除隔离。253 项后端测试、Ruff、格式及隔离双模式 HTTPS 通过。 | 5.1 已验收。接续 5.2 的 HTTP/WSS 契约与兼容性检查；7002 继续运行已授权的 4.1/v17。 |
| 2026-12-05 | 5.2 HTTP/WSS 契约和发布兼容性校验通过 | v1/v2 OpenAPI 登记 Cookie、Origin、设备头、公开操作和对象权限；独立 WSS schema 描述快照、增量和重连。Central 协商设备协议时返回版本，旧客户端继续收到原有事件。客户端保留错误码、请求 ID 和原操作 ID。验证过期身份、旧连接代次、单目标离线及未知操作。CI 以 7002 的 `8fda420` 对比请求与响应，合成删除路由、删除字段、增加必填头均被检出。修正测试客户端修改共用握手头导致的夹具串扰后，253 项后端、7 项前端领域、三浏览器、格式、契约再生成及构建通过。 | 5.3 适配器分层、作用域缓存和本设备清理。现网仍为已授权 v17。 |
| 2026-12-05 | 5.3 审批、草稿与设备缓存通过隔离验收 | Local 和 Central 共用审批提交前的内容与权限复核、分窗组件和会话草稿存储。适配器拆出身份、读取及命令接口。Local 偏好按已验证设备和 Codex 账号隔离，旧未标记数据停留在原命名空间。用户资料支持清除当前设备的工作区缓存和草稿。提示词 CAS 通过领域异常映射，两个 API 保留原有 409 错误码。双身份浏览器验证了在途旧设备请求、只删除当前身份缓存，以及另一身份标记仍存在。253 项后端、7 项领域、三浏览器、构建、格式及隔离 HTTPS 通过。与认可的 Local 截图相比，亮度差大于 16 的像素占比在 1280px 聊天、320px 列表和 320px 交互区分别为 0.03%、0.13%、0.02%。Central 环境管理及逐个处理弹窗通过。 | 6.1 建立浏览器可见时间及双模式负载测量。7002 运行 4.1/v17。 |
| 2026-12-05 | 6.1 端到端测量与合成负载通过 | [测量方法、原始样本和首次结果](enterprise-performance.md)记录目录首行、模拟原生审批到真实浏览器横幅、HTTP 分母和 429、SQLite 写锁等待、事件循环延迟、故障时刻、恢复、未知操作及 CPU/RSS。每种模式 12 次浏览器导航，Local / Central 的审批 P95 分别为 67.5 / 575.0 ms。Central 另用 5 用户、10 环境、1,000 条元数据、10 个逻辑客户端复测，断线、撤设备及旧代次拒绝通过。注入锁占用并核对等待、未知操作及滚动样本分母；254 项后端、格式和隔离 HTTPS 通过。 | 6.2 对照三轮基准与候选，验证单个慢目标对正常目录及交互的影响。 |
| 2026-12-05 | 6.2 并发热点修复及三轮慢目标对照通过 | 心跳超时与真实断开分离。相同范围目录读取合并在途结果，设备独立核权与释放读预算。Central 分目标显示首屏，审批索引可独立更新，分页在首屏范围校验完成后开放。三轮 P95 的中位数，目录由 4070.8 ms 降至 995.6 ms，审批由 3418.0 ms 降至 223.2 ms。18 次导航均先显示正常目标，三轮未发生非预期部分失败或预算拒绝。256 项后端测试、7 项前端领域测试、格式、构建、契约兼容、三浏览器和隔离 HTTPS 通过。 | 根据用户的新架构要求，先将本机接入纳入同一 Central 工作台，再在该部署形态补齐 6.3 诊断及阶段 7 的候选验收。7002 继续运行已授权的 4.1/v17。 |
| 2026-12-05 | Central 统一入口和本机目标通过隔离验收 | Central v19 将运行服务的 Linux 账号作为本机环境接入。一个 Web 账号在同一工作台添加本机或 SSH 目标。平台管理员没有隐含的本机授权，网页不能填写本机 Socket。两个设备在合成 Unix App Server 上看到同一条待办，只提交一次回复并同步关闭。用 v17 夹具验证偏好导入、旧操作核对和防重放，源库哈希一致。258 项后端测试、7 项前端领域测试、三浏览器、类型检查、构建和 API 兼容通过。回环 HTTPS/WSS 验证新入口及旧 URL，断开本机后整站仍 ready，使用预迁移快照回退旧构建通过。 | 7002 当前为旧 combined/v17，LAN 和 FRP 两个 readiness 复核均为 200。切换需执行成对备份和 v19 迁移，两条真实申请继续只读。本机由获授权账号在切换后手动添加。6.3 运行诊断和阶段 7 最终候选验收仍待推进。 |
| 2026-12-05 | 7002 经授权上线统一入口，Central v17→v19 | 当前账号的 7002 用户服务切换到独立构建 `2892c1e`，发布构建通过 258 项后端测试。双库加密恢复点 `pre-unified-v19-1796439947226378242` 已解包校验，使用私有副本演练 v17→v19 并核对原账号、设备、授权、申请与操作。回环、LAN、FRP 使用原 TLS 信任配置通过 Central readiness、静态入口及匿名 HTTP/WSS 拒绝。LAN 和 FRP 的浏览器均验证 `/`、`/?mode=local`、`/central/` 显示同一个 Central 登录页。7003 在三个入口均已退役。两条原有申请逐项比对后均保留待审批，本机绑定数为零，共享 Daemon 的 Socket 和进程、FRPC 进程及旧 Local 库保持原值。 | 登录后由已绑定的网页账号手动添加本机。恢复点仅用于配套的旧 combined 配置与 v17 构建；回退前核对新入口产生的写入。下一开发项为统一部署的 6.3 诊断，阶段 7 的正式候选仍需完成。 |
| 2026-12-05 | 本机快捷入口与 SSH 直接登记通过隔离验收 | 工作台为获授权账号显示「本机（Local）」快捷入口。Central 可配置在可信主机范围内直接用 SSH 认证并登记，原申请可复用连接表单。固定的本机 Socket 和对应的 SSH 主机别名接受同一归属检查。合成测试验证本机和另一 Linux 账号的 SSH 环境共存、拒绝重复目标、拒绝未固定公钥的地址及跨账号读取。259 项后端测试、领域测试、TypeScript 构建、API 兼容及 Chromium 工作台通过。 | 7002 用该服务主机经复核的回环与局域网 SSH 公钥启用直接登记。其他主机根据实际接入范围维护可信公钥。之前的申请继续可查。 |
| 2026-12-05 | 7002 上线本机快捷入口与 SSH 直接登记 | 构建 `35f643e` 通过干净安装的 259 项后端测试。Chromium、Firefox、WebKit 工作台验收通过。用系统 Ed25519 主机公钥校验本机回环与局域网的 22 端口后启用直接登记。切换后的回环、LAN、FRP HTTPS、Central readiness 和匿名 WSS 边界验证通过，LAN 与 FRP 浏览器验收通过。已登记本机目标与现有申请仍在，数据库为 v19，共享 App Server Socket 和 FRPC 进程维持原值。 | 真实 SSH 登录由用户使用自己的凭据发起。需要回退时使用私有检查点 `pre-direct-ssh-1796441052056655908` 的旧配置和发布指针。 |
| 2026-12-05 | 统一连接管理及 Local 管理员权限通过隔离验收 | 侧栏使用单一「连接管理」，普通用户管理远程环境。启动配置支持关闭 Local，只有绑定的管理员能列出和使用本机目标。覆盖普通用户、未绑定管理员、角色降级及禁用 Local 后仍不得通过回环 SSH 接入服务账号。直接 SSH 默认核对系统回环公钥，其他目标使用服务账号的 OpenSSH `known_hosts`，支持精确 IP 和哈希匹配及吊销。261 项后端全量、最终 8 项专项、前端领域、类型检查和构建、三浏览器工作台、API 兼容及隔离 HTTPS/WSS 通过。 | 7002 更新使用同一 v19 数据库。去掉单独的主机清单引用，保留回退文件。局域网 HTTPS 入口照常验证，SSH 按个人 `known_hosts` 的实际内容核验。 |
| 2026-12-05 | 7002 启用管理员 Local 与自动 SSH 信任来源 | 已切换至 `3c28608`，干净安装通过 262 项后端测试。启动配置显式启用 Local，并移除单独的 SSH 主机清单引用。回环默认公钥与上次已核验的系统公钥一致，其他地址读取原个人 `known_hosts`。回环、LAN、FRP 的 HTTPS、就绪状态、匿名 WebSocket 边界和浏览器登录页通过。v19 数据库、现有环境记录、申请、共享 App Server Socket 及 FRPC 保持原值。 | 回退点 `pre-connection-management-1796442163748906474`。LAN IP 在个人 `known_hosts` 中没有 Ed25519 记录，Web 的 LAN 入口正常。实机 22 端口在握手前断开，真实 SSH 登录未验；隔离 SSH 和权限测试通过。 |
| 2026-12-05 | 7002 完成管理员账号交接 | 使用私有恢复点 `pre-admin-handoff-1796442464892198665` 和已校验的 Central v19 备份。创建管理员 `admin` 并设置随机初始密码与首次改密要求，原管理员降为普通用户并撤销原网页登录设备和旧开户凭据。原账户密码、远程绑定、申请与操作记录逐项比对保留。旧本机目标撤权，启动配置授权新管理员，本机连接由管理员改密后发起。私有副本验证初始密码登录、改密前拒绝工作台、改密后本机权限及初始密码失效。线上 LAN/FRP readiness 通过，原 Codex Socket 及 FRPC 进程保持原值。 | 部署构建仍为 `3c28608`，数据库仍为 v19。密码只发给管理员，未进入仓库或交接记录。 |
| 2026-12-05 | 用户管理与自助找回通过隔离验收 | 支持按用户名签发单次注册链接、管理员设置临时密码、普通账号自助注册。Central v20 增加带密钥的恢复码摘要和 Argon2id 辅助答案，支持仅恢复码、仅辅助问题及双凭据校验。管理员找回须包含恢复码。覆盖邀请并发单次消费、已邀请用户名保留、匿名与越权拒绝、首次改密、找回后的设备撤权及恢复备份清理。Chromium、Firefox、WebKit 工作台通过，真实隔离 HTTPS 浏览器验证完成自助注册、找回和旧会话失效。 | 新部署默认关闭自助注册；当前 7002 已获授权在备份验证后升级 v20 并开启。真实账号和环境申请仅做保留性核验。 |
| 2026-12-05 | 7002 上线用户管理与自助注册，Central v19→v20 | 构建 `201960b` 干净安装通过 266 项后端测试。校验 v19 私有恢复点 `pre-account-management-v20-1796444792499963502`，在副本中逐表核对原数据和 Local 所有者再切换。回环、LAN、FRP 的 HTTPS、WSS 认证边界通过，LAN 和 FRP 浏览器验证注册、找回入口及三种找回选项。原环境申请、共享 Codex Daemon 与 FRPC 进程保持一致。 | 7002 启用 `public_registration`。需要回退时先核对 v20 上线以来的账号和撤权写入，再使用对应 v19 回退点。真实账号注册、改密和找回由使用者自行发起。 |
| 2026-12-05 | Windows 原生 Codex 的 SSH 接入通过隔离验收 | Linux 侧通过经固定主机公钥认证的 SSH 通道启动官方 `codex.exe app-server proxy`，并复用现有工作区授权、凭据、会话与审批流程。隔离的真实 SSH 握手和模拟 App Server 验证原 Thread ID、双客户端订阅与待办解决同步、断开后原生客户端继续读取、重复主机及越权拒绝。271 项后端测试、三浏览器登记测试、Linux StreamLocal 与 HTTPS 回归、API 兼容性通过。Central 库沿用 v20。 | 待用户提供 Windows 环境后核验 OpenSSH 默认执行环境、主机 Ed25519 公钥、现有默认后台和同一个测试 Thread。然后按既有流程启用 7002 的 Windows 入口。共享 Daemon 验收使用既有后台，永久删除仍仅模拟。 |
| 2026-12-05 | 7002 启用 Windows 原生 SSH 入口 | 构建 `638a3e4` 干净安装通过 271 项后端测试。Windows 本机核验一台主机的 Ed25519 指纹，Linux 已用固定公钥完成 SSH 握手。Central v20 备份通过校验，回退点 `pre-windows-ssh-1796448578725026636`。回环、LAN、FRP 的 HTTPS 和匿名 API/WSS 边界通过。原有环境申请、服务主机的共享 Codex Daemon 和 FRPC 保持一致。 | 用户通过网页输入自己的 SSH 凭据后，继续核对 Windows 原生 Codex 握手与只读会话目录。若已登记 Windows 目标，回退旧构建前须先处理对应绑定。 |
| 2026-12-05 | Windows 代理握手失败时增加只读分阶段诊断 | 实机 SSH 认证通过后，原代理未完成握手。新实现沿用已认证通道查询 CLI 版本和默认后台状态，分阶段返回固定提示。隔离 SSH 测试覆盖同一认证内诊断、目标状态和大输出边界。33 项专项测试、类型检查与前端构建通过。 | 用户可从 7002 页面再次验证获取诊断。Windows 目标登记和实机会话读取仍待确认。 |
| 2026-12-05 | 7002 上线 Windows 分阶段诊断 | 构建 `096992a` 干净安装通过 272 项后端测试。Central WebSocket 在断线时先释放登记，再等待内部任务结束。组合测试等待正常 ASGI 断开后才退出，两条相关用例各重复六次通过。线上回环、LAN、FRP 的 HTTPS 和匿名 API/WSS 边界通过。Central 仍为 v20，Windows 固定主机公钥、原环境申请、共享 Daemon 和 FRPC 保持一致。 | 用户从 7002 提交 SSH 认证后，按新的诊断结果核对 Windows CLI、默认后台或代理握手。 |
| 2026-12-05 | Windows 代理兼容 npm 与独立 CLI | 实机 SSH 可运行 npm Codex CLI 0.168.0，Windows 本机共享后台已由用户启动并核验为 0.170.0。Linux 侧改用固定 CMD 命令解析 `codex`，代理和诊断共用同一入口。 | 发布后用网页验证原生 SSH 代理、只读会话目录和已有会话状态。 |
| 2026-12-05 | 7002 上线 Windows npm 启动入口 | 构建 `a4544a9` 干净安装通过 272 项后端测试。回环、LAN、FRP 的 HTTPS 和匿名 API/WSS 边界通过。保留 v20 数据库、既有主机指纹与环境申请，Linux 共享 Codex Daemon 和 FRPC 继续运行。Windows 0.170.0 的官方会话目录 schema 包含当前账户和状态库过滤。 | 实机网页登记和会话目录读取取决于用户提交的 SSH 认证。 |
| 2026-12-05 | 7002 通过 Windows 原生实机接入及只读目录验收 | 用户确认网页连接成功。7002 的登记与连接审计均成功，服务进程持有活动 SSH 连接。环境登记前通过 Windows 默认后台的 `initialize` 和当前账户的只读 `thread/list` 探测。 | 同一真实测试会话的双客户端实时同步与交互仍待单独验收。永久删除沿用模拟验收。 |
| 2026-12-05 | 侧栏设置整合及偏好账户核验兼容通过 | 左侧导航提供同级的「连接管理」，窄屏从侧栏抽屉进入。界面和通知归入「设置」。若 `account/read` 未提供完整的 ChatGPT 账户作用域，通过 `accountSession/list` 只读核对唯一活动的托管登录和明确选中的工作区，兼容原偏好作用域。身份仍不完整时，提示显示对应的运行环境。273 项后端测试、7 项前端领域测试、三浏览器 Local 和 Central 工作台、格式检查、前端构建及 HTTP 契约检查通过。 | 发布沿用 Central v20；Windows 网页重新连接后需核对该实机的偏好状态。 |
| 2026-12-05 | 7002 上线侧栏设置及偏好核验兼容 | 构建 `3ade3b6` 干净安装通过 273 项后端测试与 systemd 单元校验。回环、LAN 和 FRP 的 HTTPS、就绪状态和未登录 API/WSS 边界通过，LAN 与 FRP 的浏览器均加载新版入口。沿用 Central v20，保留旧版指纹资源。核对共享 Codex Daemon、FRPC 进程和既有环境申请。 | Windows 已登记目标可用原凭据重新连接。偏好同步的 Windows 实机结果待核验。 |
| 2026-12-05 | 7002 的 Windows 偏好账户提示仍可复现 | 7002 只读核对确认 Windows SSH 连接在线且连接审计成功。用户随后在已连接的 Windows 环境再次看到 Codex 账户与工作区信息不可核验的提示。 | 待核对该 Windows 共享后台的只读账户响应。偏好写入及跨设备读回已通过隔离测试。 |
| 2026-12-05 | 确认 Windows 共享后台未报告已登录账户 | Windows 本机使用同一控制 Socket 进行只读探测。`account/read` 与 `accountSession/list` 均成功，分别返回空账户与无活动托管登录，用户和工作区字段均为空。 | 用 Windows 原生 CLI 显式连接该共享后台，若出现登录流程则由环境所有者登录。登录后的偏好同步仍待实机确认。 |
| 2026-12-05 | Windows 原生 CLI 的后台兼容性检查失败，提供本机登录工具 | 用户在管理员 PowerShell 中遇到 TUI 后台连接检查失败。辅助脚本通过已经实机验证的默认控制 Socket 发起受限的本机 ChatGPT 浏览器登录，不调用会话或 Daemon 生命周期方法。使用模拟 Socket 验证登录成功、现有账户、托管登录、其他认证方式及拒绝非预期授权地址五种情况。本机只读核查验证已有账号时直接结束。 | 真实授权由 Windows 环境所有者完成，登录后的偏好同步待实机核验。7002 的部署版本保持不变。 |
| 2026-12-05 | Windows 实机确认当前提供方无须 OpenAI 登录 | 环境所有者在 Windows 本机运行登录辅助工具，得到 `OPENAI_LOGIN_NOT_REQUIRED`，流程在只读账户查询后退出。此前实机查询也确认共享后台未返回可核验的用户与工作区。 | 按现有账户隔离规则，会话置顶、标签和手动排序仅在当前连接中保留。提供方切换或新增非 OpenAI 账户的持久化作用域需另行决定。 |
| 2026-12-05 | 会话偏好的临时保存说明改为按操作显示 | 未核验账户的临时保存说明移到会话管理、标签编辑和批量整理。手动排序成功后显示短提示。隔离测试确认列表顶部无该提示、临时排序不发送持久化请求，正式偏好的版本冲突继续可见。Chromium、Firefox、WebKit 的 Central 工作台、Chromium 的旧 Local 工作台、7 项前端领域测试与生产构建通过。 | 前端可单独发布，后台凭据与偏好作用域保持现有规则。 |
| 2026-12-05 | 7002 发布按操作显示的会话偏好提示 | 版本 `b6d677f` 的干净发布构建通过 273 项后端测试。先发布带指纹的静态文件，再原子替换入口，保留前一版资源和入口检查点。回环、LAN、FRP HTTPS 及匿名 API/WSS 边界通过，LAN 和 FRP 的浏览器均加载到新版。 | 7002 服务、共享 Codex Daemon 与 FRPC 进程保持运行，Windows SSH 连接发布后仍在线。 |
| 2026-12-05 | 工作台标签浮窗和会话列表底部切换通过验收 | 「设置」和「连接管理」共用浮窗框架，桌面侧栏显示选中项并可切换，手机从抽屉进入。标签支持方向键切换，浮窗内容独立滚动。会话列表底部统一提供「所有会话」和带计数的「待处理会话」，历史通过状态筛选。Chromium、Firefox、WebKit Central 工作台、Chromium 旧 Local 工作台、7 项领域测试和生产构建通过。 | 按前端资源发布流程更新 7002。 |
| 2026-12-05 | 7002 上线工作台标签浮窗与列表底部切换 | 构建 `2ca79cd` 的干净发布包通过 273 项后端测试。发布静态资源并原子替换入口。回环、LAN、FRP HTTPS、匿名 API/WSS 边界和新旧资源读取正常，LAN 和 FRP 浏览器已加载新版。 | 7002 服务、共享 Codex Daemon、FRPC 进程及 Windows SSH 连接在更新后仍在线。 |
| 2026-12-05 | 运行提示与消息内容对齐 | Central 的运行提示和正文共用横向留白，原提示位置及计时继续沿用。Chromium、Firefox、WebKit 分别验证 1280、1600、390 像素下提示与消息区的左缘，旧 Local 工作台和前端构建通过。 | 单独发布静态前端资源。 |
| 2026-12-05 | 7002 上线运行提示对齐 | 从 `786c5c8` 的干净 Git 存档构建前端并发布静态资源，保留上一版入口检查点。回环、LAN、FRP HTTPS 和匿名 API/WSS 边界通过，LAN 和 FRP 浏览器均加载到新版。 | Windows SSH 在线，7002 与共享 Codex Daemon 继续运行。 |
| 2026-12-05 | 刷新后恢复会话通过验收 | Chromium、Firefox、WebKit 验证 Central 恢复桌面历史会话、归档会话、手机当前会话和重名 ID 的正确环境。手机手动返回列表或环境代次变化后保留列表，未加载历史通过已授权目录按 ID 重新核对，无自动恢复后台操作。旧 Local、退出登录回归、7 项前端领域测试、构建、格式检查及 273 项后端测试通过。 | 更新 7002 静态文件并核对 LAN 与 FRP。 |
| 2026-12-05 | 7002 上线刷新会话恢复 | 从 `56f821e` 的干净 Git 存档构建前端，产物与通过测试的版本一致。保留上一版入口检查点。回环、LAN、FRP 的 HTTPS、匿名 API/WSS 边界和新旧文件均通过。浏览器从 LAN 和 FRP 加载并刷新新版。 | 7002、共享 Codex Daemon、FRPC 保持原进程，现有 Windows SSH 在线。 |
| 2026-12-05 | Windows 共享后台额度和目录实机恢复 | [只读额度检查](../scripts/codex-daemon-limits-check.cjs)确认共享后台额度接口要求账户认证。设备所有者完成后台登录并从 7002 重新连接 SSH 后，确认新会话和额度均已显示。隔离测试核对 RPC 范围、错误分类和账户信息脱敏。 | 保留现有共享后台进程。 |
| 2026-12-05 | 已加载会话的显式接入回归通过 | Central 区分远端已加载与当前网页连接已订阅。预览使用原读取接口，用户可为已加载会话点击「接入会话」，以原生命周期接口和账户、目标、代次校验建立订阅。权限入口在接入前禁用。Chromium、Firefox、WebKit 的 Central 回归、旧 Local 回归及后端会话控制专项通过。 | 仅发布 7002 静态前端资源。 |
| 2026-12-05 | 7002 上线已加载会话的接入入口 | 从 `5e877ac` 的干净 Git 存档构建，与已测试产物逐文件一致。发布静态文件并保留上一版入口检查点。回环、LAN、FRP 的 HTTPS、匿名 API/WSS 边界与新旧资产均通过，LAN 与 FRP 浏览器加载新版。 | 已核对问题账号对应的授权 SSH 连接仍在线。RC、FRPC 和共享 Codex Daemon 保持原进程。 |
| 2026-12-05 | 普通账号的显式接入通过实机验收 | 用户在获授权的 SSH 环境中打开原会话，点击「接入会话」后确认设置面板可打开。只读核对操作记录，该账号有一次已确认的会话接入。 | 按原接手点继续阶段 6.3。 |

| 2026-12-06 | 登录后自动连接已验证环境开发验收 | Central 成功密码认证后使用当前所有者已保存的凭据及已登记本机目标完成一次有界连接尝试；保持原授权、近期身份及限流，失败独立，读取刷新不产生自动连接。278 项 Python 综合测试、Ruff、TypeScript、7 项领域测试、隔离构建及 Central Chromium 工作台回归通过。 | 7002 仍待部署账号按现有发布流程更新；不改变当前 6.3 接手点。 |

| 2026-12-06 | 7002 切换到统一运维目录及新账号 | 官方最终备份恢复并核对授权，278 项测试通过；三入口可信 HTTPS readiness/首页比对及匿名 API/WSS 拒绝通过。保留全部原授权，Local disabled，未放宽服务账号同机 SSH 约束。 | 新 RC/FRPC active/enabled、linger 开启；旧两服务 inactive/disabled；两套旧 6201/6202 不变。详见 [部署交接](usr-local-deployment-handoff.md)。 |

| 2026-12-06 | 7002 上线显式同服务账号 SSH 授权 | `3eb9b73` 独立发布通过 281 项后端测试及前端构建。生产配置、固定当前账号 Socket 与其他账号拒绝的只读核验通过，保留加密备份、前版配置与发布指针。回环、LAN、FRP 可信 HTTPS readiness、首页及匿名 HTTP/WSS 边界通过。 | 新 RC/FRPC active/enabled，FRPC 未重启，原账号两项服务仍 inactive/disabled。Local 仍关闭，旧授权保留。实际 SSH 重连由授权用户确认，未进行真实会话写入。阶段 6.3 接手点不变。 |

| 2026-12-06 | 7002 上线工作台自动连接及活动会话订阅 | `cf13c97` 独立发布、282 项后端测试、Ruff、契约兼容、TypeScript 和构建通过。合成设备绑定 WSS 验证有效旧登录、已保存凭据、其他用户与未保存凭据隔离、已加载订阅/历史不唤醒、显式断开抑制。现网配置核验、备份、三入口可信 HTTPS readiness/首页及匿名 HTTP/WSS 拒绝通过。 | RC active/enabled、FRPC PID 未变；保留授权和旧发布回退点。原生会话实机重连由用户正常刷新确认，未发送真实指令或审批。阶段 6.3 接手点不变。 |

| 2026-12-06 | 7002 修正永久删除结果分类及操作记录入口 | `fa0ffa6` 独立发布、283 项 Python 测试、7 项前端领域测试、Chromium 合成工作台、代码检查、类型与构建通过。已知原生删除拒绝记录为 rejected，未知和可能部分删除仍防重；会话菜单可直接定位原操作记录。 | 回环、LAN、FRP HTTPS readiness、首页版本、匿名 API/WSS 边界通过。仅重启 RC，FRPC 保持运行。旧未知操作保留以供用户实际核对；未删除任何真实会话。 |

| 2026-12-06 | 7002 发布删除前活跃引用核对 | `c93730d` 独立构建，285 项 Python 测试、8 项前端领域、Chromium 合成拒绝提示、实际生成 schema、API 兼容及类型构建通过。按授权目标/账户实时去重计数，非零或未核验占用拒绝；原生跨进程锁及历史依赖保留。 | 三入口可信 HTTPS readiness、首页及匿名 API/WSS 边界通过，FRPC 未重启。仅模拟删除，未改变 v20 持久账本和原授权。 |

| 2026-12-06 | 7002 静态发布紧凑筛选与输入区整理 | `b68db97` 干净构建匹配已验收产物，8 项前端领域及 Central/兼容 Local Chromium 回归、类型和构建通过。四项筛选单行及窄屏布局通过，输入区操作记录移至更多菜单，保留待核对防重。 | 回环、LAN、FRP 可信 HTTPS readiness、新首页、新旧资源及匿名 API/WSS 边界通过；RC、FRPC 均未重启，后端版本不变。 |

| 2026-12-06 | 批量管理按钮样式统一 | `d6c2ca8` 生产构建、Chromium 浅色桌面/深色手机及选中状态通过，干净构建匹配验收产物。 | 7002 静态更新；三入口 HTTPS/匿名边界通过，RC/FRPC 未重启。 |

| 2026-12-06 | 7002 独立管理员侧栏及操作记录导航整理 | `e2e38d3` Central/旧 Local Chromium、8 项领域、类型和构建通过，普通用户无管理入口，管理员平级页面与手机导航、原会话及创建核对流程通过。 | 静态发布三入口 HTTPS、旧/新资源、匿名普通/管理员 API 与 WSS 边界通过；RC/FRPC 未重启，后端不变。 |
| 2026-12-06 | 侧栏头像连接状态 | `5dd2a49` Central/兼容 Local Chromium、8 项领域、类型、构建及格式通过，桌面与手机头像位置和重连/断开状态通过。 | 原子更新 7002，三入口可信 HTTPS、新旧资源、匿名 API/WSS 边界通过，RC/FRPC 未重启。 |
| 2026-12-06 | 未决删除直接核对路径 | `ba996e9` Central/兼容 Local Chromium、8 项领域、类型、构建与格式通过，模拟旧未决删除的人工核对与占用拒绝，不自动重试。 | 更新 7002 静态入口，三入口 HTTPS、新旧资源、匿名 API/WSS 边界通过；后端未重启，未真实删除。 |
| 2026-12-06 | Central 多账号独立标签页 | `9712903` 286 项 Python、Chromium 多账号/退出/旧 Local/Central、8 项领域、API 兼容、类型和构建通过。 | 私有 v20 检查点，7002 后端及静态发布，三入口可信 HTTPS、默认/独立匿名身份与 WSS 边界通过，FRPC 不变。 |
| 2026-12-06 | 新标签页普通地址默认独立登录 | `6ed7de9` Chromium/WebKit 标签页、Chromium Local/Central/退出、8 项领域、类型、构建与格式通过。 | 7002 原子静态发布，三入口 HTTPS 与匿名 API/WSS 边界通过，实际服务匿名双页登录入口及刷新核对通过。RC/FRPC 不变。 |
| 2026-12-06 | 单一侧栏账户头像 | `f2dec5f` Central/旧 Local Chromium、标签页与退出、8 项领域、类型、构建及格式通过。 | 7002 静态更新，三处 HTTPS readiness、新旧资源与匿名授权边界通过，RC/FRPC 不变。 |
| 2026-12-06 | 搜索刷新合并会话管理工具行 | `39bc93f` Central/旧 Local Chromium 布局、搜索、扫描及批量回归，8 项领域、类型、构建与格式通过。 | 7002 静态更新，三入口可信 HTTPS、新旧资源及匿名授权边界通过，RC/FRPC 不变。 |
| 2026-12-06 | 手机左滑待办/置顶/隐藏 | `2c6450a` Central/旧 Local Chromium 手势、偏好持久化、隐藏恢复及原会话/标签回归，8 项领域、类型、构建与格式通过。 | 7002 静态更新，三入口可信 HTTPS、新旧资源、匿名边界通过，RC/FRPC 不变。 |
| 2026-12-06 | 会话列点击式三项快捷操作，完整菜单迁入聊天头部 | `35b6d20` Central/旧 Local Chromium 行内快捷操作、无左滑、聊天完整菜单及原生命周期模拟回归，8 项领域、类型、构建和格式通过。 | 7002 静态更新，三入口可信 HTTPS、新旧资源、匿名边界通过，RC/FRPC 不变。 |
| 2026-12-06 | 会话行快捷删除 | `a49c747` Central/旧 Local Chromium、320 像素布局、取消不写入、待交互禁用、模拟占用拒绝，8 项领域、类型、构建和格式通过。 | 7002 静态更新，三入口可信 HTTPS、新旧资源、匿名 API/WSS 边界通过，RC/FRPC 不变，无真实删除。 |
| 2026-12-06 | 状态栏额度重置时间 | `9073359` Central/旧 Local Chromium 多窗口重置时间、跨环境隔离、缓存/旧值、320 像素折叠回归及 9 项领域、类型、构建和格式通过。 | 7002 静态更新，三入口可信 HTTPS、新旧资源、匿名 API/WSS 边界通过，RC/FRPC 未重启。 |
| 2026-12-06 | 状态栏额度仅显示百分比 | `5f97193` Central/旧 Local Chromium、10 项领域、类型、构建、格式及原状态布局回归通过。 | 7002 静态更新，三入口可信 HTTPS、新旧资源、匿名 API/WSS 边界通过，RC/FRPC 未重启。 |
| 2026-12-06 | 状态栏文字基线对齐 | `722b7d4` Central/旧 Local Chromium 完整浏览器回归、三浏览器合成控件基线几何验证、10 项领域、类型、构建和格式通过。 | 7002 静态更新，三入口可信 HTTPS、新旧资源及匿名 API/WSS 边界通过，RC/FRPC 不变。 |
| 2026-12-06 | 去除队列 UI、支持图片粘贴 | `51a8d06` Central/旧 Local Chromium 模拟剪贴板图片、文件选择、附件限制、明确发送、队列无请求及原交互回归，10 项领域、类型、构建和格式通过。 | 7002 静态更新，三入口可信 HTTPS、新旧资源及匿名 API/WSS 边界通过，RC/FRPC 不变，原队列不修改。 |
| 2026-12-06 | 左上 Logo 展开/折叠侧栏 | `22726e3` Central/旧 Local Chromium 键盘、点击、手机抽屉关闭及焦点恢复、10 项领域、类型、构建、格式通过。 | 7002 静态更新，三入口可信 HTTPS、新旧资源及匿名 API/WSS 边界通过，RC/FRPC 未重启。 |
| 2026-12-06 | 两级筛选与底部三栏 | `fa20c77` Central/旧 Local Chromium 类型切换无残留、目录/标签、底部三栏、窄屏和原批量回归，11 项领域、类型、构建、格式通过。 | 7002 静态更新，三入口可信 HTTPS、新旧资源及匿名 API/WSS 边界通过，RC/FRPC 未重启。 |
| 2026-12-06 | 新建会话移入搜索左侧 | `2e7ab65` Central/旧 Local Chromium 紧凑工具行、移动端创建入口、权限/焦点及模拟创建回归，11 项领域、类型、构建、格式通过。 | 7002 静态更新，三入口可信 HTTPS、新旧资源及匿名 API/WSS 边界通过，RC/FRPC 未重启。 |
| 2026-12-06 | 新标签页入口失败后独立登录修复 | `130031d` Chromium/WebKit 入口故障/能力探测与账号隔离、Chromium 弱网退出/Central/旧 Local、11 项领域、类型、构建、格式通过。 | 7002 静态更新，回环/LAN/FRP 匿名浏览器新槽位/刷新/入口恢复及可信 HTTPS 边界通过，RC/FRPC 未重启。 |
| 2026-12-06 | 会话拖动排序恢复与头像手势 | `335ae5f` Central/旧 Local Chromium 验证全部设备视图、鼠标整行、CDP 触摸头像、键盘、跨设备隔离及偏好保存，12 项领域、类型、构建和格式通过。 | 7002 静态更新，回环/LAN/FRP 可信 HTTPS、新旧资源及匿名 API/WSS 边界通过，RC/FRPC 未重启。下一阶段仍为 6.3。 |
| 2026-12-06 | 6.3 运行诊断与告警开发、隔离验收及上线 | `3d15987` 干净构建通过 292 项后端测试（含 6 项私有监测测试）、12 项领域、Ruff、类型和生产构建；OpenAPI/WSS 契约未变化，隔离 HTTPS/WSS 探针成功识别页面健康但事件丢失、单目标断开及所有者隔离，监测文件只含聚合计数。 | 完成 Central 私有备份及 v20 检查点后发布 7002，回环/LAN/FRP HTTPS、新旧资源、默认和独立标签页匿名 HTTP/WSS 边界及运行快照、实例锁通过。FRPC 未重启，未操作真实会话。现场仅告警一条历史未核对操作，保持原状态。按用户要求此处收尾；阶段 7 新候选长稳未启动，额外三浏览器候选回归停止，不能计为完成。 |
| 2026-12-07 | 登录表单自动填充一致性修复 | `ac81e8e` 复现输入框可见值与响应式状态不一致导致的合成 401；改为提交时读取实际表单字段，保留原认证与标签页隔离，表单原生回退限定 POST。Chromium/Firefox/WebKit 登录回归、Central/旧 Local Chromium 工作台、12 项领域、类型、构建和格式通过。 | 7002 静态更新，三入口 HTTPS、新旧资源及匿名 API/WSS 边界通过；RC/FRPC 未重启，未更改真实账号、密码或撤销设备。实际报告的桌面登录仍由所有者刷新后复核；阶段 7 保持待接手。 |
| 2026-12-07 | 邀请有效时长与平台角色管理 | `66bdca2` 294 项后端、12 项领域、Central Chromium 工作台及标签页回归、类型、构建、格式、旧 API 兼容通过。模拟验证邀请有效期上下限、管理员创建、近期认证、角色变更、最后可用管理员保护、旧凭据撤销和工作区隔离；邀请/公开注册仍只能开户为普通用户。 | Central 私有备份与 v20 检查点已核验，7002 新构建上线，回环/LAN/FRP HTTPS、匿名 HTTP/WSS、新旧资源及私有监测通过；FRPC 未重启，未创建真实测试账号、修改现有角色或操作真实 Codex 会话。阶段 7 保持待接手。 |
| 2026-12-07 | 用户管理双标签、开放用户名邀请与注册直达链接 | `c1c24be` 295 项后端、12 项领域、Central Chromium 工作台及标签页回归、类型/构建、格式和旧 API 兼容通过。未指定用户名邀请为独立单次凭据，模拟验证重复消费、预留名称冲突、撤销及期限；公开注册保持普通用户空工作区，不需要审批。 | Central 私有备份与 v20 检查点已核验，7002 新构建上线。回环/LAN/FRP 可信 HTTPS、匿名 HTTP/WSS、公开注册能力与新入口、匿名管理员边界、私有监测通过。FRPC 未重启，未创建真实测试账号。阶段 7 保持待接手。 |
| 2026-12-07 | 用户表格权限选择与登录入口精简 | `ee6a1e1` Central Chromium 验证三列表格、权限选择成功/取消/拒绝、最后管理员保护、320px 布局、邀请直链、公开注册及忘记密码内管理员恢复码；标签页回归、12 项领域、类型构建和格式通过。 | 7002 静态更新，回环/LAN/FRP 可信 HTTPS、新旧资源、匿名 API/WSS 边界通过，RC/FRPC 未重启，后端不变。 |
| 2026-12-07 | 管理员账号生命周期与操作菜单 | `8ea8ed9` 296 项后端、12 项领域、Central Chromium 工作台、类型/构建、格式、旧 API 契约不变。模拟管理员禁用/启用、临时密码首次改密、账号不可逆关闭、最后已设密管理员保护和旧凭据撤销；操作菜单默认回到「操作」。 | 私有备份及 v20 检查点已核验，7002 新构建上线；三入口可信 HTTPS、匿名 HTTP/WSS、新旧资源及私有观测通过，FRPC 未重启，未操作真实账号或 Codex 会话。 |
| 2026-12-07 | 删除账号文案简化 | `cc81c40` 去除操作菜单和确认提示的「办理离职」字样，删除逻辑及安全保护不变；Central Chromium、12 项领域、类型构建和格式通过。 | 7002 静态更新，三入口可信 HTTPS、新旧资源及匿名 API/WSS 边界通过，RC/FRPC 未重启。 |
| 2026-12-07 | 响应式账户头像位置调整 | `9b308eb` Central/旧 Local Chromium 验证电脑聊天区右上、手机列表左上、手机聊天区右上、单一头像、连接状态、账户菜单与导航焦点恢复；12 项领域、类型构建、格式通过。 | 7002 静态更新，三入口可信 HTTPS、新旧资源、匿名 API/WSS 边界通过，RC/FRPC 未重启。 |
| 2026-12-07 | 手机头像统一右上角 | `95495cf` 手机列表恢复左侧导航、头像右侧，电脑和手机聊天页不变；Central/旧 Local Chromium、12 项领域、类型构建、格式通过。 | 7002 静态更新，三入口 HTTPS、新旧资源、匿名 API/WSS 边界通过，RC/FRPC 未重启。 |
| 2026-12-07 | 新标签页从复制的工作台地址进入独立登录 | `868d5c7` Chromium/Firefox/WebKit 多账号、普通/复制网址、原标签刷新、旧标记迁移、弱网重试及退出；Central/旧 Local 工作台、12 项领域、类型构建和格式通过。 | 7002 静态更新，三入口可信 HTTPS、新旧资源、匿名 HTTP/WSS 及匿名浏览器新槽位/刷新验证通过；RC/FRPC 未重启。 |
| 2026-12-07 | Central 工单中心 | `5ff1cda` 299 项后端重跑通过、12 项领域、Chromium/Firefox/WebKit 工单双角色及窄屏流程、Central/旧 Local 工作台和标签页、类型构建、格式、API 兼容通过。 | 7002 完成私有备份、v20 检查点与 v21 兼容回退验证，迁移至 v21；三入口可信 HTTPS、匿名工单及原 API/WSS、新旧资源和私有监测通过，FRPC 不变，未操作真实工单或 Codex 会话。 |
| 2026-12-07 | 侧栏命名和左下折叠按钮 | `01a9245` Central/旧 Local Chromium、双角色工单导航、键盘及手机版焦点、类型构建和格式通过。 | 7002 静态更新，三入口 HTTPS、匿名 API/WSS 和新旧资源通过，RC/FRPC 不变。 |
| 2026-12-07 | 统一青瓷/墨青外观 | `ca45f3f` Chromium/Firefox/WebKit 24 组颜色对比度及登录主题，Chromium/WebKit 工单，Central/旧 Local 工作台、标签页和弱网退出、12 项领域、类型构建/格式通过。 | 7002 静态更新，三入口可信 HTTPS、匿名深色登录窄屏、API/WSS、新旧资源通过，RC/FRPC 不变。 |
| 2026-12-07 | Smart Alarm 原始配色 | `18d0675` 三浏览器实际参考颜色、默认迁移、25 组对比度及窄屏；Central/旧 Local、工单、标签页、12 项领域、类型构建和格式通过。 | 7002 静态入口和 manifest 更新，三入口可信 HTTPS、实际登录颜色、匿名 API/WSS、新旧资源通过，RC/FRPC 不变。 |
| 2026-12-07 | 工单 GitHub Issue 入口 | `92da93f` 三浏览器双角色工单、模拟新标签页与 opener 隔离、320px 布局及类型构建/格式通过。 | 7002 静态发布，三入口可信 HTTPS、匿名 API/WSS 与新旧资源通过，RC/FRPC 不变。 |
| 2026-12-07 | 侧栏 GitHub 仓库链接 | `9c924c7` 三浏览器合成外链、折叠/展开及窄屏、Central/旧 Local 工作台、类型构建与格式通过。 | 7002 三入口静态更新及匿名 HTTP/WSS 通过，RC/FRPC 不变。 |
| 2026-12-07 | 会话三栏及活跃视图 | `d7775fd` Central/旧 Local 活跃/历史隔离、三栏顺序及原筛选回归、12 项领域和类型构建/格式通过。 | 7002 静态更新，三入口可信 HTTPS、匿名 API/WSS、新旧资源通过，RC/FRPC 不变。 |
| 2026-12-07 | 待交互窗口卡顿优化 | `bf607c1` Central/旧 Local Chromium 合成回归，版本突发读取合并、表单及 Diff 惰性渲染、焦点与原交互核对；13 项领域、标签页、类型构建、格式、干净产物一致。 | 7002 静态更新，三入口可信 HTTPS、匿名 API/WSS、新旧资源通过，RC/FRPC 不变；未操作真实审批。 |
| 2026-12-07 | 连接管理使用教程 | `1b733ea` Central Chromium Linux/Windows 教程、键盘选择、复制命令、320px、无写入、返回连接管理；工单、13 项领域、类型构建及格式通过。 | 7002 静态更新，三入口可信 HTTPS、匿名 API/WSS、新旧资源通过，RC/FRPC 不变。 |
| 2026-12-07 | 深色主题名称简化 | `642d927` Central Chromium 主题文字、配色及工作台回归，类型构建、格式和干净产物比对通过。 | 7002 静态更新，三入口可信 HTTPS、匿名 API/WSS、新旧资源通过，RC/FRPC 不变。 |

| 2026-12-07 | Central-only 与完成耗时记录上线 | `041deff` 独立干净构建、225 项后端测试、类型构建、Ruff、配置校验、v21 备份及回退点验证通过。 | 7002 仅重启 RC；三入口可信 HTTPS、匿名 API/WSS、v1 404、浏览器登录页及新工作台资源通过，FRPC 不变。长稳正式门槛仍未关闭。 |

| 2026-12-07 | 原生文本流式输出及工单 GitHub 图标上线 | `14979e4` 独立构建、229 项后端测试、Ruff、配置和 v21 私有备份验证通过。 | 7002 仅重启 RC；三入口 HTTPS、匿名 API/WSS、登录页和新静态资源通过，FRPC 不变，保留前版回退点。 |
