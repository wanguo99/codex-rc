# codex-rc

Codex RC（Remote Control）是一个面向 Linux 的自托管 Codex CLI Web 远程会话管理工具。

用户继续在 Linux 终端中正常运行 `codex`，并通过手机或电脑浏览器辅助管理已经运行的会话。Web 客户端采用即时通讯软件式的会话列表与聊天交互模式，不替代原生 Codex CLI。

> 当前状态：1.0.0-rc.4 扩展候选开发验证版（正式发布门槛仍未关闭）。已实现共享 App Server 接入、会话列表及整理、历史会话后台恢复、消息历史分页、实时事件、Markdown/代码展示、文本输入、列表快捷交互、人工审批、结构化问题组件和 HTTPS 登录。原 rc.3 基础能力已针对 Codex CLI 0.173.0 完成指定真实会话与隔离自动化测试；rc.4 新功能以合成验收为主，真实扩展写能力仍关闭。开发部署支持通过会话允许列表限定联调范围；当前开发机经用户授权已启用全部独立运行会话扫描。

## 核心目标

- 自动发现共享 App Server 中已运行的 Codex CLI 会话，每个会话对应独立的聊天窗口。支持点击“扫描会话”即时重新枚举当前用户已加载的独立会话（包括运行中与空闲）。
- 实时显示消息、任务进度、工具执行和会话状态。
- 对等待人工审批或回答问题的会话显示红点；请求真正结束后才清除提示。列表中的 `↵` 按钮弹出实际请求和可用操作，不切换聊天窗口；直接点击明确的操作或使用方向键、Enter 确认，选项不预选。后台确认所有待处理请求解决后自动关闭弹窗。
- 支持发送文本消息、选择交互选项，以及使用上下方向键和 Enter 确认。等待交互时可以继续编辑本地草稿。
- 支持会话搜索、筛选、置顶、分组、重命名分组、折叠、隐藏和恢复；未读蓝点与待交互红点相互独立。隐藏会话产生的待交互提示仍可以在“待处理”筛选中查看。
- 进入会话时只加载最近最多 30 条文字消息（用户输入及 Codex 的回复，含中间进度文字）；点击顶部按钮或向上滚动到顶部时再加载一页，保持当前阅读位置。命令、文件修改和计划等默认合并为每轮一个“查看本轮执行记录”按钮，首次展开才请求实际内容。支持 Markdown 排版、代码块复制、工具输出及 Diff 展示、会话详细信息，并可在聊天顶部或会话管理浮窗直接复制原始会话 ID，以便使用 `codex resume <会话ID>` 接回终端。
- 本地终端与 Web 客户端共享同一会话；用户可在两者间切换，而不重新启动任务。支持在“历史”中手动恢复已退出的会话，在共享后台继续聊天，无需启动终端。
- Web 客户端关闭或网络断开不影响原有 Codex 会话的正常运行。

## 架构

```text
Linux 主机
┌─────────────────────────────────────────┐
│ Codex CLI 1   Codex CLI 2   Codex CLI N │
│      └───────────┬─────────────┘        │
│                  ▼                      │
│       Codex App Server Daemon            │
│                  │                      │
│        Unix Socket / JSON-RPC            │
│                  ▼                      │
│           codex-rc Web Agent             │
│      会话发现 / 事件分发 / 交互 / 认证    │
└──────────────────┬──────────────────────┘
                   │ HTTPS / WebSocket
           手机或电脑浏览器
```

代理作为共享 App Server 的额外客户端，以运行 Codex CLI 的同一 Linux 用户身份接入现有控制 Socket：

```text
${CODEX_HOME:-$HOME/.codex}/app-server-control/app-server-control.sock
```

Unix Socket 上使用 WebSocket 承载 JSON-RPC 消息；代理对浏览器提供经过认证的 HTTP 和 WebSocket 接口，不直接暴露 Codex 内部协议。

