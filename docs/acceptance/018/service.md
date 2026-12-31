# 018 服务对照与独立读回

以 [018 固定提交](../../../integration/batches/018.json) 为准，矩阵号 `6a8307a74bd44900a0c20c5c0cc4cd73`。主线 `69cb0b49` 提供 Python 对照源码、原版 Web、测试及产品定义。新版 Web 来自 `964504b3`，Rust 服务、合成 SSH 端点和差分脚本来自 `974c4124`。装配框架为 `060e72cb`。每份摘要分别记录实际二进制、Web 和驱动。

## 复验入口

准备主线锁定 Python 3.13 虚拟环境的 `PY`、完整矩阵根 `M` 和只读 Playwright 缓存。在联调仓库根目录运行，每次使用新目录。两组服务可以错峰，四组合约对照亦可用 `--groups A B C` 和 `--groups D` 分开运行。

```sh
D=$(mktemp -d "$PWD/.local/service018.XXXXXXXX")
"$PY" -EsB integration/service_018.py "$M" "$D/C" --pair C
"$PY" -EsB integration/service_018.py "$M" "$D/D" --pair D
"$PY" -EsB integration/service_018_contrast.py "$M" "$D/contrast"
```

- [服务驱动](../../../integration/service_018.py) 在新目录分别复制测试依赖，离线安装浏览器驱动。每项沿用原 `rust_regression.py` 的独立网络命名空间、临时库和主目录，串行执行。只给子进程的用例选择器补登记 `first_identity` 和 `import_recovery`，原脚本、认证、程序、静态资源和凭据版本检查不变。
- 先用 `evidence.context` 和 `checked_group` 验证冻结来源与成品，再将 Rust 提交、对应 Web 提交和 `backend/build-evidence.json` 实际摘要传入原 `--matrix-source`。它在测试前后核对同一产物。原 `rust_matrix` 标记清单修订 `8e1e7347`。已核对 HTTP、WSS、H 映射、F24 和任务五个输入与本批主线逐一相同，归档保留原标记。
- 每项的 `captures` 仅表示被 `rust_contract` 观察并记录的动作。原版 `read_capture` 复核脚本、服务摘要和成功状态码。浏览器、子进程或原始流量可能无采样，不能据此推断未访问或已全面通过。未完成运行仅保留原日志及 `interrupted.json` 的未核验文件摘要。
- [四组直接对照](../../../integration/service_018_contrast.py) 分别运行四个成品，固定请求入口和合成数据。INT-036 对 H065 和归档会话 H097 同测正常多页、空标识、重复游标、纯空白。响应的 `displayIds` 只计两个有效条目中展示名直接等于标识的数量，实际渲染须另核。INT-042 只在已停机的合成副本内准备五个条件，每次重新认证、验证新连接代次、H068 正常读回、三张表不变及无原生归档和响应。`matchesExpectedRead` 保存历史 007 比较口径，当前读回以 `matches017Decision` 为准。

## 四个成品的接口差异

[逐项证据](service-contrast.jsonl) 共 20 行。逐一核过 [本批矩阵](matrix.json) 及原始输出摘要。前一进程执行 A、B、C，因下列 6 个差异非零退出。D 独立进程完成。两个入口与五个重启副本均已实际执行。

|问题与条件|A、B 的 Python 成品|C、D 的 Rust 成品|
|---|---|---|
|INT-036，H065 和 H097 正常分页、隐藏项、缺失或空值|均 200，共两个有效模型|相同|
|INT-036，加入空串或纯空白标识|两种输入均多返回 1 个无效项|两种输入均过滤，保留 2 个有效项|
|INT-036，两个有效模型分别缺展示名、展示名纯空白|直接返回标识作为展示名的数量为 0|均回退为标识|
|INT-036，重复游标|均 409|均 409|
|INT-042，H054 正常、缺批次、少成员、摘要损坏、恢复|200、404、404、**200**、200|200、404、404、**404**、200|
|INT-042，每次 H068、操作表和原生副作用|均 200，三表无变化，原生归档和响应均零次|相同|

