# 017 后续隔离复验

2027-01-01，使用 [017 四个固定输入](../../../integration/batches/017.json)与[原矩阵](../017/matrix.json)。本目录补充原始[首报与复测](../../comparison/017/retests/failed.tsv)。不同顺序、诊断、故障注入和再次执行分别保留。这里的通过只表示该次输入满足记录中的断言。没有据此变更历史销号。

## 重放、脱敏和计数

[主表](inputs/paired.jsonl)对应[17 次调用](inputs/runs.json)，[旧附件](attachments/paired.jsonl)对应[独立调用](attachments/runs.json)。按 attempt 连接到轮次，再按 group、case、engine、view 找步骤。118 条含先导及复测，93 条通过，11 条失败，2 条超时，4 条附加检查失败，8 条未执行。未执行来自 pending 将不能共用的提示词准备和待答场景放在一起被保护条件拒绝。拆开后见 delivery、delivery-repeat、save。C 的两条旧上传发送等待超时仍在 timed-failure。

[导出器](../../../integration/replay_evidence.py)核对冻结版本、组别、源报告、TLS 文件、步骤、退出码、跟踪摘要和输入次序。步骤列表只代表已观察到的检查。若基础通过且附加检查失败，单独标记 extra-check-failed。未进入后置的留缺项。原始请求体、页面内容、数据库和日志保持私有。浏览器只访问合成环境。运行方法见[执行说明](../../../integration/REPLAY.md)，每次输出目录须为新的私有路径。

```sh
pins=integration/batches/017.json
python -EsB integration/prompt_recheck.py "$pins" "$matrix" "$root/prompts" --groups A B C D --cases prompts-current --engines chromium --views desktop
python -EsB integration/account_recheck.py "$pins" "$matrix" "$root/auth-deadline" deadline --groups A B
python -EsB integration/account_recheck.py "$pins" "$matrix" "$root/auth-network" network --groups A B
python -EsB integration/replay_evidence.py "$pins" "$matrix" "$root/export" "$root/prompts" "$root/auth-deadline" "$root/auth-network"
```

其余表按执行器分别列批号、程序或日志摘要。时序和终端使用[017 服务适配](../017/README.md)，只在工具副本加入观察。迁移使用[原迁移适配](../017/migration.md)。需要隔离网络的入口继续使用私有 venv 和网络命名空间。不能把不同服务、视口或探针的断言合成一个成功结果。

## 仍有差异的五项

|编号|本轮分段证据与交接|
|---|---|
|INT-026|[终端](terminal.jsonl) C、D 的 WebKit 原始输入都在第 9 项 Python 替换通过后，Rust 替换等待收到 Socket error。独立观察的关闭、错误、已观测三元组在 C 为 Python 1/0/1、Rust 0/1/1，D 两端均 1/0/1。观察器完成不能抵消异常关闭。交后端核对桥接关闭帧、替换及资源释放，缺真实 PTY 退出的独立证据。|
|INT-029|两组旧流程在 W16-167 后的根目录限制处停下，未到 W16-092。[单独切换](attachment-switch.jsonl) Chromium、Firefox 两视口完成，WebKit 旧路径两视口均未通过。直接转发缺文件体，422。用同一 File 转交的触摸诊断均 201，原目标文件 20 字节，新目标 0 份，取消 1 次。A 已有 ResizeObserver 错误，末尾 FE3.account.scope 未过，390 宽无溢出且控件在视口内。C 对照完成。交主线定位页面错误，联调保留请求体对照，未证明上传造成页面异常。|
|INT-039|主表 order-raw 的 C 长按后偏移 −48 像素，应落 2、实落 3，服务保存与读回均 0312。order-live 重算后落 2，已写回 0213，旧回读仍未过 W09-241。order-confirm 将读取与保存修订绑定后 A/B/C 均取得 3/2 及 0213。定位到工具旧坐标和过早匹配，未证明服务乱序。|
|INT-052|主表 notice 的 A 桌面及触摸，重试和切换共 4 条未过 W15-106。列表中有提示，桌面可访问计数 1、移动 0，原文保护通过，清除计数均 0，切换后旧提示仍在。迟到成功和迟到错误 4 条通过。交主线分别验证可见警报、重试及切换清除。|
|INT-053|[服务](service.jsonl) D 的 chat_controls 首轮 Python 在菜单条件处中断，另轮完成。旧起点 hit 和稳定起点 stable 各两轮四段完成。只有 stable 同时约束命中、返回、修订 9/9/3/3 与零写入。不能用旧起点成功推断首败是否命中控件。待用相同原始触点再次捕获拦截源。|

