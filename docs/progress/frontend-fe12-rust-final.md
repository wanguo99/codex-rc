# FE12.4 计划、个人设置及分页配对短测

2026-12-29。Rust 0db8c514 与主线前端、两版重构前端均在临时回环实例运行。旧 Rust bc1da31e 只支持阶段排序的结果见 [早期核查](frontend-fe12-rust.md)。聊天方向和按钮已经在新 Rust 可保存，早期拒绝期望据实保留。未更改旧断言或正式功能定义。

## 冻结输入

| 配对 | 前端 | Rust 可执行文件 SHA-256 | 公开原件 / Brotli / gzip |
| --- | --- | --- | --- |
| C | 9b68fa976d734ff71ae3ac42d74d9a41b14510c9 | 459deccdd454536981ec2e1f46ae633bc1906224c56cab098109f63996443a21 | 105 / 58 / 58 |
| D 第一版 | 8090faaf343adcb63612b8081266e6bdc4660cfc | ffeec306343ca219823bf920ebeb9f36e68fd3ba4232ff23e447da27d5999555 | 113 / 81 / 81 |
| D 第二版 | 2a6e7260c2673fae8a4a9e525d32cc7ae3e1a659 | bcca0d66a5f8b8a8b26bd90dafa23339b3ad9ad42f3ac1ce04d93090cf7df30c | 113 / 81 / 81 |

- 服务 0db8c514c57544a2054f4d16cff406cbc604c5be，从前端仓库只读导出 176 个 Rust 文件。C 逐个核对 333 个前端跟踪文件，两版 D 各 649 个。锁定离线 release 构建，比对静态资源清单、编译依赖和二进制内嵌内容。浏览器用例还核对服务返回的每个公开原件与编码副本。C 在两次对照中复用同一份原始结果。
- 原验收工具为 73d6111a67f21122882c804a68e9cddfd4e3bf5d，独立行布局、旧排序拒绝诊断、游标链路等在隔离副本增加。新正向脚本 fe12_appearance_pair.py 与同名 mjs 的摘要随各次报告登记。两版 D 前端差异限 rowDrag.ts 和 project-upload.mjs，本报告未验证拖动修复。
- 全组均为空状态、合成 SSH 和 App Server、独立临时目录及回环临时端口。服务需要核验本机公钥文件属主，沙箱映射为 65534，本轮经授权在沙箱外运行隔离实例。无真实用户、真实 SSH 环境、真机或长稳结论。

## 原始失败及重新核对

每组 16 个功能或诊断进程和 3 个入口进程。旧脚本按失败和明确服务不足返回非零总退出码。每项子进程按实际断言分别计数，一次重放的子进程数并不代表独立交互数量。

| 组 | 断言完成 | 明确观察到能力不足 | 原断言失败 | 其中旧拒绝期望 | 其中游标 | 其中早结束 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C | 6 | 3 | 10 | 4 | 5 | 1 |
| D 第一版 | 7 | 3 | 9 | 4 | 5 | 0 |
| D 第二版 | 7 | 3 | 9 | 4 | 5 | 0 |

1. old-appearance、appearance12 在同一次基础保存成功后，新增 chatSwipeLeft 返回 200、修订 1→2，旧 422 期望失败。appearance 在 fe11_preferences_pair.mjs 第 139 行等待“个人设置未确认保存”超时，报告的 login 是上一个阶段名。sort 首次恢复 forward 正确，提交 unfinished 后在 fe12_sort_pair.mjs 第 48、89 行仍要求恢复旧值。四个失败原样保留，当前保存能力由独立正向用例判读。
2. paths、earlier、history、chain-earlier、chain-history 揭示两个游标交互缺口。两条 chain 只在原失败断言前补观察，重现同样的失败。
3. C 的 start 在 FE8.early.before 后未通过 W19-777.start。两版 D 的 start 和各组 steer 均核到原生操作恰好一次，且没有审批答复。该组差异限对应澄清与早结束顺序。
4. plan、report 和 timeout 虽然单进程退出为零，三项均含 Rust 能力缺口标记。三内核空目标入口各 46 个检查完成。timeout 整体进程时长 C 为 87.640 秒，D 第一版为 83.481 秒，第二版为 83.349 秒。普通业务重放使用 Chromium 桌面，rows-narrow 额外核对模拟触屏。

## 新增 H015 和 H016 正向验证

- C、两版 D 各跑 Chromium、Firefox、WebKit 的 1360×840 鼠标和 390×844 模拟触摸，三次配对合计 18 次均完成，每个组合 10 个浏览器检查与 7 个服务检查。Python 对照使用同样产物及两个 Chromium 视口，合计 6 次均完成。Python 服务代码取 73d6111a，与 9b68fa97 的 backend 树哈希同为 9d6cf600fe3771035e6b68b950d2ee3e986f7b24。
- 每个用例先独立提交 13 次设置。6 次成功后增至修订 6，6 次非法值、空值或重复按钮返回 422，1 次过期修订返回 409。每次均重新 GET 并核对结果。覆盖旧客户端省略聊天和排序保留原值，显式空按钮列表再省略仍保留空值。
- 浏览器打开实际计划面板，依次保存 forward、unfinished、reverse、forward。每次只允许一个 PUT，两个阶段分组均核对顺序、编号、正文、唯一当前项 3 及 2/5。再从系统设置切换手机左滑为菜单，关闭工作计划按钮和 Plan 模式开关，保留终端按钮。提交收到 200 及“已保存”，关闭重开后读回与回执相同，另一设备 H015 核对最终修订 11、两个聊天字段和排序。浏览器合计 5 次保存，无消息写入。
- W24-784、785、786 的面板操作可保存，W24-788 有省略字段保留证据。本轮正向脚本反向运行于 C 与旧 Rust bc1da31e，在第一个完整保存期望 200 时明确失败。旧服务状态沿用直接接口的实测，负控脚本未进入浏览器。