第一阶段优先支持共享 Daemon 中的会话。其他独立 App Server 或 `--no-daemon` 进程不能假定可以实时接管；未来可考虑对已经纳入 tmux/PTY 管理的终端提供兼容模式。

## App Server 接入

| 功能 | 协议方法或事件 |
| --- | --- |
| 发现已加载会话 | `thread/loaded/list` |
| 查询当前账户的已保存历史 | `thread/list` |
| 获取会话信息与历史 | `thread/read`、`thread/turns/list`、`thread/items/list` |
| 接入会话实时事件及恢复未加载会话 | `thread/resume` |
| 运行状态变更 | `thread/status/changed` |
| 流式回复 | `item/agentMessage/delta` |
| 命令与文件修改审批 | `item/commandExecution/requestApproval`、`item/fileChange/requestApproval` |
| 权限审批与用户提问 | `item/permissions/requestApproval`、`item/tool/requestUserInput` |
| 交互完成 | `serverRequest/resolved` |
| 发送消息或补充指令 | `turn/start`、`turn/steer` |
| 中断当前任务 | `turn/interrupt` |

具体方法及字段以目标 Codex 版本的协议定义为准。当前已依据 0.173.0 生成的实验性协议 schema 实现；新会话尚无已持久化历史时会先显示元数据，随后自动重试实时订阅，不创建替代会话。后台实时缓存保留最近最多 24 个 turn（每轮最多 250 个展示项），用于事件和审批上下文；浏览器不直接下载整个缓存。聊天页面使用 `GET /api/v1/threads/{id}/transcript?limit=30&view=messages`，由官方跨 turn 的 `thread/items/list` 降序游标读取文字消息，随后按时间正序显示；早期分页仍使用同一官方游标。实时详情采用 `GET /api/v1/threads/{id}?itemLimit=30&view=messages`，仅传输文字、执行记录存在性标记及独立的待处理交互。目标版本原生项目列表没有按消息类型筛选参数，代理有界读取并过滤，工具日志/Diff 不随默认聊天投影发送到浏览器（待审批上下文除外）。首次点击“查看本轮执行记录”才调用 `GET /api/v1/threads/{id}/turns/{turnId}/activity`；每次最多 30 项，可刷新或继续分页。已打开时合并实时增量，重新打开时只显示最近一页，不重放已加载的旧页。极长或工具密集的历史经过有界扫描后可能返回少于 30 条文字，可继续向上分页。

## 技术选型

| 模块 | 初始选型 |
| --- | --- |
| 后端代理 | Python、FastAPI |
| 前端 | Vue 3、TypeScript |
| 本地通信 | WebSocket over Unix Socket、JSON-RPC |
| 浏览器通信 | HTTP API、WebSocket |
| 持久化 | SQLite（应用自身状态，按需引入） |
| 部署 | 单一 Web 服务，前端静态资源由后端托管，支持 systemd |

## 开发验证端口

本项目固定使用 `127.0.0.1:6201` 作为默认 Linux 开发验证监听地址。FRP 公网映射同样使用 `6201`，不占用其他项目的端口；端口冲突时应明确报错，不自动切换端口。

当前开发机采用共享 FRPC 用户服务 `frpc.service`。在其子配置目录 `~/.config/frp/conf.d/` 中使用独立的 `codex-rc.toml`：

```toml
[[proxies]]
name = "codex-rc-6201"
type = "tcp"
localIP = "127.0.0.1"
localPort = 6201
remotePort = 6201
```

2026-12-02 已完成 6201 临时 HTTP 探针验证，随后使用真正的 HTTPS Web 服务替换探针。开发机 FRPC 断线后恢复注册，公网 HTTPS 健康检查、登录和指定测试会话查询均通过。

实际会话页面与控制接口必须启用认证，并通过可信私网或 HTTPS 访问。FRP 传输层 TLS 不等于浏览器端 HTTPS，不允许通过未加密的公网 HTTP 传输 Codex 会话和交互数据。

## 开发与运行

