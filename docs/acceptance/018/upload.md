# 018 附件、工程上传与并发发送

2027-01-01，批次 `6a8307a74bd44900a0c20c5c0cc4cd73`。[四个来源](../../../integration/batches/018.json)固定为 main `69cb0b49`、前端 `964504b3`、后端 `974c4124`、联调装配 `060e72cb`。新增观察器只在隔离夹具副本中执行。原版与新版分别使用各自构建页面。A、B 从同一固定 Python 源码启动，C、D 分别启动所选组合的 Rust 单文件。

[017 原判与补测](../../issues/recheck-upload.md)、[017 目录证据](../017/upload.jsonl)、[首报](../../issues/initial.tsv)和[追加报告](../../issues/additional.tsv)继续保留。018 的同名场景使用新产品与新夹具，不能给 017 的无报告、失败和缺少原生次数补记通过。

## Python 对照

[A 组](upload-A.jsonl)和 [B 组](upload-B.jsonl)各通过 48/48。每组六个双设备先导、六个附件全流程、十二次并发发送、十二次禁止发送和十二次登录失效。行 1–6 是双端先导，行 7–12 是附件全流程，行 13–24 是点击发送和拒绝回车，行 25–36 分别是读取和首件上传失效，行 37–48 是回车发送和拒绝点击。各组实际 H086 均声明支持串行，未在正式候选中观察到该声明为假或缺省。

两组附件每次选择器均 21/21，取消后明确重试均收到 409，最终保留先前完整原件。每次混合发送对应唯一原生启动。A 的 WebKit 桌面和触摸都通过 W16-092.png 后的选择器和页面检查。两次采样均无横向溢出，控件完全在视口内。本轮没有重现首报的布局异常，无法据此确认首次触发原因或给历史失败销号。

两组均无页面异常。另有 A 28 次、B 31 次控制台错误。按本机私有轨迹，A 28 次和 B 28 次在同设备的 401、409、422 响应后 100 ms 内出现，时间接近不证明因果。B 在 Chromium 双设备先导桌面、触摸和拒绝回车触摸另各一次，分别在 2321、923、809 ms，位于初始化 H027/H028 的请求与 200 回执之间。原轨迹没有保留控制台正文。

## Rust 对照

[C 组](upload-C.jsonl)与 [D 组](upload-D.jsonl)独立执行，各通过 48/48。行号与 A/B 一致。每组 36 次发送能力或过期对照都观察到 H086 串行声明。两组各 6 次混合发送均有且仅有一次同号启动，主动取消后均需用户重新选择才能继续。无页面异常，C 26 次、D 27 次控制台错误均在同设备的 4xx 响应后 100 ms 内出现。

两种后端有一处可见差异。完整暂存后、最终改名前取消时，C/D 的重试收到 201，最终只有重试文件对应的完整内容。A/B 的 409 对应已经落盘的首件。W16-191 要求停止后续件并提示核对目录，W16-192 要求明确重选时禁止覆盖。四组均无自动重试、部分文件、错目录文件或覆盖现象。未以取消结果推断所有取消时点都能撤销远端写入。

INT-029 在 C WebKit 双视口与 A 一样通过页面末尾检查，选择器均为 21/21，切换次序与实际文件一致。四组 192 条记录包含 24 条重复先导和 168 条上传相关输入，不折算为 192 项新交互覆盖。被动清退、真实故障丢包和完整工程验收需看各自独立证据。

下表按 168 条上传相关输入中独立请求的终态统计，单列主动取消，未含下文目录专项。每组 18 个 H096 分别来自 12 次并发发送和 6 次混合消息发送。

| 组合 | H101 201 | H101 409 | H101 422 | H101 401 | H101 主动取消 | H096 200 | 同号原生启动 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 48 | 18 | 6 | 6 | 6 | 18 | 18 |
| B | 48 | 18 | 6 | 6 | 6 | 18 | 18 |
| C | 54 | 12 | 6 | 6 | 6 | 18 | 18 |
| D | 54 | 12 | 6 | 6 | 6 | 18 | 18 |

## 验收条件

[独立入口](../../../integration/upload_018.py)对来源、运行夹具、H086 调用归属观察器和附件夹具校验摘要。复用了已交接的移除输入 `44429c9f`，加测发送前后尺寸、选择器次数、页面错误发生时最后一项断言、取消后重选回执与实际字节。原版主线两批之间的 `7f3838dd` 改了操作回执等逻辑，未见附件布局专门修复。Rust `1081c5af` 在打开临时文件、分块写入和改名前补了可写性校验。目录变更用例不能证明凭据或身份在上述三个时点失效时也已正确拒绝。

