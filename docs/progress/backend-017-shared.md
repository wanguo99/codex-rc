# 联调 017 · Rust 共同责任复核

2027-01-01。按 [017 原表][review] 的责任分支逐行筛选，67 行中涉及 Rust 的有 17 行。INT-013、024、025、055 已关闭，余 13 项中 INT-015 由后端独立负责。[总台账](backend-017.md)列出全部 13 项。这里复核其中 6 项及两处 HTTP 差异。对照[原始 001 分派][initial]、[后续分派][additional]、[前端交接][feedback]和[协议对照][compare]，截至联调 `468e1543` 未发现新增分派。INT-049 的 D 侧失败仍按联调和前端分派处理，未发现服务拒绝写入的证据。

以下结果均为原记录与源码的复核。017 C、D 分别用原版和新版页面，Rust 固定在 `7802d126`。服务套件同时跑 Python 参照和 Rust 程序，不能用组别判断失败发生在哪一侧。下文的 [C][service-c]、[D][service-d] 可按 `attempts` 查询首轮和重放，`http` 是按接口汇总的样本。浏览器记录到请求只能证明发起，实收依据另列。这六项均未证实需要 Rust 产品改动，无相应修复提交。候选上的专项执行与跨分支销号另计。

## INT-027 · Firefox 触摸粘贴

F20-034、W23-223、T12。[C 通道][channel-c]和 [D 通道][channel-d] 的 `extra.firefox.terminal_browser` 及 `extraRepeats` 都停在 Python 的 mobile。合成粘贴没有读到指定文本，页面等不到确认按钮。失败输入尚未跑到 Rust，不能据此判定 Rust 丢帧。补足合成事件数据后，两组 `firefox-synthetic-paste` 均退出 0，包含 mobile、paste、panes、replacement、inspect。未验证真实系统剪贴板。

[页面用例](../../scripts/rust_terminal_browser.mjs)区分取消和原样发送。[终端接收](../../rust/src/ssh/terminal.rs)在每帧检查授权后只将 1～65536 字节的二进制输入交给当前 PTY。联调应先确认事件可读到合成文本，保留取消零输入、确认一次、换行、按钮粘贴及实际 PTY 计数。分开执行真实设备粘贴，服务端不补发输入。

## INT-033 · 触摸创建最终复核

F10-002、W10-029、H081。001 D Chromium 触摸首次在[联合断言][creation]失败，已经收到创建响应，但当次没有单独核实请求数、原生次数及失败子项。017 [priority.jsonl][priority] 的 `creation-receipts` 四组各 6/6，均完成 W10-029 和 FE11.creation.native。[FE11 入口][fe11]选择当前契约，首次 H081 只提交一次，业务回执为 `rejected`。[原生轨迹][native]先查目录、读元数据，另一次明确创建才出现唯一的 `thread/start`。

[目录核验](../../rust/src/directories.rs)检查目标作用域、候选及原生元数据，链接在[创建派发](../../rust/src/operations.rs)前拒绝。联调和前端按用户设备分别记录可管理目标、待处理代次、操作索引三次读取，分验 H081、警告、名称与目录保留、按钮可操作和拒绝段原生创建零次。后续成功不可抵销首段失败。

## INT-038 · 换号时邀请回执迟到

F03-024、W04-057、H002、H020、H021、H027。017 C 的 `late` 首轮完成，D 的 Rust 段停于 `late switch`，原样重放完成。[用例](../../scripts/rust_late_browser.mjs)到此处已通过一次真实 H002 取回 201，核对原账号登出、新账号登录和设备切换。未完成的是把先前暂扣的响应交给浏览器、匹配页面响应并再核对 201。后续身份释放、旧面板关闭和邀请内容未显示均未在首轮证实。[010 观察][timing]另有转发完成却未匹配到响应的样本，不能由此推定跨账号显示。

[签发事务](../../rust/src/accounts/tickets.rs)核实管理员、保存摘要、登记审计并在提交后再查身份。邀请签发是已发生的状态变更，禁止重放。联调和前端保留原时限，分记转发、匹配响应或取消、身份请求释放、旧面板卸载、重新进入后的列表和旧内容显示标志，不记录邀请码或响应正文。

## INT-040 · 无效排序回执后的重复读取

