# 前端重构进度与专项验证

## 2026-12-28 · FE3 账号、用户与 SSH 环境
- FE3.1 资料、改密、注册、邀请兑换和自助找回共用 `AccountPort`。6 处请求移出表单，适配器外直接引用剩 6 个文件，身份预算仍为 18 次、16 处。改密收到明确业务拒绝可原窗纠正，结果未知、过期或关闭清除密码。旧版的注册、找回设置窗口关闭后仍各触发一次备用复制。现在只允许仍显示的有效凭据执行备用复制，已交给浏览器的首次写入不可撤回。12 项表单回归与临时 Python 服务的 13 项账号、46 项身份检查均在 Chromium、Firefox、WebKit 通过，覆盖改密后新登录、单次恢复码用后失效及 390×844 触摸模拟。另通过历史 122 项、工作台 411 项、关联 Python 8 项、账号与认证 40 项、无障碍、请求与构建预算。W03 全部 188 号命中前端断言，未据此推断端到端成功。Rust 实包及逐号结论归入 FE3.7。
- FE3.2 用户管理拆为名册、权限判断、写操作、一次性凭据交付和 `AdministrationPort`。面板 13 处直接请求降至 1 处目标读取。凭据显示前沿用管理员身份复核，隐藏后延迟分享或复制失败不再触发备用复制。W04 的 119 号前端断言命中，历史 60 项、相关 Python 10 项通过。三内核各通过账号与管理 21 项、Python 账号配对 13 项、管理配对 24 项。两个隔离设备验证首次改密、禁用后登录失效、重新启用、角色读回、定向邀请及撤销。隐藏单次链接后独立等待读回，列表保留待用凭据且无明文。类型、格式、架构、身份、资源、性能与无障碍检查通过。
- FE3.2 追加 `95ef83a4` 实包配对。Python、Rust 返回相同的 105 个公开文件，gzip 与 Brotli 各 75 个，公开摘要 `b4e31ac15620`。三内核 Rust 各完成 7 个账号和 21 个管理检查，指定密码开户、首次改密、启停、撤销登录及主动改密均按同一路径验证。Rust 角色变更 422，回显原角色，重新打开复核未变化。注册、恢复与票据能力未声明，未触发请求。拒绝和不可用均不算业务成功。
- FE3.3 `EnrollmentPort`、主机确认、表单与 SSH 密钥读取分离。主机检查只发地址、端口、用户名，未知系统须明确选择。W05-051 旧版收到无绑定的在线响应仍提示就绪。现校验目标、指纹、账号、平台、端口、地址及返回的操作编号，兼容同一 IPv6 地址的规范化。缺失或错配不得误报，不重发。只在回放副本补齐旧夹具的绑定回执，现行合成服务同步补齐。102 号前端断言均命中，历史 76 项、工作台 22 项、Python 自助登记 38 项、关联 7 项通过。三内核登记专项各 16 项。另用临时 Python 服务及固定回环合成 SSH 验证就绪、主次按钮顺序、目标唯一性及绑定，Chromium 10 项通过。直接引用请求剩 5 个文件。
- FE3.4 W05-103/104/105 旧版在实际登记已生效时点击关闭、按 Esc 或点击遮罩，三种操作均缺少核对提示。现在派发后离开明确提示已停止等待，要求在连接管理核对。仅检查主机时关闭不显示该提示。Chromium、Firefox、WebKit 桌面与 390×844 触摸模拟各执行一次正常 W05-051 和三种延迟响应，临时 Python 服务共 24 轮、276 个断言通过。独立设备逐轮读回 1 个目标，未重复登记或回填新表单。使用回环 TLS 和临时 SSH，响应已到浏览器后延迟交付，未声称覆盖物理断网。三内核登记专项各 9 项、历史 13 项、交互复核、无障碍、身份、架构、资源与性能检查通过。Rust 配对另记。
- FE3.4 追加 `d029d160` 配对。Rust 实包和 Python 服务返回相同的 105 个公开文件以及各 75 个 gzip、Brotli 文件，摘要分别为 `a4717a36b3ec`、`8d4b4488bb94`。相同三内核、两视口、四种操作在 Rust 也完成 24 轮、276 个断言，独立设备每次仅见一个目标。两端合计 48 轮、552 个断言。
- FE3.5 由 `ConnectionPort` 接管连接管理与详情的 15 处 HTTP 调用，目录、快照轮询、诊断、凭据编辑各自管理状态。适配器外直接请求剩 3 个文件。W06-096 旧版 Chromium 复现连续选文件后第一次读取覆盖第二次选择，现用读取代次隔离选择、手动编辑和关闭。历史 V2231 在回放副本核对最新选择，密钥修订使用契约数值。147 号前端断言命中，历史 76、工作台 37、关联 Python 5 项、连接策略及恢复 17 项通过。三内核各 25 项连接回归通过。临时 Python 服务桌面与 390×844 触摸模拟三内核各 14 项，覆盖搜索、主机指纹、凭据修订与诊断显示。另通过浏览器整套、无障碍、类型、格式、架构、资源、请求与身份预算，完整工作台 198,535 B。
- FE3.5 追加 `caafb74e` 实包配对。两端三内核桌面及 390×844 触摸各 14 个检查，6 组检查逐项一致，均返回公开文件摘要 `a37748510245`、协商压缩摘要 `67d4d929350e`。只覆盖合成已保存密码的 Linux 目标及诊断面板读操作，密钥轮换另按合成响应和 Python 服务用例记录。
- FE3.6 `useConnectionRecovery` 统一断开前读回、按代次确认、手动重连和策略修订。只有明确的缺凭据冲突转入详情。手动断开后刷新不连接，离线禁止开启延长恢复。临时 Python 服务下三内核与两视口各 23 项，连续切换开启、关闭、默认短时恢复各推进一版。取消断开未写入，确认断开仅发送当前代次，刷新仍离线，主动重连仅提供新操作号，最终独立读取新代次。每轮 SSH 仅首次登记与主动重连两次认证。W06-176 的 Python 隔离用例确认改密后旧登录失效，仅恢复符合条件的连接。历史 61、工作台 37、聊天刷新 9、交互复核 34、关联 Python 6、策略与恢复 25 项通过。三内核各 12 项连接专项，补齐 V5413 和 V5791 后 31 个编号原断言无遗漏。浏览器整套、无障碍、身份、资源及性能门槛通过。
- FE3.7 [590 号联验](frontend-fe3.md)已按 `d6c65b9c` 实现与 `fb5ade8a` 配对断言追加。211 项在记录范围内通过，372 项部分验证，7 项存在 Rust 能力差距。25 个原部分项中 19 项通过，剩余 W03-004 和 W06-174 至 W06-178。定向、开放邀请的撤销分别按 W04-100、101 回读。三内核每个内核 Python 214 个检查、Rust 199 个检查，拒绝路径独立判定。`b81341f7` 为后续共用回放增加按模块记录参数的能力，FE2 的 287 号在 8 个历史文件及通知专项组合复核，登记断言无遗漏。