每组每个内核与视图先做一次双设备 `clients` 先导。Chromium 158.0.8127.18、Firefox 159.0、WebKit 27.2 分别使用桌面鼠标 1360 × 840 和触摸模拟 390 × 844。合成登录、单独数据库、动态回环 HTTPS/WSS、合成 SSH/SFTP 及原生协议替身均在私有目录。未连接真实用户会话，未验证真实手机、外部 Linux 或 Windows SSH、真实账号撤权。

| 关联与入口 | 实际动作和必须同时满足的判据 |
| --- | --- |
| INT-008、INT-029 · F13-012、F13-020 · `uploads` | 在合法目录中分别于上传回执和暂存时移除图片、文本，核对草稿和进度。涉及 W16-228～230。根目录不允许工程上传。实际点选当前、只读和根目录会话，按 0、1、2、0、1、0 核验 H086 与正文。取消后真实重试，201 时必须为重试文件，409 时必须保留首件。四份工程文件字节正确、保护文件不变、错误目录为空、无残留。最后混合发送一次，两份文本和解码图片均匹配。W16-092.png 后仍要检查选择器和页面错误，并核对 H096 与同号原生启动。 |
| INT-041 · F11-023、F12-013 · `live-button`、`live-enter` | H101 已由服务保存并返回 201，浏览器回调暂缓。进度可见时点击、触摸发送或按 Enter，按 H086 的 serialMessages 声明核对 followCurrent，以 canSend 判断发送权限。核对 W17-218～220、H086 新读取、H045、H067、H096 单次确认和唯一同号原生启动。检查已保存文件字节，放行迟到回调后保留停止提示，无重放。 |
| INT-041 拒绝对照 · `denied-button`、`denied-enter` | 仅在浏览器发送前的 H086 成功响应中将 canSend 收紧为假。要求失败气泡、原文、警报和停止提示，H096 与原生调用均为零。此项是注入拒绝的客户端反例。 |
| INT-067 · F11-026 · `settled-control`、`settled-upload` | 历史行及正文可见，读取完成且在目录刷新调度窗口内没有新读取后选择两件。区分选件前的独立 H086，分别在目录核验或首件派发前仅清除本合成会话登录。前者核对 H086 401、零 H101，后者核对唯一 H101 401 及 W16-214。两者均检查真实 H027 匿名、登录入口、工作台撤下、无第二件、无发送和落盘。两个 018 前端的 schedule 仍使用 250 ms。该条件仅验证前置读取已隔离的路径。 |

[页面取证](../../../integration/upload_018_probe.mjs)与[导出器](../../../integration/upload_018_results.py)分别记录操作和整页网络。每条以 `batch`、`run`、`attempt`、`group`、`case`、`engine`、`view` 定位。按 `checks` 读取已完成断言。失败后的未执行项不计。仅当 `passed` 为真且尝试记录、基础结果、浏览器原报、成品文件、附加断言和整页轨迹一致时才记通过。

- `http` 每项依次为单次执行内的相对毫秒、设备序号、事件、请求序号及接口或响应码。失败事件没有状态码。按设备与请求序号匹配。主动取消 H101 的失败事件也保留。全页 `events` 另列控制台、页面异常和 WSS 帧等事件的数量，不能用控制台计数推断具体错误。
- `trace` 记录选件相关请求的局部序号、接口和状态。空状态为发起。成功场景会对照全页中同一段请求和响应，禁止用选件前发起的迟到读取代替后续核验。
- `attachment.errors` 仅留错误分类、相对毫秒、已完成断言数、当时是否已通过图片校验。`landing.saved` 由最终字节独立编码，和 `attachment.retry` 对照。0 表示未证实对应字节。没有 `verified` 不推断原生后置成功。

## 重放

使用[锁定环境](../../../integration/README.md)，M 指向已核验的 018 矩阵。D 为仓库 `.local` 下新建的权限 0700 私有父目录。每个组合及复测单独执行，保留非零退出目录，禁止覆写。示例选择 A。

