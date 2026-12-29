# 001 · Rust 历史适用范围复核

依据[主线功能定义](../../product-inventory/README.md)、[当批对照表](features.tsv)、[版本清单](../../acceptance/001/versions.json)和[服务证据](../../acceptance/001/service-C.json)。保留后端分支记录的原值和来源提交。下列结论是本批联调判断，供后端校正台账。历史版本标为“不适用”不构成候选豁免。

## 逐项复核 18 项

| 编号 | 联调判断 | 产品依据、当批验证与剩余条件 |
| --- | --- | --- |
| [F01-002](../../product-inventory/features/F01.md#f01-002) | 有意差异 | 主线未指定路径时使用默认私有状态目录。Rust 的 `config.rs` 要求显式指定目录。空白环境运行 C 的配置检查，已验证缺路径时拒绝。仍需按阶段 10 的安装方式决定默认入口，不能自动指向旧库。 |
| [F02-016](../../product-inventory/features/F02.md#f02-016) | 适用，已测 | 后端早期只考虑随机初始化。当前 `store/admin.rs` 支持人工初始化。服务用例 `login` 在两端测到受信监听、外部来源及监听变化。它与新装时随机口令流程并存。 |
| [F05-062](../../product-inventory/features/F05.md#f05-062) | 适用，已测 | `targets/ownership.rs` 读取唯一历史 local_socket。离线清单两端各测五项，单一绝对标记和增加第二个无标记所有者保持原评估结果，第二个标记、相对路径和含父级路径均拒绝。每次核对数据库内容摘要与修改时间不变。 |
| [F24-089](../../product-inventory/features/F24.md#f24-089) | 有条件适用 | 只针对旧受管源码部署。导入数据库不能验证服务单元、健康切换和旧目录处置。本批没有这类部署，不能据此关闭该入口。 |
| [F24-095](../../product-inventory/features/F24.md#f24-095) | Python 构建专用 | 原版预置 SQLite 源的校验由原构建流程负责。Rust 使用 Cargo 锁定的 libsqlite3-sys，版本、程序来源另外核对。 |
| [F24-113](../../product-inventory/features/F24.md#f24-113) | 遗留窗口 | 主线已停止分发桌面窗口。窗口设置持久化不进入当前 CLI 候选。 |
| [F24-114](../../product-inventory/features/F24.md#f24-114) | 遗留窗口 | 控制窗管理本机进程的操作属于旧发行。服务自身启动、可用性及停服仍应测，见 INT-013。 |
| [F24-115](../../product-inventory/features/F24.md#f24-115) | 遗留窗口 | 清除窗口显示只适用于原图形界面。终端新建账号的单次输出单独测试。 |
| [F24-116](../../product-inventory/features/F24.md#f24-116) | 遗留窗口 | 旧安装器及其手工构建配方不在主线当前发行。Windows CLI 和远程 SSH 的实机要求继续保留。 |
| [F24-126](../../product-inventory/features/F24.md#f24-126) | 部分适用 | 原脚本封装属于原版工具。诊断清洁、退出码和失败不得误报成功同样适用于 Rust。`service_exit` 另测退出确认和异常输出，尚无完整候选命令覆盖。 |
| [F24-129](../../product-inventory/features/F24.md#f24-129) | 托管部署适用 | `examples/usr-local` 保留固定部署树、独立 HOME、3 秒重试、15 秒停服。个人用户示例 `examples/linux` 为不同入口，重试 5 秒。已核对模板和模拟日志，未接管真实服务。 |
| [F24-130](../../product-inventory/features/F24.md#f24-130) | 独立运维模板 | 独立隧道须另行授权并配置，不属于任一后端的自动工作。保留主线模板，不启动隧道。 |
| [F24-131](../../product-inventory/features/F24.md#f24-131) | Python 开发入口 | 从源码树选择解释器并转发参数是原版开发脚本的职责。主线继续维护，Rust 程序不选择 Python。 |
| [F24-156](../../product-inventory/features/F24.md#f24-156) | Python 审计专用 | Python 锁文件需按解释器环境解析。Rust 构建另查 Cargo 锁和实际依赖，不能用其中一方替代另一方。 |
| [F24-157](../../product-inventory/features/F24.md#f24-157) | 两侧均需证据 | 具体 JSON 格式属于 Python。两条流水线都须能拒绝缺项和矛盾结果。本批核验 Devtool 回执和不完整套件，正式发行的全部工具输出仍待查。 |
| [F24-158](../../product-inventory/features/F24.md#f24-158) | Python 审计专用 | 主线针对指定 Pillow 记录的截止条件不扩展到 Rust。以正式构建当时实际的检查结果为准。 |
| [F24-159](../../product-inventory/features/F24.md#f24-159) | Python 单文件专用 | PyInstaller 的图像模块排除参数只适用于原版 Linux 产物。Rust 应独立验证图片行为与实际依赖。 |
| [F24-160](../../product-inventory/features/F24.md#f24-160) | Python 单文件专用 | PYZ 与外层归档扫描只适用于 Python 包。Rust 单文件元数据和资源摘要另有 `package_info` 对照，不据此替代发行包验证。 |

## 后端仍标为部分实现的五项

以下沿用后端 `dc3b2d55` 的待核条件。Linux 中的模拟测试没有提供 Windows 运行结果。正式收录前需要在受支持的环境判定产品边界并提交证据。

| 编号 | 仍需验证的条件 |
| --- | --- |
| F01-010 | Windows 普通用户与权限提升后的运行结果，核对主线对系统账号和管理员的处理。 |
| F01-049 | 显式独立目录与历史默认目录、卷类型限制的差异。 |
| F01-050 | Windows 父目录、所有者、链接及 SQLite 旁文件的实机检查。 |
| F01-051 | 历史多目录实例身份与各监听地址的排他要求。 |
| F05-033 | 当前 Windows 账号作为已授权目标的范围及对应身份核对。 |

复查使用[隔离重放入口](../../../integration/README.md#离线适用性复查)。四组业务覆盖另计。
