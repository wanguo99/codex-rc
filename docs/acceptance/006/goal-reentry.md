# 006 · INT-044 新版 Web 与 Rust 的目标草稿复入

[006 构建记录](increment.json) · [逐场核对](goal-reentry.json) · [001 四组及判定边界](../001/goal-reentry.md) · [原始问题](../001/goals.md) · [006 已有浏览器记录](browser.md)

D 组使用前端 `b302558d` 和 Rust 单文件 `c8e29306`，主线定义固定于 `315a1e8b`。仅补桌面 Chromium 158.0.8127.18，1360 × 840。两条路径各有独立双客户端先导、合成账号和目标。两次先导、一次单读对照、两次复入共五项均执行到末尾。保留既有关闭观察的中断和复查结果，本次不改变 INT-044、INT-046 或 FE13-I047 的判定。

| 输入 | 实际观察 | 原生目标读取 |
| --- | --- | ---: |
| 仍可管理，仅缺模式修订 | 预览保留原编辑，两种创建禁用，恢复后原编辑可继续 | 1 |
| 管理范围撤回，恢复后重开方案预览 | 原弹窗已撤下。重开显示原方案，输入不等于改写内容 | 2 |
| 管理范围撤回，恢复后直达普通目标详情 | 未先重开方案预览，非编辑详情中没有“之前编辑的目标草稿”入口 | 2 |

- 复入只暂时改变 H045 交付给当前浏览器的在线合成目标 `manageable` 标记。改变时会话行、目标弹窗、输入框均不可见。撤销模拟后打开“连接管理”，核对同一目标已恢复在线且可管理。关闭管理面板时没有自动打开目标，等待原会话行重新出现后才手工进入。H088 返回同一目标、代次、会话与方案修订。
- 两条复入路径各有一次 `thread/resume`，各两次 `thread/goal/get`。每条路径的 `thread/goal/set`、`thread/goal/clear`、`thread/settings/update`、`turn/start`、`turn/steer` 均为零。三个采样点均未看到原输入值、原弹窗的不可开始提示、弹窗内或全页的可见告警及错误元素。未发现内容或错误重新出现在这一会话。
- 结果与 001 D 一致。未改真实授权、未点击创建预检、未检查存储或其他身份。不能据此认定编辑值已永久丢失、可跨身份恢复，或判定撤下管理范围时如何适用 W19-022 与 W19-274。主线与前端仍需确认恢复条件。

按 [001 重放说明](../001/goal-reentry.md#保留失败及重放)准备隔离环境，`$matrix` 指向 006 矩阵，`$space` 使用新的私有目录。记录保留运行时工具摘要，格式化后生成的临时脚本摘要不变。

```bash
umask 077
python -EsB integration/goal_reentry.py 006 "$matrix" "$space/preview" --groups D
python -EsB integration/goal_reentry.py 006 "$matrix" "$space/details" --groups D --details
python -EsB -m unittest discover -s integration -p test_goal_reentry.py
```
