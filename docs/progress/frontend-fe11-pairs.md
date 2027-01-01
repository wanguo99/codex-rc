# FE11.8 四组服务对照

## 第七候选的固定输入

2026-12-29。主线前端与 Python 服务均取 `9b68fa976d734ff71ae3ac42d74d9a41b14510c9`，前端分支取 `b0d28770005b7a04d531484ca880cb068217c9d2`。Rust 从 `6d4db7b012b54d9ec512d40a82a06bae157c9548` 导出 rust 子树，各自嵌入一份前端产物。环境只用回环、临时账户、隔离数据库和合成的 SSH 与原生响应。浏览器在两种视口分别独立登录。全部为短程功能测试。

| 组 | 前端 | 服务 | 资源清单 SHA-256 前缀 | 服务文件 SHA-256 前缀 |
| --- | --- | --- | --- | --- |
| A | 主线 | Python | d69bf4ab4847 | 552c80d0b77c |
| B | 第七候选 | Python | 2ff56b08b478 | a70ed9e2c197 |
| C | 主线 | Rust | d69bf4ab4847 | 5538fe8a6186 |
| D | 第七候选 | Rust | 2ff56b08b478 | 9211ad8d7af1 |

- A、B 的 Python 服务分别使用源码和从干净检出构建的单文件，C、D 用固定 Rust 可执行文件。三内核执行 [runtime_pair](../../scripts/frontend_acceptance/runtime_pair.py) 和 [packaged_python](../../scripts/frontend_acceptance/packaged_python.py)，共 18 个进程各返回 46 条检查。主线 105 个公开文件，每种编码各 58 个压缩件。候选 115 个公开文件，每种编码各 82 个压缩件。这 18 次只验证空服务和资源等入口，无 SSH 或会话正文。代理服务实际返回的资源由脚本校验，未用开发服务器替代。运行边界以每次报告中的 limits 为准。
- H114 的历史 Rust 负例仍要求拒绝写入。另用[排序正例](../../scripts/frontend_acceptance/fe11_order_commit_pair.mjs)在 C、D 分别跑三核乘两视口，每组 6/6。逐次确认单合成目标、H073 修订与账号、H114 写入和回读顺序。此结果不代替多目标拖动、回滚或 H016。
- 原始双设备、计划、审批等入口在 [fe11_services.py](../../scripts/frontend_acceptance/fe11_services.py)。A 标准组 234 项，另外三组各 228 项，A 另有本轮提前结束的 6 项反例。补充组各 306 项，重启和设备选择组各 12 项。独立的 Python 连接排空诊断不混入总数。旧探针保留原参数及预期，新功能通过专用入口执行。
- 每个服务目录下保持原始 snapshot、结果、日志及响应摘要。用 [fe11_service_review.py](../../scripts/frontend_acceptance/fe11_service_review.py) 核对实际资源、参数、浏览器、断言与结束状态。带 `--partial` 的中间记录不能用于结论。用 [fe11_comparison.py](../../scripts/frontend_acceptance/fe11_comparison.py) 的 `--services-only` 合并完整输入。相同设备名、线程名或 W 编号均不能跨版本复用一次观察。

## 复验顺序

1. 在互不共享状态的目录分别准备两份已构建的候选和主线。Python 服务使用主线后端，联验脚本及合成夹具统一用本阶段提交。分别将这两份静态资源嵌入同提交的 Rust 服务，核对启动时返回的 manifest 与对应目录相同。
2. 设置 `PYTHONPATH=backend:tests:scripts`，执行 `python -B scripts/frontend_acceptance/fe11_services.py A --jobs 3`，再分别加 `--supplement` 或 `--retention`。其余组替换组名，C、D 还须指定相应的 `--rust-binary`。对 Rust 正向排序另跑 `fe11_order_commit_pair.py` 的默认与 `--narrow` 两种输入，各指定三个 PLAYWRIGHT_BROWSER。
3. 比较器接收 JSON，顶层键为 A、B、C、D。每组设置 standard、supplement、retention 指向上述打印的完整目录，C、D 增加 binary。比较器拒绝漏组、换包或重复输入。observed 表示达到检查终点，明确观察到的负向行为或能力缺口仍单列，failed 不获得部分断言分数。

## 第八候选的隔离入口

2026-12-29。A、C 沿用上表。B、D 前端换为 `0f7d36abaeb9396d601aa7a9a6b046bb763d4f23`，资源清单 `0444e92ddb5c`，单文件 Python `43f0ba61b7e9`，Rust `057981fac213`。Python 服务与主线一致，前端分支另有合成测试。Rust 固定 `6d4db7b0`，从 Git 归档单独构建两份，静态资源分别编入 C、D。全程使用临时账号、临时库、回环服务和合成目标。