两类输入在相同 Web 的 A/C 与 B/D 之间出现相同的服务差异。主线需修订 Python `provider_models` 的过滤以及损坏批次的完整性校验。A、B 仅有一位已跳过的成员时，摘要损坏仍收到完整旧回执。Rust 本次读回符合 [017 产品决策](../../issues/017-decisions.md)，这组实测未核对两个 Web 的无效提交控件、404 后人工提示、旧回执消失和阻止重投，两个问题继续保留。

定位时按上述提交查看源码。主线 `backend/codex_rc/usage.py` 中 `provider_models` 只判断标识是否为字符串，Rust `rust/src/catalog/models.rs` 的 `visible_model` 在第 54～70 行检查去空白后的值。主线 `backend/codex_rc/server/operation_batches.py` 的 `record` 第 147～178 行核对权限、成员数、顺序和受理状态，无法独立确认已跳过成员的清单完整性。Rust `rust/src/operations/batch.rs` 第 477 行另调用 `check_manifest`。

## 迁移、身份与回退

C、D 的 `package_info` 均通过原程序自述与构建回执交叉检查。两组 `first_identity` 均按固定脚本的四个入口完成，`import_recovery` 均有以下 14 份独立合成目录的通过记录。

|问题|实际已执行的分支|边界|
|---|---|---|
|INT-037|late_notice、scan_notice、withdrawn、exercise|通知与读取交错、撤回及首次确定身份。核对同一代次正式偏好和 WSS 更新、迟到的临时结果被拒、旧授权不变及真换号作废连接。|
|INT-016|retired、switched、legacy、explicit_legacy、legacy_stop|缺证明时收到待验证状态，普通读取和已认证工作台不能自动连接。显式重连后的认证、后续登录与重启单列，主动断开单列。|
|INT-016|enabled、key、identity、pin|完整授权按原策略恢复，分别核对密码、专用密钥、账号变化、SSH 主机身份变化。|
|INT-016|revoked、disabled、stop、forgot、replaced|撤权、禁用、显式断开、遗忘或替换凭据不得沿用原授权恢复。|

迁移脚本先用 Python 建立真实合成记录，隔离导入 Rust 后由原所有者重新登录。每项检查没有额外的原生恢复、启动或交互响应。另用迁移前备份回放 `legacy` 和 `revoked`。前者检测新验证导致的冲突并保持隔离，后者同步撤权后复核 Python 无旧授权。未据此认定整套发布包回退、实际 SSH 设备或 Web 提示通过。

## 补充终端对照

[终端入口](../../../integration/service_018_terminal.py) 使用相同矩阵校验。入口接受 `--engines webkit` 或 `--engines firefox`，通过底层 `--case` 仅选替换或粘贴，先执行原输入，再单独观察。若 Python 提前中断导致未执行 Rust，另启独立 `--candidate-only`，首轮不补写。

```sh
"$PY" -EsB integration/service_018_terminal.py "$M" "$D/C-terminal" --pair C
"$PY" -EsB integration/service_018_terminal.py "$M" "$D/D-terminal" --pair D
"$PY" -EsB integration/service_018_close.py "$M" "$D/C-close" --pair C
"$PY" -EsB integration/service_018_close.py "$M" "$D/D-close" --pair D
```

`sockets` 依次为原等待是否干净结束、通道错误次数和实际关闭标志。观察到错误后关闭仍记异常。`originalPaste` 在合成粘贴事件补入测试文本前检查原构造器是否保留输入，每个元素代表一次事件。独立 SSH 夹具只比对预期字节和次数，归档不含任何终端内容。

[C 原版 Web](service-terminal-C.jsonl) 和 [D 新版 Web](service-terminal-D.jsonl) 各保留五次运行。每个组分别调用本组 Web 的 Python 源码参考服务和本组 Rust 单文件。浏览器采用 375 × 812 触摸模拟。