需要 Python 3.11+、Node.js 20.19+/22.12+ 和现有 Codex CLI 共享后台。安装依赖并构建前端：

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
```

初始化独立私有配置（不会覆盖已有证书或口令）：

```bash
.venv/bin/python scripts/init-dev-config.py --public-host <浏览器访问的IP或域名>
```

口令保存在 `~/.config/codex-rc/access-token`，开发证书为同目录下的 `tls.crt`。请通过可信渠道获取并验证证书指纹或将证书导入受信任的客户端；正式部署应换成经过可信 CA 验证的证书。**开发证书为自签名，不应无条件忽略浏览器证书警告。**

启动开发服务（将 `PUBLIC_HOST` 和 `TEST_THREAD` 替换为相应值）：

```bash
export CODEX_RC_ORIGINS="https://127.0.0.1:6201,https://localhost:6201,https://${PUBLIC_HOST}:6201"
export CODEX_RC_THREAD_ALLOWLIST="${TEST_THREAD}"
PYTHONPATH=backend .venv/bin/python -m codex_rc
```

访问 `https://<浏览器访问的IP或域名>:6201/`，使用私有口令登录。勾选默认提供的“记住登录”后，使用有效期 30 天的持久化安全 Cookie；刷新、关闭浏览器或重启代理不需要重新输入口令。主动退出、口令轮换或过期会使凭证失效。浏览器不在 LocalStorage 中保存访问口令，服务端只在私有 `remember-sessions.sqlite3`（0600）中保存登录凭证摘要和过期时间。

若要管理当前 Linux 用户的所有已加载独立会话，在明确授权后将 `CODEX_RC_THREAD_ALLOWLIST` 设为空。点击“扫描会话”会实时扫描共享 Daemon 的 `thread/loaded/list`（包含分页），未加载的历史记录不会自动加入活动列表。子代理和附属线程不作为独立会话加入。测试允许列表仍然有效，扫描接口不能绕过它。代理不启动新的 Codex 后台，也不改变已加载会话的执行配置。

在会话列表点击“历史”，按标题或完整 UUID 搜索、分页浏览当前 ChatGPT 账户的非归档已保存独立会话。点击“恢复会话”才会通过 `thread/resume` 唤醒原 Thread、加入活动列表并进入聊天；仅恢复不会自动执行 `turn/start`，不指定新模型、工作目录、沙箱或审批策略。已经加载的同一 ID 不重复创建会话。历史卡片、会话管理菜单和聊天顶部均可复制原始 ID。手机聊天页右上角的 `···` 直接打开会话管理底部浮窗，电脑和手机客户端的列表右侧 `···` 使用同一浮窗，不再展开列表行；可直接复制、置顶、隐藏及移动分组。终端可使用：

```bash
codex resume <会话ID>
# 显式接入与 Codex RC 相同的共享后台
codex resume --remote unix:// <会话ID>
```

恢复的是已保存的对话与运行配置，不保证重新启动已被取消的命令、已退出的工具进程或未保存的输入。归档会话不自动恢复；其他账户、未授权会话或由其他执行后台占用的会话不可强行接管。

界面整理（分组、隐藏、置顶及已读标记）在可验证账户作用域及所有者权限下同步至 RC SQLite；旧浏览器偏好首次迁移时过滤未验证的会话 ID。设备主题、列表宽度、折叠和状态栏布局独立保存在本机。账号作用域未知或代理受限时保守降级为本地偏好，不覆盖完整账户设置。不会写入 Codex 会话数据。隐藏和删除分组均不关闭或归档会话。会话列表默认使用紧凑的文件夹式分组，按自定义顺序显示非空分组，“未分组”置底；可切换至按最近活动排列的视图（置顶独立分区）。搜索与非默认筛选使用平铺结果，不受折叠状态影响；按项目筛选时匹配分组展开。文件夹折叠保留会话数与待交互红点，可一键全部展开/折叠。独立的“分组管理”窗口负责空分组、创建、编辑、删除和排序，“移动分组”使用带搜索的独立列表，不再堆叠标签。聊天内容和未发送草稿不写入浏览器持久存储。

