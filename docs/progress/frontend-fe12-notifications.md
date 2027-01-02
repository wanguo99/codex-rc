# Rust 首次设置同步的增量复核

2026-12-29，使用 Chromium 158.0.8127.18。统一四组基准继续采用 0db8c514c57544a2054f4d16cff406cbc604c5be。本次只补测 Rust f5eb57068b856fe34431e8ff933dda546ebc7971 的双设备联动和个人设置。验收工具取 73d6111a67f21122882c804a68e9cddfd4e3bf5d。临时回环服务、合成 SSH 与 App Server、独立浏览器上下文。无真实用户、真机或长稳结论。

| 前端 | 补充 Rust 可执行文件 SHA-256 | 资源核对 |
| --- | --- | --- |
| C · 9b68fa976d734ff71ae3ac42d74d9a41b14510c9 | aeb8a44ac1cbab26519ba469c244fe8f1533b40be1a8a5d326c17e0645bf265c | 105 原件，58 Brotli，58 gzip |
| D · 2a6e7260c2673fae8a4a9e525d32cc7ae3e1a659 | ddc8eec6a5d27e9a505f0a05d0b522fa47decedf71e3cbc0ea9b258ef6e502e6 | 113 原件，81 Brotli，81 gzip |

前端产物、原件和压缩副本摘要分别与对应基准一致。冻结脚本校验 plan_order_pair.mjs 的 SHA-256，在临时目录启用现有双设备正向分支，使用真实 Rust 模式、旧超时与相同结果断言。原测试及其旧 Rust 负向预期保留。

## 可重复的差异

- W22-224 新账号第一次改阶段排序。基准 C、D 双端都先通过本轮和上轮计划的四个检查，随后在 10 秒等待中超时。报告标注 FE2.plan.previous 是上一检查点。额外诊断均观测到手机恰好一次 H016 PUT 200 并显示 forward，对端 0 次 E08、0 次后续 H015，仍为 reverse。此前另一个设备主动读回正确，并不能证明自动同步。
- 基准预置修订 6 后，两组均通过三次双端排序联动和随后聊天控件、手势等 31 个检查，随后 W07-429.blocked 的旧归档 422 预期失败。原记录不计整条通过。基准 rust/src/preferences.rs 第 680–683、714–718 行要求已有设置为对象才发通知。d52cc870 取消这项先决条件，仍要求偏好实际发生改变。
- f5eb5706 上，两组无预置设置的同一正向路径均完成 34 个检查。手机正序、未完成优先、倒序各发一次保存。桌面每次均核实修订事件、H015 结果、两组阶段的原编号、正文和当前项，订阅、草稿和详情读取次数保持。随后桌面保存按钮和手势，手机核对隐藏工作计划、保留菜单入口、隐藏与恢复 Plan 开关、切换左滑为菜单和恢复默认。覆盖手势取消、草稿与模式保持、归档受限菜单以及两个设备的写入范围。
- 新版 H015/H016 各组分别重跑 1360×840 鼠标和 390×844 模拟触摸。4 次均成功，每次 10 个浏览器与 7 个服务检查，覆盖省略保留、清空按钮、非法值、修订冲突、聊天方向和按钮、面板排序、重开及另一设备读回。本增量未复跑其他浏览器、计划上报和分页。

## 复验

从独立配对树运行，BIN 必须与 frontend/dist 对应，测试仅接受本地二进制。双端及个人设置脚本为 fe12_order_sync_pair.py 与 fe12_appearance_pair 的 py、mjs 两个文件。将新脚本加入冻结验收树，保留原 plan_order_pair.mjs。

~~~bash
export PYTHONPATH=backend:tests:scripts:scripts/frontend_acceptance
export PLAYWRIGHT_BROWSER=chromium
.venv/bin/python -B scripts/frontend_acceptance/fe12_order_sync_pair.py --rust-binary "$BIN"
.venv/bin/python -B scripts/frontend_acceptance/fe12_appearance_pair.py --rust-binary "$BIN"
.venv/bin/python -B scripts/frontend_acceptance/fe12_appearance_pair.py --rust-binary "$BIN" --narrow
~~~

去敏摘要 [frontend-fe12-notifications.jsonl](frontend-fe12-notifications.jsonl) 共 12 条，按每组 2 次同脚本双端新旧对照、2 次基准诊断、2 次补充 H015/H016 列示。原始双端报告分别位于 dual 的 C-old、D-old、C-new、D-new，诊断位于 C-watch、D-watch、C-seed、D-seed。新版个人设置报告在 third/C/checks 和 third/D/checks。原始失败保留。

## 三核追加检查

随后对 A、B、C、D 运行上述同一双端正向脚本。A、B 保持 Python 主线，不传 --rust-binary。C、D 使用补充版 f5eb5706。各组 Chromium、Firefox、WebKit 各一次，均同时使用桌面端和模拟手机端。[12 次报告摘要](frontend-fe12-peers.jsonl)每次均完成 34 个检查，含三个阶段排序事件、手机草稿、快捷按钮、菜单入口、恢复默认以及受限归档菜单。独立于 216 场主矩阵。本次没有把补充版结果反填到 0db8c514。