|场景|Python|Rust|终端侧复核|
|---|---|---|---|
|INT-026 WebKit 原始替换与单独观察|C、D 均完成，观察均为 [1,0,1]|C、D 均完成，观察均为 [1,0,1]|旧桥关闭，按钮禁用，接入新实例入口可见。5 次探测、1 个 PTY，无额外创建、写入、结束或自动重接。|
|INT-027 Firefox 原始合成粘贴|C、D 均在首次取消前等待确认超时|两组首轮均未到达，独立重放原输入各在同一步超时|没有得到完整的原始输入后置检查。|
|INT-027 Firefox 补足事件数据|每组 5 次原始构造均无数据，补足后均通过|相同|逐项检查未确认无输入、取消不写偏好、确认后写入次数、终端实际字节、另一端修改和重载。|

Rust 候选含 `f2e05287` 的 PTY 断开后关闭握手修订。本批同输入未再出现历史通信错误。Firefox 另修的是夹具注入，未修改终端页面或认证流程。真实设备的系统剪贴板和长时间占用未作验证，原始失败仍使终端总入口非零退出。

另在 [C](service-close-C.json) 和 [D](service-close-D.json) 重放一次 WebKit 替换。两侧分别从登录页加载前检查到浏览器关闭，`pageerror`、控制台 error、终端通道 socketerror 计数均为 0。旧桥再次正常关闭，保留原来的实例替换、探测与只读检查。以上证明这组隔离交互的实际结果，尚未测量长期资源趋势。

## 两组各 26 项原始服务进程

|组别|测试记录|退出为 0|各项用时之和|Python / Rust 有成功模型校验的 H|同一 H 两侧均观察到成功|
|---|---|---:|---:|---:|---:|
|C|[原版 Web](service-C.json)|26/26|969.8 秒|54 / 56|53|
|D|[新版 Web](service-D.json)|26/26|976.6 秒|54 / 56|53|

两份结果分别执行，均记录 607 个按用例、H、服务、分类及状态码去重的组合。6 个 H 含不能单独归给某一侧的成功样本，保留在 `mixed`。两个组的 `results.http` 相同。按分布还原原脚本的 52 份 JSON，逐一核回 SHA-256。`package_info` 仅核验程序和资源，没有 HTTP 采样。返回非成功 HTTP 状态可能是用例专门构造的拒绝条件，进程退出 0 也不能推出两种服务对同一输入返回完全相同。

- 双端交互、控制和重连覆盖 `pending_revisions`、`live_scope`、`live_reconnect`、`order` 和 `plan_tool`。另有 `management`、`models`、`native_identity`、`account_transition`、`credential_setup`、`revocation`、`recovery_proofs`、`catalog_attachment` 和 `project_boundary`。
- 两组的 `python_import` 均逐一完成 Python 库版本 21 至 25 的导入、隔离、显式释放和回退检查，并执行权限变化和不可导入输入的拒绝路径。INT-016、INT-037 的另两项分别见上文。
- `late` 两组都完成 Python 与 Rust 的 Chromium 正常领取、隐藏、关闭、超时、登出、换号以及双方独立读回。仍保留 [INT-038 原始早退](../../issues/recheck-late.md)，本轮正常结束不能解释历史取消的触发源。
- `terminal_browser` 在两组各自的 Python、Rust 实例上分别完成 Chromium mobile、panes、inspect、paste、replacement。另六项 `terminal`、`terminal_input`、`terminal_observations`、`terminal_poll`、`terminal_slots`、`terminal_transport` 逐侧检查 14 种状态。全部使用隔离 SSH 夹具。
- H101 上传撤权发生在首块写入后。两组都执行 `974c4124:scripts/test_rust_project_boundary.py` 第 370～401 行。Python 返回 503 和 `HTTP_503`，Rust 返回 403 和 `HTTP_403`。两侧都只开始偏移 0 的写入，目录文件集合未改变。测试脚本明确允许这个差别，服务端仍需核对错误码契约及 Web 的重试提示。仅 Rust 另做了短写，返回 503，不能把短写当作两侧撤权结果一致的证据。

本节仅对应 24 个已注册套件及两项补登记。其余 201 个常规套件和 10 个自带隔离要求的套件不计入本节，后续另行核对。不把静态 Web、Python 源码参考服务、四组单文件或真机结果互相替代。