| 环境变量 | 用途 |
| --- | --- |
| `CODEX_RC_THREAD_ALLOWLIST` | 逗号分隔的可访问会话 ID；联调限定测试会话，明确授权后可设为空以扫描当前用户的全部已加载独立会话 |
| `CODEX_RC_ORIGINS` | 精确允许的 HTTPS 浏览器来源，逗号分隔 |
| `CODEX_RC_CONFIG_DIR` | 私有配置目录，默认 `~/.config/codex-rc` |
| `CODEX_RC_TOKEN_FILE` | 访问口令文件（0600） |
| `CODEX_RC_TLS_CERT`、`CODEX_RC_TLS_KEY` | TLS 证书及私钥文件 |
| `CODEX_RC_SOCKET` | 共享后台 Unix Socket；默认根据 `CODEX_HOME` 查找 |
| `CODEX_RC_PORT` | 服务监听端口，默认 6201 |
| `CODEX_RC_HSTS_SECONDS` | 默认为 0（开发证书不强制 HSTS）；正式可信 HTTPS 域名部署并确认信任链后按需设置，例如 `31536000` |

## 验证

```bash
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -v
npm --prefix frontend run build
# 首次浏览器验证安装引擎：cd frontend && npx playwright install chromium firefox webkit
npm --prefix frontend run test:browser
PLAYWRIGHT_BROWSER=firefox npm --prefix frontend run test:browser
PLAYWRIGHT_BROWSER=webkit npm --prefix frontend run test:browser
```

浏览器回归使用独立的静态页面服务和模拟 API，不访问真实会话。可以通过 `PLAYWRIGHT_CHROMIUM_EXECUTABLE` 指定已安装的 Chromium。

2026-12-02 验证记录：

- Python 单元、Unix Socket 模拟集成及 Web 认证测试通过（20 项）。Vue 类型检查和生产构建通过。
- 模拟多会话浏览器回归通过：手动扫描发现新会话、安全 Markdown/代码渲染、消息历史加载、已保存历史查询/搜索/分页/复制 ID/恢复原 ID、分组/折叠/隐藏及恢复、列表快捷操作无需切换会话、后台确认后自动关闭、未读标记、审批请求未确认前保留、键盘选择、结构化回答、置顶持久化和移动端切换。初始不预选审批选项，不因打开窗口自动批准。
- 在用户专门指定的真实测试会话上，验证已加载会话发现、`thread/resume`、历史记录、WebSocket 实时更新、网页发送消息和 Codex 回复；真实命令审批的红点和审批卡显示正常，通过方向键选择拒绝并中断、Enter 提交后，服务端解决请求，红点清除，输入恢复。未执行被拒绝的命令。
- 在真实命令审批等待期间，另一 App Server 客户端成功重新订阅同一会话并收到未处理请求重放。Web 拒绝后，该客户端同时收到 `serverRequest/resolved`，验证真实跨客户端请求解决同步。
- 主动扫描已在当前开发机只读验证，已发现的独立活动会话均正常订阅，未对非测试会话发送消息、审批或中断操作。
- 记住登录已通过持久化凭证、密码轮换、退出撤销及 Cookie 安全属性测试；公网真实浏览器刷新免登录、实际服务重启后的原登录凭证及主动退出撤销均已验证。
- 新增历史分页与快捷请求读取均已在真实指定测试会话验证；本轮尝试触发快捷审批时测试命令直接完成，未获得真实待审批请求，因此仅记录快捷界面及自动关闭的模拟浏览器验收，不宣称新增快捷入口的真实审批已通过。
- 历史会话后台恢复的 `notLoaded → idle` 和保持同一 ID 已通过隔离协议与浏览器测试。真实当前账户历史列表与指定测试会话恢复接口已验证，测试会话当时已处于 idle，不另行激活其他用户工作会话，因此真实未加载历史的首次冷恢复仍需用户指定或关闭测试终端后专项验收。
- 真实结构化提问未稳定触发；结构化问答已通过模拟协议及浏览器测试，仍需真实环境专项验收。未知请求类型只提示到原终端处理，不自动答复。

