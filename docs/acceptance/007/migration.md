# 007 · 联调 09 数据继承、升级和回退

[验收方案](../../progress/frontend-fe13-integration.md#migration) · [四组程序](matrix.json) · [复算结果](migration/summary.json) · [新增离线回执](migration/extra.json) · [问题记录](../../issues/README.md)

**007 部分验证，暂缓收录。** 从 Python 的 schema 25 停服副本导入 Rust 后，C、D 首次登录都未自动接入原目标。12 场均失败，保留 INT-016。显式重连后，两组共 24 场完成双端验证。整套回退到 Python 的 12 场中，11 场通过，1 场在答复后的页面检查失败。5 次独立复测通过，首轮仍按 35/48 记录。

本轮新增 12 组离线试验，C、D 各 6 组，全部达到各自预期。直接导入、准备升级和恢复备份的结果分列。**准备升级生成的主库备份不含个人库**，本次完整回退依赖迁移前另存的整套状态。不得只凭主库恢复成功判断计划、阅读与个人设置也已恢复。

## 版本矩阵

[007 固定提交](../../../integration/batches/007.json)取主线 `315a1e8b`、新版 Web `b302558d`、Rust `cae2643a` 和联调框架 `cae67a44`。以下均为本批 Linux x86_64 单文件。程序版本引自 [Python 源码](../../../backend/codex_rc/__init__.py#L3)和 [Rust 清单](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/Cargo.toml#L3)，表中的 21～25 指数据库 schema。001、006 只作[历史范围](../001/migration-audit.md)和[前次自动恢复](../006/restore-triggers.md)对照。

| 组合 | 程序与页面 | 程序摘要前缀 | 新状态 | 停服移交与回退 |
| --- | --- | --- | --- | --- |
| A | Python 0.0.5 · 原版 | `31c3f32dd639` | 初始化后启动 | 25 源和原版回退 |
| B | Python 0.0.5 · 新版 | `6768a140d91a` | 初始化后启动 | 25 新页面回退 |
| C | Rust 0.0.4 · 原版 | `4caaadbb7d3e` | 新目录首启 | 25 导入、重启及离线专项 |
| D | Rust 0.0.4 · 新版 | `453665404457` | 新目录首启 | 25 导入、重启及离线专项 |

- [四组独立新状态](preference-retention.md)各有两台设备和三次启动，首次设置修订均为 0，H015 共 80 次、H016 共 28 次。旧字段省略、冲突及重启后读回均符合预期。[初始化入口](../../../integration/models_probe.py#L40-L52)中 A/B 使用主线初始化函数建立个人目录，C/D 由各自程序首启。此项没有执行系统安装器。
- [本批工程实测](engineering.md)在四份工程回执中使用同版主线 Python。复算时按 [007 单测摘要](../../comparison/007/units/summary.json)核对四个工程文件和[内容相同的表](../../comparison/001/units/python.tsv)，只计一次。抽取的 24 条均通过。U0288、0630、0632 涵盖空目录、被中断的初始化和非交互首启。U0264、0265、0267、0684 覆盖旧库更新、设备失效和旧授权。U0506～0511、0764～0774 覆盖旧版、备份和恢复。这里没有将 Python 单测计入 Rust。
- [主线离线准备](../../../tests/test_offline_upgrade.py#L53-L144)中 21～23 无个人资料、24 含已提交 WAL 的副本均到 25 并保持隔离，25 拒绝再次准备。未决写入、个人库复制或对账失败不产生可用目标。C、D 的旧版本资料另据本批程序核对。

## 同批服务版本对照

[服务 C](service-C.json)与[服务 D](service-D.json)各选下列 15 项，均为唯一一次 `initial`，退出 0，未用复测或适配结果。[C 渠道](channels-C.json)和[D 渠道](channels-D.json)只核对程序、参考页面、运行号和服务文件摘要，不增加迁移样本。按[采集格式](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/rust_matrix.py#L335-L341)从公开 HTTP 表重建 30 份采集摘要，逐一吻合。每组只有 `python_import` 的 9 条混合观察和 `restore_triggers` 的 Python、Rust 各 11 条观察。其余 13 项依据固定脚本断言和退出状态判定，未计作 HTTP 覆盖。观察按接口、实现、类别和状态码去重，含预期拒绝，不能当作请求次数或功能通过数。

| 固定脚本与清单 | 007 C、D 均达到的预期 | 范围限制 |
| --- | --- | --- |
| [installed](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_installed.py#L171-L283) · F24-050 | 新目录创建初始账号，HTTPS 登录并重启。既有 Rust 状态的版本过旧、过新、标识不符或仍隔离时拒绝 | 只运行已构建单文件 |
| [online_backup](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_online_backup.py#L89-L188)、[backup_keys](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_backup_keys.py#L54-L171) · F24-042～045 | 有写事务时核对提交前后快照，交叉验证备份。锁占用、恢复材料缺失、错误或内容调换分别拒绝 | 合成写入，不代表真实负载 |
| [stage_restore](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_stage_restore.py#L79-L142)、[restore_cleanup](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_restore_cleanup.py#L61-L108) · F24-044～049 | 1、17 能暂存到 18，不能直接升级到 25。18～25 各版备份可在隔离副本升至 25，Python 25 需声明来源。另核 Rust 恢复后旧登录、订阅和一次性资料清除，操作号保留 | 旧备份只含主库，暂存成功不代表完整个人状态可恢复 |
| [python_import](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_python_import.py#L605-L737) · F24-047～055 | 显式导入 21～25 到 25，核对预览、放行和 HTTPS 重新认证。拒绝 20、26、21～24 携带新未决记录、被占用及授权矛盾等输入 | [H045、H068、H079](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_python_import.py#L436-L494)的 401、403、404 为预期拒绝。双端回退仍限 25 |
| [restore_reconciliation](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_restore_reconciliation.py#L97-L143)、[restore_race](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_restore_race.py#L212-L286)、[reconciliation](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_reconciliation.py#L63-L96) · F24-051～055、123 | 预览保持源不变，核对停用、离职、撤销绑定、移除授权和冲突时保持隔离，复核放行边界 | 另见本批三用户读回，未将变更后旧副本重新上线 |
| [legacy_auth](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_legacy_auth.py#L81-L226)、[transfer](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_transfer.py#L207-L240) · F24-112、121～124 | 3 的歧义批准停用，23、24 核对旧设备与用户索引。移交复核来源、目标、设备失效和撤权 | `sameHost=true`，仅同机 Linux |
| [prepare_upgrade](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_prepare_upgrade.py#L117-L219)、[upgrade_cli](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_upgrade_cli.py#L23-L49) · F24-142～152 | 21～24 新建隔离 25，包含已提交的个人库 WAL。20、25、持锁、未放行及待确认操作等在备份前拒绝。个人库异常不发布目标 | 会产生备份，原有文件与新增材料分别核对 |
| [upgrade_rehearsal](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_upgrade_rehearsal.py#L393-L398) · F24-153 | [候选单文件](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/rust_upgrade_rehearsal.py#L447-L478)对 25 不迁移，24 走准备升级，21～23 的纯主库夹具走备份暂存升级。跨版明确放行，源不变 | 备份使用 Python 参考实现，未实际更新部署 |
| [restore_triggers](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_restore_triggers.py#L89-L195) · F07-020、021 | 原生建库的登录、工作台、强制改密、失败及并发路径均完成 | 导入目标另测，INT-016 保持未过 |

## 离线入口及失败保护

| 输入与入口 | 007 C、D 的实测 | 边界 |
| --- | --- | --- |
| Python 21、22、23、24、25 普通 `--check`，F24-050 | 两个程序分别检查 5 份无 Rust 标记的停服副本，全部退出 1、标准输出为空，输入文件和元数据不变 | 仅非交互检查。返回首次设置需交互终端，不能证明按版本区分，也未试交互启动旧目录 |
| Python 24、25 显式 `import-python`，F24-047～051 | [原有成对试验](migration-offline.json)的同一输入能导入独立 25 目录，旧登录失效，保持隔离 | 21～24 的版本导入另有服务脚本，跨实现双端业务和整套回退只测 25 |
| 以 Python 25 为基准，缺主库、个人库损坏、主库版本改为 99、目标占用、父目录只读及导入中断 | [个人资料专项](personal.json)两程序各 5 项预期拒绝。各自中断后无正式目录，留下 2 个私有暂存目录，同名重试得到隔离目标 | 与准备升级的中断分开。未证明产品自动删除残留 |
| Python 24 缺失备份，F24-044～049 | [各 4 次拒绝](../../../integration/migration_review_probe.py#L56-L93)分别缺备份目录、数据库、清单或封装文件。实际调用 `stage-restore --upgrade` 均退出 1，无正式目标或其他目录变化。随后换成完整副本可向同一位置恢复 | 每份从 24 到 25，隔离。逐号核对 3 条操作，确认所属授权，旧登录清零。没有个人库 |
| Python 24 损坏个人库，F24-149 | [截断与完好对照](migration-offline.json)中，损坏时准备失败，只保留可校验的 24 备份。完好输入准备到隔离 25 并保留个人设置 | 对照输入独立，不以失败分支证明已升级 |
| Python 24 准备升级，目标父目录只读或刚创建暂存目录即中断，F24-147～152 | [两程序各两组](../../../integration/migration_review_probe.py#L95-L194)。只读时退出 1，中断时专用子进程返回 −9。两者均未发布目标。只读时无暂存目录，中断时各留 1 个私有目录。原有文件不变，均已生成独立主库备份 | [固定程序先备份再暂存](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/store/upgrade.rs#L249-L271)。仅停止该次临时子进程。未测掉电、磁盘耗尽、备份生成中断或发布后故障 |

新增试验各自新建合成状态。21 无个人库，22 起有个人库，23 起有合成凭据库。原始目录冻结，命令接收独立工作副本。`prepare-upgrade` 在工作副本中新增恢复材料和备份目录，逐一核对原有文件及另存的原始目录。只读和中断两种情况都实际使用第一次备份另建隔离 25 目录，检查操作号、三条状态、设备、授权和外键。再从原工作副本重新准备，第二份备份也通过校验，首份和残余目录未变。第二次得到的升级目录含已核对的个人外观记录。两次均未放行或启动。

## 业务矩阵

下表按每份独立状态列出源、导入后和整套回退启动前的值。不同夹具的计数不能相加当作一次迁移。

| 对象 | 实测与保留规则 | 未核范围 |
| --- | --- | --- |
| 用户、工作区、SSH 环境及授权，F24-047、051～055 | [浏览器链路](recovery-AC.json)及[新版页面](recovery-BD.json)各场用户、工作区、目标、绑定、授权、已存密码、连接尝试均为 1 → 1 → 1。旧登录 2 → 0 → 2。重新登录后核对同一用户、工作区、所有者角色和新设备 | 旧登录行数恢复不证明旧设备仍可登录。首次连接仍有 INT-016 |
| 最新授权 | [独立三用户回执](reconcile-state.json)首轮、复验各含 C/D。放行后及同状态重启后，正常用户可见目标由 2 减至 1，已撤销对象 404。停用、离职用户登录及读取均 401。待加入请求 3 → 1 | 整套回退使用授权未变化的备份。未演练回退期间有新撤权、角色或凭据版本变化的重新上线 |
| 个人设置与终端槽 | 浏览器组 H015/H016 修订 0 → 1，导入和回退各从 1 写至 2。[个人资料](inheritance/README.md)另验 2 用户 10 表 16 行，含聊天、阶段排序、菜单、阅读、收起、静音、终端槽、清理和计划，主库排序修订 6 | 未验证迁移后每项网页交互、真实终端或进程 |
| 归属与回执，F10-006、F23-017、028、F24-048 | 浏览器组操作 5 → 5 → 5，导入时 2 条未决转未知。[服务链路](inheritance/report.json)另验 3 → 3 → 3。H068 双端读取已确认恢复操作及另两条未知、未复核的归档操作。核对目标、会话、操作号，原生归档 0 次 | 未决由停服夹具生成，实际远端是否执行仍须单独核销。未复制远端历史正文 |
| 排序、阅读和已读，F21-018、026、110、111，F16-036、037 | H073/H074/H114、H102/H103。导入和回退均由排序修订 2 写至 3、阅读 1 写至 2，旧修订 409。复开时比较各自整份偏好和阅读偏移，未混用同号修订 | 未覆盖跨环境拖动和实际滚动定位 |
| 计划和目标，F18-012、016、025 | [H088/H105](../../../integration/inheritance_probe.py#L126-L180)未接入只读到上次计划和确认时间。接入后读到当次原生目标，接收三阶段计划，空报告未清空原值。两个只读重启阶段均无原生恢复或额外目标读取 | 目标由模拟原生服务提供，未演练该服务升级、编辑或持久化 |
| 通知，F22-006、010、011 | 服务组登录 3 → 0 → 3，设备订阅 1 → 0 → 1，推送公钥记录 1 → 1 → 1。回退后的新登录仍关闭通知 | 无实际推送或系统权限检查 |
| 损坏批次，F10-031、036，H054/H068 | [同程序备份对照](batch-integrity.md)中，恢复完好副本后四组均 200。内容与摘要不符时 A/B 返回 200，C/D 返回 404，保留 INT-042 | 仅验证同程序的独立停服副本。跨实现导入这一输入仍待测。错误处理契约待定 |

## 回退步骤与未过项

1. 由 A 在新状态完成初始化、改密、登记合成目标、保存设置和业务操作。停服，核对表计数及操作号，独立复制整套目录。源与备份在试验结束前均核对未变。
2. 仅向新目录导入。先查隔离状态，预览授权差异，再按试验明确放行，使用新设备重新认证。[双端服务链路](../../../integration/inheritance_probe.py#L362-L399)为 A → C → A 及 A → D → A，各历经源、导入、重启、整套回退、回退复开 5 个阶段，共 20 次业务登录。导入阶段显式 H075 一次。
3. 停 Rust 后从迁移前整套状态复制到另一新目录，配套 Python 程序启动前核对授权、操作及原登录行。重新认证，读写原计划、设置、排序和阅读并再次启动。保留两套后续写入的差异，Rust 新写入不倒灌。若授权已改变，须先核对最新权威记录，不能依赖这条未发生撤权的回退结果。
4. [浏览器试验](../../../integration/rollback_probe.py#L190-L287)每场只在指定一侧尝试双设备操作，两侧均复查设置、身份和权限。每格为 Chromium、Firefox、WebKit 的桌面与模拟触摸各一次。

| 路径 | 原版页面 | 新版页面 |
| --- | --- | --- |
| Python 整套回退后自动连接 | A 5/6 | B 6/6 |
| Rust 导入后自动连接 | C 0/6 | D 0/6 |
| Rust 导入后显式 H075 | C 6/6 | D 6/6 |
| 显式 H075 一次，停服重启后重新登录 | C 6/6 | D 6/6 |

- **INT-016 · P1**　F07-020、021，W06-174、177。导入自动组的合成 SSH 认证增量、待办重放及答复均为 0，等待止于第 133 行。[独立分段对照](restore-triggers.json)未发 H075，H020、追加 E00、重启后仅 E00 各观察 5 秒。Python 对照和 Rust 自建目标分别新增 1、0、1 次认证，导入目标均为 0。导入时有授权和已存密码，但恢复记录为 0。[固定 Rust 的候选判断](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/targets.rs#L331-L356)要求验证记录与恢复依据匹配。需确认可信承接规则或明确要求用户再次确认，保留手动断开、身份变化和撤权限制并按相同输入复验。重启组的认证计数从重启后起算，重启前显式重连另核过 1 次。
- **INT-051 · P2**　[WebKit 模拟触摸](reconnect.md)首轮 A 已认证 1 次、待办重放 1 次、答复 2 次，通过 13 条检查后在页面收尾 `FE3.account.scope` 失败。首报无法区分页面异常与被拦截请求。5 次同输入独立复测均通过 15 条，保留首报。
- 真实更新、正式发布通道、跨机或跨平台移交、真实 SSH、真实移动设备和长稳均未测。非交互拒绝、隔离目录准备、显式放行、服务运行、整套回退各自只按已验证条件判定。

## 复算与重放

仓库根目录运行下列只读检查。复算核验四组程序、首次失败、独立复测、阶段顺序、三时点计数、版本、输入摘要和离线结果，不启动产品。服务部分还核对 15 个入口、回归驱动、采集器和候选演练脚本摘要，以及两组采集摘要。重放单项可按[服务对照](../../../integration/README.md#服务对照)以 007 固定提交分别指定 `--pair C`、`--pair D` 和 `--suite`。单项复验使用新目录，不替换完整服务记录。

```bash
python3 -EsB integration/migration_review.py
python3 -EsB -m unittest discover -s integration -p test_migration_review.py
```

若需独立重放新增 12 组，使用[准备好的隔离虚拟环境](../../../integration/README.md)、已核验的 007 矩阵和仓库外全新私有目录。一次仅运行一个离线子进程，网络与 PID 隔离。输出使用新目录，首次失败留存。复测可在另一目录显式传 `--groups C` 及 `--cases interrupted` 等选择条件。只将去敏回执用于对照。

```bash
umask 077
python -EsB integration/migration_review_lab.py "$matrix" "$space/stage09-extra"
cmp docs/acceptance/007/migration/extra.json "$space/stage09-extra/report.json"
```

[原有个人库、权限、继承和离线试验](inheritance/README.md)按各自命令重放。分段连接用 `python -EsB integration/restore_triggers_lab.py 007 "$matrix" "$space/stage09-triggers"`。浏览器用[独立迁移与回退命令](../../../integration/README.md#独立迁移与回退)，固定 `pins=integration/batches/007.json`，使用 007 的矩阵校验报告。自动接入失败需保留退出码。[边界复测](reconnect.md)用各自的新目录，不能覆盖首次记录。