## FE11 原 14 条复核

| 交互 | 本次证据 | 判读 |
| --- | --- | --- |
| W24-098 · F21-060 | 成功提示、重开读回、另一设备三字段与修订一致。 | 先前 H016 组合保存失败已消除。 |
| W24-789 · F21-140 | 左滑从计划设为菜单，保存后切换选项仍为菜单。 | 有保存与恢复证据，未外推实际滑动。 |
| W24-790 · F21-141 | 关闭工作计划按钮并保留终端，重开开关仍关。 | 对应字段可保存，未扩大到所有聊天入口。 |
| W24-792 · F21-141 | 同次关闭 Plan 模式开关，重开仍关。 | 有组合保存和单控件读回证据。 |
| W11-044 · F11-003 | H060 公开后继不同，实际旧链回环。已选路径仍在，续取仍开放，无预算提示。 | paths 记录 FE11.creation.cursorMismatch 后在 common_paths_pair.mjs 第 238 行超时。 |
| W14-049 · F17-034 | H109 原地重复能拒绝。多页原生 30→60→30，公开后继仍新，实时 59→89、历史 60→90、无告警且仍可续取。 | earlier 和 history 的直接与链路用例均重现。 |
| W19-105 · F18-015 | 五项初次自动回读显示 2/5，仍无法区分同内容重报。 | 独立自动更新有正例，原有重报断言仍受阻。 |
| W19-108 · F18-012 | 可收 100 项，101、500 及单项 4096 字仍停在旧 100 项，无 planIssue。空表清除当轮，回退到上一轮五项。 | plan 仍有差距，未核 20 万字总量。 |
| W19-349 · F18-060 | 普通模式一条发送已确认且清单可见，仍在等待上报。 | 无独立上报确认。 |
| W19-350 · F18-061 | steer 单发成立，三种重新划分取消均保留草稿，零消息。 | 重新生成及确认替换未贯通。 |
| W19-356 · F18-113 | 已发送、等待中、重复触发无重复写。 | 有效结果到达后未释放。 |
| W19-358 · F18-113 | 实等至少 60 秒，H088 重读同清单、提示超时解锁，草稿在且无补发。 | 超时分支有正例，未证实到达即解除等待。 |
| W19-517 · F18-081、F18-109 | 普通当前、仅历史、同时存在、Plan 讨论的按钮同排、顺序、等宽、复选框和重生成入口成立。 | 独立布局已核，原组合要求 W19-350.replacement，仍受阻。 |
| W19-778 · F18-112、F18-113 | 方案生成和修订均有 proposalRevision。相同阶段重报无新 planReportId。 | 方案修订可用，阶段重报未确认。 |

旧 14 条中，4 条此前受阻的 H016 保存和读回子路径恢复。2 条游标和 8 条计划相关的原组合仍有差距，不能把计划的正向子路径全部合并为通过。

## 定位和重放

- 新 Rust 相对 bc1da31e 仅改 rust/src/preferences.rs、store.rs 及 store/bootstrap.rs。读回见 preferences.rs 第 79–117 行，布局入库第 122–184 行，校验及 CAS 更新见第 447、644–702 行。计划仍在 rust/src/sessions/checklist.rs 第 32–52、77–96、106–117 行限制 100 项、每项 1000 字，空列表会清掉本轮。分页对应 rust/src/directories.rs 第 287–328 行与 rust/src/catalog/history.rs 第 330–357 行。建议后端补独立上报编号、错误保留和跨页回环保护。前端仍须等待同轮独立上报，不能依靠消息回执解锁或从公开游标推断内部位置。
- 冻结复现和批次命令见 [独立构建说明](../../scripts/frontend_acceptance/fe12_rust/README.md)。原始首次 D 与第二版 D 分别保留在 final/D、final2/D，C 在 final/C。各自 logs/provenance.json 登记构建输入，observations/results.jsonl 保留原始分类，checks/rust-*.jsonl 保留 6 份 H016 结果。相应 evidence 目录的 results.jsonl、positive.jsonl、python.jsonl 分别去敏汇总原始结果、正向和 Python 对照。未分发运行日志、账号、密码、临时证书或二进制。

[归档结果](frontend-fe12-rust-final.jsonl)逐组保留 19 次原检查。运行新版正向脚本时，将 `fe12_appearance_pair.py` 和同名 mjs 同步到隔离副本的 scripts/frontend_acceptance。使用副本自己的前端资源和独立二进制。三核各执行以下两种视口，Python 组去掉 --rust-binary 参数。

```bash
export PYTHONPATH=backend:tests:scripts:scripts/frontend_acceptance
for engine in chromium firefox webkit; do
  export PLAYWRIGHT_BROWSER="$engine"
  .venv/bin/python -B scripts/frontend_acceptance/fe12_appearance_pair.py --rust-binary "$BIN"
  .venv/bin/python -B scripts/frontend_acceptance/fe12_appearance_pair.py --rust-binary "$BIN" --narrow
done
```