## 过期输入和待定位

- INT-007 和 INT-050 将同地址响应绑定打开或保存后的请求对象。A/C 启动各两次读取，B/D 各一次。编辑、冲突重读和主动重存两端序列分别为 GET PUT PUT 与 GET PUT GET GET PUT。主表 prompts 的 8 条含先导，均通过。额外 PUT、遗漏读取、启动写入均有拒绝反例。三核双视口另见 018。
- INT-027 原 Firefox 在 Python 触摸粘贴就已超时，Rust 未执行。合成粘贴先验证 clipboardData，再验证确认、回车、输入字节及无重放，C/D 各完成 10 项。[终端记录](terminal.jsonl)保留两类输入。系统剪贴板仍未验证。
- INT-041、067 见[发送和拒绝](../../issues/recheck-upload.md)，INT-061 见[暂隐、撤单与进程退出](../../issues/recheck-scope.md)。INT-030 的 15 秒实际截止在 017 A/B 的邀请及恢复均未满足新文案，普通网络失败和显式重试共 4 条满足。不可用旧模拟文案替代截止。
- INT-032、066 见[实例及偏好等待](../../issues/recheck-catalog.md)。INT-038 见[交回前已取消](../../issues/recheck-late.md)。INT-045 见[模式切换后响应](../../issues/recheck-cancel.md)。INT-046 见[先导及路由退出](../../issues/recheck-preview.md)。
- INT-058 的 order_keys 原样两轮通过。edge 一轮在 Python 单目标最近排序的 ArrowUp 期间有 H045、H070、H052，写入 0，另一轮 16 次边界按键均无读取。不能由此推断历史单个 GET 是按键触发。INT-059 [WebKit 四轮](reading.jsonl)按 A B B A 运行，保留原五帧和四像素约束，两处检查时距离均为 0，未捕获首次异常。INT-064 见 order-confirm 的 B，已核准写入顺序。历史复测缺原始 stderr，尚无法区分当时的提前退出和工具错误。

## 十二项历史未再现

|编号|本轮对照和仍需补验的条件|
|---|---|
|INT-008|[合法目录中移除](../../issues/recheck-removal.md)，核对取消、重选和文件字节，根目录拒绝另保留。|
|INT-009|主表 revisions 24 条完成，delivery 在 B/D 换序重复，两端修订及旧答案保护均过。缺首败时事件时间线。|
|INT-011、012、022、033|[目录与触摸复验](../../issues/recheck-catalog.md)逐号列选择器、含空格搜索、草稿和禁止创建。022 新见点击超时和缺报，不能维持单纯未再现结论。|
|INT-014、049|[服务](service.jsonl)的 shutdown、history_warm、order_seen 完成。缺原始清理超时的连接与并发采样，以及已读首败五秒内的逐层到达时间。|
|INT-017|[Python](python.jsonl)单项三次、模块 23 项都完成，完整夹具按 3 个工作进程运行 104 模块，发现 1014 项，跳过 9，失败 0，用时 198.258 秒。历史中断未定因。|
|INT-050|见上方 prompts。需要保持第二端另一次主动保存。|
|INT-051|[整套回退](rollback.jsonl)两对共 24 条，A/B 包括 WebKit 触摸末尾 15 项均完成，C/D 旧连接未自动恢复，两套均非零退出。不得将回退通过延伸为迁移通过。|
|INT-057|[共享登录和退出](shutdown.jsonl) B 两次完成，未捕获历史停止原因。|

本轮换序、同序复测和单项执行均保留原时限。请求取消、旧坐标、启动读取已有直接记录。对于历史中断，缺当时的进程退出和资源采样，现时并行压力与单次成功均不能证明历史原因。保持原始日志及复验入口，下次失败关联浏览器退出、请求、服务退出码和宿主资源。
