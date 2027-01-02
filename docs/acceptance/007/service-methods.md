# 007 · 模型目录、维护命令和服务方法

[四组来源](matrix.json) · [主线方法](direct.json) · [001 触发条件](../001/direct.md) · [重放入口](../../../integration/README.md#服务方法与模型目录)

## F19-007 · 两处模型目录均有空名称

[实测回执](models.json)按组和输入独立运行 12 场。A/B 为 Python 单文件，C/D 为 Rust 单文件，使用同一个双页模型提供方。H065 从设备读取，H097 从归档会话读取。以下每个入口、每组各计一次，均调用两次合成原生接口。

| 输入 | A | B | C | D |
| --- | --- | --- | --- | --- |
| 正常分页 | 200，2 条 | 200，2 条 | 200，2 条 | 200，2 条 |
| 第二种目录包含空名称 | 200，3 条含 1 个空名 | 同左 | 同左 | 同左 |
| 原生游标重复 | 409 | 409 | 409 | 409 |

四个异常目录场景均未满足过滤要求，检查程序退出 1。INT-036 仍由主线、后端复核。主线方法 16/17 和单文件 8/12 独立计算。两种页面均未参与接口判定。

## 独立维护入口

- [单文件版本及参考队列](maintenance.json)在四个空目录环境运行。A/B 的 `version` 输出 `0.0.5`，C/D 的 `--version` 输出 `codex-rc 0.0.4`。各进程退出 0，无错误输出和目录残留。F24-030 的两个入口不同，未判定旧命令互通。
- 主线的计划写入及通知队列共 5 项通过。另取本批 Rust 固定提交的 F18-017 原始方法，单独核对内存、溢出、不同绑定、重试和新记录抢占，[5 项均通过](rust-queue.json)。[负载条件与上一批一致](../001/maintenance.md#rust-计划队列的独立方法检查)。实际保存和投递使用受控替代，完整程序的双端恢复和真实通知不计入本项。
- [本地入口](local-helpers.json)按 F24-131 验证解释器选择、参数和退出码，27/27 符合预期。F24-079、F24-130 只读取安装脚本与配置示例，不计运行通过。详见[隔离条件](../001/local-helpers.md)。

## 本批独立的 Rust 核验

[Cargo 与补充夹具](native.json)对应两次独立工程运行。C/D 各 499 项通过、4 项默认忽略。已核对通过用例名称集合摘要相同。额外在禁网测试镜像运行个人数据离线转换、托管探测 5 项、测试向量 16 项和验证链 8 项。按需入口独立列出，未更改默认忽略数，也未签署或发布正式版本。

C 单文件的目标请求补测核对 F01-002 的显式状态和 F05-062 的历史字段。Python 参考及 Rust 各完成 5 条字段检查。采集绑定当前 `315a1e8b` 清单、该组程序及固定测试副本。当前提交与 001 的容器运行脚本不同，单独锁定本次摘要，核过 Cargo 分支与网络隔离选项。此结果不补齐外部审计要求。

## 复算

在联调仓库根目录按[隔离流程](../../../integration/README.md)设置新私有工作目录、审核过的依赖及 Python 环境。以下 `python` 指该隔离环境，`matrix` 指 007 已核准的四组装配目录。

```bash
pins=integration/batches/007.json
book=docs/acceptance/007
python -EsB integration/maintenance.py "$pins" "$matrix" "$space/local-cli" "$space/maintenance.json"
python3 -EsB integration/local_helpers.py "$pins" "$space/helpers"
python3 -EsB integration/queue_lab.py "$pins" "$matrix" "$space/queue" "$space/rust-queue.json"
python -EsB integration/models_lab.py "$pins" "$matrix" "$space/models" "$space/models.json"
```

按[离线适用性复查](../../../integration/README.md#离线适用性复查)完成 C 的 markers、extra 和补充 Cargo 夹具。将对应的完整工程日志传给以下命令。本批两组均只有一次 Cargo 汇总。

```bash
python3 -EsB integration/native_results.py "$pins" "$book/matrix.json" "$space/native.json" \
  --lab "$space/extra/lab" --filtered-log "$space/filtered.log" --markers "$space/markers" \
  --cargo-log "$engineeringC" "$engineeringD" --engineering "$book/engineering-C.json" "$book/engineering-D.json"
```