## 2026-12-28 · FE2 导航、偏好与系统设置
- FE2.1 独立 `AppearancePort`、v2 响应校验和账户偏好状态。完整保存五个布局字段，允许空按钮，旧设置保留缺省语义。写入失败只在有效身份内核对一次，旧设备迟到回执、重复 E08 和过期菜单不会重写。修复首屏主题脚本因运行期依赖失效，构建时禁止引入模块。Python 双目标下第二设备与重新登录均读到修订 2 的空数组，恢复默认后为 3。模拟 422 仅回读一次，Rust 实包另记。114 个主责编号中 112 个命中前端断言，W24-788、794 包含在 17 个 Python 专项中。历史 41、工作台 137、列表 80、领域 60、浏览器、恢复、操作、三内核增量与身份配对、类型、格式、架构、身份预算、性能及构建通过。含控制器 198,140 B，非适配层直接 request 文件 12 → 11。身份过期配对先等自动刷新结束，确保受测请求能实际收到 401。
- FE2.2 导航独立维护桌面侧栏、列表宽度与搜索、标题、菜单策略、拖动和弹层准备。旧设置准备完成不再解除新面板的加载状态。6 个新用例覆盖悬停 150/220 ms、固定、断点、权限、设置重开、菜单和保存快照。311 个主责 W 的登记断言全部命中。Chromium 历史 132、工作台 44、直接挂载与遮罩 31、列表 86、领域 60、操作 58、增量 12、浏览器整套、Python 回执 6、关联服务 4、类型、架构、身份、格式、固定性能及构建通过。工作台含控制器 198,719 B。额度倒计时跨整点造成的差异由截图夹具统一日期处理，保留实际计时和资源观测。对照 FE1，60 组无溢出，59 组逐像素相同，Chromium 桌面列表 29 个差异像素，重复为 13 个。
- FE2.3 `useWorkspaceNavigation` 负责手机列表、抽屉和返回定位，`useTaskNavigation` 维护预览、直达计划、菜单返回和代次失效。统一视口与指针信号，区分目录、聊天、编辑器与终端条件。旧版 W07-024 在短暂锁定又恢复后仍可继续先前手势，3 个反例已修正。页面历史只写既有字段，保留原顺序。118 个 W 全部命中。历史 103、工作台 175、列表 92、领域 60、整套浏览器、三内核增量及横屏、Python 4 个相关服务用例及三内核身份配对、类型、格式、身份、架构、资源和性能通过。固定时间 60 组截图无溢出，58 组逐像素一致，Chromium 两组列表分别相差 159、18 像素。首次间接依赖 4,294 B 超预算，合并手势共享模块后仍超 18 B。按实际节省量压缩小资源，预算未变，完整工作台 198,577 B。构建检查解压回读，Python 配对实测 105 份公开文件、75 份 gzip 和 75 份 Brotli 协商响应。
- FE2.3 追加实包配对。`354417a1` 前端分别配 Python 与 Rust `e568f091`，Chromium、Firefox、WebKit 的 46 个登录与身份断言逐项一致。公开 105 文件摘要 `e812c4d99664`，协商的 75 份 gzip、75 份 Brotli 合计摘要 `dc0f5e7692f4`，均与本次构建一致。计数不含私有资源和离线缓存。
- FE2.4 提取 `shared/ui` 弹层、`shared/accessibility` 焦点、主题脚本与样式，设置模块维护设备外观。旧版 W24-767/768 保存按钮禁用后焦点丢到页面本体，Esc 无效。现保存成功或拒绝后仅在焦点丢失且按钮仍可用时恢复，用户已切换控件或关窗则不抢焦点。旧版 Chromium 新断言 2/6，修复后三内核各 6/6。保留主线定义，分支修订见 `scripts/frontend_acceptance/revisions.py` 的 V1557/1558，分别观察焦点与一次 Esc 关闭。117 个 W 均命中，历史 67、工作台 3、复核 18、列表 92、领域 60、浏览器整套、Python 身份、性能与延迟、类型、格式、身份、架构、构建均通过。原 10 个 axe 状态新增抽屉、设置、菜单后共 13 个零违规，保留对比度等人工判断项，Chromium 页面缩放 200% 验证保存及 Esc。三内核 60 组截图无溢出，58 组完全一致。桌面及触摸视口气泡首绘 P95 20.2/20.1 ms，锚点漂移各 0.4 px。各切换 20 次后工作台连接 1、定时器增长 0。含控制器 198,573 B。
- FE2.5 `NotificationPort` 分离设备配置、通知跳转和浏览器推送，勿扰变更交由偏好修订管理。W24-776 原版桌面与触摸对照 12 项中 10 项未满足修复预期。修复后关闭面板逐步阻止后续权限、订阅、序列化与登记，已派发写入不重放，重开从服务读取。V1429 单列新断言。保留旧目标片段与票据双定位、无效线程只筛选设备。新票据取消旧读取，额外模拟强制送达迟到的 200 验证旧结果无效。213 个 W 均命中，历史 224 个断言行、工作台 125、复核 32 例、领域及列表、增量、Python 19 项及通知 7 项、类型、身份、分层、格式、构建、15 份请求样本通过。三内核桌面和触摸模拟各内核共 16 个通知专项。Python `settings_pair.py` 每内核 16 项，含真实临时存储及拦截提供方的接收和失败，`runtime_pair.py` 各 46 项。未向真实设备发通知，未测系统送达。公开文件摘要 `3c91bfaad6a8`，压缩副本 `bb50fa173265`，工作台含控制器 198,601 B。非适配层直接引用 request 减至 10 个文件。
- FE2.5 追加 Rust 配对。前端 `9da718d4` 在两个服务均核对 105 份公开文件和 gzip、Brotli 各 75 份，摘要相同。Rust 三内核各 46 个身份检查、8 个设置检查通过。区分已接收通知配置与不支持的票据、订阅写入，受限操作未误报成功。
- FE2.6 设置、教程、反馈、版本和安装进度分别迁入功能模块。升级策略经 UpdatePort 校验，安装票据沿用原会话存储键。W24-781 在再次提交失败时保留编辑内容，清除旧成功提示，修订见 V1414。W24-715 收起排队进度仍阻止自动刷新，完成后仅刷新一次。按设备统计未结束的私有写请求和上传，旧设备回执不影响新身份。旧版 Chromium 四项反例均复现，修复后三内核各五项通过。350 个 W 均命中，历史复跑 89、工作台 17、复核 34、领域 60、列表 92、13 个 axe 状态、浏览器整套、Python 相关专项、类型、格式、身份、架构、资源、15 组性能样本通过。首次历史回放中通知定位先读取东侧目标，整批复跑及 10 次独立复核正常，票据延迟 0–500 ms，原因待核。隔离 Python 服务设置配对三内核各 20 项，两台设备分别写入并读回策略修订，无安装任务及外部请求。公开文件摘要 `0d7ca8c08053`，压缩副本 `b35db3658f2d`，工作台含控制器 198,408 B。
- FE2.7 [联验结论](frontend-fe2.md)及[断言索引](frontend-fe2.jsonl)对应前端 `f1361fed`、补测 `7473f70d`。提取通知目标定位。1,223 条主责中 536 条按夹具条件通过、676 条部分验证、11 条有实包能力差距。90 条原部分验证逐一复验。共 44 条跨域增量，42 条直接浏览器断言三内核逐位置核对，另 2 条旧客户端由 Python ASGI 验证。287 条循环场景按输入另记观察，保留浏览器和工作线程模拟的区别。公开资源和压缩副本在 Python 与 Rust 一致。没有真机结论。

