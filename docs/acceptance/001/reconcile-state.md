# 001 · 恢复后停用与离职账号的业务复验

[联调 09](../../progress/frontend-fe13-integration.md#migration) · [核查建议第 2 项](migration-audit.md) · [F24-053](../../product-inventory/features/F24.md#f24-053) · [固定构建](matrix.json) · [两轮回执](reconcile-state.json) · [驱动](../../../integration/reconcile_state.py) · [自检](../../../integration/test_reconcile_state.py)

**首轮 A → C、A → D 均通过，另取全新状态独立复验也均通过。** 001 的两个 Rust 组合在显式恢复放行后和同目录重启后，都拒绝已停用和离职账号登录。正常账号保留本人工作区，只能看到仍有效的授权。首轮无失败。

| 同一批合成账号 | A 源状态 | C、D 各自首次启动 | 同目录再次启动 |
| --- | --- | --- | --- |
| 正常普通用户 | 登录与列表 200，两个授权对象的状态均为 200 | 登录与列表 200，保留对象 200，撤销对象 404 | 与首次启动相同 |
| 后续停用的普通用户 | 登录与列表 200，列表为空 | 登录 401，会话未认证，列表 401 | 与首次启动相同 |
| 后续离职的普通用户 | 登录与列表 200，列表为空 | 登录 401，会话未认证，列表 401 | 与首次启动相同 |
| 待加入请求 | 每人一条，共三条 | 只保留正常用户的原请求 | 同一条请求 |
| 离职记录 | 无 | 离职时间和撤销记录均与权威一致 | 保持一致 |

## 验证过程

1. [建立基线](../../../integration/reconcile_state.py#L60-L132)。每组每轮都用主线 `315a1e8b` 的初始化入口创建独立的 Python 25 状态和三名普通用户。通过存储接口为每人创建一条待加入请求，再给正常账号创建两个离线授权对象。先由 001 的 A 单文件启动服务，核实三人均能正常登录，再完整停服。两个对象仅为 TEST-NET 元数据，未配置 SSH 凭据。
2. [更新权威](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_python_import.py#L621-L640)。从已停服的源目录复制出较新的权威目录。沿用后端测试的撤销、停用和离职构造方法。撤销正常用户的一个授权，停用第二名用户，给第三名用户设置离职状态和撤销时间。原始源保持不变。
3. [导入和对账](../../../integration/reconcile_state.py#L214-L287)。每个候选将自己的旧源通过 `import-python` 导入独立的隔离目录。Python 参考预览与 Rust 预览一致，停用用户、离职用户、停用对象、撤销绑定、移除授权各一项，无冲突。预览后主库未改变，仍隔离。按较新的权威执行 `reconcile-restore --apply` 后状态为已放行，重新对账五项差异均为零。
4. [复查服务](../../../integration/reconcile_state.py#L134-L178)。每阶段每人使用新的回环 HTTPS 客户端，以源端验证过的同一组合成输入各登录一次。检查新会话和目标列表，成功时精确核对用户、工作区、新设备、全部对象及其角色。对正常账号另查两个原对象的状态，保留对象始终离线。两轮合计 36 次登录，20 次按预期成功，16 次按预期拒绝。每次重启均复用同一配置、目录和主库，期间不重复导入或放行。
5. [停服核验](../../../integration/reconcile_state.py#L181-L211)。核对账号状态、离职记录、待加入请求的原始归属与编号。停用和离职账号均无可用会话记录。SQLite 完整性与外键检查通过，连接尝试记录为零。导入及服务运行期间源目录和权威目录未变，导入生成的回退材料在放行与重启期间未变。

[原专项](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_python_import.py#L643-L684)已经检查停用、离职和撤销的存储结果。本次补充三类普通用户的服务行为。范围限 Linux x86_64、001、Python 25 到 Rust 25、正常停服与再启动。未覆盖角色或凭据变化时的冲突、管理员交接、浏览器界面、外部登录、真实目标连接、版本切换或跨平台行为。

## 复跑与回执

按[隔离环境说明](../../../integration/README.md)准备 Linux 普通用户、Bubblewrap、Python 3.13 私有环境和已核验的 001 矩阵。两个输出目录必须尚不存在，位于仓库、矩阵及虚拟环境之外的私有目录内。

```bash
umask 077
python -EsB integration/reconcile_state.py "$matrix" "$space/first"
python -EsB integration/reconcile_state.py "$matrix" "$space/repeat"
python -EsB -m unittest discover -s integration -p test_reconcile_state.py
```

[运行器](../../../integration/reconcile_state.py#L407-L514)核对 A、C、D 单文件和提交版本，分别在只有回环接口的独立网络空间运行。每组上限 240 秒。仅保留去敏后的 `report.json`，不写入原始请求、响应、服务日志或账号材料。任一组未取得完整预期结果时，命令返回非零，复验另开目录并保留首轮记录。

本次两份去敏回执逐字节相同。[公开记录](reconcile-state.json)的 `trials` 分别记录首轮和复验的报告写入时间及 SHA-256，`report` 保存两次相同的完整内容。自检逐项核对固定矩阵、驱动摘要和三阶段结果，按排序键、缩进两格和末尾换行还原回执字节并校验两份摘要。
