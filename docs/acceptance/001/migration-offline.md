# 001 · 旧库接管与个人库损坏的离线补测

[09 核查](migration-audit.md) · [原有迁移试验](migration.md) · [固定矩阵](matrix.json) · [六份回执](migration-offline.json) · [驱动](../../../integration/offline_checks.py) · [回执自检](../../../integration/test_offline_checks.py)

补查核查报告建议的第 3、4 项。Linux x86_64 同批 C、D 单文件各执行三组正反对照，**首轮 6/6 符合预期**。每组包含一次产品预期拒绝和一次有效对照，共 12 次命令调用，无复测。没有启动 Web、SSH 或更新服务，没有放行副本或切换安装。

| 输入 | C 原版 Web 组合 | D 新版 Web 组合 | 同源对照 |
| --- | --- | --- | --- |
| Python 24，普通 `--check` | 拒绝，副本不变 | 拒绝，副本不变 | 同一副本显式导入到 25，仍隔离 |
| Python 25，普通 `--check` | 拒绝，副本不变 | 拒绝，副本不变 | 同一副本显式导入到 25，仍隔离 |
| Python 24，只截断个人库，`prepare-upgrade` | SQLite 校验失败，无目标 | SQLite 校验失败，无目标 | 完好副本成功准备到 25，仍隔离 |

## F24-050 · 普通检查与显式导入

使用主线 `315a1e8b` 存储实现和后端 `dc3b2d55` 的[合成数据生成器](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_python_import.py#L172-L243)。每份输入包含主库、个人库、两份合成密钥和一对临时回环证书及私钥，全部在私有目录内生成。目录没有 Rust 安装标记。版本 24、25 均指主库结构版本。

[检查副本](../../../integration/offline_checks.py#L25-L56)时，四次产品退出码均为 1，标准输出均为 0 字节。精确匹配首次初始化需交互终端的诊断。按[安装状态判断](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/rust/src/store.rs#L464-L486)，缺少 Rust 安装标记会在打开已安装数据库之前被拦截。此处没有观察到按 schema 判错。分别在普通检查和后续显式导入前后对照整目录内容、权限、文件标识、修改时间和状态变更时间，均未改变。

四次 `import-python` 都将同一份已拒绝的输入成功导入独立新目录。沿用[固定断言](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_python_import.py#L358-L397)，核对新库版本、隔离标记、个人设置、旧登录失效、目标归属、操作回执和回退材料。[F24-050](../../product-inventory/features/F24.md#f24-050) 的普通检查路径有了直接证据。`--check` [跳过端口绑定和运行服务](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/rust/src/main.rs#L333-L357)，不替代旧目录的交互式 Web 启动试验。

## F24-149 · 损坏时保留可独立验证的回退备份

[准备对照](../../../integration/offline_checks.py#L59-L148)分别复制同一份 Python 24 停服状态，只把其中一份个人库截短至原大小的一半。先确认个人设置可读，再独立确认受损副本触发 `SQLITE_CORRUPT`，其余输入文件逐字节一致。

- 两个完好对照都得到版本 25 的隔离目标，确认个人数据复制标志为真、外观记录一致、授权预览零差异。
- 两个受损副本都因 SQLite 校验退出 1，无标准输出、无目标，目标父目录未新增暂存项。该诊断不足以定位失败发生在读取、复制或最终完整性检查中的哪一步。
- [准备流程](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/rust/src/store/upgrade.rs#L249-L315)先创建主库备份，再处理个人库。四份工作副本均只新增恢复密钥和备份目录，原有文件不变。每份恰有一套主库备份，通过 [Python 独立恢复校验](../../../backend/codex_rc/server/backup.py#L182-L188)确认版本仍为 24，操作记录与声明逐项等于原主库。原始留存目录始终未变。该主库备份不能修复已损坏的个人库。

[F24-149](../../product-inventory/features/F24.md#f24-149) 原有的[个人库链接拒绝用例](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_prepare_upgrade.py#L186-L203)与本次完整性异常互补。此前的进程中断只覆盖 `import-python`。本轮未向 `prepare-upgrade` 注入中断、磁盘满或掉电，也未复测 [INT-016](../../issues/README.md)。

## 复现与核对

使用[联调环境](../../../integration/README.md)中已核验的 001 矩阵和隔离 Python 3.13 环境。普通用户执行，输出目录必须是新的私有目录，位于仓库、矩阵和虚拟环境之外。每组另用 Bubblewrap 隔离网络、进程和临时状态。

```bash
umask 077
python -EsB integration/offline_checks.py "$matrix" "$space/offline-001"
python3 -EsB -m unittest discover -s integration -p test_offline_checks.py
```

输出目录内的 `report.json` 记录程序摘要、运行号和结果。`exit` 为驱动退出码，`refusalExit` 为反例的产品退出码，`controlSchema` 和 `controlAuthorization` 只描述正向对照。`log` 取私有输出摘要。本批驱动标准错误为空，相同输入类型的去敏结果一致，所以两组对应摘要相同。自检从去敏字段重算摘要，分别核对两个程序与 001 的绑定。原始输出只留在私有目录。