## 2026-12-28 · FE1 启动、身份与运行时

- FE1.1 将部署探测、可重试启动、页面能力与登录壳装配分开。启动测试覆盖同时调用、超时旧结果和壳加载失败。工作台两个对话框按需加载，补测加载失败、关闭及旧结果。固定资源口径下，启动 5,747 B，登录 87,279 B，工作台含控制器由 203,227 B 降至 198,286 B。KaTeX 字形度量在构建期等值压缩，构建时逐项核对。类型、格式、架构、身份预算、资源、60 项领域测试、8 项身份协调、性能、横屏和可访问性脚本通过。Chromium 模拟后端的 42 项历史场景、工作台相关 40 项及完整 test:browser 通过，31 个 W01 均有本轮断言命中。逐号结论在 FE1.7 联验后追加，模拟结果不替代后端和真机验收。
- FE1.2 `useWebSession` 管理表单、身份复核、跨页替换和登录生命周期，`IdentityPort` 分离传输及设备绑定。退出后只用锁定的设备核对原会话，拒绝把占位响应当成已退出。11 项身份协调、69 项列表、60 项领域、64 项历史场景和隔离 Python HTTPS 登录、刷新、退出通过。三内核覆盖弱网、设备切换、占位与手动重试。身份审计仍为 17 个位置 19 处引用，15 次 Chromium 固定夹具启动各 1 次身份读取，普通操作为 0。类型、格式、构建、资源、交互延迟与架构检查通过，非适配层直接 request 文件由 13 降至 12。
- FE1.3 读取队列、HTTP 与上传回执转换进入 `adapters/http`，`api.ts` 保留单实现导出。换代取消排队和在途读取，写入丢失回执保留操作号并标记待核对。仅三种可选空列表透传占位标志，FE3 展示时需单列不可用。初跑发现 200 返回原始值时丢失读取退避，已恢复。隔离副本使用两后端实际的 UUID 格式及合法登录响应，保留原断言。修正后 9 项传输测试、三内核占位、48 项历史和 56 项工作台、Python 登录及 6 项回执配对通过。身份审计 16 处 18 引用，15 组固定采样通过。全量工作台 198,297 B。FE1.2 补跑 58 项操作及整套浏览器测试通过，65 个主责编号均有本轮断言。
- FE1.4 工作台的启动、刷新合并、延迟调度、撤权及卸载归 `useWorkspaceRuntime`，`useEnvironmentRuntime` 维护已授权环境、账号和连接代次。两处恢复复核随原读取迁移，身份审计 18 引用未增加。6 项运行时、52 项工作台多目标与压力、14 项历史和 9 项聊天刷新场景通过，23 个主责 W 有断言。历史 late-sync 在隔离副本补全 Fetch 头和目标列表，并同时观察调用方与合并信号，保留清理计数与取消结果断言。类型、格式、架构、15 组身份固定采样、构建和完整资源预算通过。
- FE1.4 后复查 `bea6aa00` 的构建。关闭重复提升间接导入，合并 Vue 运行时与组件助手，提高实际发布的 gzip 压缩级别。登录静态资源 15 → 13，列表累计 32 → 30，JS/CSS 1,892,463 → 1,879,668 B，登录 88,473 → 87,342 B，工作台含控制器 198,866 → 197,831 B。预算未调整。完整 test:browser、依赖图、资源、登录和 gzip 回读通过。三内核首轮 57/60 对截图完全一致。复核 WebKit 时，旧、新构建都出现 W18-584 浮窗间距停在旧位置的现象，另有悬停差异。按清单补测并独立修复。
- W18-584 在旧构建可复现。状态栏改变高度后编辑器上移 53 px，卡片仍停在原处。现监听弹性消息视口，避免直接观察流式正文。新增用例要求状态栏增高、恢复后间距均为 8 px（误差小于 2 px），没有发送和审批写入，三内核通过。历史卡片 28 项、工作台 25 项、性能和延迟均通过，无关更新批次测量次数为 0。60 组截图无横向溢出，56 组逐像素一致，3 组 WebKit 差异位于列表悬停行，1 组 Chromium 差异为 2 个像素。FE7 仍按 W 号复验。
- FE1.5 `RealtimePort`、工作台事件分发、当前会话选择、v2 帧校验与正文合并分层。旧实现对初次空快照、重连撤权及换代仍可能发送旧订阅。新握手先核验目标和代次，扩展恢复仅按当前握手协商，手机回列表撤销正文订阅并保留工作台。补测身份替换和排队切换的竞争，关闭旧连接且不再派发。隔离降级夹具现在保留合法目标，另测撤权空表。三内核各 10 项恢复场景通过，Chromium 历史 16、工作台 168、操作 58、增量 12、列表 70、领域 60 以及 15 组身份采样通过。Python 合成目录、运行事件、实时正文与登记专项 72 项通过。类型、架构、格式、构建及资源检查通过，含控制器工作台 198,129 B。71 个主责 W 的登记断言均命中，双后端和设备范围在 FE1.7 另记。
- FE1.6 `useWorkspaceRecovery` 区分 HTTP 和事件流恢复。前台确认后清理旧控制，核验当前作用域，保留响应锁。`RecoveryPort` 承接连接信号和公开入口检查。修正超过 8 秒的迟到探测仍安排页面重载，测试在旧实现触发 1 次，修正后触发 0 次。原历史回调测试在私有副本加载新组合函数，保留 12 个断言位置，卸载时先取消实际在途的模拟读取和定时器。按阶段筛选同时纳入直接调用辅助断言的工作台入口。三内核各 10 项，Chromium 历史 76、入口探测 4、工作台 60 及限流等 15 项、操作 58、完整浏览器流程、15 组身份采样和 Python 36 项通过。97 个 W 的登记断言均命中。类型、格式、架构及完整预算通过，含控制器工作台 198,186 B。
- FE1.7 截图时再次触发 W18-584。WebKit 打开桌面聊天 9 次有 3 次读到中间状态，状态栏同一帧内折行再收拢，两个观察周期首尾尺寸相同。卡片下沿变化后再核对一帧。新用例在 `4c8d6511` 的 Chromium 复现，修正后三内核通过，WebKit 连续 15 次均为 8.5 px。无关更新额外位置测量为 0，没有审批提交。与上一修复后的 60 张截图相比 55 张逐像素一致，三内核各一张的差异限于状态栏配额倒计时，另两张 Chromium 列表分别差 13 和 2 个边缘像素，单色通道最大差 7/255。没有横向溢出。后续 FE1 联验使用修正后的单独构建。
- FE1.7 [联验记录](frontend-fe1.md)与[断言索引](frontend-fe1.jsonl)对应 `a0aa36d0`。310 条登记结果断言齐备，按前端夹具边界 152 条通过、158 条部分验证。真实 Python 服务对接合成目标，三内核页面配对覆盖 53 个 W 的 68 个分支。首轮未计 Rust 实包与真机。
- FE1.7 [Rust 实包补验](frontend-fe1-rust.jsonl)三内核验证了 49 个 W 的 64 个支持分支。W01-003/004 的旧书签 404，W22-051/056 的正文扩展未协商。逐号合并为 149 条通过、159 条部分验证、2 条存在差距。FE2.1 实包另确认偏好被拒只自动回读一次，排序 405 的每目标回读仍有效。真机待验。

