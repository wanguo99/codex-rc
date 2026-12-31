# 018 旧库、继承与回退

[四组程序](matrix.json)各自使用隔离的测试目录。全部数据合成。[逐次记录](migration/attempts.json)和[汇总](migration/summary.json)覆盖首轮 14 个任务及独立复测 3 次。复算时分别替换拨号次数、错误位或失败行号，三个反例都被拒绝。

|来源|实测|保留的边界|
|---|---|---|
|[离线](migration/migration-offline.json)、[补充](migration/extra.json)、[直接启动](migration/startup.json)|C/D 普通检查拒绝 21～25 未标记库。24/25 两种终端条件共 8 次常规启动均拒绝。显式成对导入 24、25 至 25|缺少目录、主库、封装或清单均退出 1。源和工作副本分开|
|[个人库](migration/personal.json)、[权限](migration/authority.json)|中断及只读条件下检查恢复。备份单独恢复到 25 取得 3 条回执，未含个人库。完整来源重试带回个人数据，保持隔离。撤权、停用用户、离开工作区、撤销绑定、禁用目标分开验|保留私有暂存残余。未做真实断电和磁盘耗尽|
|[继承](migration/inheritance.json)、[偏好](migration/preference-retention.json)|C/D 各核源、导入、重启、整套回退、重开 5 阶段，排序修订 2、3、3、3、3。四组设置均从 0 到 3|保留导入时登录清空和旧未决状态转换检查。回退用原程序和配套库|
|[损坏清单](migration/batch-integrity.json)|正常和还原均为 200，缺少和短标识均为 404。损坏时 A/B 返回 200，C/D 返回 404|INT-042 在 018 Python 有差异，019 单验|
|[恢复触发](migration/restore-triggers.json)、[服务错误码](service.md)|两组 native、python 共 4 个输入通过，imported 各 3 次触发未拨号且存在错误提示位|保留两条旧断言失败，错误位本身无法证明 UI 解释清楚|

三引擎 × 桌面/触摸首轮 48 个输入。回退 A/B 各 6/6，C/D 手动和手动后重启各 6/6，合计 36 个通过。C/D 的旧自动恢复预期各 0/6，登录步骤第 133 行失败，实际拨号、重放、答复均 0，独立 Chromium 桌面再测各一次相同。按 INT-016 已确认的规则，缺证明应保持离线并引导重新验证。此处零拨号符合保护要求，专用引导仍缺。另一次复测是权限任务。以上材料不替代长期运行和正式升级。

## 重放

在 6ca417ae69cc8cc2cd1d3bfd9b97cdfdaf38d6e0 的私有副本应用[018 装配补丁](../../../integration/batches/018-migration.patch)，只适配联调夹具和摘要。使用私有环境及原 018 矩阵，先运行 `python -EsB integration/candidate_migration_lab.py inspect 018`。按[017 的任务命令](../017/migration.md)将批号换为 018，逐一记录每个退出码，启动任务在此时采集并校验。再应用[读取补丁](../../../integration/batches/018-migration-read.patch)核验带错误位的登录失败，负例必须为退出 1、未到达后续断言。两个补丁依次应用后已逐文件比对。

复算已公开数据可将本目录的 migration 文件夹放入上述副本对应位置，执行 `python -EsB integration/candidate_migration_results.py`。有私有原始输入时先加 `--from-private "$private"` 输出到新目录。程序对失败证据的校验成功只表示与实测记录相符。
