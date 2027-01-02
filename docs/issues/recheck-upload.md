# 上传期间发送、登录失效和并发读取复验

2027-01-01 · 工具已修订，保留五项原判，等待正式候选回归。[017 固定提交](../../integration/batches/017.json)对应[四组成品](../acceptance/017/matrix.json)，批次 `885c89fee5e7455da4dad41d611eb751`。以下为该基线的独立诊断，未改动产品、017 批次或历史证据。

## INT-041 · F11-023、F12-013，W17-218～220

[首报第 42 行](initial.tsv#L42)、[017 旧断言](../acceptance/017/writes.jsonl)与[串行对照](../acceptance/017/serial.jsonl)分别保留。C/D 两个发送入口共 24 次无有效原报。强制串行对照四组 48/48，不能据此补记原报通过。

- 旧 [select_writes](../../integration/current_receipts.py) 在 C/D 调整了 H101 成功路径，未同步改变普通消息的判据。017 前端的 `delivery_fixture.mjs` 仅在 Python 或显式串行验证时允许 `followCurrent=true`。C/D 也返回支持串行的 H086 和有效输入版本，旧拦截器会拒绝正确的 H096。原夹具在点击前创建独立响应等待，先等页面收到回执，另一个等待超时可导致 Node 未处理拒绝。
- 本轮 C Chromium 桌面原样重放按钮、回车两次，均未取得浏览器报告。第二轮加[通用轨迹](../../integration/replay.py)后，先导通过，两项均退出 1。按钮 H101 请求 26 返回 201，H096 请求 31 报失败。回车分别为 29 和 38。两例均有 Node 超时和未捕获错误，Python 在 `runtime_pair.py:102` 报无报告。轨迹 SHA-256 分别为 `15e0a134cf61ab287e979eb62c17d0a17f3b7af8b982afba2ca57d7c4da20245`、`d3eb3420730ae08e552a3e3d1cb38991c997351ebf1556bedf0d027319392c37`。没有替其他无轨迹首败补定同因。
- 新[浏览器夹具](../../integration/upload_recheck_pair.mjs)使用首个有效 H086 的真实声明，在发送时重新核对代次、目标、会话、能力及输入版本。串行能力决定是否发送 `followCurrent`。发送许可由 `canSend` 决定。四组均实际声明串行。缺省和关闭串行时省略字段的条件只做了[独立断言测试](../../integration/test_upload_recheck.py)。
- 保留 H101 真实 201，暂缓回调。进度可见时以按钮或 Enter 发送纯文字，核对 H086、H067、H045，H096 只有一次且回执为 confirmed。[合成目标](../../integration/upload_recheck_pair.py)核对操作号与唯一一次原生启动相同、内容无附件、追加和中断均为零。发送完成后上传停止一次，放行迟到回调，界面提示核对目录且不重发。最终仅一份指定文件，逐字节一致。
- 禁止对照仅在浏览器发送前复核时把成功读取的 `canSend` 收紧为假。用户仍可看到唯一失败气泡和原文、警报以及上传停止提示。H096 和启动、追加、中断均为零，已真实上传的单件仍须字节一致。该对照未执行真实账户撤权。

## INT-067 · F11-026，W16-214

[旧输入](INT-067.md)在选件前使登录过期，不能证明触发了上传。本轮用 017 前端原始 `expired` 入口和通用轨迹单独重放。C/D Chromium 双视图的双设备先导 4/4，四次旧输入都在 W16-214 失败，均未发出 H101。表中为本次浏览器内的请求序号及轨迹 SHA-256 前缀。被其他读取抢先的输入不能用于判定首件上传拒绝。未执行的后置验证保持未知。

| 组合与视图 | 实际 401 | 随后 H027 | 轨迹摘要 |
| --- | --- | --- | --- |
| C 桌面 | H086 第 25 号 | 第 26 号 200 | `2e48337416d8` |
| C 触摸 | H086 第 25 号 | 第 27 号 200 | `6f76af62812b` |
| D 桌面 | H045 第 24 号 | 第 25 号 200 | `9e62ec3a7e6c` |
| D 触摸 | H086 第 24 号和 H045 第 25 号 | 第 26 号 200 | `a1d73c2dd04a` |

新用例用两个合成文件，只清除本测试上下文的登录 Cookie，401 与 H027 来自服务。

1. 在选件后的 H086 目录核对之前失效。核对本次 H086 返回 401，H101 为零。仅此路径不能记为 W16-214 首件上传拒绝。
2. 等 H086 成功，首个 H101 真正发出前失效。必须见到唯一 H101 的 401 及上传回调，第二件和自动重试均未派发。
3. 两条路径都检查一次过期事件，H027 返回匿名、登录入口出现、工作台撤下。另验无 H096、无原生启动或追加、无文件或临时残留。请求对象与响应一一对应。

`expired-*` 保留没有独立刷新的严格序列。额外 H086、目标请求没有响应、出现无关 401 都不能通过。C/D 首次四组执行保留 8 个失败，其中 C Chromium 桌面与 D Chromium 触摸记录到了 H101 请求却没有它的回执。D Firefox 触摸的读取失效只看到 H027，无法证明命中 H086。另 5 个失败均有额外 H086，包括 C Firefox 触摸一条未观察到响应的读取。这些输入不足以认定接口正确或错误。

`scoped-*` 增加选件前同址命令读取，使用 017 前端的 `upload-observer.mjs` 核对每次调用者及作用域、目录版本和返回顺序。独立刷新必须全部成功，真实请求及其状态必须和调用记录同时吻合。页面、回调和文件断言照常执行。探针对挂载适配器的观察仅用于分辨调用方。严格序列与有独立刷新的补测分别统计。

## 逐次证据

[去敏记录](recheck-upload.jsonl)按执行目录分别导出。每个输入使用独立数据库、合成账号及 SSH/SFTP 根目录、临时 HOME、动态回环端口和新浏览器上下文。先导使用两个设备。A/B 调用固定 Python 源码及构建页面，C/D 使用对应 Rust 单文件。浏览器为 Chromium 158.0.8127.18、Firefox 159.0、WebKit 27.2，桌面 1360 × 840，触摸模拟 390 × 844。未测真实手机和外部 SSH 目标。

| 行 | 输入 | 结果 |
| --- | --- | --- |
| 1–5 | C Chromium 桌面先导、按钮、拒绝回车及两种过期 | 4/5，读取失效多一次 H086 200，保留失败 |
| 6–173 | A、B、C、D 各 42 行 | 先导 24/24，允许发送 48/48，禁止发送 48/48，严格读取过期 22/24，严格上传过期 18/24 |
| 174–245 | C、D 的 Firefox，A、B 三内核，C、D 的 Chromium 和 WebKit | 先导 24/24，分阶段读取过期 22/24，分阶段上传过期 21/24 |
| 246–257 | C、D Chromium，等历史行可见再打开会话，等正文可见后选件 | 先导 4/4，读取过期 2/4，上传过期 3/4 |
| 258–293 | C、D 三内核，另核对目录刷新窗口 | 先导 12/12，读取过期 12/12，上传过期 12/12 |
| 294–329 | A、B 三内核，另核对目录刷新窗口 | 先导 12/12，读取过期 12/12，上传过期 12/12 |
| 330–341 | C、D Chromium，独立重复目录刷新窗口对照 | 先导 4/4，读取过期 4/4，上传过期 4/4 |

共 341 次记录，324 次符合逐项断言，14 次基础失败，3 次基础通过但附加核验失败。所有 17 次异常均保留。重复先导和追加对照不能累加为新增交互覆盖。目录刷新窗口对照的四组 48/48 和独立重复 8/8 只证明已隔离前置读取时两种 401 的行为，不能抹去即时选件时的竞争，也不能据此关闭旧问题。

分阶段补测中 A/B 两条路径均完整观察，C/D 只在 Chromium 遇到下列五次差异。第 226、239 行在读取 401 前后又见 H086，未通过调用者检查。第 243 行首件上传后多一条未取得响应的 H086。第 231 行选定接口的顺序符合预期，综合检查未通过，首版未单独记录其他 401 和清除次数，保留待查。第 230 行浏览器通过，但第二个命令刷新还未返回时已发起目录读取。附加核验拒绝将并发同址读取推断为确定的先后归属。这一项的运行目录退出非零。

仅等待历史和正文就绪的 `ready-*` 中，第 248、251 行仍见并发 H086，第 254 行没观察到所选 H086 的回执。另设 `settled-*`，沿用相同可见性条件，再等当前 API 读取全部结束且在一次目录刷新调度窗口内没有新读取。017 原版 `SessionWorkspace.vue` 和新版 `useWorkspaceRuntime.ts` 的 `schedule()` 均使用 250 ms。该就绪条件随请求完成重新计时，不放宽选件后的顺序、服务和用户可见断言。另存无关 401 和测试登录状态清除次数。

`batch` 和 `run` 对应成品表，`attempt` 标识本次独立执行。每行结合组别、用例、内核和视图定位。`state` 和 `passed` 是最终判定，`basePassed` 保留配对器原判。新版运行器在失败目录留下 `base-results.jsonl`，仅有基础通过不足以计入通过。[导出器](../../integration/upload_recheck_results.py)按旧运行器摘要识别旧目录。两类结果文件并存、逐项记录缺失、失败标记或判据不一致都会拒绝导出。

`checks` 按已执行顺序记录，`failure` 可能停在最后一个已知标记。失败后未执行的步骤不算通过。每个 `trace` 元素依次是输入内请求序号、接口和状态。空状态表示发起，后续同号条目表示返回。未出现 `upload.verified` 时仅保留可观察的计数，不推定文件内容或原生后置通过。这里只导出本用例相关请求，未采集通用 WSS 时序。

最初沙箱内 esbuild 子进程受限，未启动测试。开发探针另有 3 次失败，均未纳入上述结果。D 按钮在放行回执前读取正文而中断，原报摘要 `249e6acb8d19`，改为放行后读取。A 拒绝按钮和 D 拒绝回车原先错误要求编辑框还有原文，原报摘要 `348bd90d4626`、`1bb29357646b`，依据 W17-131 分别核对失败气泡、原文和编辑框。开发探针未可靠传递进程退出码，正式诊断使用逐条日志和最终非零判定。

首轮入口、JS、Python 夹具、运行器的 SHA-256 前缀分别为 `745ca623dc58`、`ad400e3fb888`、`91ccb9716e04`、`43a87726ac00`。新增分阶段输入后前三者为 `59f8a46ac27a`、`ae46b3314622`、`bca73bc70809`，运行器依次为 `e36c03cf1326` 和 `e8360c46c527`。D 的 Chromium 和 WebKit 补测改用共享命令行并加强源摘要检查，入口 `91e65e95c124`、运行器 `e14bf149e73d`。严格输入仍可单独重放，未删历史分支。

可见性对照入口、JS、Python 为 `2f1c5056450a`、`57399ac924b3`、`7eb5fae8a88d`。调度对照为 `3e79cf6ea20c`、`87f3f5f8e2a1`、`ec064bb4d002`。两轮运行器均为 `c33f835506ac`。Chromium 独立重复时入口 `1766744b1280` 还要求发送预检 H086 的请求与回执都出现在上传响应之后。第 1–269 行通过同一导出器重新核对，判定未变。交付入口 `efa69787219b` 另支持单独重放原版过期输入。JS 夹具 `3d6ca303a72c` 仅在最后一轮后按仓库规则格式化两处断言。

## INT-056、INT-062、INT-063 的专项适用范围

[逐次回执](recheck-upload-controls.jsonl)前 12 行使用 B Web，后 12 行使用 D Web。在各自隔离命名空间执行，`fixture` 区分 Node 判据、模拟工作台和合成 Python 服务。`exit` 保留原退出码，`matched` 表示符合该项正控或反控。两组页面字节相同，均未调用 Rust 服务。Node 顺序检查的 chromium 仅为启动环境标签，未运行浏览器。A/C 不适用新版工作台。三项仍需进入完整新候选的工程验收。

| 问题与修订 | 每组实测 | 未覆盖 |
| --- | --- | --- |
| [INT-056](INT-056.md) · `5cf8d78d` | Node 3 项含无关刷新代替逐件读取、目录读取或上传回执未完成的反例，另 2 项核对 INT-067 的 401 归属。三内核各 14 项覆盖选件前、两件之间、目录版本变化、换会话、取消和稳定路径 | 模拟工作台不证明真实落盘。另跑 25 项联调目录自测，包含临时文件实际移到错误子目录、错字节和缺少逐件核对。保留 [017 文件结果](../acceptance/017/upload.jsonl)，未补记 INT-055 通过 |
| [INT-062](INT-062.md) · `dde6a50c` | 三内核各 7 项。旧 H045 在新响应前到和后到均选中本次请求的不可管理状态，模拟连接清退、无输入或额外写入。缺失新读取时不得选取旧响应，关闭监听器也须释放。去敏记录按返回次序列出受控请求 | 未验证真实撤权、SSH 进程退出及其他菜单条件 |
| [INT-063](INT-063.md) · `651a2369` | Chromium 原例、正常和取消对照退出 0。取消点击前同址读取后选中第二次成功响应，版本相符，原生启动 2、确认 2、拒绝 1。版本失配退出 1，保留 Node 断言和 Python JSONDecodeError，启动 0。向同一合成服务重复已拒绝的操作，保留原驳回，3 次 POST 触发原 2 次限制，退出 1，启动仍为 1 | 不推定 014 首败一定由相同时序触发。未用此项证明 Rust 幂等 |

## 重放方式

按[联调环境说明](../../integration/README.md)准备锁定虚拟环境、离线缓存和浏览器。下例 M 是 017 矩阵，D 是新建的私有父目录。专项需要可用的 bwrap 和独立网络命名空间，D 和虚拟环境应能在联调仓库私有 `.local` 下访问。各命令独立运行，保留非零退出及原始目录。复测创建新路径。本轮 `test_upload*.py` 共 75 项通过，含本次新增 14 项。导出时按批次、成品摘要、先导、唯一输入和逐项退出状态复核，复测目录必须单独保留。

```bash
umask 077
P=integration/batches/017.json
"$PY" -EsB integration/evidence.py "$P" "$M" A B C D
"$PY" -EsB integration/replay.py "$P" "$M" "$D/old" --groups C --cases writes-button writes-enter
"$PY" -EsB integration/upload_recheck.py "$P" "$M" "$D/old-expiry" --groups C D --engines chromium --cases original-expired
"$PY" -EsB integration/upload_recheck.py "$P" "$M" "$D/strict" --cases live-button denied-enter expired-control expired-upload live-enter denied-button
"$PY" -EsB integration/upload_recheck.py "$P" "$M" "$D/scoped" --cases scoped-control scoped-upload
"$PY" -EsB integration/upload_recheck.py "$P" "$M" "$D/ready" --groups C D --engines chromium --cases ready-control ready-upload
"$PY" -EsB integration/upload_recheck.py "$P" "$M" "$D/settled" --cases settled-control settled-upload
"$PY" -EsB integration/upload_recheck.py "$P" "$M" "$D/repeat" --groups C D --engines chromium --cases settled-control settled-upload
"$PY" -EsB integration/upload_recheck_results.py "$M" "$D/upload.jsonl" "$D/strict" "$D/scoped" "$D/ready" "$D/settled" "$D/repeat"
"$PY" -EsB integration/upload_controls_recheck.py "$M" "$D/check-B" B
"$PY" -EsB integration/upload_controls_recheck.py "$M" "$D/check-B" B --publish
"$PY" -EsB integration/upload_controls_recheck.py "$M" "$D/check-D" D
"$PY" -EsB integration/upload_controls_recheck.py "$M" "$D/check-D" D --publish
"$PY" -EsB -W error -m unittest discover -s integration -p 'test_upload*.py'
```