## 2026-12-28 · FE0 基线

[逐项验收矩阵和 78 个子阶段](frontend-matrix.md)按编号关联主线定义、操作、前置条件、历史证据与最新进度。FE0.1–FE0.4 已核对版本、职责、双后端差距和 7,152 条生效交互的分工，首批 250 条可按条件导出。此处统计不计入新组件通过数。

- FE0.5 [断言迁移和复验方法](frontend-assertions.md)覆盖 4,762 条仅引用历史测试的交互。原先只有条件的 130 条均已运行新增结果断言。
- FE0.6 [双客户端基线](frontend-dual-client.md)涵盖传输模拟、服务事件和两份隔离浏览器上下文。
- FE0.7 [视觉与性能基线](frontend-performance.md)记录三内核共 60 张截图、实际请求、时间线、内存与可访问性结果。没有真机结论。
- FE0.8 `npm --prefix frontend run quality:architecture` 核对源码依赖与[逐项存量](../../frontend/tests/fixtures/architecture-budget.json)。起点有 13 个非适配层文件直接引入 request，共 55 处调用。迁移时复核 `node frontend/scripts/check-architecture.mjs --inventory` 再收紧对应存量。身份入口保持独立审计。构建依赖复核显示工作台含控制器 203,227 B，超过既定上限 3,227 B，迁移后须通过 `npm --prefix frontend run quality:budget -- --full`。