## 会话生命周期、模型与状态栏（0.3.0）

活动会话管理浮窗提供重命名、归档、永久删除、复制终端恢复命令；历史和归档页面提供相应整理操作。归档可取消，永久删除通过官方 `thread/delete` 删除会话历史（包括派生会话），不回滚文件修改，必须填写确认词。正在执行、待审批、目标状态未知或派生会话超出授权范围时拒绝，绝不自动中断。未验证的上游能力会拒绝操作而非直接操作历史文件。

聊天底部状态栏显示配置模型和推理强度、记录的 Git 分支、上下文估算及账户额度。点击模型可读取当前提供商目录并明确更新后续轮次，保留安全策略；点击额度查看实际时间窗及重置时间；点击上下文查看实时报告和累计 Token。上下文剩余比例按照 Codex CLI 0.173.0 的最近 Token 用量与固定基线计算（与目标版本源码口径一致，仍属于用量估算），无数据标记未知。账户额度按后端共享缓存刷新且不消耗使用权益。

## 模块化与跨设备同步（0.4.0）

前端会话行、设备管理、生命周期、状态栏和界面设置独立组件化，后端抽离会话领域模型、生命周期、用量、偏好与事件层。`/api/v1/events` 提供带 epoch/revision 的初始快照和可合并会话摘要增量；浏览器遇到间隙或代次变化重新读取快照，聊天详情仍按需刷新。会话列表的待处理中心独立于隐藏/折叠状态。设置支持深浅色、系统主题、列表宽度和状态栏项排序；手机使用底部导航。共享偏好通过版本检查避免覆盖其他设备的更新。

## 原生队列、PWA 与通知（0.5.0）

聊天输入区的“队列”读取 Codex 原生待执行消息，支持加入、编辑文本项、移除、排序及对空闲会话明确开始队列任务；当前会话的普通发送和补充指令不变。RC 不建立独立自动执行队列。含附件、超长或不完整的队列消息不允许通过文本编辑覆盖。新增代码高亮、工具耗时和截断提示，长内容可通过已授权 Thread 的 `thread/items/read` 分段加载。

Manifest 和 Service Worker 支持安装为 Web App；仅缓存公共壳及静态资源，不缓存 API 或排队离线执行操作。后台 Web Push 可选开启：为 RC 服务配置 `CODEX_RC_PUSH_CONTACT`（有效的 `mailto:` 或 HTTPS 联系 URI），通过可信 HTTPS 浏览器在通知设置中明确订阅。VAPID 私钥及订阅仅存 RC 私有数据库；通知不含会话正文，支持免打扰、单会话静音、撤销设备/退出后停止通知。仅支持明确允许的浏览器推送服务；未配置、浏览器不支持时正常降级。实际外部推送和手机安装仍需专项验证，不默认发送任何通知。

## 扩展会话能力及运维（0.6.0）

所有者可从当前已授权会话的现有工作目录或显式 `CODEX_RC_WORKSPACES`（Linux 以冒号分隔的绝对目录）选择项目，新建空白 Thread，不自动创建任务或改变安全配置；使用允许列表的联调模式禁用新建。会话列表提供项目筛选及按项目整理未分组会话；聊天支持最多两张各 1 MB 的 PNG/JPEG/WebP 图片（服务端验证、重新编码并移除元数据，只提供内存图片输入，不接受任意 URL 或路径）。模型必须声明支持图片；队列仍为文本管理。会话详情展示目标及已授权子会话、按需载入本轮较早内容和明确导出已加载消息，不独立接管子 Agent。额度详情展示后台提供的近期 Token 统计。

正式用户服务管理命令（安装使用已提交的源码、原子版本指针与锁定依赖，在干净构建后注册独立 `codex-rc.service`）：

