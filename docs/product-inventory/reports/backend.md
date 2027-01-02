# 后端能力与跨端核对

[产品总览](../README.md) · [后端明细 CSV](../exports/backend.csv) · [接口、消息与迁移](protocols.md) · [运行验证](verification.md) · [Rust 差距](gaps.md)

按实现定位检索主线服务、命令、构建与运维职责。点击 F 编号可查完整条件、状态变化、拒绝路径、运行证据和验收要求。浏览器行为也可能依赖服务。若要判断一次写入是否完整，须一并检查操作归属、协议和回读结果。

- 1,071 项有服务或工具定位，其中 723 项同时登记前端，348 项仅登记服务或工具。有 63 项的服务侧依据来自脚本、配置、交付或其他工程文件。
- 另有 9 项只在前端登记实现位置，与服务存在明确的协议、消息或迁移关系，作为联验项单列。以下合计 1,080 项。剩余 362 项可从[全部功能](../exports/features.csv)查阅。此分法只统计登记位置及明确关系，不推断其余操作无需登录、数据或后端依赖。
- 无直接交互的能力由[独立职责](../mappings/independent.jsonl)说明。含操作编号表示该功能在操作归属表中列为负责项。补充声明、入口依赖、协议原文及具体位置另见明细。原生和迁移关联按原表列出，只表示联验范围。