- FE0.9 [交互断言快照](frontend-baseline.jsonl)保留 7,150 条本轮 JS 证据和 2 条仅适用旧客户端的单独入口。[44 条增量](frontend-delta.jsonl)逐号记录限制，[七条复核](frontend-review.md)中六条已复现缺陷。H114、偏好和旧客户端见[配对专项](frontend-dual-client.md)。首批 250 个 W 关联 103 个 F，已按编号追加 `bfc1b09c` 代码、`b988da11` 测试的迁移前记录。244 条部分验证，6 条存在功能差距，新组件通过数仍为 0。

- [OBS-03 大目录和历史读取](frontend-obs03.md)五批隔离负载有三批跑满 600 秒。每目标 500 条的一批在计划故障前出现两次 H108 409，另一批受 H055 限流提前中止。桌面及模拟触控专项均可通过重新选择恢复正确历史，问题继续保留到 FE5.6。

**7,152 条生效，6 条已替换。** [先看本轮变化](#changed)，再查[三批验收记录](#snapshots)。

[逐项进度](frontend.jsonl) · [按域定位](#domains) · [按编号筛选](#query) · [组合验证](#paired) · [维护步骤](#upkeep) · [历史复验](#history)

`feature/rust-rc-frontend` 按 W 号维护组件改造、交互差距和浏览器、触控及跨设备验证。产品定义和验收要求统一从[主线清单](../product-inventory/README.md)读取。本页和进度文件保留迁入时的证据，后续进展按编号追加到 `updates`。

| 版本 | 核对对象 |
| --- | --- |
| 产品实现 | `ee625a36f66970bac240df47b4d9909e194d5e2a` |
| 清单提交 | `96bfb9827022a14cb3f346e90b5b1b418ddf2cd9` |
| 本分支核对版本 | `cbe5000b97a1d490df878679dc9fb4ed92ecc9c4` |
| 原始盘点提交 | `c8322a9f3ea7d4322c244e84ce8e34489186a1d0` |

2026-12-27 首次迁移。前一次产品核对是 `014c2f5e`，对应清单 `1c5abab0`。`259a3a1e` 修正实例锁观测，`ee625a36` 调整阶段排序和聊天偏好。`b9857121` 同步产品清单，`0851b444` 更新部署交接，`96bfb982` 校正验收汇总。后三笔只涉及文档。

每个编号一行，共 **7,158 行**。`definition` 相对本目录指向定义，`inventoryCommit` 固定导入版本。`changes` 和 `issues` 分别查[定义变更](../product-inventory/changes/definitions.jsonl)与[已知问题](../product-inventory/gaps/observed.jsonl)。[基线表](../product-inventory/baseline.json)列出各批源码和验证记录对应的版本。

`acceptance` 仅保存主线[逐项验收](../product-inventory/acceptance/interaction.jsonl)的快照。先看 `scope` 和 `revision`。带 `delta` 的条目按[本次增量](../product-inventory/changes/verification.jsonl)核对，`previous` 保存旧结论。其余证据按[原始运行批次](../product-inventory/evidence/runtime/runs.jsonl)复查。分支验收另记。

<a id="changed"></a>

## 本轮变化与重构入口

本次[主线增量](../product-inventory/reports/verification.md#preferences-delta)涉及 **44 条交互**，新增 8 条、修订 36 条。它们均为部分验证。对应行的 `baselineReview` 记录共享组件位置和核对版本，便于从现有工作台开始检查。`pairedCheck` 单列 12 条 Rust 配对观察，包括前置受阻项。两者均不代表新组件已通过验收。

| 入口 | 起始编号 | 重构时先核对 |
| --- | --- | --- |
| 聊天手势 | [W07-428](../product-inventory/interactions/W07-05.md#w07-428)、[W07-429](../product-inventory/interactions/W07-05.md#w07-429) | `SessionWorkspace.vue` 与 `WorkspaceFrame.vue`。分别检查预览、取消、返回、草稿和归档回退。 |
| 计划阶段 | [W24-784](../product-inventory/interactions/W24-08.md#w24-784) 至 [W24-788](../product-inventory/interactions/W24-08.md#w24-788) | `TaskPlan.vue` 与 `appearanceStore.ts`。检查标题旁的选择器、折叠状态、有效修订和拒绝后的单次回读。 |
| 聊天快捷控件 | [W24-789](../product-inventory/interactions/W24-08.md#w24-789) 至 [W24-794](../product-inventory/interactions/W24-08.md#w24-794) | `AppearancePanel.vue` 与聊天标题、输入区。分开验证空列表、缺省值、快捷键可用性和终端权限。 |
| 其他设备 | [W22-013](../product-inventory/interactions/W22.md#w22-013)、[W22-224](../product-inventory/interactions/W22-03.md#w22-224) | 验证 [E08](../product-inventory/reports/protocols.md#e08) 的归属、重复或过期修订过滤，以及其他设置是否保留。 |

首次迁移时，7,152 条生效交互均保留为**重构未单独核验**。迁入时前端与 `ee625a36` 的文件树相同。重构分支此后的提交在 `updates` 中填写组件路径、实际运行的版本、后端组合与证据。主线断言和历史通过记录保留原范围。

<a id="snapshots"></a>

## 三批验收记录

| 字段 | 产品快照与记录 | 当时的证据 |
| --- | --- | --- |
| `history` | `427337c0` · [历史 6,046 条](../product-inventory/evidence/history/entries.jsonl) | [旧测试](../product-inventory/evidence/history/test-evidence.jsonl)中 5,904 条断言通过、142 条驱动通过 |
| `accepted` | `462e8e22` · [完成稿 7,118 条](../product-inventory/evidence/accepted/entries.jsonl) | [完成稿测试](../product-inventory/evidence/accepted/test-evidence.jsonl)中 6,985 条断言通过、133 条驱动通过 |
| `acceptance` | 主线 `ee625a36` · [本轮 7,158 条](../product-inventory/acceptance/interaction.jsonl) | [浏览器测试](../product-inventory/evidence/runtime/web.jsonl)基线取自 `30ef79d1`，另计本轮增量。6,844 条已验证通过、308 条部分验证、6 条已替换仅静态核对 |

- 完成稿测试与交接版本 `6b5d8622` 的相关产品树相同。从 `97ec1c85` 到 `8b78ab11`，[25 条检查引用](../product-inventory/changes/frontend-accepted.jsonl)更新，`correctedAtAcceptance` 标识这些记录。其中 [W23-206](../product-inventory/interactions/W23-03.md#w23-206) 还明确刷新终端状态不发送输入字节。`c8322a9f` 另收录到 `4f89a7cf` 为止的[增量核对](../web-feature-inventory/post-6b5d8622.md)。详情见[来源审计](../product-inventory/reports/audit.md)。
- `acceptedChange` 按[完成稿相对历史](../product-inventory/evidence/accepted/changes.jsonl)记录。`new` 新增 1,072、`revised` 修订 521、`refs` 仅引用变化 2,874、`unchanged` 沿用 2,651。统一清单另增 40 条，缺失的旧验收记 `null`。同号 V、Y 必须在同一批证据中查找。驱动、等待条件和关联的 Python 用例不能替代浏览器断言。
- 本轮 308 条部分验证中，134 条有浏览器断言但范围受限，130 条只核对浏览器条件，44 条来自本轮主线增量核对。`acceptance.review` 标注的[人工核对问题](../product-inventory/mappings/review.jsonl)涉及 [W05-103](../product-inventory/interactions/W05-02.md#w05-103)、[W18-564](../product-inventory/interactions/W18-06.md#w18-564)、[W19-700](../product-inventory/interactions/W19-07.md#w19-700)、[W24-767](../product-inventory/interactions/W24-08.md#w24-767)、[W24-768](../product-inventory/interactions/W24-08.md#w24-768)、[W24-776](../product-inventory/interactions/W24-08.md#w24-776)、[W24-781](../product-inventory/interactions/W24-08.md#w24-781)。
- `features` 记录[业务归属](../product-inventory/mappings/interaction-feature.jsonl)，外层 `scope` 标记产品行为的适用情形。`life` 为生效的 7,152 条记为**重构未单独核验**，`implementation.commit` 留空。即使页面在主线通过验收，也要为新组件、真实设备及搭配的后端另留证据。例如 [W09-106](../product-inventory/interactions/W09-02.md#w09-106) 的主线断言通过，但与 Rust 配对出现[排序写入 405](../product-inventory/reports/gaps.md#obs-01)。[外观整包写入 422](../product-inventory/reports/gaps.md#obs-02)也需联验。

## 已替换编号

原编号保留历史记录，重构进度转查 `acceptance.follow` 中的生效后继。每个后继单独核验，旧通过结论不沿用。

| 原编号 | 后继 |
| --- | --- |
| [W19-346](../product-inventory/interactions/W19-04.md#w19-346) | [W19-772](../product-inventory/interactions/W19-08.md#w19-772)、[W19-773](../product-inventory/interactions/W19-08.md#w19-773)、[W19-774](../product-inventory/interactions/W19-08.md#w19-774) |
| [W19-521](../product-inventory/interactions/W19-06.md#w19-521) | [W19-517](../product-inventory/interactions/W19-06.md#w19-517)、[W19-785](../product-inventory/interactions/W19-08.md#w19-785) |
| [W19-523](../product-inventory/interactions/W19-06.md#w19-523) | [W19-522](../product-inventory/interactions/W19-06.md#w19-522) |
| [W19-525](../product-inventory/interactions/W19-06.md#w19-525) | [W19-524](../product-inventory/interactions/W19-06.md#w19-524) |
| [W19-528](../product-inventory/interactions/W19-06.md#w19-528) | [W19-527](../product-inventory/interactions/W19-06.md#w19-527) |
| [W19-530](../product-inventory/interactions/W19-06.md#w19-530) | [W19-529](../product-inventory/interactions/W19-06.md#w19-529) |

<a id="paired"></a>

## 2026-12-27 组合验证

Linux x86_64 隔离容器使用 Rust 1.101.0，断网构建当前工作台与 Rust 试用版。Rust 实现核对版本 `afe94fd98328178391e20cd119140586253b0c93`。构建输入取自 `76d85e70` 的 Rust 和 `ee625a36` 的共享产品，两部分分别与分支核对版本逐对象一致。格式、Clippy 和 18 项 Rust 单测通过。浏览器使用 Chromium、临时账号、本机回环 HTTPS 和合成数据，涉及目标时使用隔离 SSH 夹具。未操作生产服务、真实会话或实机手机。

<a id="session-order"></a>

### 会话列表排序

[H114](../product-inventory/reports/protocols.md#h114) 涉及的两行分别置于单目标与跨目标。每组执行键盘上移、下移以及两种视口的鼠标拖动。八次请求均返回 **405**。客户端按涉及目标回读一次，顺序恢复，服务记录不变。窄屏拖动使用鼠标事件，触屏手势另验。基础用例见后端分支的 `scripts/feature-inventory/probe_order.py`，补测另换上移键和宽屏拖动。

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

表中行号从 1 开始，指首次迁移的 [frontend.jsonl](frontend.jsonl)。域名跳到主线分册。跨版本定位请使用编号。通过和部分验证两列只统计主线验收。

| 交互域 | 行号 | 历史 | 完成稿 | 生效 | 通过 | 部分 | 已替换 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [W01 应用启动](../product-inventory/interactions/W01.md#w01-001) | 1–31 | 31 | 31 | 31 | 30 | 1 | 0 |
| [W02 登录认证](../product-inventory/interactions/W02.md#w02-001) | 32–86 | 55 | 55 | 55 | 55 | 0 | 0 |
| [W03 账户与找回](../product-inventory/interactions/W03.md#w03-001) | 87–274 | 188 | 188 | 188 | 187 | 1 | 0 |
| [W04 用户管理](../product-inventory/interactions/W04.md#w04-001) | 275–393 | 119 | 119 | 119 | 119 | 0 | 0 |
| [W05 设备登记](../product-inventory/interactions/W05.md#w05-001) | 394–498 | 105 | 105 | 105 | 98 | 7 | 0 |
| [W06 连接管理](../product-inventory/interactions/W06.md#w06-001) | 499–676 | 178 | 178 | 178 | 161 | 17 | 0 |
| [W07 工作台导航](../product-inventory/interactions/W07.md#w07-001) | 677–1105 | 115 | 427 | 429 | 396 | 33 | 0 |
| [W08 会话发现](../product-inventory/interactions/W08.md#w08-001) | 1106–1239 | 129 | 134 | 134 | 127 | 7 | 0 |
| [W09 会话整理](../product-inventory/interactions/W09.md#w09-001) | 1240–1507 | 162 | 268 | 268 | 252 | 16 | 0 |
| [W10 会话生命周期](../product-inventory/interactions/W10.md#w10-001) | 1508–1834 | 281 | 327 | 327 | 321 | 6 | 0 |
| [W11 工作目录](../product-inventory/interactions/W11.md#w11-001) | 1835–1941 | 107 | 107 | 107 | 107 | 0 | 0 |
| [W12 消息阅读](../product-inventory/interactions/W12.md#w12-001) | 1942–2220 | 275 | 279 | 279 | 277 | 2 | 0 |
| [W13 消息渲染](../product-inventory/interactions/W13.md#w13-001) | 2221–2420 | 200 | 200 | 200 | 199 | 1 | 0 |
| [W14 执行记录](../product-inventory/interactions/W14.md#w14-001) | 2421–2595 | 175 | 175 | 175 | 174 | 1 | 0 |
| [W15 消息输入](../product-inventory/interactions/W15.md#w15-001) | 2596–2826 | 231 | 231 | 231 | 228 | 3 | 0 |
| [W16 附件与上传](../product-inventory/interactions/W16.md#w16-001) | 2827–3069 | 243 | 243 | 243 | 243 | 0 | 0 |
| [W17 消息执行](../product-inventory/interactions/W17.md#w17-001) | 3070–3293 | 223 | 223 | 224 | 224 | 0 | 0 |
| [W18 人工交互](../product-inventory/interactions/W18.md#w18-001) | 3294–4247 | 945 | 954 | 954 | 949 | 5 | 0 |
| [W19 计划与目标](../product-inventory/interactions/W19.md#w19-001) | 4248–5043 | 510 | 771 | 790 | 701 | 89 | 6 |
| [W20 模型与用量](../product-inventory/interactions/W20.md#w20-001) | 5044–5290 | 247 | 247 | 247 | 229 | 18 | 0 |
| [W21 操作核对](../product-inventory/interactions/W21.md#w21-001) | 5291–5464 | 174 | 174 | 174 | 168 | 6 | 0 |
| [W22 实时同步](../product-inventory/interactions/W22.md#w22-001) | 5465–5688 | 209 | 223 | 224 | 222 | 2 | 0 |
| [W23 独立终端](../product-inventory/interactions/W23.md#w23-001) | 5689–6364 | 361 | 676 | 676 | 640 | 36 | 0 |
| [W24 系统与扩展](../product-inventory/interactions/W24.md#w24-001) | 6365–7158 | 783 | 783 | 794 | 737 | 57 | 0 |

<a id="query"></a>

## 按编号筛选

在本分支仓库根目录运行。查看 W 号的最新分支记录，再筛出本轮仍需人工核对的交互并打印关联 F 号。

```bash
python3 -B - <<'PY'
import json
from pathlib import Path

with Path("docs/progress/frontend.jsonl").open(encoding="utf-8") as stream:
    data = {r["id"]: r for r in map(json.loads, stream)}

def current(row):
    return row["updates"][-1] if row["updates"] else row["implementation"]

print(current(data["W09-106"]), data["W09-106"].get("pairedCheck"))
for r in data.values():
    if r["acceptance"].get("review"):
        print(r["id"], r["features"], current(r)["status"], r["definition"])
PY
```

<a id="upkeep"></a>

## 继续维护

1. 从编号进入 `definition`，核对[验收范围和版本](../product-inventory/MAINTENANCE.md)。发现已替换编号时跟进全部后继，保留原编号。主线行为变化先回主线登记，再按新清单提交核对受影响的编号。
2. 在对应行的 `updates` 数组末尾追加一次完整进度记录。填写 `date`、`inventoryCommit`、分支代码提交 `commit`、当前实现状态 `status`、源码或组件位置 `locations`、差距变化 `difference` 和未完成项 `remaining`。保留导入字段及以前记录。数组为空时以 `implementation` 为起点，之后读最后一条。
3. 每次更新在 `evidence` 中记录命令或用例、版本、环境、范围、实测结果和证据位置。无实测时注明未验证及原因。写明对应 F 号、组件入口、真实或模拟设备、浏览器内核、输入方式、后端版本和双端回读结果。控件观察、主线断言、新组件断言和 Rust 联调分开记录。
4. 同步下一版清单时按编号比较[定义增量](../product-inventory/changes/definitions.jsonl)及关联契约。新号单独加行，只填有来源的记录。保留旧号和旧版本的证据，在本页另记新增范围与迁移日期。复核每个编号只有一行，提交、源码、测试和定义均可查回。

<a id="history"></a>

## 历史清单复验

[原始前端清单](../web-feature-inventory/README.md)和[历史验证工具](../web-feature-inventory/verification.md#从固定提交复现)保留原貌，停止在该目录新增产品定义。旧报告按原路径和文件内容复核。产品、测试或组件结构变化后，选择器、源码位置和证据编号只适用于固定版本。

在有完整历史的仓库根目录，先查旧编号，再按需将 `462e8e22` 导出到独立临时目录。导出本身不重跑测试。历史普通构建与控件观察使用不同副本，新验证另存为本分支记录。

```bash
python3 -B docs/web-feature-inventory/tools/query.py W09-106
python3 -B docs/web-feature-inventory/tools/inventory.py snapshot
```

如有新的分支验收，先记录分支提交和产品快照，逐项比较新增编号、检查引用和结果变化。只将新增产品定义、修订和可核验证据提交主线。两边同步后，分支继续按编号追加重构记录。