## 同一输入的逐步补查

各命令独立执行，使用不同结果目录。报告里的 `exit` 是对应原测试进程的退出值。若产品决策、页面或跨服务一致性有差距，上层进程仍返回非零，按 `accepted` 或 `matched` 复核。

```sh
"$PY" -EsB integration/service_018_interactions.py "$M" "$D/C-held" --pair C
"$PY" -EsB integration/service_018_interactions.py "$M" "$D/D-held" --pair D
"$PY" -EsB integration/service_018_import.py "$M" "$D/C-import" --pair C
"$PY" -EsB integration/service_018_import.py "$M" "$D/D-import" --pair D
"$PY" -EsB integration/service_018_ui.py "$M" "$D/ui"
```

### H091 和 H092 的未核实交互

[C 实测](service-held-C.json)和 [D 实测](service-held-D.json)均逐项重放原 `pending_revisions`。只在私有脚本通过旧键拒绝和原生计数断言之后输出两个状态码及新增原生响应数。会话身份暂不可核实时，合成 `thread/read` 返回另一会话，扫描记录一个不可读项。两侧均隐藏旧键和正文。H091 此时 Python 404、Rust 503。H092 随后尝试用旧键提交，双方均为 HTTP 200、业务态 rejected、原生响应增量 0。恢复正常读取后原键重新出现。该差距及前述 H101 需要核对错误码契约和可重试条件。

### INT-016 的真实导入与页面

F07-020、F07-021，W06-174、W06-177。使用 [C](service-import-C.json) 和 [D](service-import-D.json) 各自导入后的 Rust 服务。沿用旧库 `legacy` 的认证、主机连接次数和登录检查，将一次显式重连改由 Chromium 页面操作。

两组首次均离线。详情接口均收到 `import_verification_required`，界面均为「连接已结束，请重新验证」，未见「导入后需验证此连接」。两组点击前均无 H075，操作后各发一次，返回 202，回执与服务端最终操作号一致，页面重新在线。无额外写入或页面异常。两版 Web 均需补足原因提示。

### INT-036 和 INT-042 的成品页面

[页面证据](service-ui.jsonl)使用 A、B 的成品静态资源，对应 C、D 的 Web 摘要逐一相同。每次独立用 Chromium 和对应版本的工作台夹具，模拟 H065、H097、H054 和写入回执。这一节只判界面，不证明真实服务收到写入。真实接口见上文四组直接对照。

|检查|A 原版 Web|B 新版 Web|
|---|---|---|
|F19-007 新建和既有会话，正常改用另一个有效模型|每个入口各一次模型 PATCH，纯空白展示名未显示标识|每个入口各一次有效 PATCH，展示名回退为标识|
|相同目录同时含空串、纯空白标识|新建暴露 1 项，既有会话 2 项。精确选择纯空白值后每个入口各发一次带纯空白模型的 PATCH|两处均不含这两项。新建沿用设备默认，已有会话保持原模型，模型 PATCH 均为 0|
|F10-031、F10-036，W10-163～165，已收到三种结果后 H054 变为 404|「暂时无法核对原批次，请稍后再试。」且 3 条旧回执仍可见|「无法核实批次，请人工核对」，旧回执 0 条|
|再次核对同一批次恢复 200|未确认项在 404 后仍锁定，恢复时重新显示确认项。整段 2 次读取、1 次归档|相同|

保留三次夹具修订轨迹。[首轮中断](service-ui-interrupted.json)在 A 首例完成后将进程对象传入 JSON，序列化失败，其余 9 项未运行。首例计数从原日志核回，原浏览器退出码未知。后续仅序列化退出码。[第二轮](service-ui-attempt2.jsonl)发现纯空白参数可匹配有效模型的空白标签，A 新建选中值不符，既有会话的零写入也不足以说明拒绝。[第三轮](service-ui-attempt3.jsonl)改用精确值并核读，在 B 已过滤无效项时错误要求既有会话清空原模型，保留该断言失败。最终用例在没有无效选项时分别核对设备默认及既有会话原模型，并独立计数请求中的纯空白标识。四次不可合并统计。