```sh
P=integration/batches/018.json
G=A
python -EsB integration/evidence.py "$P" "$M" "$G"
python -EsB integration/upload_018.py "$P" "$M" "$D/first-$G" --groups "$G" \
  --engines webkit chromium firefox --cases uploads live-button denied-enter \
  settled-control settled-upload live-enter denied-button
python -EsB integration/upload_018_results.py "$M" "$D/upload-$G.jsonl" "$D/first-$G"
```

测试入口与页面探针 SHA-256 前缀为 `4e02a9e9169a` 和 `3a27a5e83f9c`，配对执行器 `c33f835506ac`，轨迹夹具 `122cccd59296`。首次开发调用缺少绑定参数，在创建运行记录前退出，修正调用后以新目录开始首轮。未启动的开发调用不计候选结果。

## 目录保护专项

[目录入口](../../../integration/upload_018_paths.py)复用 017 [逐件核验和目录切换](../../../integration/upload_precondition.py)的合成服务与浏览器断言。每次执行前复核原 Python、JS 生成结果摘要。仅在测试观察器中追加读取发起时的已送件数和选择事件数。沿用单独网络命名空间、临时目录及合成 SFTP，禁止借用实际 SSH。命令须能使用 bwrap。

- INT-054 核验已看到变化、目录返回原路径、用户主动重选、超限确认失效与取消。未重选时新目录应保持空，真正重选后只允许一份原件落入新目录。
- INT-055 在同一会话扣住真实控制回执，或在 HTTP 请求发出后暂缓转发，再切换工作目录。服务应拒绝旧版本并返回 409。首件已经成功时只允许原位置保留首件。另有稳定、超限、停止、丢回执、客户端收到无效版本及移动视口对照。
- INT-056 按选件动作逐件判定。每个 H101 前都须有对应选择次数、已送件数、目录及未配对操作列表的 H086。全局刷新、上一件发出的迟到响应都不能填补本件缺口。每条 `client.transport.controls` 依次表示序列下标、读取发起阶段、是否伴随操作列表读取、已派发文件数、选择次数。另核对每个 201 回执、完整原件、无错目录或临时文件、无原生任务和交互应答。移动视口仅在浏览器内切换尺寸。
- [导出核验](../../../integration/upload_018_paths_results.py)按独立目录核对逐项开始与终态、日志摘要、资产、服务与原生调用次数。复验和失败都放单独目录。失配时不将基础浏览器通过记作专项通过。

```sh
python -EsB integration/upload_018_paths.py "$P" "$M" "$D/paths-$G-desktop" "$G" chromium desktop \
  stable visible late transit reselect cancel afterFirst visibleAfterFirst between overflowTransit \
  holdVisible stop lost badVersion oldMissing returned holdSame transitSame
python -EsB integration/upload_018_paths.py "$P" "$M" "$D/paths-$G-touch" "$G" chromium touch mobile mobileMove
python -EsB integration/upload_018_paths_results.py "$M" "$D/upload-paths-$G.jsonl" \
  "$D/paths-$G-desktop" "$D/paths-$G-touch"
```

### 目录逐次结果与归属

目录驱动 `dc80182f68b0`，生成的浏览器脚本 `a0df8eb7f024`、合成服务脚本 `51cac967681e`。首轮每组 Chromium 桌面 18 项，触摸 2 项。行号按上面命令顺序。

| 组合 | 通过 | 观察 |
| --- | ---: | --- |
| [A](upload-paths-A.jsonl) | 20/20 | 11 次 201，5 次 409，只有明确重选才在新目录写入 |
| [B](upload-paths-B.jsonl) | 20/20 | 与 A 相同，逐件核对完整 |
| [C](upload-paths-C.jsonl) | 19/20 | 第 8 行 visibleAfterFirst 未到放行，第二件已派发。只观察到原目录首件，未完成最终存储核验 |
| [D](upload-paths-D.jsonl) | 19/20 | 第 7 行 afterFirst 放行后等待工程入口重新启用超时，未完成第二件判定和最终存储核验 |

[原样重放](upload-paths-repeat.jsonl)共 4/6。C 先执行 visibleAfterFirst、afterFirst、between，D 先执行 afterFirst、visibleAfterFirst、between。两组 afterFirst 均在生成的浏览器脚本第 569 行超时。最后通过标记为 INT.destination.before，状态提示已经出现，随后等待的是可用的工程上传控件。首件已发出，暂缓了 3 或 4 个 GET。没有完成浏览器回执和最终双目录检查，不能按首件成功或错误目录落盘定性。