F09-073、W09-226、W09-227、H114、H073。[注入用例][receipts]先取回成功 H114 并核实两个目标的作用域、修订和排名，仅修改交给浏览器的副本。017 [原题][ranks]首轮 C Chromium 在重复排名、C 和 D Firefox 在漏排名失败。[重放][rank-repeat]仍保留 C 的两处失败，D 通过。不能把浏览器收到的损坏副本当作服务返回的原始数据。

[计数题][reads]中 C Chromium、D Firefox 的 W09-226 均为 `2.2.1.1.1`。按[计数定义][counter]，两个目标各发起两次偏好 GET，已获取的回读与原响应一致，本轮仅一次排序提交，写请求计数为一。额外 GET 的逐次服务实收与发起者尚未证明。[计数复测][reads-repeat]两例均过，原题仍保留。[排序处理](../../rust/src/preferences/order.rs)逐目标核验身份、代次与修订，[事务](../../rust/src/preferences.rs)提交后才[通知相关目标](../../rust/src/events/feed.rs)。现有证据无法区分通知触发和错误回执主动重读。

主线与两版 Web 对照相同故障，联调分别跟踪每个目标的通知、页面合并读取、请求发起、服务收到、响应修订和独立读回。保留每目标一次回读、一次 H114 和最终保存值检查。不要在服务端丢弃合法 GET 来改变计数。

## INT-053 · 手机计划窗口右滑返回

F22-035、F18-085、F21-094、W19-621、W19-658，控件例外见 W19-651。[原单][swipe]的 008、009 首败在 D 的 Python 参照，禁用终端、菜单进入后等待面板移除超时，Rust 对应段未执行。010 补充观察六次有三次超时，其中一次实际命中控件。首次失败未记录落点。017 C/D 的 `chat_controls` 首轮均完成。返回手势无专用 HTTP 接口，设置 H015、H016 的 200 样本只证明设置读写，不证明返回成功。

[原测试](../../scripts/rust_chat_controls.mjs)为 375×812，从标题同高 x=75 向右滑 170 像素，保留 10 秒期限。联调并列原输入与布局连续三帧稳定后的正文起点，另验控件不返回。前端记录实际落点、滑动开始、菜单或聊天返回位置、焦点、设置修订及原生零写入。模拟页面通过不能覆盖未到达的服务段。

## INT-058 · 越界方向键与来源未知的 GET

F21-031、W09-106、W09-107、W09-199、H114。[010 首报][keys]只在 D 的 Python 跨目标阶段记录一次未分类 GET。上键后检查通过，下键后行序和模式正常，累计方法数组非空。未记录 URL、响应或服务实收，尚未到 Rust 和原生计数阶段。两轮补测共 32 次越界按键无请求。017 C/D 的 `order_keys` 首轮均通过。

[原版边界判断](../../frontend/src/workspace/sessionReorderStore.ts)在缺少相邻行时返回，排序写入仅经 H114。联调保留[全页无请求断言](../../scripts/rust_order_keys.mjs)，针对每次按键记录方法、接口类别、页内调用来源、WSS 刷新和服务响应。主线复核独立后台读取归属。另查跨目标同号和单目标的合法换位、独立设备读回、修订和原生零操作，不能只查未写入。

## HTTP 差异

| 入口与依据 | 实收及副作用 | 复核边界 |
| --- | --- | --- |
| H061，F11-020、W11-089～091，[目录专项](../../scripts/test_rust_directory_admission.py) | C/D 的 `directory_admission` 均完成。非法单级名 Python 409、Rust 422，均未新增目录。根、错设备、错代次和重名均拒绝。合法名 201，权限 0700。 | [Rust](../../rust/src/directories.rs)把非法名称归入输入错误，在 mkdir 前复核父目录可读性和授权。分别保留非法名、签名冲突和合法非根正例。 |
| H101，F11-032、034、W16-201，[传输专项](../../scripts/test_rust_project_boundary.py) | C/D 的 `project_boundary` 均完成。先确认第一个 128 字节分片落入临时文件，再注销上传设备并继续送流。Python 503、Rust 403，仅记录偏移 0，目录项集合与之前一致，无新成品或残留。 | [Rust](../../rust/src/operations/project.rs)流中重查授权，仅对本请求确认独占创建的临时文件限时清理。分开验证写前过期、流中注销、短写与目录不可达，不能承诺失联时必定清除。 |

