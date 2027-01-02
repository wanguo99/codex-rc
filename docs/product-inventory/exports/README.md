# 阅读与表格导出

[66bf1e64 · 管理员与普通用户按相同规则接入 SSH 和 Codex](../reports/verification.md#ssh-role-parity)

[e7feaffb · 维护构建手动升级到下一正式补丁](../reports/verification.md#managed-patch-update)

[55bbad92 · 四组合构建的直接依赖一致性](../reports/verification.md#dependency-consistency)

[同一提交四组合 · 构建检查与专项复验](../reports/verification.md#four-builds)

[de152650 · INT-006 · 原版工作台首次读取常用提示词](../reports/verification.md#int-006-workspace)

[53cfda7d · 019 至 023 · 原版工作台、额度时限与状态恢复](../reports/verification.md#main-023-web)

[ddd77427 · 019 至 023 · 主线服务端核验](../reports/verification.md#main-023-api)

最新增量 [`610d865a`](../reports/verification.md#int-054-preflight) · INT-054 区分上传确认前的普通刷新与点击后的逐件复核，补记 H086 的直接读取和目录版本签发。

此前增量 [`c2b71612`](../reports/verification.md#int-048) · INT-048 重新接入后退出 Plan 遇到目标冲突时，延迟的旧目录不能清空本次目标草稿。

此前增量 [`bbe2dd90`](../reports/verification.md#int-054-budget) · INT-054 核对原版上传目录复核及确认界面的体积增量，按实测调整合计预算，保留单块上限。

此前增量 [`098a0445`](../reports/verification.md#int-006) · INT-006 常用提示词的保存回执只收起仍未改变的原编辑，继续输入时保留文字和焦点。

此前增量 [`a8653eed`](../reports/verification.md#int-054) · INT-054 页面已经观察到的工作目录变化立即使旧选件失效，每件写前复读控制快照。

此前增量 [`909da767`](../reports/verification.md#int-055) · INT-055 工程上传使用选件时的目录版本，服务拒绝失效条件并核对发布结果。

[清单首页](../README.md) · [离线阅读](html/index.html) · [维护规范](../MAINTENANCE.md)

此前增量 [`d8721926`](../reports/verification.md#devtool-03514) 更新 F24-094 的中断与重试说明。前次增量 [`a7006493`](../reports/verification.md#matrix-fixtures)，仅更新 F24-094 的联调检查。[此前的 CI 修正](../reports/verification.md#ci-runner) `db5371f1` 调整 F24-103 的条件，补充 F24-102 的检查位置。此前的[构建专项](../reports/verification.md#build-framework)核对 22 项功能和 1 条交互。功能表和交互表的「变更提交」按时间追加。「主线提交」与同序检查版本键共同指明位置，历史验收按原批次查阅。

## 按用途选表

CSV 使用 UTF-8 和字节顺序标记，首行是中文表头。导入时选择逗号分隔、双引号限定，编号、版本和定位列设为文本，保留前导零与路径。条目数不含表头。按编号连接表格，避免依赖行号或排序位置。

| 表格 | 条目 | 用途 | 口径 |
|---|---:|---|---|
| [features.csv](features.csv) | 1,442 | 查产品定义、状态与主线实现位置 | 按 F 编号 |
| [interactions.csv](interactions.csv) | 7,158 | 查入口、前提、权限、结果、异常与检查 | 按 W 编号，含已替换 |
| [links.csv](links.csv) | 8,398 | 从交互回查业务，或按业务筛选全部交互 | 按 W 和 F 组合，含 10 条历史关系 |
| [backend.csv](backend.csv) | 1,080 | 查服务、脚本、协议与数据联验项 | 1,071 个实现定位和 9 个关联联验项 |
| [operations.csv](operations.csv) | 140 | 从 H、E、T、P 查直接请求、依赖、示例及处理证据 | 按操作编号 |
| [interfaces.csv](interfaces.csv) | 126 | 核对主线与 Rust 路由、处理器和差异 | 按方法与路径 |
| [websocket.csv](websocket.csv) | 66 | 查工作台和终端的握手、消息、方向与限制 | 按通道和行为 |
| [native.csv](native.csv) | 76 | 查原生 RPC 请求、通知与结果处理 | 按类别及原生名称 |
| [migrations.csv](migrations.csv) | 25 | 查数据库变更、关联表及历史边界 | 按迁移版本 |
| [source-files.csv](source-files.csv) | 746 | 逐个核对受控文件、归属及排除 | 按合入前路径 |
| [source-delta.csv](source-delta.csv) | 345 | 历次产品变更的文件摘要和直接引用 | 按产品提交与路径 |
| [web-bindings.csv](web-bindings.csv) | 836 | 查控件、事件绑定、交互归属和静态入口 | 按提取的绑定记录 |
| [acceptance.csv](acceptance.csv) | 8,600 | 筛选条件、操作、预期、拒绝方式与各类证据编号 | 按 F 或 W，包含 6 条已替换 |
| [assertions.csv](assertions.csv) | 7,899 | 把 V 号对应到 JS 位置、套件、条件和断言 | 按登记位置，含 29 条没有直接命中的记录 |
| [cases.csv](cases.csv) | 1,800 | 由 U、R 或 Y 查 Python、Rust 或 Web 相关用例 | 不同批次可能含同名用例，不相加计通过数 |
| [runs.csv](runs.csv) | 74 | 查测试版本、环境、结果、重试和未解决问题 | 按验证组，含早期失败 |
| [rust.csv](rust.csv) | 1,442 | 原始 Rust 判定与对应任务，新增两项待核对 | 按 F 编号 |
| [development.csv](development.csv) | 940 | 排期、核对前置依赖及联验、落实验收要求 | 按建议顺序，编号仍为 F |
| [technical-review.csv](technical-review.csv) | 1,424 | 核对技术选择建议及原始试验要求 | 原始 F 评审范围 |
| [references.csv](references.csv) | 428 | 查八个参考项目的证据定位、限制与适用范围 | 按评审条目 |

多值列按相应表头与数据字典阅读。功能、交互和验收表常用 ` | ` 分隔，任务表常用 ` / ` 分隔。需要精确分隔时读取同编号 JSONL 数组。可能被表格软件解释为公式的内容加英文单引号保护，原值可在 JSONL 查回。

构建专项的 5 项验收范围变动标为“主线增量核对”。其余条目保留历史证据，专项核对单列。参见[增量证据](../changes/verification.jsonl)，旧批次定位保留在逐项验收的 `previous` 中。操作表个人偏好字段定义 JSON 现为三条字段定义的数组。原始源码与控件扫描按 `014c2f5e` 查阅。

## 按位置查证据

1. 筛选 [acceptance.csv](acceptance.csv) 的功能或交互编号，先读生命周期、证据范围和预期。再取对应的 V、U、R、Y 或批次编号。
2. 到 [assertions.csv](assertions.csv) 看 JS 命中的类型与实际执行位置。到 [cases.csv](cases.csv) 看用例名、跳过或适用套件。额外 L 号在[隔离补测](../evidence/runtime/supplement.jsonl)查看。
3. [运行报告](../reports/verification.md)给出各类结果的适用条件。以前的验证编号须在原始版本的证据表内解析。

在无网络环境下保留整个 `html` 目录，打开 `index.html`。先查名称索引或功能域，再点击编号。浏览器的页面查找只覆盖当前文件。HTML 仅依赖随附样式表，不需要服务或脚本。