[附加调用观察](upload-paths-observe.jsonl)共 2/4，保留原先按同一微任务是否连读操作列表来选择 H086 的逻辑。两组均按 visibleAfterFirst、afterFirst 顺序执行。观察器独立计数真实 readProjectDirectory 与 readCommandControl，在状态提示出现后另查逐件读取。两条失败都停在新增的 INT.destination.owner，后续控件、回执和最终文件未验证。

- C afterFirst 中已启动两次目录读取，第二次没有交回结果。另有一次命令刷新。仅靠同地址回复数量不足以证明第二件核验完成。
- D visibleAfterFirst 暂扣时只启动过一次目录读取，另有两次命令刷新。该次旧筛选器实际选中非第二件的 H086。新旧页面均可能出现伴随读取，不能把未在同一微任务看到操作列表当作目录读取的充分条件。首报缺少调用记录，不能把每次超时都归于同一原因。

[逐件归属对照](upload-paths-owner.jsonl)共 4/4。[诊断入口](../../../integration/upload_018_owner.py)仅改变浏览器夹具的暂扣位置，等第二次真实目录核验解析出目标、代次、会话及版本后暂扣，不改变服务回执。保留原有用户可见检查、双目录落盘、HTTP 头和错误码断言。两组 visibleAfterFirst 都只提交首件，收到 201，另有两次命令刷新。两组 afterFirst 都收到 201、409，另有一次命令刷新。四次都只保留原目录首件，草稿不变，未启动任务。

`owner.reads` 依次记录读取发起时已送件数、选择次数、返回时已送件数、上下文与版本是否全部相符。`owner.heldAt` 表示旧观察器选择响应时已经发起的目录读取次数。最早 C 逐件入口 `82da15a9cafb`，扩展到 D 和旧判据观察后为 `eb277b506933`。C、D 逐件浏览器脚本摘要均为 `f7c1a0a1e606`。首轮、原样复测和两种夹具对照分别保留，不能拼接成整批通过。当前应归联调工具修订，未发现可确认的产品错写。INT-054/055 保留 017 的关闭依据，018 全量回归仍须单列，INT-056 不据本次直接销号。

```sh
python -EsB integration/upload_018_paths.py "$P" "$M" "$D/repeat-C-desktop" C chromium desktop visibleAfterFirst afterFirst between
python -EsB integration/upload_018_paths.py "$P" "$M" "$D/repeat-D-desktop" D chromium desktop afterFirst visibleAfterFirst between
python -EsB integration/upload_018_paths_results.py "$M" "$D/upload-paths-repeat.jsonl" "$D/repeat-C-desktop" "$D/repeat-D-desktop"
python -EsB integration/upload_018_owner.py "$P" "$M" "$D/watch-C" C --observe-original
python -EsB integration/upload_018_owner.py "$P" "$M" "$D/owner-C" C
```

D 的两种观察分别在新目录指定 D。各自的 `diagnosis.jsonl` 已由目录导出器重读，保留所有失败。以上 14 条复测与观察另计，不增加首轮 80 条分母。

## B 组初始化控制台线索

[固定分类](upload-console-B.jsonl)与[静态资源补采](upload-asset-B.jsonl)都按 Chromium 桌面先导、触摸先导、桌面拒绝回车、触摸拒绝回车顺序执行，各 4/4 完成原功能断言。单独统计这 8 条诊断，不替代首报。

[分类观察器](../../../integration/upload_018_console.py)的首条在 866 ms 捕获静态资源网络错误，随后 16278 ms 的 409 来自 API。另有一次触摸先导 API 409。两次拒绝回车均无控制台错误。[资源诊断](../../../integration/upload_018_asset.py)仅接受当前成品资源路径的摘要和固定网络类别。独立补采中两个先导各有一次 API 409，没有再出现静态资源错误，仍未确定路径和错误码。不能认定前三次控制台错误与补测同因，也未证明发生登录或上传故障。

```sh
python -EsB integration/upload_018_console.py "$P" "$M" "$D/console-B" B
python -EsB integration/upload_018_asset.py "$P" "$M" "$D/asset-B"
```

本次 `test_upload*.py` 共 89 项通过，包括 14 项针对 018 夹具、证据脱敏、过期回执和错误目录的独立检查。Ruff 与页面探针 Prettier 检查通过。工具自测不计入产品验证。
