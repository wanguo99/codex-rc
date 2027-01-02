# 017 · 联调 09 数据继承、升级和回退

2026-12-31，**部分通过，保留 INT-016 收录阻塞和 INT-042 读数差异。** 复用[017 固定清单](../../../integration/batches/017.json)和[四组程序](matrix.json)，对四组重新建立 Linux x86_64 合成实例，未使用旧库或旧运行结果。以下计数来自这次[首轮与复验](migration/attempts.json)、[汇总](migration/summary.json)和[服务入口](migration/services.jsonl)。[010 历史结果](../010/migration.md)分开保留。

## 程序、版本和失败保护

A、B 分别运行原版页面和新版页面的 Python 单文件程序，C、D 分别运行对应页面的 Rust 单文件程序。建源和回退的 Python 来自主线 `e1f4650e`，新版页面来自 `622b3061`，Rust 来自 `7802d126`。四个程序摘要前缀依次为 `3ef1ce95`、`ab81e93c`、`7a861d1e`、`16fe40be`，批号 `885c89fee5e7455da4dad41d611eb751`。所有可写目录相互隔离，原库、整套备份及每个验收工作副本分开保存。

| 入口 | 实测通过的范围 | 拒绝及边界 |
| --- | --- | --- |
| [空状态与重启](migration/preference-retention.json) | 四组各两设备 10 步，设置修订从 0 到 3，每组 3 次成功、2 次冲突和 2 次非法值，重启读回一致 | A、B 由主线初始化，C、D 使用隔离首启。未做系统级安装 |
| [普通检查](migration/migration-offline.json)、[旧库补充](migration/extra.json)及[常规启动](migration/startup.json) | C、D 均用未标记的 21～25 做 `--check`，24、25 再分管道及交互终端直接启动。源与副本都未改变 | 检查和启动拒绝均退出 1。非交互因缺少终端退出，交互路径明确拒绝未标记目录。没有自动打开 Python 库 |
| [显式导入](https://github.com/wanguo99/codex-rc/blob/7802d126bc4c418950787b0ab89d5c56583c3d36/scripts/test_rust_python_import.py) | C、D 分别导入 Python 主库 21～25 到新目录 25，核验隔离、回退材料、预览、显式放行和 HTTPS 登录。22 起带个人库，23 起带凭据库 | 20、26、21～24 的不适用未决状态、重复目标、库被占用、授权冲突、材料失效均拒绝。旧登录不能直接接管 |
| [备份与暂存恢复](https://github.com/wanguo99/codex-rc/blob/7802d126bc4c418950787b0ab89d5c56583c3d36/scripts/test_rust_stage_restore.py) | 1、17 两个样本仅暂存至 18，18～25 按支持路径暂存至 25。另验在线事务、备份密钥及恢复后权限 | 1、17 不可直接升到 25。24 分别缺目录、主库、清单、封装材料均拒绝，未发布目标 |
| [准备升级](https://github.com/wanguo99/codex-rc/blob/7802d126bc4c418950787b0ab89d5c56583c3d36/scripts/test_rust_prepare_upgrade.py)与[候选演练](https://github.com/wanguo99/codex-rc/blob/7802d126bc4c418950787b0ab89d5c56583c3d36/scripts/rust_upgrade_rehearsal.py) | 21～24 准备至 25。演练中 21～23 走主库备份暂存，24 走准备升级，25 同版无需升级 | 20、25、未放行、持锁、提交中或待确认拒绝准备。个人库损坏、父目录只读、中断均未发布可用目标 |

中断仅针对夹具子进程。24 准备升级时只读退出 1、中断退出 −9，分别留下 0、1 个私有暂存目录。两组原件校验未变。**这一步生成的主库备份不含个人库**，单独恢复得到隔离 25 目录和 3 条回执，须从完整来源重新准备才带回个人记录。[个人库专项](migration/personal.json)另测缺主库、个人库损坏、主库 99、目标占用、只读及中断。中断各留两个私有暂存项，新目标导入后仍处隔离。未覆盖断电、磁盘耗尽和真实跨机切换。

## 对象归属和回退

| 对象 | 导入与回退实测 |
| --- | --- |
| 用户、工作区、SSH 绑定与授权 | 浏览器源、导入和回退各 1 名用户、1 个工作区、1 项绑定、1 个目标及 1 项授权。旧 Web 登录 2→0→2。末列是独立备份的原有行。业务检查均重新登录 |
| 最新授权 | [三用户对账](migration/authority.json)首轮及独立复验各核对停用用户、离开、停用目标、绑定撤销、授权移除各一次。预览和应用一致，无残余变更。放行和重启后有效用户仅保留一项授权，失效对象 404，停用、离开均为 401 |
| 个人设置、排序、阅读 | 两名用户的个人库 10 表 16 行保留，旧登录 2→0。[双端业务链路](migration/inheritance.json)每条五阶段、每阶段两台设备，排序修订 2→3→3→3→3，阅读 1→2→2→2→2。回退后从旧副本独立更新 |
| 会话、通知、计划、目标 | 每条服务链路原有 1 条计划及阅读记录，设备推送订阅 1→0→1，推送公钥 1→1→1。核对三步计划、上次确认与空报告。目标由合成原生服务提供，五阶段读取 1、1、0、1、0。未测真实推送和原生服务存储升级 |
| 操作与批次 | 浏览器链路操作 5→5→5，提交中、待确认两条转为未知，保留原有确认、拒绝和未知，不重放。服务链路操作 3→3→3。[INT-042](migration/batch-integrity.json) 四组完好或恢复后 H054 均 200，整批或成员缺失均 404。内容与摘要不符 A/B 200、C/D 404，H068 均 200，判据仍待确认 |

1. 用 A 建立状态，停服后检查归属、操作与完整性，将整个目录另存，所有失败试验使用独立副本。
2. 仅向新目录离线导入。先核对隔离状态和最近授权，预览并明确放行，重新登录，分开记录自动接入与显式 H075。
3. 停下该隔离实例，用迁移前整套副本的另一份拷贝和配套 Python 程序回退，复核身份、授权和未决记录后再进行双设备读写。A→C→A 和 A→D→A 各覆盖源、导入、重启、回退及再次启动。Rust 期间新增写入不会自动带回。
4. 本次整套回退限备份后授权未变的样本。撤权对账独立验证。旧备份若与最新权限或凭据不符，仍须重新核对，不能用旧快照恢复已撤权对象。


## INT-016 首次恢复

Chromium、Firefox、WebKit 分别走桌面和触屏，首轮 36/48。对比首次登录、第二个触发点及重启触发，区分导入状态、认证成功后的状态和原版回退。没有用后两者覆盖首次失败。

| 路径 | 首轮 | 观察 |
| --- | --- | --- |
| 导入后首次登录自动接入 C、D | 各 0/6 | 两组均无 SSH 认证、无待处理重放、无应答，待处理红点检查前止步。分别重新建源、导入，Chromium 桌面仍失败 |
| 对应备份回退 A、B | 各 6/6 | 两组各 6 次认证、12 次应答 |
| 导入后明确重连 C、D | 各 6/6 | 两组各 6 次认证、12 次应答 |
| 重新验证后重启 C、D | 各 6/6 | 两组各 6 次认证、12 次应答。通知可再次投递，按已完成操作及应答检查重复提交 |

[触发拆分](migration/restore-triggers.json)各测一次登录 H020、同进程附加 E00、重启后仅 E00。Python 源与 Rust 本地已验证目标各组 SSH 次数均 1、0、1。导入旧目标两组均 0、0、0，持久尝试计数停在 1。原预期未通过。与[阶段 08 有完整证明的对照](backend.jsonl)分开记录。

由所有者裁决缺少完整验证依据的旧连接是否必须重新确认。若要求重认，需明确用户提示及一次成功验证后的恢复条件。若要求首登自动接入，后端应先证明旧数据能核验同一所有者、授权、绑定、主机身份、账号和凭据版本，再按原用例复验。继续禁止手动断开、撤权、凭据或身份已变的连接自动恢复。INT-042 由主线与 Rust 后端统一损坏批次的读取契约后重验。当前[问题表](../../issues/review.tsv)不变。

## 重放与证据边界

以联调 `d5055e4b` 为基底，使用[准备说明](../../../integration/README.md)中的锁定环境和独立私有目录。两个夹具补丁分别在空白副本使用，均不进入程序。先检查补丁再应用。独立重放保留新日志，勿覆盖已发布文件。收集器核对的是本次结果形态，原用例退出 1 仍是失败。

- [数据与浏览器补丁](../../../integration/batches/017-migration.patch)固定 017 的清单、程序、目录及前端夹具摘要。先运行 `python -EsB integration/candidate_migration_lab.py inspect 017`。随后用 `python -EsB integration/candidate_migration_lab.py run 017 "$matrix" "$private/$task" "$task"` 逐项执行下表，保留各次退出码。
- [服务补丁](../../../integration/batches/017-service.patch)核对本次 Rust 且限制主线输入。C、D 各 15 个入口最初全部在旧主线清单校验处退出 1，未执行产品断言。固定主线 F24 和 API 摘要并核对原 114 条方法、路径和成功状态后，重放各 15/15 通过，每组采得 31 个 HTTP 观察。只适配隔离副本的输入校验，未改 15 项验收脚本或升级演练。两次驱动、退出码和日志摘要见[逐项服务记录](migration/services.jsonl)。使用 `integration/service_lab.py` 的 `--pair` 指定 C 或 D，按 `integration/migration_review.py` 的 `SERVICE_CASES` 逐个追加 `--suite`，每组使用新目录。

| 任务 | 复验 |
| --- | --- |
| `settings integrity offline extra personal authority inheritance triggers` | 另开 `authority-repeat`，任务仍为 `authority`，追加 `--recheck "$private/authority"` |
| `AC-auto BD-auto AC-manual BD-manual AC-restart BD-restart` | 另开 `AC-auto-repeat`、`BD-auto-repeat`，分别追加 `--recheck` 指向对应首轮和 `--focus C-chromium-desktop` 或 `--focus D-chromium-desktop` |

按[数据收集器](../../../integration/candidate_migration_data.py)的八个任务校验后，用 `python -EsB integration/candidate_migration_results.py --from-private "$private"` 核对本次所有首轮及关联复验，再单独运行 `python -EsB integration/candidate_migration_results.py` 和 `python -EsB integration/migration_startup.py` 校验公开摘要与常规启动记录。