- [逐次记录](frontend-fe11-runtime.jsonl)保存每个程序与资源摘要、内核和检查点。A、B 各三核 × 源码及单文件两种入口，C、D 各三核，每次都从空目录建立两个设备，分别为 1360 × 840、390 × 844。18 次各 46 个检查点完成。这批覆盖登录、设备与空工作区，不包含真实 SSH 或业务会话。
- H114 的 C、D 正例各三核 × 两视口全部完成。核对初始顺位、实际 PATCH、修订和重读，外加账号作用域。原脚本仍期望 Rust 拒绝，保留失败数据。这些正例只证明单目标两行顺位。
- [移动端与慢读](frontend-fe11-mobile.md)和[两轮检查记录](frontend-fe11-mobile.jsonl)分别覆盖布局、作答焦点、偏好和 Python 限流。第八轮复核时以第二行作为输入。工作台重复观察只按原编号计一次。
- 全量 Python 在主线收集 1011 项，在前端分支收集 1015 项，均跳过 9 项，其余通过。前端分支运行于第七候选，第八候选的 backend 和 tests 两棵树与其相同。首轮较长的临时目录导致 Unix 套接字路径过长，改用系统临时目录的独立子目录，分别复跑失败项及完整套件。没有修改测试限值。
- 验证开始后远端 Rust 前进到 `adc5d017`。只读对比发现 H114 事务提交时限变更，H016 新布局字段、执行记录游标和 500 阶段上限未见相应实现。此处未将先前二进制的观测归入该提交。

### 未完成的历史对照

切换候选前主动停止的探索批次按已写记录数列出。第五候选归档 B 为 910/2556，D 的两种后端分别 738/2283 和 737/2283。第五候选标准 B 为 192/228，补充 D 的两个版本分别 139/306 和 154/306。首轮第七候选标准 B、D 分别 97/228 和 163/228。这些批次以及后续旧版本的复跑均不进入第八候选统计。按用户要求取消长稳，功能批次的实际用时不折算为长稳。

### 客户端重开与后端差异复现

- W07-037、040、069、070、071、092。原历史题在控件刚出现时可能读到空草稿或空账号。保留原题，强化 [fe11_reopen.mjs](../../scripts/frontend_acceptance/fe11_reopen.mjs)。分别延迟重开后的 H086 和配置改变后的 H073，只允许对应 GET 一次，返回前后核对响应数量和 200 状态。多指撤销和菜单操作后返回列表，重开期间输入框禁用，验证成功后精确恢复同一草稿、会话和账号。配置切换时先清账号再绑定，其他已存行不被重写。三核各 6/6，无消息命令。该实验复现相同中间值，不能推断历史失败的全部网络时序。
- W18-654。旧脚本 B 的空详情用例有一次未等到红点。拆分前置条件后复现两次，均只缺红点。H080 已先返回无待办，随后才挂起 H070 空索引并取得 H091 空详情。只暂停该次 H080 后原七个条件和终态均通过。两次额外诊断分别等 H080、H091 超时。保留失败并降为部分验证。未见发出审批、作答或虚构请求卡。
- [四组诊断](frontend-fe11-diagnostics.jsonl)中的 H016 单独读回五组偏好。基础字段四组均 200。单独加入 chatSwipeLeft、chatButtons、planStageOrder 及全部加入，A、B 四次 200 且修订各加一，C、D 四次 422 且修订与原值不变。对应 W24-098、789、790、792。D 初次诊断未能启动临时 CLI，使用常规临时目录隔离复验成功。仓库脚本再跑四组与诊断逐值一致。
- H109 的 [实时执行](../../scripts/frontend_acceptance/activity_earlier_pair.mjs)与[历史执行](../../scripts/frontend_acceptance/activity_history_pair.mjs)各自检查多页回环。A、B 分别完成 9、55 个检查点。C、D 在相同的两处 cycle 断言失败。附加诊断给合成端统计原生游标次数，原生 30 → 60 → 30 时再次返回不同公开游标。用户继续点击可重复访问，末页可达，没有自动死循环。W14-049 为 Rust 配合差距。诊断中的 checksBeforeExit 只计到退出前，包含额外观测，不把早退算成整题通过。

在八号已构建的隔离前端副本使用本次联验脚本，Rust 参数指向对应临时二进制。Python 入口从空临时目录启动服务。

```bash
export PYTHONPATH=backend:tests:scripts:scripts/frontend_acceptance
.venv/bin/python -B scripts/frontend_acceptance/fe11_appearance.py
.venv/bin/python -B scripts/frontend_acceptance/fe11_appearance.py "$RUST_BINARY"
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER="$engine" node --test scripts/frontend_acceptance/fe11_reopen.mjs
done
```