```bash
./scripts/codex-rc version
./scripts/codex-rc doctor
./scripts/codex-rc install --dry-run
./scripts/codex-rc install --build-only
./scripts/codex-rc install
codex-rc start
codex-rc status
codex-rc update --source <本地源码仓库>
codex-rc rollback
```

安装不会停止现有开发服务、共享 Codex Daemon 或 FRPC；若 6201 已占用，`start` 明确失败。配置仍由私有目录及可选 `~/.config/codex-rc/service.env` 管理。构建版本在 `$XDG_DATA_HOME/codex-rc/releases`（默认 XDG 用户路径），更新前备份 RC 私有数据库，切换失败尽可能还原旧版本。`uninstall --yes` 只移除受管理的 RC 服务注册，保留私有数据。实际安装及生产迁移需另行明确进行，不与当前开发服务同时争抢端口。

## 候选版本（1.0.0-rc.3）

新增有界会话缓存、事件驱动扫描、操作 ID 跨刷新核对及离线导出的 [API v1 契约](docs/api-v1.json)，前端生成类型与 CI 契约校验。上下文剩余量参考 [0.173.0 协议源码](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/protocol/src/protocol.rs) 及 [CLI 使用口径](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/tui/src/chatwidget.rs)。操作记录只保存待核对 ID，不保存消息、权限答案或附件；人工核对后可解除当前浏览器的重复操作阻止，不篡改后台结果。

Codex 输出使用柔和的浅灰蓝/深蓝灰气泡，保持深浅色文字对比度；进入或重新打开会话默认定位最新消息，手动向上阅读时不被实时刷新拉回。完整候选版测试及尚未关闭的正式发布门槛见 [发布验收清单](docs/release-checklist.md)。永久删除按照用户指示仅进行模拟验收，未删除真实会话。长期稳定性、真实设备以及可信公网正式部署未验收前不发布稳定的 `v1.0.0` 标签。

rc.3 默认文字分页及执行记录惰性加载；超过 120 条已加载消息才虚拟化已实际测量的视口外内容，界面设置可选择完整渲染。支持手机视觉视口调整、键盘横向阅读表格、模态焦点返回。生产构建预压缩公共内容指纹 JS/CSS，支持 Brotli/gzip 协商及不可变缓存，认证、HTML、API 和聊天数据始终 no-store。三浏览器合成回归及选定无障碍规则检查不等同真机或完整 WCAG 认证。

## 扩展候选（1.0.0-rc.4）

rc.4 之后的开发 UI 改进：分组目录与日常会话列表分离、文件夹视图与最近视图切换、可搜索移动分组、分组顺序调整；原 rc.4 不可变候选快照及长稳验证保持不变。

R5 增加按需公式渲染、当前草稿图片放大与替换、会话快捷动作中心。常规消息不下载公式运行时；不默认保存附件、执行快捷 Shell 或自动批准。

R4 新增限单会话的手动历史搜索和分区详情；历史搜索逐页、可停止、按项目 ID 读取原消息，不维护全文索引。分叉和上下文压缩目前仅模拟契约，运行时禁用，等待真实隔离验收。

R3 优化长消息页面字节预算、宽表格阅读及设备阅读偏好；额度数值按 30 秒自动更新，切换会话复用账户级缓存，暂时读取失败保留上次有效数值并提示过时。

R2 新增非破坏性会话库批量整理、原生队列快照核对与拖拽/复制到草稿、上下文详细口径及工作目录搜索。新建空白会话保持原生共享后台和权限策略。

R1 在既有候选版基础上增加会话内已加载消息查找、逐条提示词/回复的官方时间戳（缺失显示未知）、多请求编号/折叠、自适应输入与手动收藏常用提示词。模板与草稿只在当前页面内存维护，不自动发送；消息时间不使用浏览器接收时间冒充。扩展源码阶段与原候选发布快照独立；验收进度见[扩展验证记录](docs/extension-validation.md)。

