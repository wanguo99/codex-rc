# 007 · 原始预期和单独诊断

[固定构建](matrix.json) · [复验输入与运行方法](../../../integration/README.md#007-同批浏览器复验) · [已发布浏览器对照](../../comparison/007/pairs/profiles.tsv)

下列各项是独立运行条件。A/B 由主线 Python 源码提供服务，使用对应构建的页面。C/D 用 Rust 单文件。所有业务数据、目标、设备和原生交互均为隔离合成。计数排除 `clients` 先导。观察到某个错误或旧断言不匹配时，单独保留该场结果。

## 计划、回环与预检

- INT-001 的 [A 提早结束](early.jsonl)在 Chromium 桌面、触摸各复现一次。进入同一运行轮次后，未等到应有的阶段上报就解除等待。脚本观察到 `W19-356.earlyEnd.gap`，业务记 0/2。计划应用和 H100 原生读取计数另见[专项](plan-apply.md)。
- INT-025 的[执行页回环](cycles.jsonl)用历史、向前两种入口，各在 Chromium 桌面和触摸执行。A、B 各 4/4，C、D 各 0/4，均止于 `cycle`。8 个独立先导里 D 触摸一次没有浏览器报告，未推断身份或页面原因。[同条件复测](cycles-repeat.jsonl)先导通过，两条回环仍失败。
- INT-045 的 [H086 读取](preflight-reads.jsonl)中 A/B/C 桌面完成，D 等不到选中的原请求响应。[单独记录传输事件](preflight-request.jsonl)时，C 桌面通过，C 触摸和 D 两个视口发生相同等待超时。三次路由都读到 200，所选页面请求均报告取消，退出 Plan 的提醒已经可见，目标写意图 0 次。保留超时并按原时限复验。
- INT-044 的[仅撤回可管理标志](dismiss.jsonl)保留真实在线目标。B 6/6，D 5/6，D 的 Chromium 触摸在 `INT.goal.unmanageable` 联合判断处中断，[同条件重测](dismiss-repeat.jsonl)成功。这项检查界面退出和停止写入，未证明重新进入后还能找回草稿。

## 排序与设备切换

- INT-037 的[临时设备退场](ranks-retired.jsonl)中 C、D 三个内核两个视口各六次看到旧连接失效、另一设备的顺序仍在。该诊断不能证明 W09-212 要求的同代接替。
- INT-039 的 Chromium 触摸在[初始轨迹](ranks-gesture.jsonl)里 A 未通过，B/C/D 通过。[观察原落点](ranks-point.jsonl)时 A/C 长按后上移 48 像素，预期、请求、保存分别为 `0213/0312/0312`。[按移动后的坐标](ranks-live.jsonl)三者一致，A/C 仍未通过。[记录修订](ranks-sync.jsonl)后，按[最终请求一一匹配](ranks-confirm.jsonl)的四组都通过，A/C 两个目标仍各观察到两份响应。B/D 各次都通过，保留 A/C 的交互和回执时序问题。
- INT-040 的[无效排序回执](ranks-reads.jsonl)在 Chromium、Firefox 桌面分别执行。A/B/D 各 2/2，C 两次未通过。Chromium 的 W09-228 记录两目标读数 1 和 2，Firefox 在 W09-227 等待超时。[C 原样复验](ranks-reads-repeat.jsonl)时 Chromium 在 W09-228 超时，Firefox 在 W09-226 得到 2 和 2。异常计数处提交仍为一次，已回读的内容与原成功响应相同。

## 原预期复验

| 输入 | 007 的原始结果 |
| --- | --- |
| [设置及排序](former-settings.jsonl) | INT-021。A/B 各 8/8，C/D 各 1/8。旧夹具仍按此前未实现的状态判断。早期 `login` 标签无法确定登录失败。正向行为单独检查。 |
| [发现和退避](former-discovery.jsonl) | INT-043。C/D 各 0/2。旧脚本要求非订阅期继续扫描并保留旧的重试节奏，分别停在扫描次数和首次退避。 |
| [提示词](former-prompts.jsonl) | INT-006、007。A 在第 37 行中断，B 完成，C 停在 W15-158 直接保存，D 页面到末尾后在 `transcript_pair.py:49` 的历史读取预期失败。[A/D 复测](former-prompts-repeat.jsonl)同处中断。另查[两设备在途编辑](drafts.md)。 |
| [账号入口](account-reference.jsonl)及[不可用的链接](unavailable.jsonl) | 原版 A/C 的三个入口和三内核共 18/18，Chromium 桌面的不可用分支四组各 1/1。只覆盖模拟业务。 |

## 目标编辑和排序首轮

[目标编辑](goal-edits.jsonl)的独立先导 24/24。手工目标和方案两项，四组的三内核双视口均通过。撤回管理资格的场景中，A 6/6，B 0/6，C 5/6，D 0/6。原断言登记到 `FE8.limits.enabled` 后超时。C 和 D 各有一次 Chromium 桌面意外未完成，分别为资格变化和预检。D 预检止于 `FE8.H088.goal`，不能将最后完成的步骤当成失败接口。[原样复验](goal-edits-repeat.jsonl)中 C 两项均通过，D 预检通过、资格变化仍超时。INT-044 见[撤回与重新进入](goal-reentry.md)，与只缺启动条件分开判断。

[排序](ranks.jsonl)先导 24/24，A 29/30，B 30/30，C 21/30，D 24/30。C、D 临时设备各六次在 W09-098 后中断，INT-037 的接替条件仍待核对。Chromium 模拟触摸的 W09-241 首轮 A、C 未过，[复验](ranks-session-repeat.jsonl)中 A 通过，C 再次中断。C 无效排序回执首轮 Chromium 停在 W09-228，Firefox 停在 W09-226，[复验](ranks-receipt-repeat.jsonl)中 Chromium 通过，Firefox 仍停在同处。以上均在原时限内执行，诊断读数另见上文 INT-039 和 INT-040。

```bash
python -EsB integration/paired.py "$pins" "$matrix" "$space/goal-cd" --groups C D --cases goalcheck-permission goalcheck-preflight --engines chromium --views desktop
python -EsB integration/paired.py "$pins" "$matrix" "$space/rank-ac" --groups A C --cases ranks-session --engines chromium --views touch
python -EsB integration/paired.py "$pins" "$matrix" "$space/rank-c" --groups C --cases ranks-receipt --engines chromium firefox --views desktop
```

每次命令独立保留原始输出，遇到非零先核对各场记录，按相同选择传给 `rollup.py`。
