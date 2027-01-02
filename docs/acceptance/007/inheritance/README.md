# 007 · 数据导入、重启与整套回退

[逐阶段结果](report.json) · [四组构建来源](../matrix.json) · [首次自动连接与双端操作](../reconnect.md) · [测试条件和逐项断言](../../001/inheritance/README.md)

使用 007 的程序，从头建立两套独立的 schema 25 合成状态，运行 A → C → A 和 A → D → A。每条链路启动五次，每次都用两台模拟设备重新登录，共 10 次服务启动、20 次业务登录。这里由单文件提供 HTTPS，SSH 和原生线程由合成目标提供。未运行浏览器、外部通知或实际升级。

两条链路的五个阶段均通过。核对了源与备份的文件内容和元数据、对象归属、修订、两台设备所见的业务内容及未决操作。两批次使用相同探针，007 重新测得的阶段明细与 001 一致。所有程序运行号和摘要只取本批。

| 检查点 | 两条链路的实测 |
| --- | --- |
| 导入前 | 置顶和排序写至修订 2，阅读写至 1。收到三阶段计划，保存一条确认和两条未决操作，再停服留存整套副本。 |
| 旧库导入 | 预览核对、明确放行后第一次接入手动调用 H075。旧登录和旧设备通知订阅清零，目标授权、阅读、计划、通知公钥和三条操作仍在。重新认证后确认一条，另两条保持结果未知。 |
| Rust 重启 | 接续导入后的新计划和确认时间，读取排序修订 3、阅读修订 2，未为历史视图自动恢复线程或另查目标。 |
| 回退到 A | 恢复迁移前整套副本，读到原始计划、排序修订 2、阅读修订 1 和原订阅记录。新登录的通知保持关闭。写入和 Rust 分支不同的计划与阅读偏移。 |
| A 再启动 | 读到回退后写入的值。相同修订号逐项比对内容，对应用户和目标一致，未将 Rust 写入倒灌到 A。 |

**仍限制收录。** 导入时要手动重连，INT-016 保留。回退不包含迁移之后在 Rust 中发生的新写入。当前证据不覆盖线上数据、其他库版本、真实设备或独立安装器。

```bash
python -EsB integration/inheritance_lab.py integration/batches/007.json "$matrix" "$space/inheritance-007"
python3 -EsB -m unittest discover -s integration -p test_inheritance.py
```

使用[隔离实验环境](../../../../integration/README.md)和 007 的全新矩阵。输出目录须位于检出与矩阵外，原始日志留私有目录。

## 个人资料和导入中断

[两份实际 Rust 单文件的 14 次离线验证](../personal.json)使用 007 的固定程序和全新合成副本，C、D 各 7 项均达到预期。逐字段及存储范围见[001 的同项说明](../../001/migration.md#个人资料和导入中断)。校验程序同时检查首次与交接版各自的版本、程序、运行号、检查集完整性和结果字段。

- 两份导入逐表比对 10 表共 16 行，包括外观、菜单、聊天、计划、终端槽、问题收起、静音、阅读与清理记录。排序与已读修订 6，旧登录从 2 行变为 0。回退的备份仍有 2 行。未以此推断页面与终端进程的实际状态。
- 缺主库、个人库损坏、主库版本 99、目标已占用和父目录只读均拒绝，未覆盖既有内容。
- 专用子进程在建立暂存目录后中断。各留两个私有暂存目录，正式目标均不存在。各自重试后形成隔离目标。此项未证明系统会自动清除中断残留。

```bash
python -EsB integration/personal_lab.py integration/batches/007.json "$matrix" \
  "$space/personal-007" "$space/personal-007.json"
python3 -EsB -m unittest discover -s integration -p test_personal.py
```

## 旧库版本、损坏与恢复后的账号状态

[离线的六组对照](../migration-offline.json)分别检查 C、D。普通检查拒绝 Python 24 和 25 的目录，原副本不变。用同一份副本显式导入均得到隔离状态的版本 25。单独截断个人库后，两组准备升级都在 SQLite 校验失败，未生成可用目标。各自的完好副本准备成功并保持隔离。以上共 12 次调用，范围同 [001 的说明](../../001/migration-offline.md)。

[恢复权限首轮和独立复测](../reconcile-state.json)每轮分别运行 A → C 和 A → D，均从新建的三个合成账号开始。测试[条件和预期](../../001/reconcile-state.md)保持一致。放行后及同目录重启后，正常用户的原有工作区和有效授权仍可用，撤销对象返回 404，停用和离职账号均被拒绝。三条待加入请求只保留有效用户的一条。每轮比较两次权限核对的预计与实际变化，并独立保存结束时间和结果摘要。两轮报告逐字节相同。未实际连接其他业务目标。

```bash
python -EsB integration/offline_checks.py "$matrix" "$space/offline-007" --batch 007
python -EsB integration/reconcile_state.py "$matrix" "$space/reconcile-007-first" --batch 007
python -EsB integration/reconcile_state.py "$matrix" "$space/reconcile-007-repeat" --batch 007
```

默认参数仍重放 001 的原始探针。007 核验两份构建来源、21 个共用依赖及实际程序。每次使用新的私有目录，按 `report.json` 核查。