## 开发计划

完整的商用级优化方案及分阶段实施清单见：

- [设计方案](docs/design.md)：产品功能、交互、会话生命周期、模型与额度状态栏、前后端架构、API、数据一致性、安全和发布验收。
- [开发计划](docs/development-plan.md)：版本路线、任务编号、优先级、依赖、测试与验收条件。
- [同类项目参考](docs/reference-projects.md)：四个本地参考源码快照、架构/功能对照、安全边界与采用优先级。
- [详细功能借鉴分析](docs/reference-feature-analysis.md)：逐项目功能证据、RC 差距、后续功能设计及分批开发验收建议。
- [扩展验证记录](docs/extension-validation.md)：各阶段基线、能力矩阵、模拟测试及未验证事项。
- [参考功能扩展开发计划](docs/extension-development-plan.md)：17 项需求的 R0～R6 详细实施、接口、安全与验收任务；与原正式发布验收分开管理。
- [安全发布复核](docs/security-review.md)：威胁模型、ASVS 控制方向、目前开发侧证据及正式部署门槛。

以下为原基础能力的进度记录；参考功能扩展以扩展计划和验证记录的逐项状态为准，未实施或未验证的功能不视为已上线。

- [x] App Server 连接、自动会话发现、重试及实时订阅。
- [x] 会话列表、聊天窗口、会话搜索、实时状态及移动端布局。
- [x] 命令审批、结构化提问组件、文本输入和键盘交互。
- [x] HTTPS、登录、来源校验、会话访问范围及自动化测试。
- [x] 历史分页、未读提示、会话分组与折叠、视图隐藏/恢复、置顶和列表快捷交互。
- [x] 已保存历史会话浏览、搜索、手动后台恢复及 ID 复制。
- [ ] 更多请求类型、跨设备界面偏好同步及长期运行可靠性验证。
- [ ] 验证更多真实结构化提问及不同 Codex 版本的兼容性。

## SSH 私网连接

可使用 Linux 已有 OpenSSH 公钥认证和本地端口转发访问 RC，仍保留独立 Web 设备身份、HTTPS 与授权校验。详见 [SSH 连接认证方案](docs/ssh-access.md)。不上传 SSH 私钥、不暴露通用远程 Shell；直接使用 SSH 密钥进行网页登录作为单独设计事项。

## 安全设计

0.2.0 增加设备身份、一次性配对、只读/消息/人工交互权限、独立撤销、最小审计和操作 ID 去重。设置入口在会话列表底部“设备”，主口令登录为所有者；低权限设备使用配对登录。旧记住登录 Cookie 经成功验证后迁移为所有者设备。新增 `/api/v1` 接口兼容旧路径，`/api/v1/health/ready` 表示后台连接及同步状态；操作结果未知时应查询操作状态或在原终端核对，不自动重放。活动发现同时核对当前账户的已保存会话目录，因此首次尚未持久化的会话可能延迟显示。超长或缺少关键上下文的审批不提供远程允许。

当前仍属开发验证，不宣称已通过生产级安全审计；可信公网入口、完整协议兼容、更多真实双客户端并发及长稳测试仍需专项验证。详见 [验证记录](docs/validation.md)。

- 保留 Codex 原有沙箱、权限及审批策略，不自动批准任何交互请求。
- 不需要将 Codex 的登录凭证传输到浏览器或另一个服务器。
- 默认限制服务的监听范围；远程访问通过可信私网、SSH 隧道或启用认证的 HTTPS。
- 不读取或修改 Codex 私有数据库作为控制手段，不因代理启停而擅自重启共享 Daemon。

## 参考

- [Codex App Server API](https://developers.openai.com/codex/app-server)
- [Codex App Server 双客户端接入测试](https://github.com/openai/codex/blob/main/codex-rs/app-server-test-client/README.md#testing-thread-rejoin-behavior)
- [Codex 开源仓库](https://github.com/openai/codex)