两项均符合拒绝和副作用约束，错误码差异仍保留给主线和联调。当前决定要求逐项记录，没有指定两端必须统一成哪一个状态码。跨分支重验需绑定新的程序和 Web 摘要。

[review]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/issues/review.tsv
[initial]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/issues/initial.tsv
[additional]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/issues/additional.tsv
[feedback]: https://github.com/wanguo99/codex-rc/blob/7b4db3e5813535fbcc1c5051c3af9742be019591/docs/progress/frontend-fe13-feedback.md
[compare]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/comparison/017/README.md
[service-c]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/acceptance/017/service-C.json
[service-d]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/acceptance/017/service-D.json
[channel-c]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/acceptance/017/channels-C.json
[channel-d]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/acceptance/017/channels-D.json
[creation]: https://github.com/wanguo99/codex-rc/blob/622b30619b1193ba8b018ed0fb907b541629dc52/scripts/frontend_acceptance/creation_receipts_pair.mjs
[native]: https://github.com/wanguo99/codex-rc/blob/622b30619b1193ba8b018ed0fb907b541629dc52/scripts/frontend_acceptance/creation_receipts_pair.py
[fe11]: https://github.com/wanguo99/codex-rc/blob/622b30619b1193ba8b018ed0fb907b541629dc52/scripts/frontend_acceptance/fe11_creation_pair.mjs
[priority]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/acceptance/017/priority.jsonl
[timing]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/acceptance/010/timing.md
[receipts]: https://github.com/wanguo99/codex-rc/blob/622b30619b1193ba8b018ed0fb907b541629dc52/scripts/frontend_acceptance/catalog_receipts_pair.mjs
[ranks]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/acceptance/017/ranks.jsonl
[rank-repeat]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/acceptance/017/retests/ranks.json
[counter]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/integration/current_order.py
[reads]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/acceptance/017/ranks-reads.jsonl
[reads-repeat]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/acceptance/017/retests/ranks-reads.json
[swipe]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/issues/INT-053.md
[keys]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/issues/INT-058.md

## 019 接续复核

按联调 9ec94b0e 的 recheck.tsv、019 追加决定及 020 范围更新。保留原 017 首败。编号均指 INT，结论由独立联调复验后决定。

| 编号 | 现有证据与后续责任 |
| --- | --- |
| 015 | 018 C/D 和 019 分源验证可运行。新候选更新 019 锁和工具，独立固定两个组合的装配摘要。单源包单列。 |
| 016 | 019 四个服务专用码及 H075 一次，原版提示通过。新版 529256d7 的后续记录已有专用提示修复，需新 B/D 同输入复验。新增检查点及缺版本见[本轮记录](backend-019.md)。 |
| 018 | 可信审计阻塞，逐组按实际来源及依赖签发。 |
| 026 | 018 WebKit C/D 替换均未再现通信错误，保留 017 首败。 |
| 027 | Firefox 完整合成粘贴可用，系统剪贴板和实机未验。 |
| 033 | 创建三次补验未再现，首次最终复核对象缺证。保留真实创建计数。 |
| 036 | 019 H065/H097 四组过滤空白、显示名回退及重复游标通过。 |
| 037 | b00e167a 通过 019 首次确认和并发专项。Python 同所有者迟到计数另列 071。 |
| 038 | 双页面双服务 late 补验完成，首败缺取消证据，须观察旧内容撤下和签发次数。 |
| 040 | 019 A/C Firefox、WebKit 补验通过，额外读取需按发起、转发和服务实收分别计数。 |
| 042 | 019 合法及还原 200，缺失和损坏 404。补验执行设备和非法确认，主线复核启动与回收。 |
| 053 | 第四次手势落在控件，固定起点通过。未证实 Rust 责任，需实机。 |
| 058 | 越界后额外读取涉及 H045/H070/H052，触发来源未定，保留浏览器和服务计数。 |

H061 非法目录名仍按 Python 409 和 Rust 422 分列，无目录创建。054/055 保留已关闭记录并回归 H086 与 H101。068、074、078 为 C/D 首败调查项，分别需会话选择退出原因、重连后新请求及输入路由归属证据。081 为原版拒绝后旧正文清退。020 仅 B/D 阅读和分页专项，未替代后端完整回归。