新增的个人偏好同外观修订保存，旧客户端漏传时保留原值。见[存储与事件](protocols.md#chat-controls)与[本轮增量](verification.md#preferences-delta)。

## 由客户端行为回查服务

| 联验项 | 服务侧依据 | 核对重点 |
|---|---|---|
| [F09-085](../features/F09.md#f09-085) 目录读取失败分设备提示并撤销过期可见内容 | [H080](../reports/protocols.md#h080) | 按设备隔离目录失败，旧可见内容不能继续使用。 |
| [F14-028](../features/F14.md#f14-028) 浏览器拒绝损坏或过期帧 | [E05](../reports/protocols.md#e05) | 收到损坏帧或失效代次不得推进状态。 |
| [F14-030](../features/F14.md#f14-030) 兼容旧目标版本快照 | [E04](../reports/protocols.md#e04) | 旧版目标变化事件缺少字段时补读偏好。 |
| [F18-111](../features/F18.md#f18-111) 按显示偏好排列本轮和上次阶段 | [turn/plan/updated](protocols.md#native) | 阶段更新与本地排列分开核对，排序偏好不能改写原生阶段。 |
| [F18-112](../features/F18.md#f18-112) 在 Plan 模式生成或修订讨论方案 | [H096](../reports/protocols.md#h096)、[turn/start](protocols.md#native) | 用普通消息发讨论请求，只在相应模式及状态下允许。 |
| [F18-113](../features/F18.md#f18-113) 分开跟踪方案请求和进度请求的确认状态 | [H096](../reports/protocols.md#h096)、[H086](../reports/protocols.md#h086)、[turn/start](protocols.md#native)、[turn/steer](protocols.md#native) | 将讨论与进度请求分开核验，控制快照和发送回执都要看。 |
| [F20-040](../features/F20.md#f20-040) 浏览器区分失效终端和未确认结束 | [T07](../reports/protocols.md#t07) | 区分明确结束和无法确认的断开。 |
| [F20-042](../features/F20.md#f20-042) 浏览器拒绝矛盾的终端槽位记录 | [T07](../reports/protocols.md#t07)、[T09](../reports/protocols.md#t09)、[T10](../reports/protocols.md#t10) | 由槽位快照核查矛盾记录，避免重用已失效的会话。 |
| [F23-012](../features/F23.md#f23-012) 批次成员定位整体保留 | [迁移 22](protocols.md#migrations) | 检查批次成员的服务端记录与浏览器保留规则。浏览器不会执行数据库迁移。 |

<a id="areas"></a>

## 按功能域浏览

| 功能域 | 有服务或工具位置 | 其中两端均有 | 追加联验 | 有生效交互 | 仅静态核对 |
|---|---:|---:|---:|---:|---:|
| [F01 服务启动与配置](#f01) | 53 | 15 | 0 | 11 | 2 |
| [F02 Web 身份认证](#f02) | 27 | 19 | 0 | 14 | 1 |
| [F03 账号管理](#f03) | 43 | 37 | 0 | 35 | 0 |
| [F04 工作区与授权](#f04) | 14 | 8 | 0 | 0 | 1 |
| [F05 SSH 环境管理](#f05) | 53 | 33 | 0 | 24 | 2 |
| [F06 SSH 凭据管理](#f06) | 22 | 15 | 0 | 15 | 1 |
| [F07 SSH 连接生命周期](#f07) | 38 | 18 | 0 | 15 | 0 |
| [F08 Codex 后台接入](#f08) | 43 | 7 | 0 | 0 | 1 |
| [F09 会话发现与目录](#f09) | 44 | 25 | 1 | 30 | 3 |
| [F10 会话生命周期](#f10) | 31 | 27 | 0 | 26 | 0 |
| [F11 目录与文件管理](#f11) | 29 | 29 | 0 | 20 | 3 |
| [F12 消息发送](#f12) | 22 | 22 | 0 | 19 | 1 |
| [F13 附件与图片](#f13) | 14 | 14 | 0 | 11 | 0 |
| [F14 实时监控](#f14) | 31 | 31 | 2 | 26 | 2 |
| [F15 人工交互](#f15) | 53 | 53 | 0 | 36 | 1 |
| [F16 历史与阅读](#f16) | 46 | 39 | 0 | 25 | 2 |
| [F17 内容展示](#f17) | 22 | 22 | 0 | 22 | 2 |
| [F18 计划与目标](#f18) | 96 | 87 | 3 | 83 | 1 |
| [F19 模型与账户](#f19) | 28 | 25 | 0 | 22 | 4 |
| [F20 SSH 交互终端](#f20) | 43 | 43 | 2 | 40 | 3 |
| [F21 个人设置与多端协同](#f21) | 88 | 81 | 0 | 58 | 5 |
| [F22 通知与移动端](#f22) | 31 | 17 | 0 | 20 | 2 |
| [F23 操作可靠性与安全](#f23) | 51 | 30 | 1 | 17 | 1 |
| [F24 运维与发布](#f24) | 149 | 26 | 0 | 18 | 12 |

<a id="f01"></a>

### F01 服务启动与配置

[功能域目录](#areas) · [完整功能](../features/F01.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F01-001](../features/F01.md#f01-001) 启动单一 HTTPS 服务 | 服务与后台 | — | — | 部分验证 |
| [F01-002](../features/F01.md#f01-002) 默认状态目录 | 服务与后台 | — | — | 仅静态核对 |
| [F01-003](../features/F01.md#f01-003) 隐式读取目录内配置 | 服务与后台 | — | — | 部分验证 |
| [F01-004](../features/F01.md#f01-004) 交叉核验状态目录 | 服务与后台 | — | — | 部分验证 |
| [F01-005](../features/F01.md#f01-005) 解析相对路径与主目录 | 服务与后台 | — | — | 部分验证 |
| [F01-006](../features/F01.md#f01-006) 拒绝未支持的 TOML 项 | 服务与后台 | — | — | 部分验证 |
| [F01-007](../features/F01.md#f01-007) 环境变量优先级 | 服务与后台 | — | — | 部分验证 |
| [F01-008](../features/F01.md#f01-008) 拒绝旧模式与本地直连 | 服务与后台 | — | — | 部分验证 |
| [F01-009](../features/F01.md#f01-009) 只读预检 | 服务与后台 | — | — | 部分验证 |
| [F01-010](../features/F01.md#f01-010) 普通用户运行 | 服务与后台 | — | — | 环境受限 |
| [F01-011](../features/F01.md#f01-011) 私有状态目录和文件 | 服务与后台 | — | — | 环境受限 |
| [F01-012](../features/F01.md#f01-012) 互斥持有实例锁 | 服务与后台 | — | — | 部分验证 |
| [F01-013](../features/F01.md#f01-013) 默认回环与显式端口 | 服务与后台 | — | — | 部分验证 |
| [F01-014](../features/F01.md#f01-014) 局域网第二监听器 | 服务与后台 | — | — | 部分验证 |
| [F01-015](../features/F01.md#f01-015) 端口冲突与回滚 | 服务与后台 | — | — | 部分验证 |
| [F01-016](../features/F01.md#f01-016) 交互首次启动 | 服务与后台 | — | — | 部分验证 |
| [F01-017](../features/F01.md#f01-017) 首启中断续作 | 服务与后台 | — | — | 部分验证 |
| [F01-018](../features/F01.md#f01-018) 初始化会话及凭据密钥 | 服务与后台 | — | — | 部分验证 |
| [F01-019](../features/F01.md#f01-019) 创建中央库与校验版本 | 服务与后台 | — | — | 部分验证 |
| [F01-020](../features/F01.md#f01-020) 首个管理员与一次性口令 | 服务与后台 | — | — | 部分验证 |
| [F01-021](../features/F01.md#f01-021) 回环自签证书 | 服务与后台 | — | — | 部分验证 |
| [F01-022](../features/F01.md#f01-022) 自定义 HTTPS 证书对 | 服务与后台 | — | — | 部分验证 |
| [F01-023](../features/F01.md#f01-023) 局域网证书 IP 核验 | 服务与后台 | — | — | 部分验证 |
| [F01-024](../features/F01.md#f01-024) 可信来源与 Host | 服务与后台 | — | — | 部分验证 |
| [F01-025](../features/F01.md#f01-025) 浏览器响应保护 | 服务与后台 | — | — | 部分验证 |
| [F01-026](../features/F01.md#f01-026) 可配置 HSTS | 服务与后台 | — | — | 部分验证 |
| [F01-027](../features/F01.md#f01-027) 请求方法与分路径体积控制 | 服务与后台 | — | — | 部分验证 |
| [F01-028](../features/F01.md#f01-028) 加载服务依赖与预检 | 服务与后台 | — | — | 部分验证 |
| [F01-029](../features/F01.md#f01-029) 后台任务启动与逆序释放 | 服务与后台 | — | — | 部分验证 |
| [F01-030](../features/F01.md#f01-030) 受控关停与连接排空 | 服务与后台 | — | — | 部分验证 |
| [F01-031](../features/F01.md#f01-031) 入口页面和登录路径 | 服务与客户端 | [P01](../reports/protocols.md#p01) | — | 部分验证 |
| [F01-032](../features/F01.md#f01-032) 旧版入口路径兼容 | 服务与客户端 | [P01](../reports/protocols.md#p01)、[P02](../reports/protocols.md#p02) | — | 部分验证 |
| [F01-033](../features/F01.md#f01-033) 静态清单与应用图标 | 服务与客户端 | [P02](../reports/protocols.md#p02) | — | 部分验证 |
| [F01-034](../features/F01.md#f01-034) 预压缩静态资源协商 | 服务与客户端 | — | — | 部分验证 |
| [F01-035](../features/F01.md#f01-035) 指纹资源缓存 | 服务与客户端 | — | — | 部分验证 |
| [F01-038](../features/F01.md#f01-038) 部署标记及功能开关发现 | 服务与客户端 | [H028](../reports/protocols.md#h028) | — | 部分验证 |
| [F01-039](../features/F01.md#f01-039) 启动并发检查与恢复 | 服务与客户端 | [H027](../reports/protocols.md#h027)、[H028](../reports/protocols.md#h028) | — | 部分验证 |
| [F01-040](../features/F01.md#f01-040) 按部署限制消息正文字数 | 服务与客户端 | [H028](../reports/protocols.md#h028)、[H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F01-041](../features/F01.md#f01-041) 按部署限制单条消息图片数 | 服务与客户端 | [H028](../reports/protocols.md#h028)、[H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F01-042](../features/F01.md#f01-042) 按部署限制单张图片大小 | 服务与客户端 | [H028](../reports/protocols.md#h028)、[H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F01-043](../features/F01.md#f01-043) 按部署限制文本附件个数 | 服务与客户端 | [H028](../reports/protocols.md#h028)、[H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F01-044](../features/F01.md#f01-044) 按部署限制文本附件合计字节数 | 服务与客户端 | [H028](../reports/protocols.md#h028)、[H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F01-045](../features/F01.md#f01-045) 按部署限制工程文件上传大小 | 服务与客户端 | [H028](../reports/protocols.md#h028)、[H101](../reports/protocols.md#h101) | — | 部分验证 |
| [F01-046](../features/F01.md#f01-046) 校验已安装状态和凭据库 | 服务与后台 | — | — | 部分验证 |
| [F01-047](../features/F01.md#f01-047) 私有文件独占创建和原子发布 | 服务与后台 | — | — | 部分验证 |
| [F01-048](../features/F01.md#f01-048) 读取前后核对私有文件 | 服务与后台 | — | — | 部分验证 |
| [F01-049](../features/F01.md#f01-049) 历史 Windows 私有状态位置与卷限制 | 服务与后台 | — | — | 环境受限 |
| [F01-050](../features/F01.md#f01-050) 历史 Windows 私有权限及句柄核验 | 服务与后台 | — | — | 环境受限 |
| [F01-051](../features/F01.md#f01-051) 历史 Windows 实例锁与监听排他 | 服务与后台 | — | — | 环境受限 |
| [F01-052](../features/F01.md#f01-052) 统一 HTTP 服务容量与代理行为 | 服务与后台 | — | — | 仅静态核对 |
| [F01-053](../features/F01.md#f01-053) 限制公开路由和自动跳转 | 服务与后台 | — | — | 部分验证 |
| [F01-054](../features/F01.md#f01-054) 统一输入、对象和数据库错误响应 | 服务与客户端 | — | — | 部分验证 |
| [F01-055](../features/F01.md#f01-055) 判断停服是否属于正式更新切换 | 服务与客户端 | — | — | 部分验证 |

<a id="f02"></a>

### F02 Web 身份认证

[功能域目录](#areas) · [完整功能](../features/F02.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F02-001](../features/F02.md#f02-001) 无身份共享登录能力协商 | 服务与客户端 | [H027](../reports/protocols.md#h027) | — | 部分验证 |
| [F02-002](../features/F02.md#f02-002) 初始化浏览器标识 | 服务与客户端 | [H027](../reports/protocols.md#h027) | — | 部分验证 |
| [F02-003](../features/F02.md#f02-003) 登录政策发现 | 服务与客户端 | [H027](../reports/protocols.md#h027) | — | 部分验证 |
| [F02-004](../features/F02.md#f02-004) 受限工作台延迟加载 | 服务与客户端 | [H027](../reports/protocols.md#h027) | — | 部分验证 |
| [F02-008](../features/F02.md#f02-008) 标准化用户名与口令核验 | 服务与客户端 | [H020](../reports/protocols.md#h020) | — | 部分验证 |
| [F02-009](../features/F02.md#f02-009) 登录计算并发控制 | 服务与后台 | — | — | 仅静态核对 |
| [F02-010](../features/F02.md#f02-010) 登录频率限制 | 服务与后台 | [H020](../reports/protocols.md#h020)、[H022](../reports/protocols.md#h022) | — | 部分验证 |
| [F02-011](../features/F02.md#f02-011) 登录成功升级旧口令摘要 | 服务与后台 | [H020](../reports/protocols.md#h020) | — | 部分验证 |
| [F02-012](../features/F02.md#f02-012) 同浏览器并发登录仲裁 | 服务与客户端 | [H020](../reports/protocols.md#h020) | 迁移 24 | 部分验证 |
| [F02-013](../features/F02.md#f02-013) 登录提交时重核账号 | 服务与后台 | [H020](../reports/protocols.md#h020) | — | 部分验证 |
| [F02-014](../features/F02.md#f02-014) 端口隔离的浏览器 Cookie | 服务与客户端 | [H020](../reports/protocols.md#h020) | — | 部分验证 |
| [F02-015](../features/F02.md#f02-015) 会话有效期与保持登录 | 服务与客户端 | [H020](../reports/protocols.md#h020) | 迁移 1 | 部分验证 |
| [F02-016](../features/F02.md#f02-016) 首个默认管理员可信入口限制 | 服务与客户端 | [H020](../reports/protocols.md#h020)、[H022](../reports/protocols.md#h022) | — | 部分验证 |
| [F02-017](../features/F02.md#f02-017) 初始改密强制门槛 | 服务与客户端 | [H022](../reports/protocols.md#h022)、[H027](../reports/protocols.md#h027) | 迁移 7 | 部分验证 |
| [F02-018](../features/F02.md#f02-018) 修改个人密码 | 服务与客户端 | [H022](../reports/protocols.md#h022) | — | 部分验证 |
| [F02-019](../features/F02.md#f02-019) 改密后撤销所有旧设备并重新认证 | 服务与客户端 | [H022](../reports/protocols.md#h022) | — | 部分验证 |
| [F02-020](../features/F02.md#f02-020) 主动确认当前身份 | 服务与后台 | [H019](../reports/protocols.md#h019) | — | 部分验证 |
| [F02-021](../features/F02.md#f02-021) 跨设备会话并存与重启恢复 | 服务与客户端 | [H027](../reports/protocols.md#h027) | 迁移 1 | 部分验证 |
| [F02-022](../features/F02.md#f02-022) 清理过期设备和浏览器记录 | 服务与后台 | [H020](../reports/protocols.md#h020) | — | 部分验证 |
| [F02-023](../features/F02.md#f02-023) 设备最近活跃时间 | 服务与后台 | — | 迁移 17 | 部分验证 |
| [F02-024](../features/F02.md#f02-024) 请求级设备身份核验 | 服务与客户端 | [H027](../reports/protocols.md#h027) | — | 部分验证 |
| [F02-025](../features/F02.md#f02-025) 设备与用户总请求频率限制 | 服务与后台 | — | — | 部分验证 |
| [F02-030](../features/F02.md#f02-030) 身份失效后恢复 | 服务与客户端 | [H027](../reports/protocols.md#h027) | — | 部分验证 |
| [F02-033](../features/F02.md#f02-033) 切回前台时遮盖私有页面 | 服务与客户端 | [H027](../reports/protocols.md#h027) | — | 部分验证 |
| [F02-036](../features/F02.md#f02-036) 显式退出当前设备 | 服务与客户端 | [H021](../reports/protocols.md#h021) | 迁移 9 | 部分验证 |
| [F02-037](../features/F02.md#f02-037) 退出结果不明时只读核对 | 服务与客户端 | [H021](../reports/protocols.md#h021)、[H027](../reports/protocols.md#h027) | — | 部分验证 |
| [F02-041](../features/F02.md#f02-041) 登录及个人认证动作的审计 | 服务与客户端 | [H019](../reports/protocols.md#h019)、[H020](../reports/protocols.md#h020)、[H021](../reports/protocols.md#h021)、[H022](../reports/protocols.md#h022) | — | 部分验证 |

<a id="f03"></a>

### F03 账号管理

[功能域目录](#areas) · [完整功能](../features/F03.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F03-001](../features/F03.md#f03-001) 查看个人资料 | 服务与客户端 | [H027](../reports/protocols.md#h027) | — | 部分验证 |
| [F03-004](../features/F03.md#f03-004) 查询平台用户名单 | 服务与客户端 | [H008](../reports/protocols.md#h008) | — | 部分验证 |
| [F03-005](../features/F03.md#f03-005) 指定普通用户初始密码 | 服务与客户端 | [H009](../reports/protocols.md#h009) | 迁移 1 | 部分验证 |
| [F03-006](../features/F03.md#f03-006) 显式创建额外管理员 | 服务与客户端 | [H009](../reports/protocols.md#h009)、[H010](../reports/protocols.md#h010) | 迁移 1 | 部分验证 |
| [F03-007](../features/F03.md#f03-007) 初始密码策略 | 服务与客户端 | [H009](../reports/protocols.md#h009)、[H027](../reports/protocols.md#h027) | — | 部分验证 |
| [F03-008](../features/F03.md#f03-008) 生成一次性初始密码 | 服务与客户端 | [H010](../reports/protocols.md#h010) | — | 部分验证 |
| [F03-009](../features/F03.md#f03-009) 禁用账号及回收访问 | 服务与客户端 | [H011](../reports/protocols.md#h011) | — | 部分验证 |
| [F03-010](../features/F03.md#f03-010) 重新启用账号 | 服务与客户端 | [H011](../reports/protocols.md#h011) | — | 部分验证 |
| [F03-011](../features/F03.md#f03-011) 防止失去最后一个可用管理员 | 服务与客户端 | [H011](../reports/protocols.md#h011)、[H012](../reports/protocols.md#h012)、[H013](../reports/protocols.md#h013)、[H014](../reports/protocols.md#h014) | — | 部分验证 |
| [F03-012](../features/F03.md#f03-012) 将普通账号提升为管理员 | 服务与客户端 | [H013](../reports/protocols.md#h013) | — | 部分验证 |
| [F03-013](../features/F03.md#f03-013) 将管理员降为普通用户 | 服务与客户端 | [H013](../reports/protocols.md#h013) | — | 部分验证 |
| [F03-014](../features/F03.md#f03-014) 变更角色后撤销旧授权 | 服务与客户端 | [H013](../reports/protocols.md#h013) | — | 部分验证 |
| [F03-015](../features/F03.md#f03-015) 强制重设临时密码 | 服务与客户端 | [H014](../reports/protocols.md#h014) | — | 部分验证 |
| [F03-016](../features/F03.md#f03-016) 永久关闭 Web 账号 | 服务与客户端 | [H012](../reports/protocols.md#h012) | — | 部分验证 |
| [F03-017](../features/F03.md#f03-017) 离职时回收环境并封存未决操作 | 服务与客户端 | [H012](../reports/protocols.md#h012) | — | 部分验证 |
| [F03-018](../features/F03.md#f03-018) 单独初始化首个管理员 | 服务与后台 | — | — | 部分验证 |
| [F03-019](../features/F03.md#f03-019) 离线交接平台管理权 | 服务与后台 | — | — | 部分验证 |
| [F03-020](../features/F03.md#f03-020) 离线紧急恢复管理员 | 服务与后台 | — | — | 部分验证 |
| [F03-021](../features/F03.md#f03-021) 数据库限制最后管理员和离职状态 | 服务与后台 | — | 迁移 18 | 部分验证 |
| [F03-022](../features/F03.md#f03-022) 票据和自助凭据被动失效 | 服务与后台 | — | 迁移 17、迁移 20 | 部分验证 |
| [F03-023](../features/F03.md#f03-023) 按签发人查询定向票据 | 服务与客户端 | [H001](../reports/protocols.md#h001) | — | 部分验证 |
| [F03-024](../features/F03.md#f03-024) 创建指定用户名的邀请 | 服务与客户端 | [H002](../reports/protocols.md#h002) | 迁移 17 | 部分验证 |
| [F03-025](../features/F03.md#f03-025) 签发限时管理员恢复码 | 服务与客户端 | [H002](../reports/protocols.md#h002) | 迁移 17 | 部分验证 |
| [F03-026](../features/F03.md#f03-026) 创建不限用户名的开放邀请 | 服务与客户端 | [H005](../reports/protocols.md#h005) | — | 部分验证 |
| [F03-027](../features/F03.md#f03-027) 查看待用开放邀请 | 服务与客户端 | [H004](../reports/protocols.md#h004) | — | 部分验证 |
| [F03-028](../features/F03.md#f03-028) 控制邀请有效期和票据容量 | 服务与客户端 | [H002](../reports/protocols.md#h002)、[H005](../reports/protocols.md#h005) | — | 部分验证 |
| [F03-029](../features/F03.md#f03-029) 撤销未消费票据 | 服务与客户端 | [H003](../reports/protocols.md#h003) | — | 部分验证 |
| [F03-030](../features/F03.md#f03-030) 敏感结果显示前核对身份 | 服务与客户端 | [H027](../reports/protocols.md#h027) | — | 部分验证 |
| [F03-032](../features/F03.md#f03-032) 解析邀请深链接 | 服务与客户端 | [H027](../reports/protocols.md#h027) | — | 部分验证 |
| [F03-033](../features/F03.md#f03-033) 消费票据的有效性与并发控制 | 服务与客户端 | [H018](../reports/protocols.md#h018) | — | 部分验证 |
| [F03-034](../features/F03.md#f03-034) 接受指定用户名邀请 | 服务与客户端 | [H018](../reports/protocols.md#h018) | — | 部分验证 |
| [F03-035](../features/F03.md#f03-035) 领取开放邀请时选择新用户名 | 服务与客户端 | [H018](../reports/protocols.md#h018) | — | 部分验证 |
| [F03-036](../features/F03.md#f03-036) 用管理员恢复码重设密码 | 服务与客户端 | [H018](../reports/protocols.md#h018) | — | 部分验证 |
| [F03-037](../features/F03.md#f03-037) 开放注册入口及直达链接 | 服务与客户端 | [H026](../reports/protocols.md#h026)、[H027](../reports/protocols.md#h027) | — | 部分验证 |
| [F03-038](../features/F03.md#f03-038) 自主注册普通账号 | 服务与客户端 | [H026](../reports/protocols.md#h026) | — | 部分验证 |
| [F03-039](../features/F03.md#f03-039) 注册后一次展示恢复码 | 服务与客户端 | [H026](../reports/protocols.md#h026) | — | 部分验证 |
| [F03-040](../features/F03.md#f03-040) 自助注册和找回独立限流 | 服务与后台 | [H023](../reports/protocols.md#h023)、[H026](../reports/protocols.md#h026) | — | 部分验证 |
| [F03-041](../features/F03.md#f03-041) 查询当前找回方式 | 服务与客户端 | [H024](../reports/protocols.md#h024) | 迁移 20 | 部分验证 |
| [F03-042](../features/F03.md#f03-042) 设置或轮换自助恢复码 | 服务与客户端 | [H025](../reports/protocols.md#h025) | 迁移 20 | 部分验证 |
| [F03-043](../features/F03.md#f03-043) 使用辅助问题找回 | 服务与客户端 | [H025](../reports/protocols.md#h025) | — | 部分验证 |
| [F03-044](../features/F03.md#f03-044) 联合设置恢复码和问题 | 服务与客户端 | [H025](../reports/protocols.md#h025) | — | 部分验证 |
| [F03-045](../features/F03.md#f03-045) 按已设置方式核对自助找回 | 服务与客户端 | [H023](../reports/protocols.md#h023) | — | 部分验证 |
| [F03-046](../features/F03.md#f03-046) 自助重设密码并消费找回凭据 | 服务与客户端 | [H023](../reports/protocols.md#h023) | — | 部分验证 |

<a id="f04"></a>

### F04 工作区与授权

[功能域目录](#areas) · [完整功能](../features/F04.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F04-001](../features/F04.md#f04-001) 随账号建立个人工作区 | 服务与后台 | — | 迁移 1 | 部分验证 |
| [F04-002](../features/F04.md#f04-002) 从登录身份确定工作区 | 服务与客户端 | [H027](../reports/protocols.md#h027) | 迁移 1 | 部分验证 |
| [F04-003](../features/F04.md#f04-003) 查询工作区列表 | 服务与后台 | [H112](../reports/protocols.md#h112) | — | 仅静态核对 |
| [F04-004](../features/F04.md#f04-004) 查询本人工作区成员 | 服务与后台 | [H113](../reports/protocols.md#h113) | — | 部分验证 |
| [F04-005](../features/F04.md#f04-005) 事务内复核当前授权 | 服务与后台 | — | — | 部分验证 |
| [F04-006](../features/F04.md#f04-006) 平台管理与目标访问分离 | 服务与客户端 | [H045](../reports/protocols.md#h045)、[H048](../reports/protocols.md#h048) | — | 部分验证 |
| [F04-007](../features/F04.md#f04-007) 区分目标可见性和可管理性 | 服务与客户端 | [H045](../reports/protocols.md#h045)、[H048](../reports/protocols.md#h048) | 迁移 2 | 部分验证 |
| [F04-008](../features/F04.md#f04-008) 目标操作核对所有者和绑定 | 服务与客户端 | [H079](../reports/protocols.md#h079) | 迁移 2 | 部分验证 |
| [F04-009](../features/F04.md#f04-009) 多个 Web 身份独立接入同一 SSH 账号 | 服务与客户端 | [H030](../reports/protocols.md#h030)、[H031](../reports/protocols.md#h031) | 迁移 25 | 部分验证 |
| [F04-010](../features/F04.md#f04-010) 在线连接与当前请求双重授权 | 服务与客户端 | — | — | 部分验证 |
| [F04-011](../features/F04.md#f04-011) 在线期间切换有效设备 | 服务与后台 | — | — | 部分验证 |
| [F04-012](../features/F04.md#f04-012) 记录权限撤销事件 | 服务与后台 | — | 迁移 18 | 部分验证 |
| [F04-014](../features/F04.md#f04-014) 目录和正文返回前复核访问权 | 服务与客户端 | [H080](../reports/protocols.md#h080)、[H108](../reports/protocols.md#h108)、[H111](../reports/protocols.md#h111) | — | 部分验证 |
| [F04-015](../features/F04.md#f04-015) 账号与 SSH 授权变更和审计同事务 | 服务与客户端 | [H009](../reports/protocols.md#h009)、[H011](../reports/protocols.md#h011)、[H047](../reports/protocols.md#h047) | — | 部分验证 |

<a id="f05"></a>

### F05 SSH 环境管理

[功能域目录](#areas) · [完整功能](../features/F05.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F05-001](../features/F05.md#f05-001) 连接管理列表与刷新 | 服务与客户端 | [H017](../reports/protocols.md#h017)、[H032](../reports/protocols.md#h032)、[H033](../reports/protocols.md#h033)、[H045](../reports/protocols.md#h045) | — | 部分验证 |
| [F05-004](../features/F05.md#f05-004) 显示目标详情与在线快捷入口 | 服务与客户端 | [H045](../reports/protocols.md#h045)、[H048](../reports/protocols.md#h048) | — | 部分验证 |
| [F05-005](../features/F05.md#f05-005) 获取部署登记能力 | 服务与客户端 | [H032](../reports/protocols.md#h032) | — | 部分验证 |
| [F05-008](../features/F05.md#f05-008) 提交待核准 Linux 环境申请 | 服务与客户端 | [H034](../reports/protocols.md#h034) | 迁移 4 | 部分验证 |
| [F05-009](../features/F05.md#f05-009) 重复申请复用待办或已有批准 | 服务与客户端 | [H034](../reports/protocols.md#h034) | 迁移 4 | 部分验证 |
| [F05-010](../features/F05.md#f05-010) 查询并继续未完成登记 | 服务与客户端 | [H033](../reports/protocols.md#h033) | — | 部分验证 |
| [F05-011](../features/F05.md#f05-011) 撤回待核准申请 | 服务与客户端 | [H035](../reports/protocols.md#h035) | — | 部分验证 |
| [F05-012](../features/F05.md#f05-012) 部署者离线核准目标 | 服务与后台 | — | 迁移 3 | 部分验证 |
| [F05-013](../features/F05.md#f05-013) 核准与清理对应待办 | 服务与客户端 | [H030](../reports/protocols.md#h030) | — | 部分验证 |
| [F05-014](../features/F05.md#f05-014) 列出可认领 SSH 绑定 | 服务与客户端 | [H017](../reports/protocols.md#h017) | — | 部分验证 |
| [F05-015](../features/F05.md#f05-015) 按批准标识认领环境 | 服务与客户端 | [H046](../reports/protocols.md#h046) | 迁移 2、迁移 3 | 部分验证 |
| [F05-016](../features/F05.md#f05-016) 限制当前批准和目标数量 | 服务与客户端 | [H030](../reports/protocols.md#h030)、[H031](../reports/protocols.md#h031)、[H046](../reports/protocols.md#h046) | — | 仅静态核对 |
| [F05-017](../features/F05.md#f05-017) 防止篡改批准和重复绑定 | 服务与后台 | — | 迁移 3 | 部分验证 |
| [F05-018](../features/F05.md#f05-018) 部署者撤销批准 | 服务与后台 | — | — | 部分验证 |
| [F05-019](../features/F05.md#f05-019) 验证 Socket 归属清单 | 服务与后台 | — | — | 部分验证 |
| [F05-020](../features/F05.md#f05-020) 只读评估现有 Socket 归属 | 服务与后台 | — | — | 部分验证 |
| [F05-021](../features/F05.md#f05-021) 独占激活 Socket 归属策略 | 服务与后台 | — | 迁移 12 | 部分验证 |
| [F05-022](../features/F05.md#f05-022) 归属策略生效后限制连接 | 服务与客户端 | [H017](../reports/protocols.md#h017)、[H032](../reports/protocols.md#h032)、[H046](../reports/protocols.md#h046) | 迁移 12 | 部分验证 |
| [F05-023](../features/F05.md#f05-023) 读取部署固定主机公钥 | 服务与后台 | — | — | 部分验证 |
| [F05-024](../features/F05.md#f05-024) 可信主机文件权限及规模 | 服务与后台 | — | — | 部分验证 |
| [F05-025](../features/F05.md#f05-025) 加载用户已有 known_hosts | 服务与后台 | — | — | 部分验证 |
| [F05-026](../features/F05.md#f05-026) 装入系统回环 SSH 公钥 | 服务与后台 | — | — | 部分验证 |
| [F05-027](../features/F05.md#f05-027) 校验 Linux 登记端点与固定路径 | 服务与客户端 | [H030](../reports/protocols.md#h030)、[H034](../reports/protocols.md#h034) | — | 部分验证 |
| [F05-028](../features/F05.md#f05-028) 识别本机与普通系统用户 | 服务与后台 | — | — | 部分验证 |
| [F05-029](../features/F05.md#f05-029) 核验本机同 UID 的 SSH 账号 | 服务与后台 | — | — | 部分验证 |
| [F05-030](../features/F05.md#f05-030) 核验同账号控制路径及所有权 | 服务与后台 | — | — | 部分验证 |
| [F05-031](../features/F05.md#f05-031) 允许启动后出现的原生同账号别名 | 服务与后台 | — | — | 部分验证 |
| [F05-032](../features/F05.md#f05-032) 区分 Windows 原生目标与 Linux 目标 | 服务与客户端 | [H030](../reports/protocols.md#h030)、[H031](../reports/protocols.md#h031) | — | 部分验证 |
| [F05-033](../features/F05.md#f05-033) Windows 宿主遗留远端限制 | 服务与后台 | — | — | 部分验证 |
| [F05-034](../features/F05.md#f05-034) 限制首次确认私网范围 | 服务与后台 | — | — | 部分验证 |
| [F05-035](../features/F05.md#f05-035) 限制可探测的首次 SSH 端点 | 服务与客户端 | [H044](../reports/protocols.md#h044) | — | 部分验证 |
| [F05-036](../features/F05.md#f05-036) 优先复用已核验主机类型 | 服务与客户端 | [H044](../reports/protocols.md#h044) | — | 部分验证 |
| [F05-037](../features/F05.md#f05-037) 首次探测并显示 Ed25519 指纹 | 服务与客户端 | [H044](../reports/protocols.md#h044) | — | 部分验证 |
| [F05-038](../features/F05.md#f05-038) 限制主机核验尝试和并发 | 服务与后台 | [H044](../reports/protocols.md#h044) | — | 仅静态核对 |
| [F05-039](../features/F05.md#f05-039) 自动判断 SSH 服务平台 | 服务与客户端 | [H044](../reports/protocols.md#h044) | — | 部分验证 |
| [F05-040](../features/F05.md#f05-040) 未知平台时明确指定系统 | 服务与客户端 | [H030](../reports/protocols.md#h030)、[H031](../reports/protocols.md#h031)、[H044](../reports/protocols.md#h044) | — | 部分验证 |
| [F05-041](../features/F05.md#f05-041) 绑定首次确认的设备与两分钟有效期 | 服务与客户端 | [H030](../reports/protocols.md#h030)、[H031](../reports/protocols.md#h031)、[H044](../reports/protocols.md#h044) | — | 部分验证 |
| [F05-042](../features/F05.md#f05-042) 持久记录已确认的主机公钥 | 服务与客户端 | [H030](../reports/protocols.md#h030)、[H031](../reports/protocols.md#h031) | — | 部分验证 |
| [F05-043](../features/F05.md#f05-043) 直接登记 Linux 设备 | 服务与客户端 | [H030](../reports/protocols.md#h030) | — | 部分验证 |
| [F05-044](../features/F05.md#f05-044) 直接登记 Windows 原生设备 | 服务与客户端 | [H031](../reports/protocols.md#h031) | — | 部分验证 |
| [F05-045](../features/F05.md#f05-045) 禁止隐式重复和别名冲突 | 服务与客户端 | [H030](../reports/protocols.md#h030)、[H031](../reports/protocols.md#h031) | — | 部分验证 |
| [F05-046](../features/F05.md#f05-046) 新登记并发占位和限流 | 服务与后台 | [H030](../reports/protocols.md#h030)、[H031](../reports/protocols.md#h031) | — | 部分验证 |
| [F05-047](../features/F05.md#f05-047) 核验原生目录后才发布目标 | 服务与客户端 | [H030](../reports/protocols.md#h030)、[H031](../reports/protocols.md#h031) | — | 部分验证 |
| [F05-048](../features/F05.md#f05-048) 区分登记失败阶段 | 服务与客户端 | [H030](../reports/protocols.md#h030)、[H031](../reports/protocols.md#h031) | — | 部分验证 |
| [F05-049](../features/F05.md#f05-049) 判断首次连接的目录是否为空 | 服务与客户端 | [H030](../reports/protocols.md#h030)、[H031](../reports/protocols.md#h031) | — | 部分验证 |
| [F05-051](../features/F05.md#f05-051) 更改连接名称及版本 | 服务与客户端 | [H049](../reports/protocols.md#h049) | 迁移 5 | 部分验证 |
| [F05-052](../features/F05.md#f05-052) 确认并移除连接 | 服务与客户端 | [H047](../reports/protocols.md#h047) | — | 部分验证 |
| [F05-053](../features/F05.md#f05-053) 禁用绑定和目标时联动清理 | 服务与后台 | — | 迁移 9、迁移 10、迁移 12 | 部分验证 |
| [F05-060](../features/F05.md#f05-060) 强制直接登记与可信主机来源 | 服务与客户端 | [H032](../reports/protocols.md#h032)、[H034](../reports/protocols.md#h034) | — | 部分验证 |
| [F05-061](../features/F05.md#f05-061) 连接既有环境时重查主机绑定 | 服务与客户端 | [H055](../reports/protocols.md#h055)、[H075](../reports/protocols.md#h075) | — | 部分验证 |
| [F05-062](../features/F05.md#f05-062) 历史归属清单的本机路径标记 | 服务与后台 | — | — | 部分验证 |
| [F05-063](../features/F05.md#f05-063) 重启和网络范围变化后重查已确认主机 | 服务与客户端 | [H044](../reports/protocols.md#h044)、[H075](../reports/protocols.md#h075) | — | 部分验证 |
| [F05-066](../features/F05.md#f05-066) 打开新增设备表单、调整高级选项和安全退出 | 服务与客户端 | — | — | 部分验证 |

<a id="f06"></a>

### F06 SSH 凭据管理

[功能域目录](#areas) · [完整功能](../features/F06.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F06-001](../features/F06.md#f06-001) 单独初始化 SSH 凭据库 | 服务与后台 | — | — | 部分验证 |
| [F06-002](../features/F06.md#f06-002) 判定能否保存 SSH 密码 | 服务与客户端 | [H032](../reports/protocols.md#h032)、[H056](../reports/protocols.md#h056) | — | 部分验证 |
| [F06-003](../features/F06.md#f06-003) 核验凭据库主密钥和版本 | 服务与后台 | — | 迁移 3 | 部分验证 |
| [F06-004](../features/F06.md#f06-004) 读取目标凭据元信息 | 服务与客户端 | [H056](../reports/protocols.md#h056) | — | 部分验证 |
| [F06-006](../features/F06.md#f06-006) 临时密码认证 | 服务与客户端 | [H030](../reports/protocols.md#h030)、[H031](../reports/protocols.md#h031)、[H055](../reports/protocols.md#h055) | — | 部分验证 |
| [F06-009](../features/F06.md#f06-009) 一次性 OpenSSH Ed25519 私钥验证 | 服务与客户端 | [H030](../reports/protocols.md#h030)、[H031](../reports/protocols.md#h031)、[H055](../reports/protocols.md#h055) | — | 部分验证 |
| [F06-010](../features/F06.md#f06-010) 约束临时私钥解析成本 | 服务与后台 | — | — | 部分验证 |
| [F06-011](../features/F06.md#f06-011) 私钥解析并发与限速 | 服务与后台 | — | — | 仅静态核对 |
| [F06-012](../features/F06.md#f06-012) 登记成功后记住密码 | 服务与客户端 | [H030](../reports/protocols.md#h030)、[H031](../reports/protocols.md#h031) | — | 部分验证 |
| [F06-013](../features/F06.md#f06-013) 已登记环境更新保存密码 | 服务与客户端 | [H055](../reports/protocols.md#h055) | — | 部分验证 |
| [F06-014](../features/F06.md#f06-014) 密码加密绑定目标和版本 | 服务与后台 | — | 迁移 10 | 部分验证 |
| [F06-015](../features/F06.md#f06-015) 使用保存密码明确连接 | 服务与客户端 | [H055](../reports/protocols.md#h055) | — | 部分验证 |
| [F06-016](../features/F06.md#f06-016) 忘记已保存密码 | 服务与客户端 | [H077](../reports/protocols.md#h077) | 迁移 10 | 部分验证 |
| [F06-017](../features/F06.md#f06-017) 生成连接专用 Ed25519 密钥 | 服务与客户端 | [H057](../reports/protocols.md#h057) | — | 部分验证 |
| [F06-018](../features/F06.md#f06-018) 只登记已有公钥 | 服务与客户端 | [H057](../reports/protocols.md#h057) | 迁移 3 | 部分验证 |
| [F06-019](../features/F06.md#f06-019) 加密保管专用私钥 | 服务与后台 | — | 迁移 3 | 部分验证 |
| [F06-020](../features/F06.md#f06-020) 用已登记专用密钥认证 | 服务与客户端 | [H055](../reports/protocols.md#h055) | — | 部分验证 |
| [F06-021](../features/F06.md#f06-021) 准备更换专用密钥 | 服务与客户端 | [H059](../reports/protocols.md#h059) | 迁移 5 | 部分验证 |
| [F06-022](../features/F06.md#f06-022) 显式验证候选密钥 | 服务与客户端 | [H055](../reports/protocols.md#h055) | — | 部分验证 |
| [F06-023](../features/F06.md#f06-023) 验证成功才切换专用密钥 | 服务与客户端 | [H055](../reports/protocols.md#h055) | — | 部分验证 |
| [F06-024](../features/F06.md#f06-024) 取消密钥轮换 | 服务与客户端 | [H058](../reports/protocols.md#h058) | — | 部分验证 |
| [F06-025](../features/F06.md#f06-025) 恢复前选择已验证的凭据 | 服务与后台 | [H075](../reports/protocols.md#h075) | — | 部分验证 |

<a id="f07"></a>

### F07 SSH 连接生命周期

[功能域目录](#areas) · [完整功能](../features/F07.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F07-003](../features/F07.md#f07-003) 读取连接状态与目标身份 | 服务与客户端 | [H079](../reports/protocols.md#h079) | — | 部分验证 |
| [F07-004](../features/F07.md#f07-004) 区分验证中、恢复等待和手动离线 | 服务与客户端 | [H045](../reports/protocols.md#h045)、[H079](../reports/protocols.md#h079) | — | 部分验证 |
| [F07-008](../features/F07.md#f07-008) 从详情发起连接验证 | 服务与客户端 | [H055](../reports/protocols.md#h055) | — | 部分验证 |
| [F07-009](../features/F07.md#f07-009) 连接操作去重与健康复用 | 服务与客户端 | [H055](../reports/protocols.md#h055)、[H075](../reports/protocols.md#h075) | — | 部分验证 |
| [F07-010](../features/F07.md#f07-010) 独立计算普通连接与自动恢复预算 | 服务与后台 | [H055](../reports/protocols.md#h055)、[H075](../reports/protocols.md#h075) | — | 部分验证 |
| [F07-011](../features/F07.md#f07-011) 共享 SSH 容量限制 | 服务与后台 | — | — | 部分验证 |
| [F07-012](../features/F07.md#f07-012) 保存连接尝试与清理旧记录 | 服务与后台 | — | 迁移 5 | 部分验证 |
| [F07-013](../features/F07.md#f07-013) 核验中持续检查设备和授权 | 服务与后台 | — | — | 部分验证 |
| [F07-014](../features/F07.md#f07-014) 按目标保持健康连接 | 服务与后台 | — | — | 部分验证 |
| [F07-015](../features/F07.md#f07-015) 一键使用已验证凭据重连 | 服务与客户端 | [H075](../reports/protocols.md#h075) | — | 部分验证 |
| [F07-016](../features/F07.md#f07-016) 重连缺凭据时引导详情 | 服务与客户端 | [H075](../reports/protocols.md#h075) | — | 部分验证 |
| [F07-017](../features/F07.md#f07-017) 手动操作接替待恢复任务 | 服务与客户端 | [H055](../reports/protocols.md#h055)、[H075](../reports/protocols.md#h075) | — | 部分验证 |
| [F07-018](../features/F07.md#f07-018) 确认断开前获取最新代次 | 服务与客户端 | [H063](../reports/protocols.md#h063)、[H079](../reports/protocols.md#h079) | — | 部分验证 |
| [F07-019](../features/F07.md#f07-019) 跨登录保持手动断开意图 | 服务与客户端 | [H063](../reports/protocols.md#h063)、[H079](../reports/protocols.md#h079) | 迁移 23 | 部分验证 |
| [F07-020](../features/F07.md#f07-020) 成功登录或改密后恢复既有环境 | 服务与客户端 | [H020](../reports/protocols.md#h020)、[H022](../reports/protocols.md#h022) | — | 部分验证 |
| [F07-021](../features/F07.md#f07-021) 工作台重新订阅后筛选可恢复的 SSH 连接 | 服务与客户端 | — | — | 部分验证 |
| [F07-022](../features/F07.md#f07-022) 普通读取不发起 SSH | 服务与客户端 | [H027](../reports/protocols.md#h027)、[H045](../reports/protocols.md#h045)、[H056](../reports/protocols.md#h056)、[H079](../reports/protocols.md#h079) | — | 部分验证 |
| [F07-023](../features/F07.md#f07-023) 重启后偏好读取短暂等待恢复 | 服务与后台 | — | — | 部分验证 |
| [F07-024](../features/F07.md#f07-024) 限制当前登录重复自动尝试 | 服务与客户端 | [H020](../reports/protocols.md#h020) | — | 部分验证 |
| [F07-025](../features/F07.md#f07-025) 区分登录恢复和掉线恢复的后台启动权限 | 服务与后台 | [H020](../reports/protocols.md#h020) | — | 部分验证 |
| [F07-026](../features/F07.md#f07-026) 按断线原因决定是否自动恢复 | 服务与后台 | — | — | 部分验证 |
| [F07-027](../features/F07.md#f07-027) 默认五次限时恢复 | 服务与后台 | — | — | 部分验证 |
| [F07-028](../features/F07.md#f07-028) 恢复等待不能被登录绕过 | 服务与后台 | — | — | 部分验证 |
| [F07-029](../features/F07.md#f07-029) 每次重试重新核对原授权 | 服务与后台 | — | — | 部分验证 |
| [F07-030](../features/F07.md#f07-030) 短暂恢复再掉线沿用原预算 | 服务与后台 | — | — | 部分验证 |
| [F07-031](../features/F07.md#f07-031) 恢复完成后替换连接代次 | 服务与客户端 | — | — | 部分验证 |
| [F07-032](../features/F07.md#f07-032) 查看和修改恢复策略 | 服务与客户端 | [H076](../reports/protocols.md#h076)、[H079](../reports/protocols.md#h079) | 迁移 23 | 部分验证 |
| [F07-033](../features/F07.md#f07-033) 扩展恢复绑定已验证身份与凭据 | 服务与客户端 | [H076](../reports/protocols.md#h076) | — | 部分验证 |
| [F07-034](../features/F07.md#f07-034) 持久关闭自动恢复 | 服务与客户端 | [H076](../reports/protocols.md#h076) | — | 部分验证 |
| [F07-035](../features/F07.md#f07-035) 回到默认短时恢复 | 服务与客户端 | [H076](../reports/protocols.md#h076) | — | 部分验证 |
| [F07-036](../features/F07.md#f07-036) 持久保存扩展故障进度 | 服务与后台 | — | 迁移 23 | 部分验证 |
| [F07-037](../features/F07.md#f07-037) 延长退避并尊重五分钟窗口 | 服务与后台 | — | — | 部分验证 |
| [F07-038](../features/F07.md#f07-038) 扩展恢复跨服务重启 | 服务与后台 | — | — | 部分验证 |
| [F07-039](../features/F07.md#f07-039) 扩展故障仅一次后台启动占用 | 服务与后台 | — | — | 部分验证 |
| [F07-040](../features/F07.md#f07-040) 扩展恢复发现身份或绑定变化时终止 | 服务与后台 | — | — | 部分验证 |
| [F07-041](../features/F07.md#f07-041) 退役旧连接并记录终止原因 | 服务与后台 | — | — | 部分验证 |
| [F07-042](../features/F07.md#f07-042) 按用户停止在途连接和恢复 | 服务与后台 | — | — | 部分验证 |
| [F07-043](../features/F07.md#f07-043) 关闭服务时取消登记和恢复 | 服务与后台 | — | — | 部分验证 |

<a id="f08"></a>

### F08 Codex 后台接入

[功能域目录](#areas) · [完整功能](../features/F08.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F08-001](../features/F08.md#f08-001) 每个目标共用原生客户端 | 服务与后台 | — | — | 部分验证 |
| [F08-002](../features/F08.md#f08-002) 先验证固定主机再认证 | 服务与后台 | — | — | 部分验证 |
| [F08-003](../features/F08.md#f08-003) SSH 建连超时和保活 | 服务与后台 | — | — | 部分验证 |
| [F08-004](../features/F08.md#f08-004) Linux 固定 StreamLocal 通道 | 服务与客户端 | — | — | 部分验证 |
| [F08-005](../features/F08.md#f08-005) Windows 固定原生代理通道 | 服务与客户端 | — | — | 部分验证 |
| [F08-006](../features/F08.md#f08-006) SSH 私有流升级原生 WebSocket | 服务与后台 | — | — | 部分验证 |
| [F08-007](../features/F08.md#f08-007) 原生链路心跳及关闭检测 | 服务与后台 | — | — | 部分验证 |
| [F08-008](../features/F08.md#f08-008) 分类 SSH 和原生传输失败 | 服务与客户端 | — | — | 部分验证 |
| [F08-009](../features/F08.md#f08-009) 限制后台探测与启动命令 | 服务与后台 | — | — | 部分验证 |
| [F08-010](../features/F08.md#f08-010) Linux 只在指定通道错误后探测 | 服务与后台 | — | — | 部分验证 |
| [F08-011](../features/F08.md#f08-011) 证明 Linux 标准后台确实缺失 | 服务与后台 | — | — | 部分验证 |
| [F08-012](../features/F08.md#f08-012) 识别重启后的 Linux 原生悬空别名 | 服务与后台 | — | — | 部分验证 |
| [F08-013](../features/F08.md#f08-013) Linux 经同一 SSH 尝试一次官方启动 | 服务与客户端 | — | — | 部分验证 |
| [F08-014](../features/F08.md#f08-014) Windows 代理失败后分阶段诊断 | 服务与客户端 | — | — | 部分验证 |
| [F08-015](../features/F08.md#f08-015) 证明 Windows 标准后台确实缺失 | 服务与后台 | — | — | 部分验证 |
| [F08-016](../features/F08.md#f08-016) Windows 原生后台单次启动和代理复验 | 服务与客户端 | — | — | 部分验证 |
| [F08-017](../features/F08.md#f08-017) 后台启动前后复核对象授权 | 服务与后台 | — | — | 部分验证 |
| [F08-018](../features/F08.md#f08-018) 按既有 SSH 打开项目文件子系统 | 服务与后台 | — | — | 部分验证 |
| [F08-019](../features/F08.md#f08-019) 关闭目标通道时释放传输资源 | 服务与后台 | — | — | 部分验证 |
| [F08-020](../features/F08.md#f08-020) 原生客户端初始化和人工审批声明 | 服务与后台 | — | initialize、initialized | 部分验证 |
| [F08-021](../features/F08.md#f08-021) 识别原生构建版本与 Codex 主目录 | 服务与后台 | — | initialize | 部分验证 |
| [F08-022](../features/F08.md#f08-022) 原生请求与响应关联 | 服务与后台 | — | — | 部分验证 |
| [F08-023](../features/F08.md#f08-023) 校验原生消息及隔离异常帧 | 服务与后台 | — | — | 仅静态核对 |
| [F08-024](../features/F08.md#f08-024) 原生发送前异步与同步复核 | 服务与后台 | — | — | 部分验证 |
| [F08-025](../features/F08.md#f08-025) 归类原生已知拒绝原因 | 服务与后台 | — | — | 部分验证 |
| [F08-026](../features/F08.md#f08-026) 以轻量原生目录验证接入 | 服务与后台 | — | — | 部分验证 |
| [F08-027](../features/F08.md#f08-027) 处理初始化期原生账号通知 | 服务与后台 | — | account/updated | 部分验证 |
| [F08-028](../features/F08.md#f08-028) 区分工作区路由就绪和账号切换 | 服务与后台 | — | account/read | 部分验证 |
| [F08-029](../features/F08.md#f08-029) 原生 ChatGPT 双字段身份 | 服务与后台 | — | — | 部分验证 |
| [F08-030](../features/F08.md#f08-030) 原生账号字段缺失时补查活动登录 | 服务与后台 | — | accountSession/list | 部分验证 |
| [F08-031](../features/F08.md#f08-031) 明确未登录模式按连接代次隔离 | 服务与后台 | — | — | 部分验证 |
| [F08-032](../features/F08.md#f08-032) API Key 模式按连接代次隔离 | 服务与后台 | — | — | 部分验证 |
| [F08-033](../features/F08.md#f08-033) 账号查询失败或信息模糊时禁止写入 | 服务与后台 | — | account/read | 部分验证 |
| [F08-034](../features/F08.md#f08-034) 身份缓存与实时核验分离 | 服务与后台 | — | — | 部分验证 |
| [F08-035](../features/F08.md#f08-035) 收到账号变化退役已发布连接 | 服务与客户端 | — | account/updated | 部分验证 |
| [F08-036](../features/F08.md#f08-036) 发现无通知的原生身份变化 | 服务与后台 | — | — | 部分验证 |
| [F08-037](../features/F08.md#f08-037) 按需建立独立历史只读通道 | 服务与后台 | — | — | 部分验证 |
| [F08-038](../features/F08.md#f08-038) 限制历史客户端原生方法和能力 | 服务与后台 | — | — | 部分验证 |
| [F08-039](../features/F08.md#f08-039) 核对主副通道原生账号 | 服务与后台 | — | account/updated、accountSession/list | 部分验证 |
| [F08-040](../features/F08.md#f08-040) 隔离配置读取和单项队列探测 | 服务与后台 | — | config/read | 部分验证 |
| [F08-041](../features/F08.md#f08-041) 历史通道串行化与取消后释放 | 服务与后台 | — | — | 部分验证 |
| [F08-042](../features/F08.md#f08-042) 历史副通道超大响应独立分类 | 服务与后台 | — | — | 部分验证 |
| [F08-043](../features/F08.md#f08-043) 过滤原生事件的旧序号与重复序号 | 服务与后台 | — | — | 部分验证 |

<a id="f09"></a>

### F09 会话发现与目录

[功能域目录](#areas) · [完整功能](../features/F09.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F09-001](../features/F09.md#f09-001) 按目标先发布活跃目录 | 服务与客户端 | [H052](../reports/protocols.md#h052) | — | 部分验证 |
| [F09-002](../features/F09.md#f09-002) 按账号发现已加载主会话 | 服务与后台 | — | thread/list、thread/loaded/list | 部分验证 |
| [F09-003](../features/F09.md#f09-003) 会话允许列表裁剪 | 服务与后台 | — | — | 部分验证 |
| [F09-004](../features/F09.md#f09-004) 扫描期间暂存完整快照 | 服务与后台 | — | — | 部分验证 |
| [F09-005](../features/F09.md#f09-005) 扫描与即时事件冲突处理 | 服务与后台 | — | thread/status/changed | 部分验证 |
| [F09-006](../features/F09.md#f09-006) 自动订阅已验证会话 | 服务与后台 | — | thread/resume | 部分验证 |
| [F09-007](../features/F09.md#f09-007) 扫描失败的逐会话隔离 | 服务与后台 | — | — | 部分验证 |
| [F09-008](../features/F09.md#f09-008) 扫描新鲜度超时 | 服务与后台 | — | — | 部分验证 |
| [F09-009](../features/F09.md#f09-009) 周期与事件唤醒扫描 | 服务与后台 | — | thread/name/updated、thread/started、thread/status/changed、thread/unarchived | 部分验证 |
| [F09-010](../features/F09.md#f09-010) 扫描监督退避与降级 | 服务与后台 | — | — | 部分验证 |
| [F09-011](../features/F09.md#f09-011) 显式扫描与反馈 | 服务与客户端 | [H078](../reports/protocols.md#h078) | — | 部分验证 |
| [F09-012](../features/F09.md#f09-012) 已验证新建空白会话保留 | 服务与后台 | — | thread/started | 部分验证 |
| [F09-013](../features/F09.md#f09-013) 历史目录按账号分页 | 服务与客户端 | [H080](../reports/protocols.md#h080) | thread/list | 部分验证 |
| [F09-014](../features/F09.md#f09-014) 历史页游标绑定 | 服务与客户端 | [H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F09-015](../features/F09.md#f09-015) 历史索引与实际加载交叉核实 | 服务与客户端 | [H080](../reports/protocols.md#h080) | thread/loaded/list | 部分验证 |
| [F09-016](../features/F09.md#f09-016) 首页补齐冷置顶 | 服务与客户端 | [H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F09-017](../features/F09.md#f09-017) 跨目标聚合目录接口 | 服务与后台 | [H111](../reports/protocols.md#h111) | — | 部分验证 |
| [F09-018](../features/F09.md#f09-018) 归档目录独立查询 | 服务与客户端 | [H080](../reports/protocols.md#h080) | thread/list | 仅静态核对 |
| [F09-019](../features/F09.md#f09-019) 精确 ID 查询 | 服务与客户端 | [H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F09-020](../features/F09.md#f09-020) 历史目录关键词与双游标 | 服务与客户端 | [H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F09-021](../features/F09.md#f09-021) 多设备独立并发刷新 | 服务与客户端 | [H052](../reports/protocols.md#h052)、[H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F09-022](../features/F09.md#f09-022) 目录刷新期间保留旧页 | 服务与客户端 | [H052](../reports/protocols.md#h052)、[H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F09-023](../features/F09.md#f09-023) 持续更新时合并刷新 | 服务与客户端 | [H070](../reports/protocols.md#h070) | — | 部分验证 |
| [F09-024](../features/F09.md#f09-024) 滚动与手动继续加载 | 服务与客户端 | [H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F09-027](../features/F09.md#f09-027) 跨设备同 ID 隔离 | 服务与客户端 | [H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F09-029](../features/F09.md#f09-029) 待交互与未读筛选分离 | 服务与客户端 | [H073](../reports/protocols.md#h073)、[H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F09-034](../features/F09.md#f09-034) 对候选会话批量查正文 | 服务与客户端 | [H090](../reports/protocols.md#h090) | — | 部分验证 |
| [F09-040](../features/F09.md#f09-040) 新空会话的首次排序 | 服务与客户端 | [H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F09-041](../features/F09.md#f09-041) 列表时钟入口与时间取值优先级 | 服务与客户端 | [H095](../reports/protocols.md#h095) | — | 部分验证 |
| [F09-043](../features/F09.md#f09-043) 会话详情概览 | 服务与客户端 | [H052](../reports/protocols.md#h052)、[H080](../reports/protocols.md#h080) | thread/read | 仅静态核对 |
| [F09-049](../features/F09.md#f09-049) 原生会话元数据准入检查 | 服务与后台 | — | — | 部分验证 |
| [F09-050](../features/F09.md#f09-050) 原生分页完整性与循环保护 | 服务与后台 | — | — | 部分验证 |
| [F09-051](../features/F09.md#f09-051) 接入期间区分回调与缓冲事件 | 服务与后台 | — | — | 部分验证 |
| [F09-052](../features/F09.md#f09-052) 按两次原生响应序号合并接入快照 | 服务与后台 | — | thread/goal/cleared、thread/goal/updated | 部分验证 |
| [F09-053](../features/F09.md#f09-053) 接入时补取最新聊天与用户输入时间 | 服务与后台 | — | — | 部分验证 |
| [F09-054](../features/F09.md#f09-054) 自动接入失败后的有限重试 | 服务与后台 | — | — | 仅静态核对 |
| [F09-055](../features/F09.md#f09-055) 隔离提示到期清理 | 服务与后台 | — | — | 部分验证 |
| [F09-056](../features/F09.md#f09-056) 补齐置顶时复用可信的活跃摘要 | 服务与后台 | [H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F09-057](../features/F09.md#f09-057) 服务端会话摘要和最近消息预览 | 服务与客户端 | [H052](../reports/protocols.md#h052)、[H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F09-058](../features/F09.md#f09-058) 用户输入时钟独立维护 | 服务与客户端 | [H052](../reports/protocols.md#h052)、[H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F09-069](../features/F09.md#f09-069) 跨目标顺序请求分组 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F09-078](../features/F09.md#f09-078) 不同浏览器同步手动顺序，分别选择显示方式 | 服务与客户端 | [H073](../reports/protocols.md#h073)、[H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F09-082](../features/F09.md#f09-082) 按当前筛选范围保存可见次序 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F09-084](../features/F09.md#f09-084) 读取会话摘要时验证字段并兼容可选内容 | 服务与客户端 | [H052](../reports/protocols.md#h052)、[H080](../reports/protocols.md#h080)、[H086](../reports/protocols.md#h086) | — | 部分验证 |
| [F09-085](../features/F09.md#f09-085) 目录读取失败分设备提示并撤销过期可见内容 | 客户端与服务联验 | [H080](../reports/protocols.md#h080) | — | 部分验证 |

<a id="f10"></a>

### F10 会话生命周期

[功能域目录](#areas) · [完整功能](../features/F10.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F10-001](../features/F10.md#f10-001) 管理操作资格复核 | 服务与客户端 | [H045](../reports/protocols.md#h045)、[H070](../reports/protocols.md#h070) | — | 部分验证 |
| [F10-002](../features/F10.md#f10-002) 空白新建会话 | 服务与客户端 | [H081](../reports/protocols.md#h081) | fs/getMetadata、thread/start | 部分验证 |
| [F10-003](../features/F10.md#f10-003) 创建结果身份和元数据核实 | 服务与客户端 | [H081](../reports/protocols.md#h081) | — | 部分验证 |
| [F10-004](../features/F10.md#f10-004) 创建后首次命名 | 服务与客户端 | [H081](../reports/protocols.md#h081)、[H104](../reports/protocols.md#h104) | — | 部分验证 |
| [F10-005](../features/F10.md#f10-005) 新建后配置模型 | 服务与客户端 | [H065](../reports/protocols.md#h065)、[H081](../reports/protocols.md#h081)、[H107](../reports/protocols.md#h107) | thread/start | 部分验证 |
| [F10-006](../features/F10.md#f10-006) 历史预览与显式恢复 | 服务与客户端 | [H105](../reports/protocols.md#h105) | thread/resume | 部分验证 |
| [F10-007](../features/F10.md#f10-007) 恢复失败撤销临时登记 | 服务与客户端 | [H105](../reports/protocols.md#h105) | — | 部分验证 |
| [F10-008](../features/F10.md#f10-008) 已加载线程手动重新接入 | 服务与客户端 | [H105](../reports/protocols.md#h105) | thread/resume | 部分验证 |
| [F10-010](../features/F10.md#f10-010) 生成终端恢复命令 | 服务与客户端 | [H070](../reports/protocols.md#h070)、[H079](../reports/protocols.md#h079) | — | 部分验证 |
| [F10-012](../features/F10.md#f10-012) 重命名活动和归档会话 | 服务与客户端 | [H104](../reports/protocols.md#h104) | thread/name/set、thread/name/updated | 部分验证 |
| [F10-013](../features/F10.md#f10-013) 归档单条会话 | 服务与客户端 | [H083](../reports/protocols.md#h083) | thread/archive | 部分验证 |
| [F10-014](../features/F10.md#f10-014) 恢复归档 | 服务与客户端 | [H110](../reports/protocols.md#h110) | thread/unarchive | 部分验证 |
| [F10-015](../features/F10.md#f10-015) 永久删除确认与原生执行 | 服务与客户端 | [H082](../reports/protocols.md#h082) | thread/delete | 部分验证 |
| [F10-016](../features/F10.md#f10-016) 删除前占用诊断与复查 | 服务与客户端 | [H087](../reports/protocols.md#h087) | thread/read | 部分验证 |
| [F10-017](../features/F10.md#f10-017) 删除诊断核实派生关系 | 服务与客户端 | [H082](../reports/protocols.md#h082)、[H087](../reports/protocols.md#h087) | thread/list | 部分验证 |
| [F10-018](../features/F10.md#f10-018) 已加载引用和持久依赖去重 | 服务与客户端 | [H082](../reports/protocols.md#h082)、[H087](../reports/protocols.md#h087) | thread/loaded/list | 部分验证 |
| [F10-019](../features/F10.md#f10-019) 终端侧聊可选择性判定 | 服务与客户端 | [H087](../reports/protocols.md#h087) | — | 部分验证 |
| [F10-020](../features/F10.md#f10-020) 逐个选择侧聊与二次复核 | 服务与客户端 | [H082](../reports/protocols.md#h082) | — | 部分验证 |
| [F10-021](../features/F10.md#f10-021) 删除与归档发送前竞态保护 | 服务与后台 | [H082](../reports/protocols.md#h082)、[H083](../reports/protocols.md#h083) | thread/delete | 部分验证 |
| [F10-022](../features/F10.md#f10-022) 原生拒绝与未知结果区分 | 服务与客户端 | [H082](../reports/protocols.md#h082) | — | 部分验证 |
| [F10-023](../features/F10.md#f10-023) 移除通知与本地状态同步 | 服务与客户端 | — | thread/archived、thread/closed、thread/deleted、thread/unarchived | 部分验证 |
| [F10-024](../features/F10.md#f10-024) 真实删除事件触发一次清理回调 | 服务与后台 | — | thread/deleted | 部分验证 |
| [F10-026](../features/F10.md#f10-026) 批量归档 | 服务与客户端 | [H053](../reports/protocols.md#h053) | thread/archive | 部分验证 |
| [F10-027](../features/F10.md#f10-027) 批量取消归档 | 服务与客户端 | [H053](../reports/protocols.md#h053) | thread/unarchive | 部分验证 |
| [F10-028](../features/F10.md#f10-028) 批量永久删除 | 服务与客户端 | [H053](../reports/protocols.md#h053) | thread/delete | 部分验证 |
| [F10-029](../features/F10.md#f10-029) 批次清单原子登记与幂等 | 服务与客户端 | [H053](../reports/protocols.md#h053) | — | 部分验证 |
| [F10-030](../features/F10.md#f10-030) 批内中止和跳过 | 服务与后台 | [H053](../reports/protocols.md#h053) | — | 部分验证 |
| [F10-031](../features/F10.md#f10-031) 批次结果回读 | 服务与客户端 | [H054](../reports/protocols.md#h054) | — | 部分验证 |
| [F10-034](../features/F10.md#f10-034) 拒绝删除原因短期回读 | 服务与客户端 | [H054](../reports/protocols.md#h054)、[H068](../reports/protocols.md#h068) | — | 部分验证 |
| [F10-035](../features/F10.md#f10-035) 按批次原始成员逐个接纳 | 服务与后台 | [H053](../reports/protocols.md#h053) | — | 部分验证 |
| [F10-036](../features/F10.md#f10-036) 按顺序验证批次全部回执 | 服务与客户端 | [H054](../reports/protocols.md#h054) | — | 部分验证 |

<a id="f11"></a>

### F11 目录与文件管理

[功能域目录](#areas) · [完整功能](../features/F11.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F11-001](../features/F11.md#f11-001) 从当前账号目录提取常用工作路径 | 服务与客户端 | [H060](../reports/protocols.md#h060) | — | 部分验证 |
| [F11-002](../features/F11.md#f11-002) 首屏补上新建空白会话的目录 | 服务与客户端 | [H060](../reports/protocols.md#h060) | — | 仅静态核对 |
| [F11-003](../features/F11.md#f11-003) 常用目录继续加载和合并 | 服务与客户端 | [H060](../reports/protocols.md#h060) | — | 部分验证 |
| [F11-005](../features/F11.md#f11-005) 常用目录在创建前重查账号目录 | 服务与客户端 | [H081](../reports/protocols.md#h081) | — | 部分验证 |
| [F11-006](../features/F11.md#f11-006) 仅空白会话可证明的常用目录补查 | 服务与客户端 | [H081](../reports/protocols.md#h081) | — | 仅静态核对 |
| [F11-007](../features/F11.md#f11-007) 打开已授权 SSH 账号的主目录 | 服务与客户端 | [H062](../reports/protocols.md#h062) | — | 部分验证 |
| [F11-008](../features/F11.md#f11-008) 受限环境禁止任意目录浏览 | 服务与客户端 | [H061](../reports/protocols.md#h061)、[H062](../reports/protocols.md#h062) | — | 部分验证 |
| [F11-009](../features/F11.md#f11-009) 面包屑逐级导航与返回 | 服务与客户端 | [H062](../reports/protocols.md#h062) | — | 部分验证 |
| [F11-010](../features/F11.md#f11-010) Windows 虚拟根及本地盘符切换 | 服务与客户端 | [H062](../reports/protocols.md#h062) | — | 部分验证 |
| [F11-011](../features/F11.md#f11-011) 只列安全的子目录 | 服务与客户端 | [H062](../reports/protocols.md#h062) | — | 部分验证 |
| [F11-013](../features/F11.md#f11-013) 目录树分页及目录变化检测 | 服务与客户端 | [H062](../reports/protocols.md#h062) | — | 部分验证 |
| [F11-016](../features/F11.md#f11-016) 进入目录即选中，确认后才允许创建会话 | 服务与客户端 | [H062](../reports/protocols.md#h062) | — | 部分验证 |
| [F11-017](../features/F11.md#f11-017) 创建前核对浏览签名并重查目录权限 | 服务与客户端 | [H081](../reports/protocols.md#h081) | — | 部分验证 |
| [F11-018](../features/F11.md#f11-018) 原生文件元数据最终核验 | 服务与客户端 | [H081](../reports/protocols.md#h081) | — | 部分验证 |
| [F11-020](../features/F11.md#f11-020) 在签名父目录下新建单级子目录 | 服务与客户端 | [H061](../reports/protocols.md#h061) | — | 部分验证 |
| [F11-021](../features/F11.md#f11-021) 新建成功后进入子目录并登记操作 | 服务与客户端 | [H061](../reports/protocols.md#h061) | — | 部分验证 |
| [F11-022](../features/F11.md#f11-022) 子目录创建结果不明时回读父目录 | 服务与客户端 | [H061](../reports/protocols.md#h061)、[H062](../reports/protocols.md#h062) | — | 部分验证 |
| [F11-023](../features/F11.md#f11-023) 独立上传文件到当前工程目录 | 服务与客户端 | [H086](../reports/protocols.md#h086)、[H101](../reports/protocols.md#h101) | — | 部分验证 |
| [F11-024](../features/F11.md#f11-024) 超限附件改传工程前须确认 | 服务与客户端 | [H086](../reports/protocols.md#h086)、[H101](../reports/protocols.md#h101) | — | 部分验证 |
| [F11-027](../features/F11.md#f11-027) 工程上传请求体与设备校验 | 服务与客户端 | [H101](../reports/protocols.md#h101) | — | 部分验证 |
| [F11-028](../features/F11.md#f11-028) 工程文件名解码与跨平台限制 | 服务与客户端 | [H101](../reports/protocols.md#h101) | — | 部分验证 |
| [F11-029](../features/F11.md#f11-029) 工程上传按目标和服务控制并发 | 服务与客户端 | [H101](../reports/protocols.md#h101) | — | 仅静态核对 |
| [F11-030](../features/F11.md#f11-030) 限制工程上传到已接入会话工作目录 | 服务与客户端 | [H086](../reports/protocols.md#h086)、[H101](../reports/protocols.md#h101) | — | 部分验证 |
| [F11-031](../features/F11.md#f11-031) 独占创建私有工程上传临时文件 | 服务与客户端 | [H101](../reports/protocols.md#h101) | — | 部分验证 |
| [F11-032](../features/F11.md#f11-032) 工程文件流式传输长度校验与授权复核 | 服务与客户端 | [H101](../reports/protocols.md#h101) | — | 部分验证 |
| [F11-033](../features/F11.md#f11-033) 最终发布前再次核对并禁止覆盖 | 服务与客户端 | [H101](../reports/protocols.md#h101) | — | 部分验证 |
| [F11-034](../features/F11.md#f11-034) 失败或取消后仅清理自有临时文件 | 服务与客户端 | [H101](../reports/protocols.md#h101) | — | 部分验证 |
| [F11-035](../features/F11.md#f11-035) 工程上传回执与异常提示 | 服务与客户端 | [H101](../reports/protocols.md#h101) | — | 部分验证 |
| [F11-037](../features/F11.md#f11-037) 创建会话的跨平台路径准入 | 服务与客户端 | [H081](../reports/protocols.md#h081) | — | 部分验证 |

<a id="f12"></a>

### F12 消息发送

[功能域目录](#areas) · [完整功能](../features/F12.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F12-001](../features/F12.md#f12-001) 空闲会话发送普通文本 | 服务与客户端 | [H096](../reports/protocols.md#h096) | turn/start | 部分验证 |
| [F12-002](../features/F12.md#f12-002) 运行中追加指定轮次指令 | 服务与客户端 | [H096](../reports/protocols.md#h096) | turn/steer | 部分验证 |
| [F12-003](../features/F12.md#f12-003) 跟随当前轮次连续发送 | 服务与客户端 | [H086](../reports/protocols.md#h086)、[H096](../reports/protocols.md#h096) | turn/steer | 部分验证 |
| [F12-004](../features/F12.md#f12-004) 多设备并发发送 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F12-005](../features/F12.md#f12-005) 消息发送前状态核验 | 服务与客户端 | [H045](../reports/protocols.md#h045)、[H067](../reports/protocols.md#h067)、[H086](../reports/protocols.md#h086)、[H096](../reports/protocols.md#h096) | thread/read、turn/started | 部分验证 |
| [F12-006](../features/F12.md#f12-006) 重复操作去重 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F12-007](../features/F12.md#f12-007) 请求结果未知时核对 | 服务与客户端 | [H068](../reports/protocols.md#h068) | — | 部分验证 |
| [F12-009](../features/F12.md#f12-009) 失败消息手动重发 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F12-010](../features/F12.md#f12-010) 手动中断运行轮次 | 服务与客户端 | [H093](../reports/protocols.md#h093) | turn/interrupt | 部分验证 |
| [F12-011](../features/F12.md#f12-011) 发送文字的 Unicode 计数与空白处理 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F12-013](../features/F12.md#f12-013) 只在授权会话具备写入条件时启用发送 | 服务与客户端 | [H045](../reports/protocols.md#h045)、[H067](../reports/protocols.md#h067)、[H086](../reports/protocols.md#h086) | — | 部分验证 |
| [F12-014](../features/F12.md#f12-014) 按设备签发输入版本并在写出前复核 | 服务与客户端 | [H086](../reports/protocols.md#h086)、[H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F12-015](../features/F12.md#f12-015) 防止计划讨论和执行模式串发 | 服务与客户端 | [H086](../reports/protocols.md#h086)、[H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F12-016](../features/F12.md#f12-016) 连发排队容量与等待上限 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 仅静态核对 |
| [F12-017](../features/F12.md#f12-017) 重叠提交可接续刚完成的前一条消息 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F12-018](../features/F12.md#f12-018) 运行中待审批或待输入仍可补充说明 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F12-019](../features/F12.md#f12-019) 原生系统错误后手动继续会话 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F12-020](../features/F12.md#f12-020) 额度错误后的继续提示 | 服务与客户端 | [H086](../reports/protocols.md#h086) | — | 部分验证 |
| [F12-021](../features/F12.md#f12-021) 计划更新消息固定在已查看轮次 | 服务与客户端 | [H096](../reports/protocols.md#h096) | turn/start、turn/steer | 部分验证 |
| [F12-022](../features/F12.md#f12-022) 提示词作为独立纯文本发送 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F12-024](../features/F12.md#f12-024) 按原生客户端标识合并发送气泡 | 服务与客户端 | — | — | 部分验证 |
| [F12-030](../features/F12.md#f12-030) 不携带输入版本的兼容消息 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |

<a id="f13"></a>

### F13 附件与图片

[功能域目录](#areas) · [完整功能](../features/F13.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F13-001](../features/F13.md#f13-001) 同步部署的消息及附件限制 | 服务与客户端 | [H028](../reports/protocols.md#h028) | — | 部分验证 |
| [F13-009](../features/F13.md#f13-009) 累计文本附件字节与数量 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F13-017](../features/F13.md#f13-017) 文本文件以独立文字片段投递 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F13-018](../features/F13.md#f13-018) 纯图片启动与追加消息 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F13-019](../features/F13.md#f13-019) 正文与文件及图片混合投递 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F13-020](../features/F13.md#f13-020) 发送图片前核实当前模型图像能力 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F13-021](../features/F13.md#f13-021) 服务器验证图片来源及真实栅格格式 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F13-022](../features/F13.md#f13-022) 服务端图片纠正方向和重新编码 | 服务与客户端 | [H096](../reports/protocols.md#h096) | — | 部分验证 |
| [F13-023](../features/F13.md#f13-023) 历史和实时正文仅标识原生图片位置 | 服务与客户端 | — | — | 部分验证 |
| [F13-024](../features/F13.md#f13-024) 图片进入可见区域后按需只读加载 | 服务与客户端 | [H094](../reports/protocols.md#h094) | — | 部分验证 |
| [F13-025](../features/F13.md#f13-025) 实时图片记录尚未持久化时有限补读 | 服务与客户端 | [H094](../reports/protocols.md#h094) | — | 部分验证 |
| [F13-026](../features/F13.md#f13-026) 历史图片生成受限缩略图并保留缺失位置 | 服务与客户端 | [H094](../reports/protocols.md#h094) | — | 部分验证 |
| [F13-027](../features/F13.md#f13-027) 历史图失败提示和手动重试 | 服务与客户端 | [H094](../reports/protocols.md#h094) | — | 部分验证 |
| [F13-029](../features/F13.md#f13-029) 上传和历史预览只调用声明的栅格解码器 | 服务与客户端 | [H094](../reports/protocols.md#h094)、[H096](../reports/protocols.md#h096) | — | 部分验证 |

<a id="f14"></a>

### F14 实时监控

[功能域目录](#areas) · [完整功能](../features/F14.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F14-001](../features/F14.md#f14-001) 工作台实时连接握手 | 服务与客户端 | [E00](../reports/protocols.md#e00)、[E09](../reports/protocols.md#e09) | — | 部分验证 |
| [F14-002](../features/F14.md#f14-002) 实时通道并发上限 | 服务与客户端 | [E00](../reports/protocols.md#e00)、[E09](../reports/protocols.md#e09) | — | 仅静态核对 |
| [F14-003](../features/F14.md#f14-003) 只读客户端帧校验 | 服务与客户端 | [E00](../reports/protocols.md#e00)、[E09](../reports/protocols.md#e09) | — | 部分验证 |
| [F14-004](../features/F14.md#f14-004) 工作台握手后的升级分流与订阅登记 | 服务与客户端 | [E00](../reports/protocols.md#e00) | — | 部分验证 |
| [F14-005](../features/F14.md#f14-005) 所有者共享版本监听 | 服务与客户端 | [E00](../reports/protocols.md#e00)、[E05](../reports/protocols.md#e05) | — | 部分验证 |
| [F14-006](../features/F14.md#f14-006) 活动工作台调度目标发现 | 服务与客户端 | [E00](../reports/protocols.md#e00) | — | 部分验证 |
| [F14-007](../features/F14.md#f14-007) 逐次复核身份及目标权限 | 服务与客户端 | [E00](../reports/protocols.md#e00)、[E09](../reports/protocols.md#e09) | — | 部分验证 |
| [F14-008](../features/F14.md#f14-008) 在线目标版本全量替换 | 服务与客户端 | [E04](../reports/protocols.md#e04) | — | 部分验证 |
| [F14-009](../features/F14.md#f14-009) 目录与待交互按版本刷新 | 服务与客户端 | [E04](../reports/protocols.md#e04) | — | 部分验证 |
| [F14-010](../features/F14.md#f14-010) 后台事件合并与保活检查 | 服务与客户端 | [E05](../reports/protocols.md#e05) | — | 部分验证 |
| [F14-011](../features/F14.md#f14-011) 切回前台验证连接 | 服务与客户端 | [E02](../reports/protocols.md#e02)、[E06](../reports/protocols.md#e06) | — | 部分验证 |
| [F14-012](../features/F14.md#f14-012) 断线与超时重建工作台 | 服务与客户端 | [E07](../reports/protocols.md#e07)、[E09](../reports/protocols.md#e09) | — | 部分验证 |
| [F14-013](../features/F14.md#f14-013) 可见标签页续约 | 服务与客户端 | [E03](../reports/protocols.md#e03) | — | 部分验证 |
| [F14-014](../features/F14.md#f14-014) 勿扰与会话布局的跨页修订通知 | 服务与客户端 | [E08](../reports/protocols.md#e08)、[H015](../reports/protocols.md#h015) | — | 部分验证 |
| [F14-015](../features/F14.md#f14-015) 升级前通知与重启断开 | 服务与客户端 | [E07](../reports/protocols.md#e07) | — | 部分验证 |
| [F14-016](../features/F14.md#f14-016) 单会话订阅与取消 | 服务与客户端 | [E01](../reports/protocols.md#e01) | — | 部分验证 |
| [F14-017](../features/F14.md#f14-017) 仅订阅核验过的已附加会话 | 服务与客户端 | [E01](../reports/protocols.md#e01)、[E05](../reports/protocols.md#e05) | — | 部分验证 |
| [F14-018](../features/F14.md#f14-018) 失去附加状态清空旧投影 | 服务与客户端 | [E01](../reports/protocols.md#e01)、[E05](../reports/protocols.md#e05) | thread/closed | 部分验证 |
| [F14-019](../features/F14.md#f14-019) 受限实时文本快照 | 服务与客户端 | [E05](../reports/protocols.md#e05) | — | 部分验证 |
| [F14-020](../features/F14.md#f14-020) 实时增量和正文替换 | 服务与客户端 | [E05](../reports/protocols.md#e05) | item/agentMessage/delta | 部分验证 |
| [F14-021](../features/F14.md#f14-021) 原生文本与目录更新分流 | 服务与客户端 | [E05](../reports/protocols.md#e05) | item/agentMessage/delta | 部分验证 |
| [F14-022](../features/F14.md#f14-022) 原生重试进度和最终失败 | 服务与客户端 | [E05](../reports/protocols.md#e05) | error、item/reasoning/summaryPartAdded、item/reasoning/summaryTextDelta、item/reasoning/textDelta | 部分验证 |
| [F14-023](../features/F14.md#f14-023) 执行活动按需同步 | 服务与客户端 | [E05](../reports/protocols.md#e05) | item/commandExecution/outputDelta、item/completed、item/started | 部分验证 |
| [F14-024](../features/F14.md#f14-024) 协作模式实时同步 | 服务与客户端 | [E05](../reports/protocols.md#e05) | — | 部分验证 |
| [F14-025](../features/F14.md#f14-025) 协商增量恢复协议 | 服务与客户端 | [E01](../reports/protocols.md#e01)、[E04](../reports/protocols.md#e04)、[E05](../reports/protocols.md#e05)、[E09](../reports/protocols.md#e09) | — | 部分验证 |
| [F14-026](../features/F14.md#f14-026) 按流验证增量前驱 | 服务与客户端 | [E01](../reports/protocols.md#e01)、[E05](../reports/protocols.md#e05) | — | 部分验证 |
| [F14-027](../features/F14.md#f14-027) 重置窗口与缺口识别 | 服务与客户端 | [E05](../reports/protocols.md#e05) | — | 部分验证 |
| [F14-028](../features/F14.md#f14-028) 浏览器拒绝损坏或过期帧 | 客户端与服务联验 | [E05](../reports/protocols.md#e05) | — | 部分验证 |
| [F14-029](../features/F14.md#f14-029) 实时关闭与订阅资源回收 | 服务与客户端 | [E05](../reports/protocols.md#e05)、[E09](../reports/protocols.md#e09) | — | 部分验证 |
| [F14-030](../features/F14.md#f14-030) 兼容旧目标版本快照 | 客户端与服务联验 | [E04](../reports/protocols.md#e04) | — | 部分验证 |
| [F14-031](../features/F14.md#f14-031) 更新中断在途历史后的补读 | 服务与客户端 | [E07](../reports/protocols.md#e07)、[E09](../reports/protocols.md#e09)、[H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F14-032](../features/F14.md#f14-032) 实时快照缺失时定期同步在读历史 | 服务与客户端 | [E09](../reports/protocols.md#e09)、[H108](../reports/protocols.md#h108) | — | 仅静态核对 |
| [F14-033](../features/F14.md#f14-033) 前台探活后重新核验会话可写状态 | 服务与客户端 | [E06](../reports/protocols.md#e06)、[H070](../reports/protocols.md#h070)、[H086](../reports/protocols.md#h086) | — | 部分验证 |

<a id="f15"></a>

### F15 人工交互

[功能域目录](#areas) · [完整功能](../features/F15.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F15-001](../features/F15.md#f15-001) 独立查询每个环境的待交互索引 | 服务与客户端 | [H070](../reports/protocols.md#h070) | — | 部分验证 |
| [F15-002](../features/F15.md#f15-002) 区分真实阻塞、异步等待和未知状态 | 服务与客户端 | [H070](../reports/protocols.md#h070)、[H091](../reports/protocols.md#h091) | — | 部分验证 |
| [F15-003](../features/F15.md#f15-003) 短暂失去归属时发布脱敏提示 | 服务与客户端 | [H070](../reports/protocols.md#h070) | — | 部分验证 |
| [F15-005](../features/F15.md#f15-005) 按事件修订调度待交互读取 | 服务与客户端 | [H070](../reports/protocols.md#h070) | — | 部分验证 |
| [F15-006](../features/F15.md#f15-006) 不完整索引期间保留已核对卡片并禁用 | 服务与客户端 | [H070](../reports/protocols.md#h070)、[H091](../reports/protocols.md#h091) | — | 部分验证 |
| [F15-008](../features/F15.md#f15-008) 单会话交互只读核验 | 服务与客户端 | [H045](../reports/protocols.md#h045)、[H067](../reports/protocols.md#h067)、[H086](../reports/protocols.md#h086)、[H091](../reports/protocols.md#h091) | — | 部分验证 |
| [F15-009](../features/F15.md#f15-009) 未接入会话查看交互状态 | 服务与客户端 | [H091](../reports/protocols.md#h091) | — | 部分验证 |
| [F15-010](../features/F15.md#f15-010) 原生请求入队、重放去重和内容修订 | 服务与客户端 | [H091](../reports/protocols.md#h091) | — | 部分验证 |
| [F15-011](../features/F15.md#f15-011) 按真实请求确认或撤回待交互 | 服务与客户端 | [H070](../reports/protocols.md#h070)、[H091](../reports/protocols.md#h091) | serverRequest/resolved | 部分验证 |
| [F15-017](../features/F15.md#f15-017) 审批摘要与完整上下文分开显示 | 服务与客户端 | [H091](../reports/protocols.md#h091) | — | 部分验证 |
| [F15-022](../features/F15.md#f15-022) 命令执行审批和本会话授权 | 服务与客户端 | [H091](../reports/protocols.md#h091)、[H092](../reports/protocols.md#h092) | item/commandExecution/requestApproval | 部分验证 |
| [F15-023](../features/F15.md#f15-023) 终端输入与人工确认类审批 | 服务与客户端 | [H091](../reports/protocols.md#h091)、[H092](../reports/protocols.md#h092) | item/commandExecution/requestApproval | 部分验证 |
| [F15-024](../features/F15.md#f15-024) 网络访问审批按具体主机与协议核对 | 服务与客户端 | [H091](../reports/protocols.md#h091)、[H092](../reports/protocols.md#h092) | item/commandExecution/requestApproval | 部分验证 |
| [F15-025](../features/F15.md#f15-025) 只给普通命令补齐精确匹配的工作目录 | 服务与客户端 | [H091](../reports/protocols.md#h091) | — | 部分验证 |
| [F15-026](../features/F15.md#f15-026) 文件修改审批显示有序变更和完整 Diff | 服务与客户端 | [H091](../reports/protocols.md#h091)、[H092](../reports/protocols.md#h092) | item/fileChange/requestApproval | 部分验证 |
| [F15-027](../features/F15.md#f15-027) 审批上下文与聊天预览独立缓存 | 服务与客户端 | [H091](../reports/protocols.md#h091) | — | 部分验证 |
| [F15-028](../features/F15.md#f15-028) 审批上下文缺失时有限回读 | 服务与客户端 | [H091](../reports/protocols.md#h091) | thread/items/read | 部分验证 |
| [F15-029](../features/F15.md#f15-029) 文件补丁变化和接入快照冲突保护 | 服务与客户端 | [H091](../reports/protocols.md#h091)、[H092](../reports/protocols.md#h092) | item/completed、item/fileChange/patchUpdated、item/fileChange/requestApproval、item/started | 部分验证 |
| [F15-030](../features/F15.md#f15-030) 上下文缺失、超限及不支持请求的降级 | 服务与客户端 | [H091](../reports/protocols.md#h091)、[H092](../reports/protocols.md#h092) | — | 部分验证 |
| [F15-031](../features/F15.md#f15-031) 权限申请只授权本轮或拒绝 | 服务与客户端 | [H091](../reports/protocols.md#h091)、[H092](../reports/protocols.md#h092) | item/permissions/requestApproval | 部分验证 |
| [F15-032](../features/F15.md#f15-032) 识别 MCP 工具同意与普通表单边界 | 服务与客户端 | [H091](../reports/protocols.md#h091) | mcpServer/elicitation/request | 部分验证 |
| [F15-033](../features/F15.md#f15-033) MCP 工具审批优先展示原生投影 | 服务与客户端 | [H091](../reports/protocols.md#h091) | mcpServer/elicitation/request | 部分验证 |
| [F15-034](../features/F15.md#f15-034) MCP 单次同意、持久同意与取消调用 | 服务与客户端 | [H092](../reports/protocols.md#h092) | — | 部分验证 |
| [F15-035](../features/F15.md#f15-035) 未知请求只提示在原客户端处理 | 服务与客户端 | [H091](../reports/protocols.md#h091) | — | 部分验证 |
| [F15-036](../features/F15.md#f15-036) 正式结构化提问的校验和原生回答 | 服务与客户端 | [H091](../reports/protocols.md#h091)、[H092](../reports/protocols.md#h092) | item/tool/requestUserInput | 部分验证 |
| [F15-037](../features/F15.md#f15-037) 单题选项与自定义输入 | 服务与客户端 | [H092](../reports/protocols.md#h092) | — | 部分验证 |
| [F15-038](../features/F15.md#f15-038) 保密提问使用遮罩输入 | 服务与客户端 | [H091](../reports/protocols.md#h091)、[H092](../reports/protocols.md#h092) | — | 仅静态核对 |
| [F15-039](../features/F15.md#f15-039) 阻塞多题拆卡与一次性提交 | 服务与客户端 | [H092](../reports/protocols.md#h092) | item/tool/requestUserInput | 部分验证 |
| [F15-042](../features/F15.md#f15-042) 对待处理内容签发独立响应版本 | 服务与客户端 | [H091](../reports/protocols.md#h091)、[H092](../reports/protocols.md#h092) | — | 部分验证 |
| [F15-043](../features/F15.md#f15-043) 人工响应类型互斥与提交前复查 | 服务与客户端 | [H091](../reports/protocols.md#h091)、[H092](../reports/protocols.md#h092) | — | 部分验证 |
| [F15-044](../features/F15.md#f15-044) 传输写出前拦截已被原终端处理的响应 | 服务与客户端 | [H092](../reports/protocols.md#h092) | — | 部分验证 |
| [F15-045](../features/F15.md#f15-045) 多设备对同一请求只能有一个有效应答 | 服务与客户端 | [H092](../reports/protocols.md#h092) | — | 部分验证 |
| [F15-046](../features/F15.md#f15-046) 正式请求回包后等待原生确认 | 服务与客户端 | [H068](../reports/protocols.md#h068)、[H092](../reports/protocols.md#h092) | serverRequest/resolved | 部分验证 |
| [F15-047](../features/F15.md#f15-047) 交互结果未知和拒绝后的卡片复核 | 服务与客户端 | [H068](../reports/protocols.md#h068)、[H092](../reports/protocols.md#h092) | — | 部分验证 |
| [F15-048](../features/F15.md#f15-048) 从原生异步消息识别非阻塞提问 | 服务与客户端 | [H091](../reports/protocols.md#h091) | agentMessage/asyncQuestion | 部分验证 |
| [F15-049](../features/F15.md#f15-049) 异步问题组更新、排序与整组淘汰 | 服务与客户端 | [H091](../reports/protocols.md#h091) | agentMessage/asyncQuestion | 部分验证 |
| [F15-050](../features/F15.md#f15-050) 重连接入时从原生历史重建异步问题 | 服务与客户端 | [H091](../reports/protocols.md#h091) | — | 部分验证 |
| [F15-051](../features/F15.md#f15-051) 识别终端中已发出的标准异步答案 | 服务与客户端 | — | — | 部分验证 |
| [F15-052](../features/F15.md#f15-052) 异步题逐题回答并转换为普通输入 | 服务与客户端 | [H092](../reports/protocols.md#h092) | turn/start、turn/steer | 部分验证 |
| [F15-053](../features/F15.md#f15-053) 异步答案以原生接受为确认边界 | 服务与客户端 | [H092](../reports/protocols.md#h092) | — | 部分验证 |
| [F15-055](../features/F15.md#f15-055) 同轮审批阻塞时显式排队异步答案 | 服务与客户端 | [H091](../reports/protocols.md#h091) | — | 部分验证 |
| [F15-056](../features/F15.md#f15-056) 解除阻塞后的单次复核与取消排队 | 服务与客户端 | [H091](../reports/protocols.md#h091)、[H092](../reports/protocols.md#h092) | — | 部分验证 |
| [F15-057](../features/F15.md#f15-057) 显式关闭单个异步问题而不发送答案 | 服务与客户端 | [H091](../reports/protocols.md#h091)、[H092](../reports/protocols.md#h092) | — | 部分验证 |
| [F15-058](../features/F15.md#f15-058) 异步关闭仅覆盖当前版本且与作答互斥 | 服务与客户端 | [H092](../reports/protocols.md#h092) | — | 部分验证 |
| [F15-059](../features/F15.md#f15-059) 已核验账号持久保存异步关闭标记 | 服务与客户端 | [H092](../reports/protocols.md#h092) | — | 部分验证 |
| [F15-060](../features/F15.md#f15-060) 无稳定账号时关闭标记限当前代次 | 服务与客户端 | [H092](../reports/protocols.md#h092) | — | 部分验证 |
| [F15-061](../features/F15.md#f15-061) 重连接入时恢复已关闭问题 | 服务与客户端 | — | — | 部分验证 |
| [F15-062](../features/F15.md#f15-062) 把已验证子代理审批投影到根会话 | 服务与客户端 | [H091](../reports/protocols.md#h091) | thread/status/changed | 部分验证 |
| [F15-063](../features/F15.md#f15-063) 子代理待审批缺请求时有限重接 | 服务与客户端 | [H070](../reports/protocols.md#h070) | thread/resume | 部分验证 |
| [F15-064](../features/F15.md#f15-064) 子代理上下文和解决事件按来源隔离 | 服务与客户端 | [H091](../reports/protocols.md#h091) | item/fileChange/patchUpdated | 部分验证 |
| [F15-065](../features/F15.md#f15-065) 子代理审批真正发送前重查祖先关系 | 服务与客户端 | [H092](../reports/protocols.md#h092) | — | 部分验证 |
| [F15-066](../features/F15.md#f15-066) 子代理退出或换归属后清理投影 | 服务与客户端 | [H070](../reports/protocols.md#h070)、[H091](../reports/protocols.md#h091) | — | 部分验证 |
| [F15-070](../features/F15.md#f15-070) 提交中请求计数与可响应键分离 | 服务与客户端 | [H070](../reports/protocols.md#h070)、[H091](../reports/protocols.md#h091) | — | 部分验证 |

<a id="f16"></a>

### F16 历史与阅读

[功能域目录](#areas) · [完整功能](../features/F16.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F16-001](../features/F16.md#f16-001) 打开在线或未加载历史 | 服务与客户端 | [H108](../reports/protocols.md#h108) | thread/turns/list | 部分验证 |
| [F16-002](../features/F16.md#f16-002) 显式读取归档历史正文 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-003](../features/F16.md#f16-003) 历史游标限定可见范围 | 服务与客户端 | [H108](../reports/protocols.md#h108) | thread/turns/list | 部分验证 |
| [F16-004](../features/F16.md#f16-004) 合并前校验历史位置与投影版本 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-006](../features/F16.md#f16-006) 接入时从只读通道补足最新轮 | 服务与后台 | — | — | 部分验证 |
| [F16-007](../features/F16.md#f16-007) 在已验证历史连接中恢复接入快照顺序 | 服务与后台 | — | — | 部分验证 |
| [F16-008](../features/F16.md#f16-008) 历史预取受限或中断时保留实时接入 | 服务与后台 | — | — | 部分验证 |
| [F16-009](../features/F16.md#f16-009) 历史大帧减量重读 | 服务与后台 | — | — | 部分验证 |
| [F16-010](../features/F16.md#f16-010) 先读最近一轮再回溯 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-011](../features/F16.md#f16-011) 新建空会话兼容未落盘历史 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-012](../features/F16.md#f16-012) 轮内分段和跨轮续读 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-013](../features/F16.md#f16-013) 插入新轮后找回未读完的旧轮 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-014](../features/F16.md#f16-014) 自适应条目读取预算 | 服务与客户端 | [H108](../reports/protocols.md#h108) | thread/items/list | 部分验证 |
| [F16-015](../features/F16.md#f16-015) 正文与工具活动分开读取 | 服务与客户端 | [H108](../reports/protocols.md#h108) | thread/items/list | 部分验证 |
| [F16-016](../features/F16.md#f16-016) 按轮与条目双键去重排序 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-017](../features/F16.md#f16-017) 单条预览及整页响应限制 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-018](../features/F16.md#f16-018) 实时状态补足落盘消息 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-019](../features/F16.md#f16-019) 补入无消息的失败尾轮 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-020](../features/F16.md#f16-020) 首轮读完后的预取许可 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-021](../features/F16.md#f16-021) 按条目判定最新聊天与用户输入时间 | 服务与客户端 | [H095](../reports/protocols.md#h095) | — | 部分验证 |
| [F16-022](../features/F16.md#f16-022) 选择待补时的目录行并限制并发 | 服务与客户端 | [H095](../reports/protocols.md#h095) | — | 部分验证 |
| [F16-027](../features/F16.md#f16-027) 历史批查顺序和部分结果判定 | 服务与客户端 | [H090](../reports/protocols.md#h090) | — | 部分验证 |
| [F16-028](../features/F16.md#f16-028) 明确启动及停止单会话历史搜索 | 服务与客户端 | [H090](../reports/protocols.md#h090) | — | 部分验证 |
| [F16-029](../features/F16.md#f16-029) 原生历史字面及全部关键词匹配 | 服务与客户端 | [H090](../reports/protocols.md#h090) | — | 部分验证 |
| [F16-030](../features/F16.md#f16-030) 历史命中类型、摘录和时间 | 服务与客户端 | [H090](../reports/protocols.md#h090) | — | 部分验证 |
| [F16-031](../features/F16.md#f16-031) 单次历史搜索资源边界 | 服务与客户端 | [H090](../reports/protocols.md#h090) | — | 仅静态核对 |
| [F16-032](../features/F16.md#f16-032) 历史搜索签名游标和页数上限 | 服务与客户端 | [H090](../reports/protocols.md#h090) | — | 部分验证 |
| [F16-035](../features/F16.md#f16-035) 独立查看历史命中原文 | 服务与客户端 | [H094](../reports/protocols.md#h094) | — | 部分验证 |
| [F16-036](../features/F16.md#f16-036) 跨设备读取阅读位置 | 服务与客户端 | [H102](../reports/protocols.md#h102) | — | 部分验证 |
| [F16-037](../features/F16.md#f16-037) 保存版本化阅读标记 | 服务与客户端 | [H103](../reports/protocols.md#h103) | — | 部分验证 |
| [F16-038](../features/F16.md#f16-038) 回到最新时清除远端阅读位置 | 服务与客户端 | [H103](../reports/protocols.md#h103) | — | 部分验证 |
| [F16-039](../features/F16.md#f16-039) 归档与普通阅读进度分开 | 服务与客户端 | [H102](../reports/protocols.md#h102)、[H103](../reports/protocols.md#h103) | — | 仅静态核对 |
| [F16-040](../features/F16.md#f16-040) 关闭阅读同步保护旧进度 | 服务与客户端 | [H016](../reports/protocols.md#h016)、[H102](../reports/protocols.md#h102)、[H103](../reports/protocols.md#h103) | — | 部分验证 |
| [F16-041](../features/F16.md#f16-041) 并发位置冲突只保留更新滚动 | 服务与客户端 | [H102](../reports/protocols.md#h102)、[H103](../reports/protocols.md#h103) | — | 部分验证 |
| [F16-042](../features/F16.md#f16-042) 阅读回执丢失与重连 | 服务与客户端 | [H102](../reports/protocols.md#h102)、[H103](../reports/protocols.md#h103) | — | 部分验证 |
| [F16-045](../features/F16.md#f16-045) 本地与远端阅读位置择取 | 服务与客户端 | [H102](../reports/protocols.md#h102) | — | 部分验证 |
| [F16-048](../features/F16.md#f16-048) 有界翻页找回阅读标记 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-053](../features/F16.md#f16-053) 首屏先绘制再预取一页 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-054](../features/F16.md#f16-054) 向上滚动及手动加载更早记录 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-056](../features/F16.md#f16-056) 断线缺口有限自动补页 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-060](../features/F16.md#f16-060) 已裁剪段手动重载 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F16-066](../features/F16.md#f16-066) 服务端按真实 JSON 大小核算展示缓存 | 服务与后台 | — | — | 部分验证 |
| [F16-067](../features/F16.md#f16-067) 优先回收旧轮与未受保护条目 | 服务与后台 | — | — | 部分验证 |
| [F16-068](../features/F16.md#f16-068) 极端缓存压力下缩短受保护项预览 | 服务与后台 | — | — | 部分验证 |
| [F16-069](../features/F16.md#f16-069) 拒绝跨越省略区或已完成条目的增量 | 服务与客户端 | — | — | 部分验证 |
| [F16-070](../features/F16.md#f16-070) 重建服务端展示缓存时保留已知事实 | 服务与客户端 | — | — | 部分验证 |

<a id="f17"></a>

### F17 内容展示

[功能域目录](#areas) · [完整功能](../features/F17.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F17-020](../features/F17.md#f17-020) 用户与助手消息分角色展示 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F17-021](../features/F17.md#f17-021) 已回答问题的用户消息排版 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F17-022](../features/F17.md#f17-022) 计划提案正文以回复展示 | 服务与客户端 | [E05](../reports/protocols.md#e05)、[H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F17-023](../features/F17.md#f17-023) 超长正文预览和截断标记 | 服务与客户端 | [H108](../reports/protocols.md#h108)、[H109](../reports/protocols.md#h109) | — | 部分验证 |
| [F17-024](../features/F17.md#f17-024) 按原生条目读取文字或输出 | 服务与客户端 | [H094](../reports/protocols.md#h094) | thread/items/read | 部分验证 |
| [F17-025](../features/F17.md#f17-025) 逐次加载完整文字 | 服务与客户端 | [H094](../reports/protocols.md#h094) | — | 部分验证 |
| [F17-031](../features/F17.md#f17-031) 最新轮实时执行开关 | 服务与客户端 | [H109](../reports/protocols.md#h109) | — | 部分验证 |
| [F17-032](../features/F17.md#f17-032) 展开历史或归档执行记录 | 服务与客户端 | [H109](../reports/protocols.md#h109) | — | 部分验证 |
| [F17-033](../features/F17.md#f17-033) 轮次活动签名分页 | 服务与客户端 | [H109](../reports/protocols.md#h109) | — | 部分验证 |
| [F17-034](../features/F17.md#f17-034) 活动续读及局部恢复 | 服务与客户端 | [H109](../reports/protocols.md#h109) | — | 部分验证 |
| [F17-035](../features/F17.md#f17-035) 活动历史和实时预览合并 | 服务与客户端 | [H109](../reports/protocols.md#h109) | — | 部分验证 |
| [F17-036](../features/F17.md#f17-036) 命令执行摘要和探索动作 | 服务与客户端 | [H109](../reports/protocols.md#h109) | item/commandExecution/outputDelta | 部分验证 |
| [F17-037](../features/F17.md#f17-037) 文件变更差异及行数 | 服务与客户端 | [H094](../reports/protocols.md#h094)、[H109](../reports/protocols.md#h109) | — | 部分验证 |
| [F17-038](../features/F17.md#f17-038) MCP 工具活动最小展示 | 服务与客户端 | [H109](../reports/protocols.md#h109) | — | 仅静态核对 |
| [F17-039](../features/F17.md#f17-039) 实时面板补齐已完成输出 | 服务与客户端 | [H094](../reports/protocols.md#h094) | — | 部分验证 |
| [F17-040](../features/F17.md#f17-040) 历史输出手动分段 | 服务与客户端 | [H094](../reports/protocols.md#h094) | — | 部分验证 |
| [F17-044](../features/F17.md#f17-044) 消息精确时间及展开 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F17-046](../features/F17.md#f17-046) 当前轮次工作时长 | 服务与客户端 | [H086](../reports/protocols.md#h086) | turn/started | 部分验证 |
| [F17-047](../features/F17.md#f17-047) 原生模型重连状态 | 服务与客户端 | — | error | 部分验证 |
| [F17-048](../features/F17.md#f17-048) 已完成轮次耗时及完成时间 | 服务与客户端 | [H108](../reports/protocols.md#h108) | turn/completed | 部分验证 |
| [F17-049](../features/F17.md#f17-049) 失败轮提示与敏感诊断过滤 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F17-051](../features/F17.md#f17-051) 详情执行摘要选轮 | 服务与客户端 | [H109](../reports/protocols.md#h109) | — | 仅静态核对 |

<a id="f18"></a>

### F18 计划与目标

[功能域目录](#areas) · [完整功能](../features/F18.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F18-001](../features/F18.md#f18-001) 任务和子会话详情加载及刷新 | 服务与客户端 | [H088](../reports/protocols.md#h088) | — | 部分验证 |
| [F18-002](../features/F18.md#f18-002) 详情卡片中的目标与子会话 | 服务与客户端 | [H088](../reports/protocols.md#h088) | — | 部分验证 |
| [F18-003](../features/F18.md#f18-003) 按分区读取独立任务面板 | 服务与客户端 | [H088](../reports/protocols.md#h088) | — | 部分验证 |
| [F18-004](../features/F18.md#f18-004) 子智能体目录范围与数量上限 | 服务与客户端 | [H088](../reports/protocols.md#h088) | — | 部分验证 |
| [F18-005](../features/F18.md#f18-005) 只认可授权的原生派生关系 | 服务与客户端 | [H084](../reports/protocols.md#h084)、[H088](../reports/protocols.md#h088) | — | 部分验证 |
| [F18-006](../features/F18.md#f18-006) 子智能体状态分组与历史折叠 | 服务与客户端 | [H088](../reports/protocols.md#h088) | — | 部分验证 |
| [F18-007](../features/F18.md#f18-007) 子智能体只读对话 | 服务与客户端 | [H084](../reports/protocols.md#h084) | — | 部分验证 |
| [F18-008](../features/F18.md#f18-008) 子会话游标签名与重试 | 服务与客户端 | [H084](../reports/protocols.md#h084) | — | 部分验证 |
| [F18-009](../features/F18.md#f18-009) 子对话展示及返回目录 | 服务与客户端 | [H084](../reports/protocols.md#h084) | — | 部分验证 |
| [F18-012](../features/F18.md#f18-012) 原生阶段清单全量替换 | 服务与客户端 | [H088](../reports/protocols.md#h088) | turn/plan/updated | 部分验证 |
| [F18-013](../features/F18.md#f18-013) 接入期间缓存阶段事件和轮次交接 | 服务与客户端 | — | turn/completed、turn/plan/updated | 部分验证 |
| [F18-014](../features/F18.md#f18-014) 清单进度、活动阶段和历史分组 | 服务与客户端 | [H088](../reports/protocols.md#h088) | turn/plan/updated | 部分验证 |
| [F18-015](../features/F18.md#f18-015) 工作计划变更后按需刷新 | 服务与客户端 | [H086](../reports/protocols.md#h086)、[H088](../reports/protocols.md#h088) | — | 部分验证 |
| [F18-016](../features/F18.md#f18-016) 阶段记录按账户加密保存 | 服务与后台 | — | — | 部分验证 |
| [F18-017](../features/F18.md#f18-017) 阶段缓存和异步写入限额 | 服务与后台 | — | — | 仅静态核对 |
| [F18-018](../features/F18.md#f18-018) 未加载或重连会话的历史清单 | 服务与客户端 | [H088](../reports/protocols.md#h088) | — | 部分验证 |
| [F18-019](../features/F18.md#f18-019) 原生方案生成中与最终稿 | 服务与客户端 | — | item/completed、item/plan/delta、item/started | 部分验证 |
| [F18-020](../features/F18.md#f18-020) 方案预览、截断和版本 | 服务与客户端 | [H088](../reports/protocols.md#h088) | — | 部分验证 |
| [F18-021](../features/F18.md#f18-021) 从已授权历史补回缺失提案 | 服务与客户端 | [H088](../reports/protocols.md#h088)、[H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F18-022](../features/F18.md#f18-022) 开工时方案与后续新稿分离 | 服务与客户端 | [H088](../reports/protocols.md#h088) | — | 部分验证 |
| [F18-024](../features/F18.md#f18-024) 从当前方案进入可编辑目标 | 服务与客户端 | [H088](../reports/protocols.md#h088) | — | 部分验证 |
| [F18-025](../features/F18.md#f18-025) 读取任务目标及能力 | 服务与客户端 | [H088](../reports/protocols.md#h088) | thread/goal/get | 部分验证 |
| [F18-026](../features/F18.md#f18-026) 目标状态和资源使用面板 | 服务与客户端 | [H088](../reports/protocols.md#h088) | — | 部分验证 |
| [F18-027](../features/F18.md#f18-027) 目标变化通知和草稿保护 | 服务与客户端 | [H088](../reports/protocols.md#h088) | thread/goal/cleared、thread/goal/updated | 部分验证 |
| [F18-028](../features/F18.md#f18-028) 目标编辑分步确认与取消 | 服务与客户端 | [H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-029](../features/F18.md#f18-029) 目标操作字段互斥和旧协议兼容 | 服务与客户端 | [H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-030](../features/F18.md#f18-030) 目标并发修改与同秒冲突 | 服务与客户端 | [H089](../reports/protocols.md#h089) | thread/goal/get | 部分验证 |
| [F18-031](../features/F18.md#f18-031) 写入前核对已有目标操作 | 服务与客户端 | [H067](../reports/protocols.md#h067)、[H086](../reports/protocols.md#h086)、[H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-032](../features/F18.md#f18-032) 仅创建暂停目标 | 服务与客户端 | [H089](../reports/protocols.md#h089) | thread/goal/set | 部分验证 |
| [F18-033](../features/F18.md#f18-033) 显式创建并开始 | 服务与客户端 | [H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-034](../features/F18.md#f18-034) 省略创建方式的兼容路径 | 服务与客户端 | [H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-035](../features/F18.md#f18-035) 普通编辑已有目标 | 服务与客户端 | [H089](../reports/protocols.md#h089) | thread/goal/set | 部分验证 |
| [F18-036](../features/F18.md#f18-036) 暂停当前目标 | 服务与客户端 | [H089](../reports/protocols.md#h089) | thread/goal/set | 部分验证 |
| [F18-037](../features/F18.md#f18-037) 恢复已暂停目标 | 服务与客户端 | [H089](../reports/protocols.md#h089) | thread/goal/set | 部分验证 |
| [F18-038](../features/F18.md#f18-038) 清除任务目标 | 服务与客户端 | [H089](../reports/protocols.md#h089) | thread/goal/clear | 部分验证 |
| [F18-039](../features/F18.md#f18-039) 目标回执核验及拒绝后保留草稿 | 服务与客户端 | [H088](../reports/protocols.md#h088)、[H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-040](../features/F18.md#f18-040) 未知目标结果按原操作核对 | 服务与客户端 | [H068](../reports/protocols.md#h068)、[H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-041](../features/F18.md#f18-041) 长目标分流与明确附件确认 | 服务与客户端 | [H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-042](../features/F18.md#f18-042) 目标附件受信位置识别 | 服务与客户端 | [H088](../reports/protocols.md#h088) | fs/getMetadata | 部分验证 |
| [F18-043](../features/F18.md#f18-043) 附件绑定授权及回执 | 服务与后台 | — | — | 部分验证 |
| [F18-044](../features/F18.md#f18-044) 长目标创建独立目录并回读 | 服务与客户端 | [H089](../reports/protocols.md#h089) | fs/createUniqueDirectory、fs/readDirectory、fs/writeFile | 部分验证 |
| [F18-045](../features/F18.md#f18-045) 长目标正文受限读取 | 服务与客户端 | [H088](../reports/protocols.md#h088) | fs/readFile | 部分验证 |
| [F18-046](../features/F18.md#f18-046) 附件不可用时隐藏引用并限制修改 | 服务与客户端 | [H088](../reports/protocols.md#h088)、[H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-047](../features/F18.md#f18-047) 文件操作后再次验证目标 | 服务与客户端 | [H088](../reports/protocols.md#h088)、[H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-048](../features/F18.md#f18-048) 创建后优先观察原生启动 | 服务与客户端 | [H089](../reports/protocols.md#h089) | turn/start | 部分验证 |
| [F18-049](../features/F18.md#f18-049) 启动前再次核对会话和末轮 | 服务与客户端 | [H089](../reports/protocols.md#h089) | thread/turns/list | 部分验证 |
| [F18-050](../features/F18.md#f18-050) 启动前核验原生输入队列 | 服务与客户端 | [H089](../reports/protocols.md#h089) | thread/queue/list | 部分验证 |
| [F18-051](../features/F18.md#f18-051) 确认空闲后只补发一次启动消息 | 服务与客户端 | [H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-052](../features/F18.md#f18-052) 区分目标确认和实际启动结果 | 服务与客户端 | [H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-053](../features/F18.md#f18-053) 核验会话协作模式能力 | 服务与客户端 | [H085](../reports/protocols.md#h085) | collaborationMode/list | 部分验证 |
| [F18-054](../features/F18.md#f18-054) 识别可信模式设置和初始版本 | 服务与客户端 | — | — | 部分验证 |
| [F18-055](../features/F18.md#f18-055) 显式切入或退出 Plan | 服务与客户端 | [H107](../reports/protocols.md#h107) | thread/settings/update | 部分验证 |
| [F18-056](../features/F18.md#f18-056) 切换前阻止活跃目标和并发变化 | 服务与客户端 | [H107](../reports/protocols.md#h107) | — | 部分验证 |
| [F18-057](../features/F18.md#f18-057) 以原生通知确认切换结果 | 服务与客户端 | [H107](../reports/protocols.md#h107) | thread/settings/updated | 部分验证 |
| [F18-058](../features/F18.md#f18-058) 按方案开始前先退出 Plan | 服务与客户端 | [H107](../reports/protocols.md#h107) | — | 部分验证 |
| [F18-059](../features/F18.md#f18-059) 按方案创建目标时验证两次写入的关联 | 服务与客户端 | [H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-060](../features/F18.md#f18-060) 空闲时发消息核对计划 | 服务与客户端 | [H096](../reports/protocols.md#h096) | turn/start | 部分验证 |
| [F18-061](../features/F18.md#f18-061) 进行中请求逐阶段更新完整计划 | 服务与客户端 | [H096](../reports/protocols.md#h096) | turn/steer | 部分验证 |
| [F18-062](../features/F18.md#f18-062) 按需读取系统账号计划工具设置 | 服务与客户端 | [H071](../reports/protocols.md#h071) | — | 部分验证 |
| [F18-063](../features/F18.md#f18-063) 隔离读取工具配置及用户层路径 | 服务与客户端 | [H071](../reports/protocols.md#h071) | config/read | 部分验证 |
| [F18-064](../features/F18.md#f18-064) 按层判断配置继承及覆盖 | 服务与客户端 | [H071](../reports/protocols.md#h071) | — | 部分验证 |
| [F18-065](../features/F18.md#f18-065) 确认开启或关闭账号计划工具 | 服务与客户端 | [H072](../reports/protocols.md#h072) | config/value/write | 部分验证 |
| [F18-066](../features/F18.md#f18-066) 按原生文件版本写单个布尔字段 | 服务与客户端 | [H072](../reports/protocols.md#h072) | config/value/write | 部分验证 |
| [F18-067](../features/F18.md#f18-067) 保存后回读并区分生效状态 | 服务与客户端 | [H072](../reports/protocols.md#h072) | config/read | 部分验证 |
| [F18-068](../features/F18.md#f18-068) 计划工具未知结果恢复与人工核对 | 服务与客户端 | [H068](../reports/protocols.md#h068)、[H069](../reports/protocols.md#h069)、[H071](../reports/protocols.md#h071) | — | 部分验证 |
| [F18-069](../features/F18.md#f18-069) 协调工具设置与应用操作 | 服务与客户端 | [H072](../reports/protocols.md#h072)、[H100](../reports/protocols.md#h100) | — | 部分验证 |
| [F18-070](../features/F18.md#f18-070) 应用设置到原会话的只读预检 | 服务与客户端 | [H099](../reports/protocols.md#h099) | — | 部分验证 |
| [F18-071](../features/F18.md#f18-071) 核验原会话已持久保存及可直接输入 | 服务与客户端 | [H099](../reports/protocols.md#h099)、[H100](../reports/protocols.md#h100) | thread/read | 部分验证 |
| [F18-072](../features/F18.md#f18-072) 核验目标、输入队列及生效设置 | 服务与客户端 | [H099](../reports/protocols.md#h099)、[H100](../reports/protocols.md#h100) | thread/goal/get、thread/queue/list | 部分验证 |
| [F18-073](../features/F18.md#f18-073) 单会话暂停订阅确认和取消 | 服务与客户端 | [H100](../reports/protocols.md#h100) | — | 部分验证 |
| [F18-074](../features/F18.md#f18-074) 只退订当前 RC 客户端的指定会话 | 服务与客户端 | [H100](../reports/protocols.md#h100) | thread/unsubscribe | 部分验证 |
| [F18-075](../features/F18.md#f18-075) 区分退订明确拒绝和未知结果 | 服务与客户端 | [H068](../reports/protocols.md#h068)、[H099](../reports/protocols.md#h099)、[H100](../reports/protocols.md#h100) | — | 部分验证 |
| [F18-076](../features/F18.md#f18-076) 等待卸载时限制会话操作 | 服务与客户端 | — | — | 部分验证 |
| [F18-077](../features/F18.md#f18-077) 超时或出现活动后有条件恢复监控 | 服务与客户端 | — | — | 部分验证 |
| [F18-078](../features/F18.md#f18-078) 跨目录缺口保留退订约束 | 服务与客户端 | — | — | 部分验证 |
| [F18-079](../features/F18.md#f18-079) 卸载后保留选择并手动恢复原会话 | 服务与客户端 | — | — | 部分验证 |
| [F18-080](../features/F18.md#f18-080) 按实时模式版本复核控制快照 | 服务与客户端 | [E05](../reports/protocols.md#e05)、[H086](../reports/protocols.md#h086) | — | 部分验证 |
| [F18-081](../features/F18.md#f18-081) 计划浮窗按钮与输入区开关同步模式 | 服务与客户端 | [H107](../reports/protocols.md#h107) | — | 部分验证 |
| [F18-084](../features/F18.md#f18-084) 取消接入后跳过不可读的目标页 | 服务与客户端 | [H088](../reports/protocols.md#h088) | — | 部分验证 |
| [F18-089](../features/F18.md#f18-089) 校验原生目标用量通知 | 服务与后台 | — | thread/goal/updated | 部分验证 |
| [F18-090](../features/F18.md#f18-090) 同一目标的两项用量成对更新 | 服务与客户端 | [H088](../reports/protocols.md#h088) | thread/goal/updated | 部分验证 |
| [F18-091](../features/F18.md#f18-091) 目标清除或重建时隔离旧用量 | 服务与后台 | — | thread/goal/cleared、thread/goal/updated | 部分验证 |
| [F18-092](../features/F18.md#f18-092) 接入期间保留目标更新和清除顺序 | 服务与后台 | — | thread/goal/cleared、thread/goal/updated | 部分验证 |
| [F18-093](../features/F18.md#f18-093) 读取目标附件后采用复核时的用量 | 服务与客户端 | [H088](../reports/protocols.md#h088) | fs/readFile、thread/goal/get | 部分验证 |
| [F18-095](../features/F18.md#f18-095) 轮次变化和返回前台后补读目标用量 | 服务与客户端 | [H088](../reports/protocols.md#h088) | thread/goal/get | 部分验证 |
| [F18-096](../features/F18.md#f18-096) 静默补读让位于用户编辑和回执 | 服务与客户端 | [H088](../reports/protocols.md#h088) | — | 部分验证 |
| [F18-097](../features/F18.md#f18-097) 区分重新制定目标和普通编辑 | 服务与客户端 | [H088](../reports/protocols.md#h088) | — | 部分验证 |
| [F18-100](../features/F18.md#f18-100) 锁定重拟意图并在提交前双重核对 | 服务与客户端 | [H086](../reports/protocols.md#h086)、[H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-101](../features/F18.md#f18-101) 显式重拟参数和版本必填校验 | 服务与客户端 | [H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-102](../features/F18.md#f18-102) 区分重拟重试与普通编辑的操作指纹 | 服务与客户端 | [H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-103](../features/F18.md#f18-103) 重拟前排除本地在途消息和交互 | 服务与客户端 | [H089](../reports/protocols.md#h089) | — | 部分验证 |
| [F18-104](../features/F18.md#f18-104) 重拟核实原生最后一轮已经结束 | 服务与后台 | [H089](../reports/protocols.md#h089) | thread/turns/list | 部分验证 |
| [F18-105](../features/F18.md#f18-105) 重拟排除原生队列与活动状态 | 服务与后台 | [H089](../reports/protocols.md#h089) | thread/queue/list、thread/read | 部分验证 |
| [F18-106](../features/F18.md#f18-106) 发送重拟请求前复核事件及输入变化 | 服务与后台 | [H089](../reports/protocols.md#h089) | thread/goal/set | 部分验证 |
| [F18-107](../features/F18.md#f18-107) 重拟仅替换已核验的活跃目标正文 | 服务与客户端 | [H089](../reports/protocols.md#h089) | thread/goal/get、thread/goal/set | 部分验证 |
| [F18-108](../features/F18.md#f18-108) 重拟长目标在文件往返后再次核对空闲 | 服务与客户端 | [H089](../reports/protocols.md#h089) | fs/createUniqueDirectory、fs/readFile、fs/writeFile、thread/goal/get、thread/queue/list、thread/read、thread/turns/list | 部分验证 |
| [F18-111](../features/F18.md#f18-111) 按显示偏好排列本轮和上次阶段 | 客户端与服务联验 | — | turn/plan/updated | 部分验证 |
| [F18-112](../features/F18.md#f18-112) 在 Plan 模式生成或修订讨论方案 | 客户端与服务联验 | [H096](../reports/protocols.md#h096) | turn/start | 部分验证 |
| [F18-113](../features/F18.md#f18-113) 分开跟踪方案请求和进度请求的确认状态 | 客户端与服务联验 | [H096](../reports/protocols.md#h096) | turn/start、turn/steer | 部分验证 |

<a id="f19"></a>

### F19 模型与账户

[功能域目录](#areas) · [完整功能](../features/F19.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F19-001](../features/F19.md#f19-001) 读取单会话执行设置 | 服务与后台 | [H106](../reports/protocols.md#h106) | thread/read | 部分验证 |
| [F19-002](../features/F19.md#f19-002) 状态栏模型及推理强度 | 服务与客户端 | [H086](../reports/protocols.md#h086) | — | 部分验证 |
| [F19-003](../features/F19.md#f19-003) 并行加载模型和权限目录 | 服务与客户端 | [H097](../reports/protocols.md#h097)、[H098](../reports/protocols.md#h098) | — | 仅静态核对 |
| [F19-004](../features/F19.md#f19-004) 创建前枚举设备默认模型 | 服务与客户端 | [H065](../reports/protocols.md#h065) | model/list | 部分验证 |
| [F19-005](../features/F19.md#f19-005) 在创建对话框选择初始模型和推理强度 | 服务与客户端 | [H065](../reports/protocols.md#h065) | — | 部分验证 |
| [F19-006](../features/F19.md#f19-006) 会话按提供方查询模型 | 服务与客户端 | [H097](../reports/protocols.md#h097) | model/list | 部分验证 |
| [F19-007](../features/F19.md#f19-007) 模型分页与能力白名单 | 服务与客户端 | [H065](../reports/protocols.md#h065)、[H097](../reports/protocols.md#h097) | model/list | 仅静态核对 |
| [F19-008](../features/F19.md#f19-008) 原生查询按代次合并缓存 | 服务与客户端 | [H050](../reports/protocols.md#h050)、[H051](../reports/protocols.md#h051)、[H097](../reports/protocols.md#h097) | — | 部分验证 |
| [F19-009](../features/F19.md#f19-009) 切换模型联动推理选项 | 服务与客户端 | [H107](../reports/protocols.md#h107) | — | 部分验证 |
| [F19-010](../features/F19.md#f19-010) Fast 服务档位开关 | 服务与客户端 | [H107](../reports/protocols.md#h107) | — | 部分验证 |
| [F19-011](../features/F19.md#f19-011) 设置写入意图和重复提交 | 服务与客户端 | [H107](../reports/protocols.md#h107) | — | 部分验证 |
| [F19-012](../features/F19.md#f19-012) 单独保存后续轮次模型 | 服务与客户端 | [H107](../reports/protocols.md#h107) | thread/settings/update | 部分验证 |
| [F19-013](../features/F19.md#f19-013) 查询允许的命名权限模式 | 服务与客户端 | [H098](../reports/protocols.md#h098) | permissionProfile/list | 部分验证 |
| [F19-014](../features/F19.md#f19-014) 权限目录分页和旧版提示 | 服务与客户端 | [H098](../reports/protocols.md#h098) | permissionProfile/list | 仅静态核对 |
| [F19-015](../features/F19.md#f19-015) 单独切换后续轮次权限 | 服务与客户端 | [H107](../reports/protocols.md#h107) | thread/settings/update | 部分验证 |
| [F19-016](../features/F19.md#f19-016) 同步终端或其他客户端设置 | 服务与客户端 | [H086](../reports/protocols.md#h086) | thread/settings/updated | 部分验证 |
| [F19-017](../features/F19.md#f19-017) 记录并显示轮次重路由模型 | 服务与客户端 | [H088](../reports/protocols.md#h088)、[H108](../reports/protocols.md#h108) | model/rerouted | 部分验证 |
| [F19-018](../features/F19.md#f19-018) 按原生令牌用量估算上下文 | 服务与客户端 | [H086](../reports/protocols.md#h086) | thread/tokenUsage/updated | 部分验证 |
| [F19-019](../features/F19.md#f19-019) 共享后台账户只读摘要 | 服务与后台 | [H050](../reports/protocols.md#h050) | account/read | 部分验证 |
| [F19-020](../features/F19.md#f19-020) 账户活动统计和按日用量 | 服务与后台 | [H051](../reports/protocols.md#h051) | account/usage/read | 部分验证 |
| [F19-021](../features/F19.md#f19-021) 读取多组动态额度窗口 | 服务与客户端 | [H064](../reports/protocols.md#h064) | account/rateLimits/read | 部分验证 |
| [F19-022](../features/F19.md#f19-022) 旧版单额度与不可用降级 | 服务与客户端 | [H064](../reports/protocols.md#h064) | account/rateLimits/read | 部分验证 |
| [F19-023](../features/F19.md#f19-023) 额度刷新合并及变更通知 | 服务与客户端 | [H064](../reports/protocols.md#h064) | account/rateLimits/updated | 部分验证 |
| [F19-024](../features/F19.md#f19-024) 仅为当前有效目标拉取额度 | 服务与客户端 | [H064](../reports/protocols.md#h064) | — | 部分验证 |
| [F19-029](../features/F19.md#f19-029) 识别需核对额度的最新失败轮 | 服务与客户端 | [H086](../reports/protocols.md#h086) | — | 部分验证 |
| [F19-030](../features/F19.md#f19-030) 区分额度耗尽、恢复及未知 | 服务与客户端 | [H086](../reports/protocols.md#h086) | — | 部分验证 |
| [F19-031](../features/F19.md#f19-031) 额度异常期间前台定期复查 | 服务与客户端 | [H064](../reports/protocols.md#h064)、[H086](../reports/protocols.md#h086) | — | 部分验证 |
| [F19-032](../features/F19.md#f19-032) 详情内模型与使用量 | 服务与客户端 | [H086](../reports/protocols.md#h086)、[H088](../reports/protocols.md#h088) | — | 仅静态核对 |

<a id="f20"></a>

### F20 SSH 交互终端

[功能域目录](#areas) · [完整功能](../features/F20.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F20-001](../features/F20.md#f20-001) 按部署能力显示会话终端 | 服务与客户端 | [H028](../reports/protocols.md#h028)、[T00](../reports/protocols.md#t00) | — | 部分验证 |
| [F20-002](../features/F20.md#f20-002) 按需加载终端和预建握手 | 服务与客户端 | [T00](../reports/protocols.md#t00) | — | 部分验证 |
| [F20-003](../features/F20.md#f20-003) 独立终端设备与身份握手 | 服务与客户端 | [T00](../reports/protocols.md#t00) | — | 部分验证 |
| [F20-004](../features/F20.md#f20-004) 终端首帧及页面容量 | 服务与客户端 | [T00](../reports/protocols.md#t00)、[T01](../reports/protocols.md#t01)、[T07](../reports/protocols.md#t07) | — | 部分验证 |
| [F20-005](../features/F20.md#f20-005) 核验终端目标和服务账号边界 | 服务与客户端 | [T00](../reports/protocols.md#t00)、[T07](../reports/protocols.md#t07) | — | 部分验证 |
| [F20-006](../features/F20.md#f20-006) 终端单独认证 SSH | 服务与客户端 | [T00](../reports/protocols.md#t00)、[T07](../reports/protocols.md#t07) | — | 部分验证 |
| [F20-007](../features/F20.md#f20-007) Linux 会话目录启动 | 服务与客户端 | [T01](../reports/protocols.md#t01)、[T06](../reports/protocols.md#t06) | — | 部分验证 |
| [F20-008](../features/F20.md#f20-008) Windows 临时终端与编码提示 | 服务与客户端 | [T01](../reports/protocols.md#t01)、[T06](../reports/protocols.md#t06)、[T07](../reports/protocols.md#t07) | — | 部分验证 |
| [F20-009](../features/F20.md#f20-009) 工作目录不可用时回退 | 服务与客户端 | [T06](../reports/protocols.md#t06)、[T07](../reports/protocols.md#t07) | — | 部分验证 |
| [F20-010](../features/F20.md#f20-010) 用户选择账号默认目录 | 服务与客户端 | [T01](../reports/protocols.md#t01)、[T06](../reports/protocols.md#t06)、[T07](../reports/protocols.md#t07) | — | 部分验证 |
| [F20-011](../features/F20.md#f20-011) 终端就绪与临时会话告知 | 服务与客户端 | [T06](../reports/protocols.md#t06) | — | 部分验证 |
| [F20-012](../features/F20.md#f20-012) 终端双向字节与背压 | 服务与客户端 | [T07](../reports/protocols.md#t07)、[T12](../reports/protocols.md#t12)、[T13](../reports/protocols.md#t13) | — | 部分验证 |
| [F20-013](../features/F20.md#f20-013) 终端尺寸动态调整 | 服务与客户端 | [T01](../reports/protocols.md#t01)、[T02](../reports/protocols.md#t02) | — | 部分验证 |
| [F20-014](../features/F20.md#f20-014) 无输入空闲告警和断开 | 服务与客户端 | [T07](../reports/protocols.md#t07)、[T08](../reports/protocols.md#t08) | — | 仅静态核对 |
| [F20-015](../features/F20.md#f20-015) 终端在线持续复核 | 服务与客户端 | [T00](../reports/protocols.md#t00)、[T07](../reports/protocols.md#t07)、[T12](../reports/protocols.md#t12)、[T13](../reports/protocols.md#t13) | — | 部分验证 |
| [F20-016](../features/F20.md#f20-016) 断开与终端审计 | 服务与客户端 | [T03](../reports/protocols.md#t03)、[T07](../reports/protocols.md#t07) | — | 部分验证 |
| [F20-017](../features/F20.md#f20-017) 持久终端命名空间 | 服务与客户端 | [T01](../reports/protocols.md#t01) | — | 部分验证 |
| [F20-018](../features/F20.md#f20-018) 持久能力探测和显式降级 | 服务与客户端 | [T01](../reports/protocols.md#t01)、[T07](../reports/protocols.md#t07) | — | 部分验证 |
| [F20-019](../features/F20.md#f20-019) 默认接回或新建第一个终端 | 服务与客户端 | [T01](../reports/protocols.md#t01)、[T06](../reports/protocols.md#t06)、[T07](../reports/protocols.md#t07) | — | 部分验证 |
| [F20-020](../features/F20.md#f20-020) 多终端槽位与切换 | 服务与客户端 | [T01](../reports/protocols.md#t01)、[T07](../reports/protocols.md#t07) | — | 部分验证 |
| [F20-021](../features/F20.md#f20-021) 精确实例重连 | 服务与客户端 | [T01](../reports/protocols.md#t01)、[T07](../reports/protocols.md#t07) | — | 部分验证 |
| [F20-022](../features/F20.md#f20-022) 关闭页面只脱离持久终端 | 服务与客户端 | [T03](../reports/protocols.md#t03)、[T11](../reports/protocols.md#t11) | — | 部分验证 |
| [F20-023](../features/F20.md#f20-023) 确认结束指定持久终端 | 服务与客户端 | [T04](../reports/protocols.md#t04)、[T07](../reports/protocols.md#t07)、[T11](../reports/protocols.md#t11) | — | 部分验证 |
| [F20-024](../features/F20.md#f20-024) 目录接口附带终端记录 | 服务与客户端 | [H052](../reports/protocols.md#h052)、[H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F20-025](../features/F20.md#f20-025) 终端状态持久化与冲突保护 | 服务与客户端 | [T09](../reports/protocols.md#t09)、[T10](../reports/protocols.md#t10)、[T11](../reports/protocols.md#t11) | — | 部分验证 |
| [F20-026](../features/F20.md#f20-026) 会话管理单次检查终端槽位 | 服务与客户端 | [T05](../reports/protocols.md#t05)、[T07](../reports/protocols.md#t07)、[T09](../reports/protocols.md#t09) | — | 部分验证 |
| [F20-027](../features/F20.md#f20-027) 已接入窗格手动刷新 | 服务与客户端 | [T05](../reports/protocols.md#t05)、[T07](../reports/protocols.md#t07)、[T09](../reports/protocols.md#t09) | — | 部分验证 |
| [F20-028](../features/F20.md#f20-028) 终端前台状态轮询 | 服务与客户端 | [T09](../reports/protocols.md#t09)、[T10](../reports/protocols.md#t10) | — | 部分验证 |
| [F20-031](../features/F20.md#f20-031) 虚拟按键及修饰键 | 服务与客户端 | — | — | 部分验证 |
| [F20-032](../features/F20.md#f20-032) 手机输入法与回车保护 | 服务与客户端 | — | — | 部分验证 |
| [F20-033](../features/F20.md#f20-033) 手动在终端恢复当前会话 | 服务与客户端 | — | — | 部分验证 |
| [F20-034](../features/F20.md#f20-034) 系统粘贴保留原文及确认 | 服务与客户端 | — | — | 部分验证 |
| [F20-035](../features/F20.md#f20-035) 按钮粘贴可追加一次回车 | 服务与客户端 | — | — | 部分验证 |
| [F20-036](../features/F20.md#f20-036) 终端粘贴偏好同步 | 服务与客户端 | [H015](../reports/protocols.md#h015)、[H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F20-038](../features/F20.md#f20-038) 终端面板随身份隔离清理 | 服务与客户端 | [T03](../reports/protocols.md#t03)、[T07](../reports/protocols.md#t07) | — | 部分验证 |
| [F20-039](../features/F20.md#f20-039) 桥接中拒绝非法控制帧 | 服务与客户端 | [T07](../reports/protocols.md#t07) | — | 仅静态核对 |
| [F20-040](../features/F20.md#f20-040) 浏览器区分失效终端和未确认结束 | 客户端与服务联验 | [T07](../reports/protocols.md#t07) | — | 仅静态核对 |
| [F20-041](../features/F20.md#f20-041) 检查结果失效和窗格替换保护 | 服务与客户端 | [T09](../reports/protocols.md#t09) | — | 部分验证 |
| [F20-042](../features/F20.md#f20-042) 浏览器拒绝矛盾的终端槽位记录 | 客户端与服务联验 | [T07](../reports/protocols.md#t07)、[T09](../reports/protocols.md#t09)、[T10](../reports/protocols.md#t10) | — | 部分验证 |
| [F20-043](../features/F20.md#f20-043) 无稳定账号的终端观察只留内存 | 服务与客户端 | — | — | 部分验证 |
| [F20-044](../features/F20.md#f20-044) 目录终端观察按需核验身份 | 服务与客户端 | [H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F20-056](../features/F20.md#f20-056) 阅读模式直接发送常用按键 | 服务与客户端 | — | — | 部分验证 |
| [F20-060](../features/F20.md#f20-060) 命令键盘逐键输入及连续回车 | 服务与客户端 | — | — | 部分验证 |
| [F20-061](../features/F20.md#f20-061) 扩展按键与光标定位 | 服务与客户端 | — | — | 部分验证 |
| [F20-065](../features/F20.md#f20-065) 系统键盘编辑与提交后收起 | 服务与客户端 | — | — | 部分验证 |

<a id="f21"></a>

### F21 个人设置与多端协同

[功能域目录](#areas) · [完整功能](../features/F21.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F21-001](../features/F21.md#f21-001) 选择浅色和深色主题 | 服务与客户端 | [H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-005](../features/F21.md#f21-005) 读取账号级外观 | 服务与客户端 | [H015](../reports/protocols.md#h015) | — | 部分验证 |
| [F21-006](../features/F21.md#f21-006) 多端修改外观的版本冲突 | 服务与客户端 | [H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-007](../features/F21.md#f21-007) 旧版外观转换 | 服务与客户端 | [H015](../reports/protocols.md#h015) | — | 部分验证 |
| [F21-008](../features/F21.md#f21-008) 编辑聊天内容宽度 | 服务与客户端 | [H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-009](../features/F21.md#f21-009) 状态栏项目显隐 | 服务与客户端 | [H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-010](../features/F21.md#f21-010) 状态栏项目调序 | 服务与客户端 | [H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-011](../features/F21.md#f21-011) 完整渲染已加载的会话消息 | 服务与客户端 | [H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-018](../features/F21.md#f21-018) 按原生账号读目标偏好 | 服务与客户端 | [H073](../reports/protocols.md#h073) | 迁移 9 | 部分验证 |
| [F21-019](../features/F21.md#f21-019) 临时偏好不回灌 | 服务与客户端 | [H073](../reports/protocols.md#h073) | — | 部分验证 |
| [F21-020](../features/F21.md#f21-020) 限制列表模式只读偏好 | 服务与客户端 | [H073](../reports/protocols.md#h073)、[H074](../reports/protocols.md#h074)、[H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-021](../features/F21.md#f21-021) 优先显示目录而不阻塞偏好 | 服务与客户端 | [H073](../reports/protocols.md#h073) | — | 部分验证 |
| [F21-022](../features/F21.md#f21-022) 偏好并发排队与取消 | 服务与客户端 | [H073](../reports/protocols.md#h073)、[H074](../reports/protocols.md#h074)、[H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-023](../features/F21.md#f21-023) 偏好版本冲突回滚 | 服务与客户端 | [H074](../reports/protocols.md#h074) | 迁移 9 | 部分验证 |
| [F21-024](../features/F21.md#f21-024) 首次引用会话的目录核对 | 服务与客户端 | [H074](../reports/protocols.md#h074) | thread/list | 部分验证 |
| [F21-025](../features/F21.md#f21-025) 删除与首次置顶竞争 | 服务与客户端 | [H074](../reports/protocols.md#h074) | — | 部分验证 |
| [F21-026](../features/F21.md#f21-026) 置顶或取消单个会话 | 服务与客户端 | [H074](../reports/protocols.md#h074) | — | 部分验证 |
| [F21-027](../features/F21.md#f21-027) 按可见消息版本自动已读 | 服务与客户端 | [H074](../reports/protocols.md#h074) | — | 部分验证 |
| [F21-028](../features/F21.md#f21-028) 批量置顶与取消 | 服务与客户端 | [H074](../reports/protocols.md#h074) | — | 部分验证 |
| [F21-029](../features/F21.md#f21-029) 批量标记已读 | 服务与客户端 | [H074](../reports/protocols.md#h074) | — | 仅静态核对 |
| [F21-030](../features/F21.md#f21-030) 拖动手动排序 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-031](../features/F21.md#f21-031) 键盘移动会话顺序 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-033](../features/F21.md#f21-033) 删除后的延迟个人数据清理 | 服务与后台 | — | thread/deleted | 部分验证 |
| [F21-034](../features/F21.md#f21-034) 按 Web 主体同步常用提示词 | 服务与客户端 | [H042](../reports/protocols.md#h042) | 迁移 11 | 部分验证 |
| [F21-035](../features/F21.md#f21-035) 从当前输入新增常用提示词 | 服务与客户端 | [H043](../reports/protocols.md#h043) | — | 部分验证 |
| [F21-037](../features/F21.md#f21-037) 提示词拖放和键盘重排 | 服务与客户端 | [H043](../reports/protocols.md#h043) | — | 部分验证 |
| [F21-038](../features/F21.md#f21-038) 移除单条提示词 | 服务与客户端 | [H043](../reports/protocols.md#h043) | — | 部分验证 |
| [F21-039](../features/F21.md#f21-039) 清空提示词库 | 服务与客户端 | [H043](../reports/protocols.md#h043) | — | 仅静态核对 |
| [F21-040](../features/F21.md#f21-040) 核对提示词保存结果 | 服务与客户端 | [H042](../reports/protocols.md#h042)、[H043](../reports/protocols.md#h043) | — | 部分验证 |
| [F21-044](../features/F21.md#f21-044) 换代后的手动恢复草稿 | 服务与客户端 | [H073](../reports/protocols.md#h073) | — | 部分验证 |
| [F21-047](../features/F21.md#f21-047) 按需补读更旧输入 | 服务与客户端 | [H108](../reports/protocols.md#h108) | — | 仅静态核对 |
| [F21-062](../features/F21.md#f21-062) 私有个人数据库独立存放 | 服务与客户端 | — | — | 部分验证 |
| [F21-063](../features/F21.md#f21-063) 限制外观数据库并发 | 服务与客户端 | [H015](../reports/protocols.md#h015)、[H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-064](../features/F21.md#f21-064) 会话删除清理的队列限额 | 服务与后台 | — | — | 部分验证 |
| [F21-065](../features/F21.md#f21-065) 持久登记跨库清理意图 | 服务与后台 | — | — | 部分验证 |
| [F21-066](../features/F21.md#f21-066) 按项隔离损坏偏好并通报变更 | 服务与后台 | — | — | 部分验证 |
| [F21-067](../features/F21.md#f21-067) 退出时排空个人清理任务 | 服务与后台 | — | — | 部分验证 |
| [F21-084](../features/F21.md#f21-084) 保存单区时核对最新设置 | 服务与客户端 | [H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-085](../features/F21.md#f21-085) 菜单提交结果不明时回读核对 | 服务与客户端 | [H015](../reports/protocols.md#h015)、[H016](../reports/protocols.md#h016) | — | 仅静态核对 |
| [F21-086](../features/F21.md#f21-086) 校验常用操作的有序子集 | 服务与客户端 | [H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-087](../features/F21.md#f21-087) 校验全部操作完整排列 | 服务与客户端 | [H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-088](../features/F21.md#f21-088) 旧客户端省略菜单字段时保留设置 | 服务与客户端 | [H015](../reports/protocols.md#h015)、[H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-089](../features/F21.md#f21-089) 分开存放菜单以兼容旧外观记录 | 服务与客户端 | [H015](../reports/protocols.md#h015)、[H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-090](../features/F21.md#f21-090) 菜单按 Web 用户与工作区隔离 | 服务与客户端 | [H015](../reports/protocols.md#h015)、[H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-091](../features/F21.md#f21-091) 菜单变更只向同主体通知新修订 | 服务与客户端 | [E08](../reports/protocols.md#e08)、[H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-092](../features/F21.md#f21-092) 菜单排序与提醒撤回分开处理 | 服务与客户端 | [E08](../reports/protocols.md#e08)、[H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-093](../features/F21.md#f21-093) 打开菜单时同步其他设备的顺序 | 服务与客户端 | [E08](../reports/protocols.md#e08)、[H015](../reports/protocols.md#h015) | — | 部分验证 |
| [F21-098](../features/F21.md#f21-098) 新增会话引用遇短暂占用后单次提交 | 服务与客户端 | [H074](../reports/protocols.md#h074) | — | 部分验证 |
| [F21-099](../features/F21.md#f21-099) 重试前再查删除序号与持久标记 | 服务与客户端 | [H074](../reports/protocols.md#h074) | — | 部分验证 |
| [F21-100](../features/F21.md#f21-100) 个人库等待后复核登录和目标归属 | 服务与客户端 | [H074](../reports/protocols.md#h074) | — | 部分验证 |
| [F21-101](../features/F21.md#f21-101) 重试后验证同一连接和原生账号 | 服务与客户端 | [H074](../reports/protocols.md#h074) | — | 部分验证 |
| [F21-102](../features/F21.md#f21-102) 个人库等待后拒绝覆盖新修订 | 服务与客户端 | [H074](../reports/protocols.md#h074) | — | 部分验证 |
| [F21-103](../features/F21.md#f21-103) 只对个人库明确忙错误退避 | 服务与客户端 | [H074](../reports/protocols.md#h074)、[H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-104](../features/F21.md#f21-104) 个人库持续占用后停止尝试 | 服务与客户端 | [H074](../reports/protocols.md#h074)、[H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-105](../features/F21.md#f21-105) 编辑菜单不执行对应会话命令 | 服务与客户端 | [H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-106](../features/F21.md#f21-106) 菜单和外观整笔提交或回滚 | 服务与客户端 | [H015](../reports/protocols.md#h015)、[H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-108](../features/F21.md#f21-108) 个人库中的菜单数据异常时拒绝读取 | 服务与客户端 | [H015](../reports/protocols.md#h015)、[H016](../reports/protocols.md#h016) | — | 仅静态核对 |
| [F21-109](../features/F21.md#f21-109) 空个人库建表一次提交 | 服务与后台 | — | — | 部分验证 |
| [F21-110](../features/F21.md#f21-110) 读取跨目标序位并兼容旧偏好 | 服务与客户端 | [H073](../reports/protocols.md#h073)、[H074](../reports/protocols.md#h074)、[H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-111](../features/F21.md#f21-111) 只由服务端分配排序序位 | 服务与客户端 | [H074](../reports/protocols.md#h074)、[H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-112](../features/F21.md#f21-112) 单目标偏好编辑保留跨目标序位 | 服务与客户端 | [H074](../reports/protocols.md#h074) | — | 部分验证 |
| [F21-113](../features/F21.md#f21-113) 置顶换区仅清除移动行的原序位 | 服务与客户端 | [H074](../reports/protocols.md#h074) | — | 部分验证 |
| [F21-114](../features/F21.md#f21-114) 按允许列表裁剪四类会话偏好 | 服务与客户端 | [H073](../reports/protocols.md#h073) | — | 部分验证 |
| [F21-115](../features/F21.md#f21-115) 首次偏好提交前重新核验原生身份 | 服务与客户端 | [H074](../reports/protocols.md#h074) | — | 部分验证 |
| [F21-116](../features/F21.md#f21-116) 自动已读等待在途排序回执 | 服务与客户端 | [H074](../reports/protocols.md#h074)、[H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-117](../features/F21.md#f21-117) 排序请求的逐目标字段和容量 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-118](../features/F21.md#f21-118) 跨目标位置必须构成连续排列 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-119](../features/F21.md#f21-119) 排序前一次核准全部参与目标 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-120](../features/F21.md#f21-120) 排序逐目标占用名额与整体超时 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-121](../features/F21.md#f21-121) 排序逐目标核对原生账号范围 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-122](../features/F21.md#f21-122) 按原修订核对排序分区 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-123](../features/F21.md#f21-123) 保留隐藏会话时核对每目标容量 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-124](../features/F21.md#f21-124) 重新核对排序行的非归档目录归属 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-125](../features/F21.md#f21-125) 其他目标读取结束后再次核对所有账号 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-126](../features/F21.md#f21-126) 排序提交前复核连接与最后观测的账号 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-127](../features/F21.md#f21-127) 排序核对已有序位的持久删除标记 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-128](../features/F21.md#f21-128) 多目标排序整笔落库和并发冲突 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-129](../features/F21.md#f21-129) 只交换可见会话占用的排序位置 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-130](../features/F21.md#f21-130) 在本账号最大序位后分配新位置 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-131](../features/F21.md#f21-131) 跨目标排序同步更新旧版目标内顺序 | 服务与客户端 | [H073](../reports/protocols.md#h073)、[H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-132](../features/F21.md#f21-132) 跨目标排序遇个人库忙时重查整组 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-133](../features/F21.md#f21-133) 排序提交后按请求顺序回执并通知其他页面 | 服务与客户端 | [E04](../reports/protocols.md#e04)、[H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F21-134](../features/F21.md#f21-134) 清理仅存排序序位的已删除会话 | 服务与后台 | — | — | 部分验证 |
| [F21-136](../features/F21.md#f21-136) 选择和保存工作计划阶段顺序 | 服务与客户端 | [H015](../reports/protocols.md#h015)、[H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-138](../features/F21.md#f21-138) 独立存储计划排序并保留旧客户端未提交的字段 | 服务与客户端 | [H015](../reports/protocols.md#h015)、[H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-139](../features/F21.md#f21-139) 计划显示顺序变化触发同一账号跨页刷新 | 服务与客户端 | [E08](../reports/protocols.md#e08)、[H015](../reports/protocols.md#h015)、[H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-140](../features/F21.md#f21-140) 设置手机会话左滑目标 | 服务与客户端 | [E08](../reports/protocols.md#e08)、[H015](../reports/protocols.md#h015)、[H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F21-141](../features/F21.md#f21-141) 独立显示会话快捷按钮 | 服务与客户端 | [E08](../reports/protocols.md#e08)、[H015](../reports/protocols.md#h015)、[H016](../reports/protocols.md#h016) | — | 部分验证 |

<a id="f22"></a>

### F22 通知与移动端

[功能域目录](#areas) · [完整功能](../features/F22.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F22-001](../features/F22.md#f22-001) 主屏安装入口 | 服务与客户端 | — | — | 部分验证 |
| [F22-006](../features/F22.md#f22-006) 查询本设备通知渠道 | 服务与客户端 | [H038](../reports/protocols.md#h038) | — | 部分验证 |
| [F22-008](../features/F22.md#f22-008) 订阅或更换系统推送 | 服务与客户端 | [H039](../reports/protocols.md#h039) | — | 部分验证 |
| [F22-009](../features/F22.md#f22-009) 关闭系统推送 | 服务与客户端 | [H039](../reports/protocols.md#h039) | — | 部分验证 |
| [F22-010](../features/F22.md#f22-010) 设置与移除 Bark 备用推送 | 服务与客户端 | [H039](../reports/protocols.md#h039) | — | 部分验证 |
| [F22-011](../features/F22.md#f22-011) 订阅持久化与归属 | 服务与后台 | [H039](../reports/protocols.md#h039) | 迁移 9 | 部分验证 |
| [F22-012](../features/F22.md#f22-012) 主动发送测试通知 | 服务与客户端 | [H041](../reports/protocols.md#h041) | — | 部分验证 |
| [F22-013](../features/F22.md#f22-013) 待办和轮次事件入队去重 | 服务与后台 | — | turn/completed | 部分验证 |
| [F22-014](../features/F22.md#f22-014) 前台页面抑制后台推送 | 服务与客户端 | — | — | 部分验证 |
| [F22-015](../features/F22.md#f22-015) 投递前复核当前请求 | 服务与后台 | — | — | 部分验证 |
| [F22-016](../features/F22.md#f22-016) 系统推送优先与备用渠道 | 服务与后台 | — | — | 部分验证 |
| [F22-017](../features/F22.md#f22-017) 失效推送订阅回收 | 服务与后台 | — | — | 部分验证 |
| [F22-018](../features/F22.md#f22-018) 通知显示时重新鉴权 | 服务与客户端 | [H038](../reports/protocols.md#h038)、[H040](../reports/protocols.md#h040) | — | 部分验证 |
| [F22-019](../features/F22.md#f22-019) 从通知定位会话 | 服务与客户端 | [H040](../reports/protocols.md#h040) | — | 部分验证 |
| [F22-022](../features/F22.md#f22-022) 全局前置和仅会话内提醒 | 服务与客户端 | [H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F22-023](../features/F22.md#f22-023) 每会话开启和取消勿扰 | 服务与客户端 | [H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F22-024](../features/F22.md#f22-024) 在设置中管理勿扰列表 | 服务与客户端 | [H015](../reports/protocols.md#h015)、[H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F22-025](../features/F22.md#f22-025) 跨设备勿扰更新与投递失效 | 服务与客户端 | [E08](../reports/protocols.md#e08)、[H015](../reports/protocols.md#h015) | 迁移 9 | 部分验证 |
| [F22-026](../features/F22.md#f22-026) 勿扰归属与删除清理 | 服务与后台 | [H016](../reports/protocols.md#h016) | 迁移 9 | 部分验证 |
| [F22-027](../features/F22.md#f22-027) 按事件类型订阅 | 服务与客户端 | [H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F22-028](../features/F22.md#f22-028) 推送跟随弹窗设置 | 服务与客户端 | [H016](../reports/protocols.md#h016) | — | 部分验证 |
| [F22-034](../features/F22.md#f22-034) 下拉刷新会话列表 | 服务与客户端 | [H078](../reports/protocols.md#h078)、[H080](../reports/protocols.md#h080) | — | 部分验证 |
| [F22-039](../features/F22.md#f22-039) 限制推送服务地址和公钥 | 服务与后台 | [H039](../reports/protocols.md#h039) | — | 部分验证 |
| [F22-040](../features/F22.md#f22-040) 限制单次渠道变更和来源 | 服务与后台 | [H039](../reports/protocols.md#h039) | — | 部分验证 |
| [F22-041](../features/F22.md#f22-041) 订阅冲突和过期后认领 | 服务与后台 | [H039](../reports/protocols.md#h039) | — | 部分验证 |
| [F22-042](../features/F22.md#f22-042) 按需装入推送签名密钥 | 服务与后台 | [H038](../reports/protocols.md#h038) | — | 部分验证 |
| [F22-043](../features/F22.md#f22-043) 构造受保护的系统通知 | 服务与后台 | — | — | 部分验证 |
| [F22-044](../features/F22.md#f22-044) 限定推送网络出口和返回值 | 服务与后台 | — | — | 仅静态核对 |
| [F22-045](../features/F22.md#f22-045) 有界通知跳转票据 | 服务与后台 | [H040](../reports/protocols.md#h040) | — | 部分验证 |
| [F22-046](../features/F22.md#f22-046) 通知后台任务故障隔离 | 服务与后台 | — | — | 仅静态核对 |
| [F22-053](../features/F22.md#f22-053) 旧客户端写入外观时保留已有勿扰 | 服务与客户端 | [H016](../reports/protocols.md#h016) | — | 部分验证 |

<a id="f23"></a>

### F23 操作可靠性与安全

[功能域目录](#areas) · [完整功能](../features/F23.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F23-001](../features/F23.md#f23-001) 生成审计流、递增事件序号与独立事件标识 | 服务与后台 | — | 迁移 2、迁移 15 | 部分验证 |
| [F23-002](../features/F23.md#f23-002) 操作状态变化与审计同事务 | 服务与后台 | — | 迁移 14 | 部分验证 |
| [F23-003](../features/F23.md#f23-003) 配置审计保留天数与容量 | 服务与后台 | — | — | 部分验证 |
| [F23-004](../features/F23.md#f23-004) 按时间和数量自动裁剪审计事件 | 服务与后台 | — | 迁移 15 | 部分验证 |
| [F23-005](../features/F23.md#f23-005) 部署所有者只读导出审计 | 服务与后台 | — | — | 部分验证 |
| [F23-006](../features/F23.md#f23-006) 审计顺序增量翻页 | 服务与后台 | — | — | 部分验证 |
| [F23-007](../features/F23.md#f23-007) 校验导出检查点并报告保留缺口 | 服务与后台 | — | — | 部分验证 |
| [F23-008](../features/F23.md#f23-008) 审计导出字段白名单与标识脱敏 | 服务与后台 | — | — | 部分验证 |
| [F23-009](../features/F23.md#f23-009) 审计导出携带运行风险计数 | 服务与后台 | — | — | 部分验证 |
| [F23-010](../features/F23.md#f23-010) 工作台登记唯一操作标识 | 服务与客户端 | — | — | 部分验证 |
| [F23-012](../features/F23.md#f23-012) 批次成员定位整体保留 | 客户端与服务联验 | — | 迁移 22 | 部分验证 |
| [F23-015](../features/F23.md#f23-015) 原生账号与连接代次限定写入范围 | 服务与客户端 | — | 迁移 13 | 部分验证 |
| [F23-016](../features/F23.md#f23-016) 服务端按授权和原始意图区分重复请求 | 服务与客户端 | — | 迁移 6、迁移 8 | 部分验证 |
| [F23-017](../features/F23.md#f23-017) 区分旧代次新操作和已有回执复查 | 服务与客户端 | [H068](../reports/protocols.md#h068) | 迁移 13 | 部分验证 |
| [F23-018](../features/F23.md#f23-018) 普通操作和批次 ID 相互保留 | 服务与客户端 | — | 迁移 22 | 部分验证 |
| [F23-019](../features/F23.md#f23-019) 每目标持久操作容量和禁止按时间重用 ID | 服务与客户端 | — | — | 部分验证 |
| [F23-020](../features/F23.md#f23-020) 阻塞同一会话的未决写入 | 服务与客户端 | — | 迁移 22 | 部分验证 |
| [F23-021](../features/F23.md#f23-021) 计划工具设置与解除订阅互斥 | 服务与客户端 | — | — | 部分验证 |
| [F23-022](../features/F23.md#f23-022) 限制同一目标在途操作数 | 服务与客户端 | — | — | 仅静态核对 |
| [F23-023](../features/F23.md#f23-023) 登记至完成使用执行标识保护 | 服务与客户端 | — | 迁移 22 | 部分验证 |
| [F23-024](../features/F23.md#f23-024) 专用数据库写入队列与锁超时 | 服务与后台 | — | — | 部分验证 |
| [F23-025](../features/F23.md#f23-025) 取消写事务与关停排空 | 服务与后台 | — | — | 部分验证 |
| [F23-026](../features/F23.md#f23-026) 区分明确拒绝与投递后结果未知 | 服务与客户端 | — | — | 部分验证 |
| [F23-027](../features/F23.md#f23-027) 写入错误提供可核对的拒绝阶段 | 服务与客户端 | — | — | 部分验证 |
| [F23-028](../features/F23.md#f23-028) 按原操作 ID 精确获取状态 | 服务与客户端 | [H068](../reports/protocols.md#h068) | 迁移 6 | 部分验证 |
| [F23-029](../features/F23.md#f23-029) 未知操作的受限精确查询 | 服务与客户端 | [H068](../reports/protocols.md#h068) | — | 部分验证 |
| [F23-030](../features/F23.md#f23-030) 近期操作按会话或新建动作读取 | 服务与客户端 | [H067](../reports/protocols.md#h067) | 迁移 9 | 部分验证 |
| [F23-031](../features/F23.md#f23-031) 操作历史按目标、会话和状态筛选 | 服务与客户端 | [H066](../reports/protocols.md#h066) | — | 部分验证 |
| [F23-032](../features/F23.md#f23-032) 操作历史稳定续页和刷新 | 服务与客户端 | [H066](../reports/protocols.md#h066) | — | 部分验证 |
| [F23-035](../features/F23.md#f23-035) 人工核对未知结果并解除阻塞 | 服务与客户端 | [H068](../reports/protocols.md#h068)、[H069](../reports/protocols.md#h069) | — | 部分验证 |
| [F23-037](../features/F23.md#f23-037) 自动核对调度只读且有界 | 服务与客户端 | [H068](../reports/protocols.md#h068) | — | 部分验证 |
| [F23-038](../features/F23.md#f23-038) 恢复启动时处理未完成操作 | 服务与后台 | — | — | 部分验证 |
| [F23-039](../features/F23.md#f23-039) 提交后保留真实交互解决依据 | 服务与后台 | — | serverRequest/resolved　迁移 14 | 部分验证 |
| [F23-040](../features/F23.md#f23-040) 断线或等待确认超时转为未知 | 服务与后台 | — | — | 部分验证 |
| [F23-041](../features/F23.md#f23-041) 原生迟到确认可修正未知但保留人工核对 | 服务与后台 | — | — | 部分验证 |
| [F23-042](../features/F23.md#f23-042) 后台定期结算过期未决记录 | 服务与后台 | — | — | 部分验证 |
| [F23-043](../features/F23.md#f23-043) 写后存储故障阻止新的危险操作 | 服务与后台 | — | — | 部分验证 |
| [F23-044](../features/F23.md#f23-044) 按目标统计操作容量并按账号汇总未决类别 | 服务与后台 | [H029](../reports/protocols.md#h029) | — | 部分验证 |
| [F23-045](../features/F23.md#f23-045) 工作台控制面读取与会话接入状态 | 服务与客户端 | [H086](../reports/protocols.md#h086) | — | 部分验证 |
| [F23-049](../features/F23.md#f23-049) 后端目标、用户和全服务并发读取限额 | 服务与客户端 | — | — | 部分验证 |
| [F23-050](../features/F23.md#f23-050) 读取名额短暂排队与交接取消 | 服务与客户端 | — | — | 部分验证 |
| [F23-051](../features/F23.md#f23-051) 内存快照与原生读取分开限额 | 服务与客户端 | [H052](../reports/protocols.md#h052)、[H070](../reports/protocols.md#h070) | — | 部分验证 |
| [F23-052](../features/F23.md#f23-052) 短暂读取拥堵与普通请求限流分开重试 | 服务与客户端 | — | — | 部分验证 |
| [F23-053](../features/F23.md#f23-053) 相同目录和消息页并发合并 | 服务与客户端 | [H080](../reports/protocols.md#h080)、[H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F23-054](../features/F23.md#f23-054) 浏览器断开只取消当前读取 | 服务与客户端 | [H086](../reports/protocols.md#h086)、[H108](../reports/protocols.md#h108) | — | 部分验证 |
| [F23-055](../features/F23.md#f23-055) 故障请求标识和受限日志采样 | 服务与客户端 | — | — | 部分验证 |
| [F23-056](../features/F23.md#f23-056) 记录持久写入分段耗时 | 服务与后台 | — | — | 部分验证 |
| [F23-057](../features/F23.md#f23-057) 按异步任务隔离写操作的发送前检查 | 服务与后台 | — | — | 部分验证 |
| [F23-058](../features/F23.md#f23-058) 查回执时结算遗留状态 | 服务与后台 | [H054](../reports/protocols.md#h054)、[H066](../reports/protocols.md#h066)、[H067](../reports/protocols.md#h067)、[H068](../reports/protocols.md#h068) | — | 部分验证 |
| [F23-059](../features/F23.md#f23-059) 人工核对重复请求只记一次 | 服务与客户端 | [H069](../reports/protocols.md#h069) | — | 部分验证 |
| [F23-060](../features/F23.md#f23-060) 兼容旧请求的操作意图指纹 | 服务与客户端 | — | 迁移 8 | 部分验证 |
| [F23-061](../features/F23.md#f23-061) 读取故障按资源分类并隐藏原生错误 | 服务与客户端 | — | — | 部分验证 |

<a id="f24"></a>

### F24 运维与发布

[功能域目录](#areas) · [完整功能](../features/F24.md)

| 编号与能力 | 范围 | 操作归属 | 原生或迁移 | 验收证据 |
|---|---|---|---|---|
| [F24-004](../features/F24.md#f24-004) 授予版本管理入口 | 服务与客户端 | [H006](../reports/protocols.md#h006)、[H027](../reports/protocols.md#h027) | — | 部分验证 |
| [F24-005](../features/F24.md#f24-005) 读取服务更新状态 | 服务与客户端 | [H006](../reports/protocols.md#h006) | — | 部分验证 |
| [F24-006](../features/F24.md#f24-006) 更新提示红点 | 服务与客户端 | [H006](../reports/protocols.md#h006) | — | 部分验证 |
| [F24-007](../features/F24.md#f24-007) 配置版本检测周期 | 服务与客户端 | [H007](../reports/protocols.md#h007) | — | 部分验证 |
| [F24-008](../features/F24.md#f24-008) 切换发布通道 | 服务与客户端 | [H007](../reports/protocols.md#h007) | — | 部分验证 |
| [F24-009](../features/F24.md#f24-009) 自动升级显式同意 | 服务与客户端 | [H007](../reports/protocols.md#h007) | — | 部分验证 |
| [F24-010](../features/F24.md#f24-010) 并发升级策略冲突 | 服务与客户端 | [H007](../reports/protocols.md#h007) | — | 部分验证 |
| [F24-011](../features/F24.md#f24-011) 手动立即检查 | 服务与客户端 | [H007](../reports/protocols.md#h007) | — | 部分验证 |
| [F24-012](../features/F24.md#f24-012) 检查响应丢失后核对 | 服务与客户端 | [H006](../reports/protocols.md#h006)、[H007](../reports/protocols.md#h007) | — | 部分验证 |
| [F24-013](../features/F24.md#f24-013) 展示签名包可安装性 | 服务与客户端 | [H006](../reports/protocols.md#h006) | — | 部分验证 |
| [F24-014](../features/F24.md#f24-014) 绑定发布版本提交安装 | 服务与客户端 | [H007](../reports/protocols.md#h007) | — | 部分验证 |
| [F24-015](../features/F24.md#f24-015) 绑定本地提交安装 | 服务与客户端 | [H007](../reports/protocols.md#h007) | — | 部分验证 |
| [F24-016](../features/F24.md#f24-016) 升级投递幂等与互斥 | 服务与客户端 | [H007](../reports/protocols.md#h007) | — | 部分验证 |
| [F24-017](../features/F24.md#f24-017) 即时唤醒更新服务 | 服务与客户端 | [H007](../reports/protocols.md#h007) | — | 部分验证 |
| [F24-018](../features/F24.md#f24-018) 安装进度与收起 | 服务与客户端 | [H006](../reports/protocols.md#h006) | — | 部分验证 |
| [F24-019](../features/F24.md#f24-019) 安装中断后追踪回执 | 服务与客户端 | [H006](../reports/protocols.md#h006)、[H007](../reports/protocols.md#h007) | — | 部分验证 |
| [F24-020](../features/F24.md#f24-020) 动态变更状态轮询间隔 | 服务与客户端 | [H006](../reports/protocols.md#h006) | — | 部分验证 |
| [F24-021](../features/F24.md#f24-021) 区分服务重启与短暂网络提示 | 服务与客户端 | — | — | 部分验证 |
| [F24-022](../features/F24.md#f24-022) 重连时核对前端指纹 | 服务与客户端 | [P01](../reports/protocols.md#p01) | — | 部分验证 |
| [F24-024](../features/F24.md#f24-024) 公开存活探针 | 服务与后台 | [H036](../reports/protocols.md#h036) | — | 部分验证 |
| [F24-025](../features/F24.md#f24-025) 公开就绪探针 | 服务与后台 | [H037](../reports/protocols.md#h037) | — | 部分验证 |
| [F24-026](../features/F24.md#f24-026) 受限目标扫描与负载诊断 | 服务与后台 | [H029](../reports/protocols.md#h029) | — | 部分验证 |
| [F24-027](../features/F24.md#f24-027) 未决操作数量诊断 | 服务与后台 | [H029](../reports/protocols.md#h029) | — | 部分验证 |
| [F24-030](../features/F24.md#f24-030) 打印程序版本 | 服务与后台 | — | — | 仅静态核对 |
| [F24-031](../features/F24.md#f24-031) 离线诊断数据库和凭据 | 服务与后台 | — | — | 部分验证 |
| [F24-032](../features/F24.md#f24-032) 诊断证书和服务可达性 | 服务与后台 | [H036](../reports/protocols.md#h036)、[H037](../reports/protocols.md#h037) | — | 仅静态核对 |
| [F24-033](../features/F24.md#f24-033) 定时发布运行观测 | 服务与后台 | — | — | 部分验证 |
| [F24-034](../features/F24.md#f24-034) 监测工作台事件停滞 | 服务与后台 | — | — | 部分验证 |
| [F24-035](../features/F24.md#f24-035) 实例锁与服务一致性告警 | 服务与后台 | — | — | 部分验证 |
| [F24-036](../features/F24.md#f24-036) 核验运行快照与会话扫描告警 | 服务与后台 | — | — | 部分验证 |
| [F24-037](../features/F24.md#f24-037) 只读汇总失败的目标 | 服务与后台 | — | — | 部分验证 |
| [F24-038](../features/F24.md#f24-038) 汇总无人核对的未知写入 | 服务与后台 | — | — | 部分验证 |
| [F24-039](../features/F24.md#f24-039) 证书到期预警 | 服务与后台 | — | — | 部分验证 |
| [F24-040](../features/F24.md#f24-040) 备份新鲜度告警 | 服务与后台 | — | — | 部分验证 |
| [F24-041](../features/F24.md#f24-041) 机器可读健康报告 | 服务与后台 | — | — | 部分验证 |
| [F24-042](../features/F24.md#f24-042) 创建并验证私有在线快照 | 服务与后台 | — | — | 部分验证 |
| [F24-043](../features/F24.md#f24-043) 管理单独的备份恢复密钥 | 服务与后台 | — | — | 部分验证 |
| [F24-044](../features/F24.md#f24-044) 备份只预演 | 服务与后台 | — | — | 部分验证 |
| [F24-045](../features/F24.md#f24-045) 验证备份可恢复性 | 服务与后台 | — | — | 部分验证 |
| [F24-046](../features/F24.md#f24-046) 暂存独立恢复目录 | 服务与后台 | — | — | 部分验证 |
| [F24-047](../features/F24.md#f24-047) 恢复时撤销登录和一次性材料 | 服务与后台 | — | — | 部分验证 |
| [F24-048](../features/F24.md#f24-048) 恢复时隔离未知写入 | 服务与后台 | — | — | 部分验证 |
| [F24-049](../features/F24.md#f24-049) 在隔离副本升级结构 | 服务与后台 | — | — | 部分验证 |
| [F24-050](../features/F24.md#f24-050) 拒绝隐式接管旧数据库 | 服务与后台 | — | — | 部分验证 |
| [F24-051](../features/F24.md#f24-051) 查询恢复隔离状态 | 服务与后台 | — | — | 部分验证 |
| [F24-052](../features/F24.md#f24-052) 预览恢复授权差异 | 服务与后台 | — | — | 部分验证 |
| [F24-053](../features/F24.md#f24-053) 恢复时沿用账号撤销 | 服务与后台 | — | — | 部分验证 |
| [F24-054](../features/F24.md#f24-054) 恢复时沿用环境撤权 | 服务与后台 | — | — | 部分验证 |
| [F24-055](../features/F24.md#f24-055) 事务放行恢复副本 | 服务与后台 | — | — | 部分验证 |
| [F24-056](../features/F24.md#f24-056) 查看密钥版本状态 | 服务与后台 | — | — | 仅静态核对 |
| [F24-057](../features/F24.md#f24-057) 离线轮换 Web 会话密钥 | 服务与后台 | — | 迁移 16 | 部分验证 |
| [F24-058](../features/F24.md#f24-058) 查看单文件包构建凭据 | 服务与后台 | — | — | 部分验证 |
| [F24-059](../features/F24.md#f24-059) 导出内置静态资源 | 服务与后台 | — | — | 部分验证 |
| [F24-060](../features/F24.md#f24-060) 便携版定期查新 | 服务与后台 | — | — | 部分验证 |
| [F24-061](../features/F24.md#f24-061) 便携版版本发现与退避 | 服务与后台 | — | — | 部分验证 |
| [F24-062](../features/F24.md#f24-062) 登记托管升级管理员 | 服务与后台 | — | — | 部分验证 |
| [F24-063](../features/F24.md#f24-063) 授权特定本地发布者 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-064](../features/F24.md#f24-064) 匹配发布通道与版本次序 | 服务与后台 | — | — | 部分验证 |
| [F24-065](../features/F24.md#f24-065) 托管检查 Atom 并回退 API | 服务与后台 | — | — | 部分验证 |
| [F24-066](../features/F24.md#f24-066) 托管检查限流与失败退避 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-067](../features/F24.md#f24-067) 本地和远端同时发现候选 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-068](../features/F24.md#f24-068) 周期任务与手动检查分离 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-069](../features/F24.md#f24-069) 自动安装按最近一次尝试去重 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-070](../features/F24.md#f24-070) 手动安装前重验身份 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-071](../features/F24.md#f24-071) 识别中断的升级任务 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-072](../features/F24.md#f24-072) 有界获取签名发布文件 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-073](../features/F24.md#f24-073) 按实际下载量报告进度 | 服务与后台 | — | — | 部分验证 |
| [F24-074](../features/F24.md#f24-074) 制作受信任的增量发布包 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-075](../features/F24.md#f24-075) 校验发布签名与来源绑定 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-076](../features/F24.md#f24-076) 核对归档及可执行文件绑定 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-077](../features/F24.md#f24-077) 独立核验受管服务和资源 | 服务与后台 | [H037](../reports/protocols.md#h037)、[H045](../reports/protocols.md#h045)、[P01](../reports/protocols.md#p01) | — | 部分验证 |
| [F24-078](../features/F24.md#f24-078) 提取切换窗口日志摘要 | 服务与后台 | — | — | 部分验证 |
| [F24-079](../features/F24.md#f24-079) 安装固定发布入口 | 独立脚本、发布或配置 | — | — | 仅静态核对 |
| [F24-080](../features/F24.md#f24-080) 验证受信本地主线来源 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-081](../features/F24.md#f24-081) 发布互斥与未完成事务阻断 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-082](../features/F24.md#f24-082) 识别纯文档与运行代码变更 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-083](../features/F24.md#f24-083) 复用本地依赖并验收精确候选 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-084](../features/F24.md#f24-084) 只读核对服务在途状态 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-085](../features/F24.md#f24-085) 准备回退程序和切换记录 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-086](../features/F24.md#f24-086) 切换前验证独立备份 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-087](../features/F24.md#f24-087) 原子换包及成功后清理 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-088](../features/F24.md#f24-088) 故障回退与需人工恢复分流 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-089](../features/F24.md#f24-089) 旧源码部署一次性迁移 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-090](../features/F24.md#f24-090) 盘点构建与历史发布保留范围 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-091](../features/F24.md#f24-091) 开发环境证书初始化 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-092](../features/F24.md#f24-092) 本机只读检查共享后台额度 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-093](../features/F24.md#f24-093) 显式启动本机共享后台登录助手 | 独立脚本、发布或配置 | — | account/login/start、account/login/cancel、account/login/completed | 仅静态核对 |
| [F24-094](../features/F24.md#f24-094) 区分工作区构建与候选构建 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-095](../features/F24.md#f24-095) 复用经验证的 SQLite 构建源 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-096](../features/F24.md#f24-096) 核对源交付树 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-097](../features/F24.md#f24-097) 构建后端和 Web 单程序 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-098](../features/F24.md#f24-098) 静态资源预压缩与体积预算 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-099](../features/F24.md#f24-099) 保留上版不可变资源 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-100](../features/F24.md#f24-100) 候选第三方组件与许可清单 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-101](../features/F24.md#f24-101) 组装公开 Linux 归档 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-102](../features/F24.md#f24-102) 手动构建与标签发布分流 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-103](../features/F24.md#f24-103) 提交前后端与协议质量检查 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-104](../features/F24.md#f24-104) 生成并校验浏览器接口契约 | 服务与客户端 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F24-105](../features/F24.md#f24-105) 检查原生协议版本 | 独立脚本、发布或配置 | — | thread/compact/start、thread/fork | 部分验证 |
| [F24-106](../features/F24.md#f24-106) 主线只读 SSH 核验 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-107](../features/F24.md#f24-107) 跨浏览器回执与协同核验 | 独立脚本、发布或配置 | [H114](../reports/protocols.md#h114) | — | 部分验证 |
| [F24-108](../features/F24.md#f24-108) 事件投递独立探针 | 独立脚本、发布或配置 | [H029](../reports/protocols.md#h029)、[H037](../reports/protocols.md#h037) | — | 部分验证 |
| [F24-109](../features/F24.md#f24-109) 多用户慢目标和故障负载验证 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-110](../features/F24.md#f24-110) 长稳投递链和基线核验 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-111](../features/F24.md#f24-111) 平台打包探测 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-112](../features/F24.md#f24-112) 合成快照跨环境移交演练 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-113](../features/F24.md#f24-113) 历史 Windows 窗口配置 | 服务与后台 | — | — | 环境受限 |
| [F24-114](../features/F24.md#f24-114) 历史 Windows 本机启停 | 服务与后台 | — | — | 环境受限 |
| [F24-115](../features/F24.md#f24-115) 历史窗口清除首次密码显示 | 服务与后台 | — | — | 环境受限 |
| [F24-116](../features/F24.md#f24-116) 历史 Windows 安装和隔离探针 | 独立脚本、发布或配置 | — | — | 环境受限 |
| [F24-117](../features/F24.md#f24-117) 开启离线凭据库主密钥轮换 | 服务与后台 | — | 迁移 16 | 部分验证 |
| [F24-118](../features/F24.md#f24-118) 分批迁移三类 SSH 凭据 | 服务与后台 | — | 迁移 16 | 部分验证 |
| [F24-119](../features/F24.md#f24-119) 到期停止与明确续期 | 服务与后台 | — | — | 部分验证 |
| [F24-120](../features/F24.md#f24-120) 凭据全部持久化后切换主密钥 | 服务与后台 | — | — | 部分验证 |
| [F24-121](../features/F24.md#f24-121) 升级旧库时停用歧义 SSH 批准 | 服务与后台 | — | 迁移 4 | 部分验证 |
| [F24-122](../features/F24.md#f24-122) 升级浏览器归属时整体失效旧设备 | 服务与后台 | — | 迁移 24 | 部分验证 |
| [F24-123](../features/F24.md#f24-123) 恢复对账时合并最新授权撤销时间 | 服务与后台 | — | 迁移 18 | 部分验证 |
| [F24-124](../features/F24.md#f24-124) 按 Web 所有者限定绑定唯一索引 | 服务与后台 | — | 迁移 25 | 部分验证 |
| [F24-125](../features/F24.md#f24-125) 拒绝退役的源码部署命令 | 服务与后台 | — | — | 部分验证 |
| [F24-126](../features/F24.md#f24-126) 构建和候选命令诊断检查 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-127](../features/F24.md#f24-127) 停服诊断避免回显控制台内容 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-128](../features/F24.md#f24-128) 个人安装的用户级服务模板 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-129](../features/F24.md#f24-129) 托管安装的运行目录和停服策略 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-130](../features/F24.md#f24-130) 独立 FRP 客户端模板 | 独立脚本、发布或配置 | — | — | 仅静态核对 |
| [F24-131](../features/F24.md#f24-131) 开发脚本选择解释器并转发参数 | 服务与后台 | — | — | 仅静态核对 |
| [F24-132](../features/F24.md#f24-132) 托管更新器的定时唤醒 | 独立脚本、发布或配置 | — | — | 仅静态核对 |
| [F24-133](../features/F24.md#f24-133) 按版本标签签署清单并分流发布 | 独立脚本、发布或配置 | — | — | 仅静态核对 |
| [F24-139](../features/F24.md#f24-139) 辅助登录前检查账户状态 | 独立脚本、发布或配置 | — | — | 仅静态核对 |
| [F24-140](../features/F24.md#f24-140) 限定原生登录链接及完成回查 | 独立脚本、发布或配置 | — | — | 仅静态核对 |
| [F24-141](../features/F24.md#f24-141) 取消进行中的辅助登录 | 独立脚本、发布或配置 | — | — | 仅静态核对 |
| [F24-142](../features/F24.md#f24-142) 从维护工具和单文件进入离线升级准备 | 服务与后台 | — | — | 部分验证 |
| [F24-143](../features/F24.md#f24-143) 限定离线升级来源和新目录 | 服务与后台 | — | — | 部分验证 |
| [F24-144](../features/F24.md#f24-144) 持有停服实例锁并排除未放行来源 | 服务与后台 | — | — | 部分验证 |
| [F24-145](../features/F24.md#f24-145) 限定升级准备的数据库版本与完整性 | 服务与后台 | — | — | 部分验证 |
| [F24-146](../features/F24.md#f24-146) 离线升级前拦截尚在提交或待确认的操作 | 服务与后台 | — | — | 部分验证 |
| [F24-147](../features/F24.md#f24-147) 从停服实例生成已验证备份并迁移临时副本 | 服务与后台 | — | — | 部分验证 |
| [F24-148](../features/F24.md#f24-148) 另行复制个人库和已提交的 WAL 内容 | 服务与后台 | — | — | 部分验证 |
| [F24-149](../features/F24.md#f24-149) 个人库不可信或复制失败时停止升级 | 服务与后台 | — | — | 部分验证 |
| [F24-150](../features/F24.md#f24-150) 只允许授权零差异的升级副本通过预检 | 服务与后台 | — | — | 部分验证 |
| [F24-151](../features/F24.md#f24-151) 发布升级目录后维持隔离至明确放行 | 服务与后台 | — | — | 部分验证 |
| [F24-152](../features/F24.md#f24-152) 输出可核对的离线升级准备报告 | 服务与后台 | — | — | 部分验证 |
| [F24-153](../features/F24.md#f24-153) 按旧库版本选择候选包升级演练 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-154](../features/F24.md#f24-154) 为两个 0.0.5 标签固定候选前版 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-156](../features/F24.md#f24-156) 按当前环境解析 Python 审计范围 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-157](../features/F24.md#f24-157) 拒绝不完整或相互矛盾的依赖检查结果 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-158](../features/F24.md#f24-158) 限时接受唯一已登记的 Pillow 告警 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-159](../features/F24.md#f24-159) Linux 单文件打包排除未使用的图像计算模块 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-160](../features/F24.md#f24-160) 启动前复查 Linux 归档的图像模块与扩展 | 独立脚本、发布或配置 | — | — | 部分验证 |
| [F24-161](../features/F24.md#f24-161) 核验带构建标记的前版首页 | 独立脚本、发布或配置 | — | — | 部分验证 |