### 第八轮四组全量结果

[服务逐场景记录](frontend-fe11-services.jsonl)的首行给出产物指纹和三组汇总，后 552 行按场景、视口和内核配对。六个主线提前结束反例只在 A 执行。下表按每组实际执行数计，三列互斥。完成观察表示探针到达终点，可能只断言了一个局部结果。明确差距是探针识别到缺少能力。失败包括断言不满足、超时及没有完整报告。失败行的 stage 是最后记录位置，不能单独据此认定根因。

| 组合 | 执行 | 完成观察 | 明确差距 | 失败 |
| --- | ---: | ---: | ---: | ---: |
| A 主线 + Python | 552 | 488 | 6 | 58 |
| B 重构 + Python | 546 | 539 | 0 | 7 |
| C 主线 + Rust | 546 | 461 | 24 | 61 |
| D 重构 + Rust | 546 | 490 | 24 | 32 |

- A、C 共同失败的有同账号回执、目标用量、连接管理、合并待办与任务窗口启动。W19-777.start 在 A、C 各 6 次未达到后续预期，B、D 各 6 次完成。A 还在计划上报与超时读回各 6 次、撤下待办 6 次、窄屏话题 2 次、窄屏上传和重启各 1 次失败。A 的 6 个明确差距是上报中提前结束。B 标准 228 次和重启与选择 12 次均完成。主线与分支的不同结果只适用于这些具体条件。
- B、D 共同新增的 7 次失败中，审批上下文各 6 次为真实回归 R50。另 1 次是 WebKit 桌面 task_views-parent-default，进程未产生报告，不能归为窄屏失败。第十轮两个后端分别按原脚本复跑该题，均完成 5 个检查点。没有证据证明原异常已彻底消除。
- C、D 各 24 次明确差距分为偏好、计划、上报、超时重读各 6 次。Rust 计划阶段及文本限制仍为 100 和 1000，缺少 500 和 4096 支持以及 planReportId、planIssue 对应行为。负向能力观察不能算业务成功。两组还各有 25 次共同失败。执行页回环 12 次见 H109。常用路径 6 次在[第三页](../../scripts/frontend_acceptance/common_paths_pair.mjs)记录 FE11.creation.cursorMismatch 后超时，W11-044 未按重复游标停止。排序 6 次是 H114 的旧拒绝预期，与正例分列。Firefox 桌面目录恢复各 1 次等待 batch 请求失败事件超时，原因未定。
- [连接排空对照](frontend-fe11-drained.jsonl)仅改变重启前的连接处理，A、B 各六次核验 W19-115，每次八个检查点。不能据此消除 A 的原始重启失败。

## 第九、十轮受影响场景

[复核脚本](../../scripts/frontend_acceptance/fe11_tail_services.py)逐个核对快照、构建、程序、实参、日志、场景集和结束状态。以 `--commit` 指定完整提交，`--binary` 指定该版 Rust 程序，再依次传 B 标准、B 补充、D 标准、D 补充四个目录。版本与 SHA-256 在各结果首行。

- [第九轮](frontend-fe11-ninth.jsonl)每端标准 54 项，覆盖双客户端、交互、计划和上报，另有 42 项待办。B 完成 94 项，Chromium 的两种视口在 W18-471 异步单题关闭失败。D 完成 78 项，18 项计划与上报差距仍在。
- W18-471 的桌面诊断中，确认发出一次对应关闭，未产生普通消息，服务端和回执符合预期。另一设备在约 3 ms 后仍显示上题，约 39 ms 后已显示下一题，期间没有补读。该现象可能影响立即取样，不足以解释两次原始失败。窄屏原因为待查。保留第八轮完成观察及后续反例，整体列为部分验证。
- [第十轮](frontend-fe11-tenth.jsonl)每端标准 36 项，覆盖双客户端和交互，另 12 项审批与表单。B、D 分别完成 48 项。两端的 W18-297 各三核两视口原题均到达同号断言。W18-471 所属场景这次也完成。第十轮未重做全套计划、偏好、断连和分页。

### 其他旧构建探索记录

收尾时停止本轮旧副本的后续调度，保留已写结果。第二轮 HTML 指纹 `63faad56` 的 Python 历史回放 2,497/2,556，记录 2,376 次 pass、121 次 ValueError。第五轮 HTML `6c3d4a0e` 的断言定位探索按 Chromium、Firefox、WebKit 分别记录 47、31、47 组，其中非零退出 7、6、8 组，Firefox 未跑完。第七轮 B 另一批标准 228 次完成，补充只记录 292/306，其中 12 次失败。没有把提前结束的回放、异常或缺失当作通过，也没有混入第八轮与后续两轮。
