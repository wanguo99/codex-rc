# 010 · 联调 09 逐项核对

[验收条件](../../progress/frontend-fe13-integration.md#migration) · [010 原始报告](migration.md) · [首轮和复验](migration/attempts.json) · [汇总](migration/summary.json) · [新增常规启动](migration/startup.json)

**保留收录阻塞。** 三批均复现 [INT-016](../../issues/README.md)。Python 已验证的目标经显式导入并放行后，Rust 首次登录时每批 12 场均未自动连接。010 中 C、D 各抽一场原样复验，仍未接入。显式重连和整套回退均有成功证据。两者都无法证明默认恢复正常。

本次只新增 010 的 8 次常规启动检查。其余取已完成的独立试验。010 原 14 组任务、3 组复验的摘要和计数保留。所有运行限 Linux x86_64、合成状态和隔离网络。

## 三批覆盖

A、B 为 Python 0.0.5，C、D 为 Rust 0.0.4。A、C 托管原版 Web，B、D 托管新版 Web。三批主线均为 `315a1e8b`。表内提交顺序为前端、后端、联调。三项 Rust 数据依次为导入后默认接入、显式 H075、显式重连一次后重启再登录。每列 12 场为两种页面各 3 个内核及 2 个视口，触摸由浏览器模拟。

| 批次及固定提交 | A/B 整套回退 | C/D 三种路径 | 双端首轮 | 另行记录 |
| --- | ---: | --- | ---: | --- |
| [001](../../../integration/batches/001.json)　`05ab68e4`、`dc3b2d55`、`a14b173f` | 12/12 | 0、12、12 | [36/48](../001/migration.md) | [独立触发](../001/restore-triggers.md)分开核对登录和工作台订阅。[早期两份先导](../001/inheritance/README.md)未并入正式业务结果 |
| [007](../../../integration/batches/007.json)　`b302558d`、`cae2643a`、`cae67a44` | 11/12 | 0、12、12 | [35/48](../007/migration/summary.json) | [INT-051](../007/reconnect.md) 的 A 组 WebKit 触摸已答复两次，收尾检查失败，另 5 次复验通过 |
| [010](../../../integration/batches/010.json)　`7b73c57c`、`cae2643a`、`8ec1d1c8` | 12/12 | 0、12、12 | [36/48](migration/summary.json) | C/D 的 Chromium 桌面默认路径各复验一次仍失败。三用户对账独立复验一次，C/D 均符合预期 |

以各批[001](../001/matrix.json)、[007](../007/matrix.json)、[010](matrix.json)的运行号和完整摘要为准。010 只使用本批 A `31c3f32dd639`、B `9108372b0c3b`、C `4caaadbb7d3e`、D `3f6352cd90c3`。007 和 010 的 A、C 程序分别同摘要，未借用旧运行结果。后续只重建 B/D 的前端增量不继承本表结论。

| 方案要求 | 早期证据 | 010 的补充和未验范围 |
| --- | --- | --- |
| ① 合成基线、不可变副本和业务归属 | [001 停服、双端及个人库](../001/migration-audit.md)、[007 服务继承](../007/inheritance/README.md)覆盖原件、显式导入和整套回退 | 下表逐对象列明保留、失效及重新认证。未承诺服务器接管远端历史、系统通知或原生目标的存储 |
| ② 空状态、旧版、移交、备份恢复和拒绝隐式接管 | [001 离线对照](../001/migration-offline.md)含 24、25 普通检查，[007](../007/migration.md)扩至 21～25，并加入四组新实例 | 除原版单文件检查，补 24、25 的常规启动。21～23 的普通入口仅有非交互 `--check`。没有在同一可写状态上切换实现 |
| ③ 失败保护、身份和未决回执 | [001 权限对账](../001/reconcile-state.md)、[007 缺项和中断](../007/migration/extra.json)分别检查停服副本和放行后的状态 | 010 已做错误版本、缺项、损坏、写入失败、中断、预览和放行后权限对照。未涵盖突然断电、磁盘耗尽或发布之后中断 |
| ④ 旧程序、整套状态和业务回退 | [001 双页面](../001/migration.md)、[007 双端复验](../007/reconnect.md)保留首轮差异 | 010 限授权未改变的整套回退。备份后发生新撤权、角色或凭据版本变更的回退再上线没有实测。Rust 期间的新增写入不倒灌 |

## 支持矩阵与拒绝条件

数字均为主库 schema。下表按入口区分，单次成功只对相应输入有效。版本 1 和 17 为两个离散样本。

| 入口 | 已完成的正向验证 | 预期拒绝或限制 |
| --- | --- | --- |
| 新装、空库与重启 | [四组新状态](preference-retention.json)各 2 台设备、10 步，H015 共 80 次，H016 共 28 次，修订 0 到 3。A/B 用主线初始化函数，C/D 自行首启。[installed](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_installed.py#L171-L283)核对初始用户、HTTPS 和重启 | 已部署 Rust 目录的错误版本、损坏和未放行情况分别拒绝。未执行系统安装器 |
| 日常使用 [F24-050](../../product-inventory/features/F24.md#f24-050) | 同类 24、25 的[独立显式导入对照](migration-offline.json)均创建隔离的 25 副本 | [普通检查](migration/extra.json)和[常规启动](migration/startup.json)均属拒绝验证，见下节 |
| [import-python](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_python_import.py#L605-L737) | 21～25 逐版导入新 25，验隔离、预览、显式放行和 HTTPS 重新登录。21 无个人库，22 起带个人库，23 起带凭据库 | 20、26、21～24 携带新未决状态、实例占用、重复目标及授权冲突均有阻止检查。只有 25 实测整套双端回退 |
| [在线备份](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_online_backup.py#L89-L188)与[暂存恢复](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_stage_restore.py#L79-L142) | 写事务提交前后均核快照。Python 1、17 仅暂存至 18，18～25 各版可在隔离副本升级到 25。Rust 自身备份另验个人库及阅读修订 17 | 1、17 不能直接升至 25，Python 25 备份须显式声明来源。材料缺失、错误和内容不符会被拒绝。预演不产生目标 |
| [prepare-upgrade](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_prepare_upgrade.py#L117-L219) | 21～24 单独准备到 25，核对已验证备份及 24 个人库已提交的 WAL，目标仍隔离 | 20、25、持锁、未放行、提交中或待确认操作均在备份前被拒。个人库有问题时可保留已生成的主库备份，不能发布目标 |
| [候选升级演练](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/rust_upgrade_rehearsal.py#L453-L518)及移交 | 21～23 的纯主库走备份暂存升级，24 走准备升级，25 同版不迁移。跨版核对隔离、放行及原有文件未变 | 备份由 Python 参照提供。移交限同机，未做正式换包、真实部署、跨机或跨操作系统交接 |

同一版本的入口可给出不同结果。例如 25 可显式导入，升级准备因版本已是 25 而拒绝，同版候选演练直接跳过迁移。[001 独立包](../001/original-package.md)和[010 原版候选](original-review.md)另验 Python `91a7096a` 到 `315a1e8b` 的隔离升级回退。[007](../007/original-review.md)复核 001 原件，没有新增独立打包。以上均不代表线上升级或托管切换。

### 010 常规启动补测

两份候选分别以 [Python 24 和 25 的合成副本](../../../integration/migration_startup_probe.py#L48-L95)直接启动，未传 `--check`，未输入终端内容。每份都含经完整性及外键检查的主库、个人库和合成配套材料。各次均使用新建的独立网络、进程空间和临时目录。

| 标准输入及输出 | C | D | 判定范围 |
| --- | ---: | ---: | --- |
| 输入关闭、输出走管道 | 2/2 拒绝 | 2/2 拒绝 | 首次设置要求交互终端，尚未到检查标记以外内容的步骤 |
| 输入输出同接自建伪终端 | 2/2 拒绝 | 2/2 拒绝 | [首次设置](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/store.rs#L464-L509)经[目录核验](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/store/bootstrap.rs#L93-L117)明确拒绝未标记且已有内容的目录 |

8 次程序退出码均为 1，标准输出 0 字节，未创建 Rust 标记。[探针](../../../integration/migration_startup.py)退出 0 表示正确识别了拒绝。每次前后核对原件和工作副本的文件内容、属主、权限、大小、修改及状态变更时间，均无变化。只对无 Rust 标记的这两种 Python 输入得出未隐式接管的结论。

## 数据前后计数及权限

以下为 010 每份独立输入。三项箭头按迁移前、导入后、旧程序配套整套备份回退启动前列出。浏览器与服务夹具使用不同合成库，计数分开。

| 对象 | 应保留、应失效及实测 | 范围和条件 |
| --- | --- | --- |
| 用户、工作区、SSH 环境、授权 | [浏览器记录](migration/attempts.json)的用户、工作区、目标、绑定、授权、保存密码、尝试记录各 1 → 1 → 1，扩展恢复行 0 → 0 → 0。登录 2 → 0 → 2 | 新设备重新认证后核对同一所有者及工作区。回到原登录行数不代表旧设备可继续登录 |
| 恢复期间权限变化 | [三用户对账](migration/authority.json)正常用户可见目标 2 → 1，待加入请求 3 → 1。停用、离职、目标停用、撤销绑定、移除授权各 1 项 | 已撤目标 404，停用和离职用户登录及读取均 401，正常用户仍能读取保留对象。放行后和重启后各查一次 |
| 会话归属与操作号 | 浏览器组 5 → 5 → 5。25 中提交中、待确认各 1 条转为未知，原未知、确认和拒绝各 1 条。[服务组](migration/inheritance.json)操作 3 → 3 → 3，含两条未知且未复核的操作 | 双端复查目标、会话和操作归属，未重发原生归档。未知状态须单独核销，不能视为已完成 |
| 个人设置、终端槽、计划偏好 | [停服资料](personal.json)2 名用户、10 张表、16 行，逐值对照原版回退。主库排序修订 6。浏览器外观修订 0 → 1，导入与回退均从 1 更新到 2 | 存储核对不代表网页每项都已执行，未启动真实终端 |
| 置顶、排序、已读、阅读定位 | [服务五阶段](migration/inheritance.json)的排序修订 2、3、3、3、3，阅读修订 1、2、2、2、2。旧修订写入 409，重启核对整份值及偏移 | 回退从原副本独立写入，修订相同不代表两边新值一致 |
| 通知 | 服务组登录 3 → 0 → 3，设备订阅 1 → 0 → 1，推送公钥记录 1 → 1 → 1 | 导入后旧设备失效，新登录通知仍关闭。未评估设备实际投递和系统权限 |
| 工作计划与原生目标 | 已存计划 1 → 1 → 1。核对三阶段清单和上次确认时间，空报告保留。五阶段原生目标读取为 1、1、0、1、0 | 目标来自合成原生服务，仅在接入后读取。未证明远端历史正文、原生目标或编辑结果由本地迁移 |

### 故障与中断

- [七项个人资料检查](../../../integration/personal_probe.py#L103-L130)每组各 1 项成功、5 项拒绝、1 项中断。拒绝输入分别为主库缺失、个人库损坏、主库版本 99、目标已占用和父目录只读。导入中断各留 2 个私有暂存目录，未发布目标，另行重试获得隔离副本。首轮的 `missing`、`future` 均针对主库，原始记录不变。
- [24 升级准备](migration/extra.json)对目标父目录只读、创建暂存目录后中断分别退出 1、−9，未发布目标，各留 0、1 个私有暂存目录。原始冻结副本未变，工作副本原有文件未变，另有新增备份。两种情况下第一次主库备份均可恢复为隔离 25，核实 3 条回执，**不含个人库**。重新准备时个人资料仍可读，第二份备份另验。未验证自动清理残留。
- 同版备份分别去掉备份目录、数据库、清单或封装文件，C、D 各 4 次拒绝，均未发布目标。使用独立的完好副本再恢复后，核对授权和回执。不能把拒绝计作一次恢复成功。
- [INT-042](batch-integrity.json)仍待统一约定。H054 正常及恢复完好备份时四组均 200，整批或成员缺失均 404，内容与摘要不符时 A/B 200、C/D 404，同次 H068 仍为 200。四组各 5 次均为同程序对照，未把损坏批次从 Python 交给 Rust。

## 回退顺序及阻塞解除条件

1. A 建立临时状态并写入业务数据。停服后核对计数、操作号和授权，保留原程序与迁移前**整套状态**的独立副本，含主库、个人库和配套材料。不能只保留准备升级产生的主库备份。
2. 导入只写新目录。检查完整性和外键，预览相对最新授权的差异。有未决冲突时保持隔离，完成对账后才显式放行。重新登录并核实原作用域及失效项。
3. 停止新实例。若期间发生撤权或身份变化，先核对最新权威记录，旧副本不可直接上线。本次仅在授权未变时，从整套停服副本另建回退目录，核对原有记录，以配套 Python 程序重新启动。两种实现从未共享可写库。
4. [浏览器](../../../integration/rollback_probe.py#L255-L292)分别走 A → C → A 和 A → D → B，每场在指定一侧做双端操作，两侧均检查设置与归属。[独立服务链路](../../../integration/inheritance_probe.py#L362-L399)走 A → C → A 和 A → D → A，各含源、导入、重启、回退、回退后复开 5 阶段，每阶段 2 台设备。两条链共 20 次业务登录。

**INT-016 仍为 P1。** [分段触发](restore-triggers.json)不发 H075，分别核对 H020、再加一次 E00、重启后仅 E00。Python 对照和 Rust 自建目标的新增认证数均为 1、0、1，导入组每段至少等 5 秒，均为 0、0、0。需明确如何继承已验证依据，或在要求本人再次确认时给出明确提示和操作入口。仍需核验手动断开、身份和授权边界，再在同一候选重放导入后的登录、订阅与双端检查。未做真实用户、共享服务、真实设备、正式更新或长稳验证。

## 服务入口与复算

[010 服务结果](services.md)中的迁移相关脚本单独核对，不从其他脚本或适配结果推算。C、D 各有 15 个入口，均只有一次 `initial` 且退出 0。按[采集规则](../../../integration/migration_review.py#L375-L512)将两个公开服务表的 30 份采集记录按条目逆向还原，分别与摘要核对。每组 `python_import` 有 9 条混合 HTTP 观察，`restore_triggers` 有 Python 和 Rust 各 11 条。其余 13 项依据固定脚本和退出码核对。HTTP 观察按接口、实现、类别、状态码去重，包含预期的 401、403、404。不能从条目数推算请求次数或业务成功数。

| 对照范围 | 同批脚本 | 如何解释 |
| --- | --- | --- |
| 首启、自建目标恢复 | `installed`、`restore_triggers` | 自建目标恢复正常，不能替代导入后首次连接 |
| 快照、恢复、过期状态 | `online_backup`、`backup_keys`、`stage_restore`、`restore_cleanup` | [F24-042～049](../../product-inventory/features/F24.md#f24-042)。预演、暂存、隔离和放行分别计算 |
| 导入与授权 | `python_import`、`restore_reconciliation`、`restore_race`、`reconciliation` | [F24-051～055](../../product-inventory/features/F24.md#f24-051)。预览不变更，冲突继续隔离。另有三用户业务读回 |
| 旧授权和移交 | `legacy_auth`、`transfer` | [F24-121～124](../../product-inventory/features/F24.md#f24-121)。旧审批、旧设备和绑定索引按各版规则核对，不代表跨平台 |
| 离线升级与演练 | `prepare_upgrade`、`upgrade_cli`、`upgrade_rehearsal` | [F24-142～153](../../product-inventory/features/F24.md#f24-142)。准备命令与候选包按版本分流各有条件 |

[001 C](../001/service-C.json)、[001 D](../001/service-D.json)和[007 C](../007/service-C.json)、[007 D](../007/service-D.json)分别重建上述 15 个入口的首轮采集摘要。001 使用原采集器登记的 `96bfb982`，其[接口表和主线相同](../../../integration/service_results.py#L15-L47)。007、010 使用 `315a1e8b`。各批按自身清单、程序和运行号核对。

010 已用 `--services` 核对[服务 C](service-C.json)与[通道 C](channels-C.json)、[服务 D](service-D.json)与[通道 D](channels-D.json)。两组的运行号、程序和页面摘要、Python 和 Rust 来源、服务文件摘要均与本批对应记录相符。每组 15 项首轮成功、15 份采集摘要重建一致。该结果不改变 14 组迁移任务中的首败与独立复验。

在联调仓库根目录使用已核验的普通用户虚拟环境。以下仅核对公开记录和本地固定对象，不启动业务。

```bash
python -EsB -W error integration/migration_review.py
python -EsB -W error integration/candidate_migration_results.py --services
python -EsB -W error integration/migration_startup.py
python -EsB -W error -m unittest discover -s integration -p 'test_migration_review.py'
python -EsB -W error -m unittest discover -s integration -p 'test_candidate_migration*.py'
python -EsB -W error -m unittest discover -s integration -p 'test_migration_startup.py'
```

只需重放新增的 8 次常规启动时，按[隔离要求](../../../integration/README.md)指定已经核验的 010 矩阵 `matrix`，以及仓库外普通用户所有、权限 0700 的私有空目录 `space`。单次串行，保留每个子进程的首次结果。只允许自建合成状态，不能提供任何原有实例或用户目录。

```bash
umask 077
python -EsB -W error integration/migration_startup.py --run "$matrix" --root "$space/first"
python -EsB -W error integration/migration_startup.py --root "$space/first"
```

第二条命令核对逐次退出、输入顺序、去敏输出及公开记录。首次失败需另存，不能在原目录覆盖。原 14 组及服务重放见[迁移方法](migration.md)和[服务方法](service-methods.md)。
