# 001 · 联调 09 数据继承与回退核查

[验收条件](../../progress/frontend-fe13-integration.md#migration) · [正式功能清单](../../product-inventory/features/F24.md#f24-042) · [001 功能对照](../../comparison/001/features.tsv) · [版本矩阵](matrix.json) · [复现入口](../../../integration/README.md#独立迁移与回退)

**001 可证明指定合成数据的离线导入和整套备份回退，仍不能整体通过联调 09。** 默认策略下，导入后首次登录的 12 次双端试验均未自动连上原目标，[INT-016](../../issues/README.md) 保持开放。授权变化后的服务行为、失败保护和跨平台还有未验条件。本次只复核已有回执与固定脚本，没有新增运行次数。

## 四组和试验单位

同批 Linux x86_64 单文件。主线 `315a1e8b`，新版 Web `05ab68e4`，Rust `dc3b2d55`。[版本命令](maintenance.md)显示 Python 为 `0.0.5`，Rust 为 `0.0.4`。下文 21～25 等数字指主库 schema，不能用程序版本号推断数据库兼容性。

| 组 | 服务和页面 | 单文件摘要前缀 | 不发重连 | 一次 H075 | 一次 H075 再重启 |
| --- | --- | --- | ---: | ---: | ---: |
| A | Python、原版 Web | `31c3f32dd639` | 6/6 | 未测 | 未测 |
| B | Python、新版 Web | `d7f1b5e94443` | 6/6 | 未测 | 未测 |
| C | Rust、原版 Web | `86f6adb8d5d0` | 0/6 | 6/6 | 6/6 |
| D | Rust、新版 Web | `3cd7e1b7dbdf` | 0/6 | 6/6 | 6/6 |

[原版页面](recovery-AC.json)和[新版页面](recovery-BD.json)各有 24 个不同的组别、操作条件、浏览器与视口组合。每格含 Chromium、Firefox、WebKit 各自的桌面和模拟触摸。每次均由 A 新建独立状态，分别走 A → C → A 或 A → D → B。表内 A、B 统计整套回退后，C、D 统计导入放行后。每次只给其中一侧做双页面操作，两侧都检查身份、授权与设置。共 36/48 完成双端操作，成功轮次各有两次合成原生回应。

[首次登录诊断](migration.md)和[操作顺序](../../../integration/rollback_probe.py#L190)显示，失败轮次的 Web 登录和归属检查成功，目标仍离线，新增合成 SSH 认证、待办重放、原生回应均为 0。输入保留过往验证记录，无主动断开，扩展恢复记录为 0。F07-015 的手动重连和重启对照不能抵消 F07-020、W06-174 的差距。登录 H020 后打开工作台的组合试验没有单独判定 F07-021、W06-177 的 E00 重订阅。

## 可迁移范围和回退

[浏览器回退](../../../integration/rollback_probe.py#L255)、[停服资料](personal.json)和[服务读写](inheritance/report.json)使用三套独立输入。以下计数按每份状态给出，依次为源、Rust 导入、旧程序恢复启动前。旧程序只使用迁移前的副本，无法保留切换后在 Rust 新写入的内容。

| 对象及清单 | 已核对 | 证据边界 |
| --- | --- | --- |
| 身份、工作区、SSH 环境与授权，F24-047、051～055 | 浏览器组的用户、工作区、目标、绑定、授权、已保存密码及连接尝试各 1 → 1 → 1。新设备重认证后读回原用户、工作区、目标编号和所有者角色，个人设置修订 0 → 1，导入和回退后分别从 1 写到 2 | 整套回退采用授权未变化的单所有者状态。另有撤权专项，见下节 |
| 登录与通知，F22-006、010、011，F24-047 | 浏览器组登录行 2 → 0 → 2。服务组登录行 3 → 0 → 3，设备订阅 1 → 0 → 1，推送公钥 1 → 1 → 1。回退后重新登录的新设备仍关闭通知 | 旧登录行回到备份中的值，不保证旧设备可免登录。未实际投递或验证系统推送权限 |
| 历史会话和操作号，F10-006，F23-017、028，F24-048 | 浏览器组 5 → 5 → 5，导入时 2 条未决改为未知。服务组 3 → 3 → 3，1 条已确认恢复回执，另 2 条夹具未决归档在导入及 A 恢复启动后均显示未知且未复核。两端按号读回，原生归档 0 次 | 未从本地状态迁移远端历史正文，未确定网络中断时远端写入是否已执行 |
| 个人设置、终端槽和清理记录 | 停服组覆盖两用户的个人库 10 表 16 行，逐值核对外观、聊天控制、菜单、阶段顺序、阅读、终端槽、计划、收起、静音归属和清理记录。主库另核对排序修订 6 | 未逐项在迁移后的页面操作，未启动真实终端 |
| 置顶、排序、已读和阅读，F21-018、026、110、111，F16-036、037 | 服务组双设备读写。导入与回退均从原排序修订 2 写到 3、阅读修订 1 写到 2。旧修订返回 409，再启动复核各自内容和偏移 | 未复核跨环境拖动或页面实际滚动定位 |
| 计划与目标，F18-012、016、025 | 未接入时只读到上次计划和确认时间。H105 显式接入后更新三阶段清单，空报告提示错误且保留清单。H088 只在接入后读到当次合成原生目标 | 远端目标的持久化、编辑和真实服务升级均未验。单账号结果不能证明换账号后记录隔离 |

[两条服务链路](inheritance/README.md)均从 A 导入 C 或 D，手动重连一次，重启 Rust，再从停服备份恢复 A 并复开。合计 10 次启动、20 个业务登录。两条均无 B 服务阶段。首次先导因空报告号预期错误失败，修正后先导只有一条确认回执，两次与正式结果分开保留。

复核回退时，先停 A，将整套状态复制为独立备份。导入只写新目录，检查数据库完整性与外键、预览授权差异，显式放行后才运行 Rust。停 Rust 后从备份再建一份全新目录，核对原操作记录和计数，再用匹配的 Python 程序启动并重新认证。期间比对源和备份未变，服务组另核对回退期间已停 Rust 目录未变。两个实现从未共用可写库。

## 离线命令、失败保护和升级版本矩阵

[服务 C](service-C.json)与[服务 D](service-D.json)各取下列 15 个 `attempts` 键，核对批次、程序摘要和运行号。每组这 15 项均只有一次 `initial`，退出码 0。其中 13 项 HTTP 样本为 0，`python_import` 为 9，`restore_triggers` 为 22。脚本完成只证明已执行的断言，不能按样本数或整段 F 编号推算覆盖率。下面的脚本链接固定到实际执行的后端提交。

| 入口和正式清单 | 实测条件与结果 | 不可外推的范围 |
| --- | --- | --- |
| [installed](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_installed.py#L171-L283) · F24-050 | C、D 从新目录首启，核对初始用户、HTTPS、重启，既有 Rust 库改为旧版、未来版、错误标识或隔离时拒绝且状态不变。[四组独立实例](models.json)另各有三次新建和业务读取 | [A、B 用 Python 初始化函数预建状态](../../../integration/models_probe.py#L40)，模型空名问题仍保留。未由本项验证完整原版旧目录直接交给 Rust 常规启动的结果 |
| [online_backup](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_online_backup.py#L89-L188)、[backup_keys](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_backup_keys.py#L54-L171) · F24-042～045 | 保持两库写事务，分别检查提交前后的快照，跨实现校验备份。锁占用、缺少恢复材料、错误或被调换的内容均有拒绝检查 | 合成 SQLite 写入，未演练生产负载下的在线维护 |
| [stage_restore](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_stage_restore.py#L79-L142)、[restore_cleanup](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_restore_cleanup.py#L61-L108) · F24-044～049 | 版本 1、17 的备份可暂存到基线 18，拒绝直接升级到 25。18～25 各版备份可在副本升到 25，Python 25 需明确选择来源。预演不发布。另验 Rust 自身快照，清除旧登录、订阅和一次性材料，保留操作号 | 旧备份暂存、结构升级和完整服务导入各有条件。低版本暂存成功不能证明能上线 |
| [python_import](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_python_import.py#L605-L737) · F24-047～055 | `import-python` 支持 Python 21～25 到 25，21 无个人库，22 起带个人库，23 起带凭据库。预览、放行、HTTPS 重认证和回退材料均核验。20、26、21～24 带新未决记录、实例占用、路径冲突、授权不一致等拒绝 | 只有 25 → 25 有上述整套双端回退。早期 schema 为合成副本 |
| [restore_reconciliation](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_restore_reconciliation.py#L97-L143)、[restore_race](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_restore_race.py#L212-L278)、[reconciliation](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_reconciliation.py#L63-L96) · F24-051～055、123 | 预览不写入，核对禁用、离职、撤销绑定、移除授权和两种时间先后的撤销记录。冲突保持隔离，放行复核事务边界。另在 [导入后 HTTPS](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_python_import.py#L436-L460) 看到所有者仍有原目标，已撤销目标从列表消失，查状态返回 404 | 未在同一条恢复链中用已停用用户验证登录结果，亦未用撤权变化后的旧整套副本演练重新上线 |
| [legacy_auth](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_legacy_auth.py#L81-L226)、[transfer](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_transfer.py#L207-L240) · F24-112、121～124 | 版本 3 的歧义批准停用，23、24 的旧设备失效及所属用户索引与 Python 对照。合成快照移交核实来源、目标、原设备与新设备失效和目标撤权 | `sameHost=true`，两端均是同一 Linux 平台，未跨机器或操作系统 |
| [prepare_upgrade](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_prepare_upgrade.py#L117-L219)、[upgrade_cli](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_upgrade_cli.py#L23-L49) · F24-142～152 | `prepare-upgrade` 只对 21～24 另建版本 25 隔离目录，保留原主库及原登录，验证备份及已提交个人库 WAL。20、25、持锁、未放行、提交中或待确认均在备份前拒绝。个人库链接及授权差异不发布目标，既有备份可校验 | 该命令会在源的备份目录写入新备份。不能套用直接导入的整目录不变、未决转未知或中断结果 |
| [upgrade_rehearsal](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_upgrade_rehearsal.py#L393-L398) · F24-153 | 按[候选包演练分流](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/rust_upgrade_rehearsal.py#L453-L518)，25 同版本无迁移，24 走升级准备，21～23 走备份暂存升级。跨版核对隔离预览、显式放行及源未变 | 此处走单文件候选入口，默认初始备份来自 Python 参考实现，未执行托管换包 |
| [restore_triggers](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_restore_triggers.py#L89-L193) · F07-020、021 | 原生建库的服务有登录、工作台重订阅、改密等独立条件 | 没有替代从 Python 导入后首次接入的失败记录 |

[个人库专项](../../../integration/personal_probe.py#L47-L131)给 C、D 各 7 个输入。每组 1 次完整复制，5 次预期拒绝，1 次暂存时终止进程后重新导入。缺主库、个人库损坏、主库版本 99、目标占用或父目录只读时，[产品退出 1、无成功输出](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_python_import.py#L323-L351)，源及已有目标不变，测试驱动退出 0。两次中断均未出现最终目标，各遗留 2 个私有暂存目录。保留输入重试后得到隔离目标。未验证自动清理、掉电恢复或磁盘满时的原子性。

## 建议追加的小范围合成验证

以下为待验证条件，未加入通过数。每个条件只取一份全新合成副本分别给 C、D，独立保留首轮和复测，沿用现有时限。

1. **INT-016 的触发点。** 在同一来源的两份已放行副本分别观察仅 H020 和登录稳定后新增一次 E00 订阅。分段记录目标状态、合成认证增量和连接代次，不发 H075。沿用原服务建库的对照，区分登录未触发、重订阅未触发与页面等待。若约定需再次确认，须另验提示和确认后接入。
2. **[F24-053](../../product-inventory/features/F24.md#f24-053) 的服务结果。** 在新旧两个时间点使用正常、已停用和离职的合成用户。先核实源状态可用，按最新权威预览并放行后，正常用户应可登录且仅见原授权对象，另两位应保持停用，重启后复查。若整套回退期间授权有变化，应先核实对账流程，不能直接上线旧副本。
3. **[F24-050](../../product-inventory/features/F24.md#f24-050) 的普通入口。** 各取完整独立的 Python 24、25 停服目录，验证 Rust 常规检查不会自动接管、写入标记或升级。另建新目标显式导入作对照。
4. **[F24-149](../../product-inventory/features/F24.md#f24-149) 的准备失败。** 在版本 24 的独立副本上只损坏个人库，运行 `prepare-upgrade`。要求无成功报告、无已发布目标，原主库仍可核对。若已生成回退备份，单独校验可恢复性。

## 发行与平台边界

[原版独立构建](original-package.md)只演练了 Linux 临时目录中 Python 前版 `91a7096a` 与候选 `315a1e8b` 的升级、回退。[C](service.md)、[D](service-D.md) 的包来源校验均有首轮失败及限定条件下的复测。[版本管理 120 条交互](../../comparison/001/versions/README.md)与[额外 32 次模拟页面试验](../../comparison/001/versions/extra/limits.md)核对界面和受控任务。[001 A 与 005 B 的 9 次资源切换](../005/README.md)跨批，使用模拟事件，单列保留。

以上均不能据以确认正式通道下载、真实安装、托管服务换包与故障回退、跨平台状态移交、真实 SSH 与原生服务兼容性或长稳。未将这些范围判作产品故障，也未据此给新版组合放行。

## 后续补测

第 3、4 项中的普通检查和损坏个人库已完成[六对独立试验](migration-offline.md)。只验证了停服输入、预期拒绝、目标是否发布及恢复备份。显式导入仍隔离。实际业务启动时的处理、准备过程被中断和其余建议分别保留。

- [F24-053 服务结果与重启](reconcile-state.md)已补齐正常、停用和离职三类合成用户的基本对照。撤销一个目标后，正常用户仍能访问保留对象。停用和离职用户均不能再登录或读取列表。角色、凭据版本冲突和管理员交接尚无此项对照。
