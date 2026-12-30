# 010 · 模型目录、服务方法和本地入口

2026-12-30。使用[固定来源](../../../integration/batches/010.json)和[四组程序](matrix.json)。各项均重新采集。**模型目录的空名称检查两轮均失败，INT-036 保留。** 模拟页面、主线方法、服务程序与隔离队列分开计数。

## F19-007 · H065 与 H097

[四组结果](models.json) · [两轮原始输出摘要及写入次序](model-attempts.json) · [输入和断言](../../../integration/models_probe.py)

每组每轮运行 3 个输入，每个输入单独创建临时目录、回环网络和合成目标，分别用设备 H065 与归档会话 H097 请求模型。A/B 为 Python 单文件，C/D 为 Rust 单文件。表中状态适用于两个入口和两轮。每个入口每次各触发两次合成原生 `model/list`，没有读入归档会话、启动轮次或更新配置。

| 双页输入 | A | B | C | D |
| --- | --- | --- | --- | --- |
| 正常，省略或缺失标识的条目被过滤 | 200，2 项 | 200，2 项 | 200，2 项 | 200，2 项 |
| 额外加入空名称 | 200，3 项含 1 项空名 | 同左 | 同左 | 同左 |
| 重复游标 | 409 | 409 | 409 | 409 |

首轮 8/12，完整复验 8/12，检查程序均退出 1。每组按“组别、输入”计一场，两个入口均达标才计通过。两轮的 JSON 完全相同，保留一份内容。复核入口分别读取两份目录中 24 个独立文件，检查摘要、次序、写入时间与矩阵冻结时间。时间为输出文件的修改时间，单位纳秒，不能当作请求耗时。未使用真实模型供应商。

## 方法、队列和辅助入口

| 输入 | 实测和限制 |
| --- | --- |
| [主线 17 项首轮](direct.json)与[复验](direct-repeat.json) | 两轮均 16/17，退出 1。仅 `DirectReads.test_F19_007_empty_name` 失败。涉及 14 个 F。方法和 ASGI 输入见[固定脚本](../../../integration/reference_direct.py)。没有把合成输入扩为端到端结论。 |
| [主线 Y001～019](reference-Y.json) | 按[主线映射](../../../integration/unit_index.py)，取前端固定提交的三份独立脚本，在 A、B 对应资源和主线 Python 临时副本中各 19/19。未使用 Rust 服务。 |
| [版本及 Python 队列](maintenance.json) | F24-030 在四份空环境核对版本、退出、标准错误及目录残留。A/B 执行 `version` 得 `0.0.5`，C/D 执行 `--version` 得 `codex-rc 0.0.4`，均退出 0 且无残留。两套参数互通另核。F18-017 计划队列 4 项、F22-046 通知队列 1 项通过。 |
| [Rust 队列](rust-queue.json) | F18-017 从本批 Rust 固定源码取三段实现。禁网测试容器内核对内存、溢出、不同绑定、重试和新记录抢占，5/5。测试使用受控保存与投递，不代表全程序长期持久化或实际通知。 |
| [本地入口](local-helpers.json) | F24-131 在模拟解释器下 27/27。F24-079 发布脚本和 F24-130 客户端模板仅读文本，未执行安装、隧道或服务操作。 |

## E04 的页面处理

[原版 A 和新版 B 的逐步检查](catalog-version.json)使用各自的装配资源，Chromium 模拟目录事件。每组分别检查旧格式、混合格式、无版本、现行格式，8/8。旧格式轮询时补读两目标偏好，混合格式只补读缺标记一方。后续再轮询不重复补读。目录修订变化只读取对应目标，切换时保留已知能力边界，全程没有写入。此处未启动后端，不给 C、D 或真实通道补记结果。

## 隔离复算

按[隔离流程](../../../integration/README.md)准备 Python 3.13 依赖、核准的离线测试镜像和已冻结的 010 装配。`python` 指该私有虚拟环境，`matrix` 指四组装配目录，`history` 指包含两份 010 历史检出的只读目录，`browsers` 指已核对的本地浏览器。使用全新私有目录。下列命令保留非零退出，任一输出缺失都不能作为完整证据。

```bash
umask 077
space=$(mktemp -d)
pins=integration/batches/010.json
python -EsB -W error integration/reference_lab.py "$pins" "$matrix" "$space/direct" "$space/direct.json" || echo "保留方法首轮"
python -EsB -W error integration/reference_lab.py "$pins" "$matrix" "$space/direct-repeat" "$space/direct-repeat.json" || echo "保留方法复验"
python -EsB -W error integration/maintenance.py "$pins" "$matrix" "$space/maintenance" "$space/maintenance.json"
python -EsB -W error integration/reference_cases.py "$pins" "$matrix" "$space/reference-Y" "$space/reference-Y.json"
python3 -EsB -W error integration/queue_lab.py "$pins" "$matrix" "$space/rust-queue" "$space/rust-queue.json"
python -EsB -W error integration/candidate_methods.py local-helpers "$matrix" "$space/helpers"
python -EsB -W error integration/candidate_methods.py models "$matrix" "$space/models" || echo "保留模型首轮"
python -EsB -W error integration/candidate_methods.py models "$matrix" "$space/models-again" || echo "保留模型复验"
python3 -EsB -W error integration/candidate_method_receipts.py record "$matrix" "$space/models" "$space/models-again" "$space/model-attempts.json"
python -EsB -W error integration/candidate_methods.py catalog-version "$matrix" "$space/catalog" --history "$history" --browsers "$browsers"
```

[候选入口](../../../integration/candidate_methods.py)核对矩阵、四个提交、组运行号和冻结工具原文，只在本次加载的独立模块中指定新候选。保留原用例、时限和判据。若模型输出改变，记录工具要求单列新结果后重新审查。现有发布回执可离线复核。

```bash
python3 -EsB -W error integration/candidate_method_receipts.py check
python3 -EsB -W error -m unittest discover -s integration -p 'test_candidate_methods.py'
```
