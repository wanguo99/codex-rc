# 010 · D 组四项首败的独立观察

[同批矩阵](matrix.json) · [首轮与原样复验](service-D.json) · [12 次补充观察](timing-D.json) · [运行与复算](../../../integration/candidate_timing.py)

每个输入另建测试副本，保留原始服务、页面、断言与等待上限。计划返回手势另设三种起点条件，其余操作保持原样。补充结果不增加 234 项的分母。完整段数按原驱动打印的 PASS 算，未到达的服务或后置检查留空，不推断为通过。固定脚本均来自后端 `cae2643a`。Python 指主线源码，Rust 指 D 的单文件。

## 迟到邀请

[INT-038](../../issues/README.md) 关联 F03-024、W04-057。原件和独立原样复验均完成 Python 一段，Rust 在 `scripts/rust_late_browser.mjs:188–189` 切换身份后等待邀请响应。两次补充沿用 [009](../009/timing.json) 的探针摘要，分别记录转发完成、浏览器收到匹配响应、相同请求的失败事件和等待超时。成功时按原脚本核对两段及各自后置条件，不伪造失败窗口计数。

| D 独立计数 | 已完成段数 | 转发完成 | 浏览器响应匹配 | 请求失败事件 | 超时 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 第 1 次 | 2/2 | — | — | — | — |
| 第 2 次 | 1/2 | 1 | 0 | 0 | 1 |

第 2 次停在 Rust 的 `late switch`。原转发调用已返回，等待匹配响应的检查没有在时限内完成。未观测到同一请求的失败事件，也未到达后续内容断言。成功的一次与失败样本并存。现有证据无法确认是否有旧内容显示。

## 计划返回手势

[INT-053](../../issues/INT-053.md) 的四段顺序为启用终端的 Python 和 Rust，再到停用终端的 Python 和 Rust。首轮在第一段默认直达计划并返回时超时，原样复验完成两段后在从菜单进入并返回时超时。两次失败都发生在 Python 参照，未到达的 Rust 步骤不下结论。

原脚本 `scripts/rust_chat_controls.mjs:240–250` 按标题选取纵坐标，从横坐标 75 向右滑动 170 像素。补充使用 [009 的相同观察程序](../../../integration/timing_review.py)。`timing` 与 `hit` 保持原位置，前三次用于记录动作和触点。后三次以正文中的不同起点条件作对照，仍要求按原入口返回并通过服务端读回、同步和无原生写入检查。成功时 `body`、`clear`、`stable` 还要求起点属于正文、避开控件且出现滑动标记变化。

| D 条件 | 已完成段数 | 实际结果 |
| --- | ---: | --- |
| 1 原位置计数 | 2/4 | Python 停用终端时从菜单进入后返回超时，计划和菜单各保留 1 个 |
| 2 原位置计数 | 0/4 | Python 启用终端时默认返回超时，计划 1 个、菜单 0 个 |
| 3 原位置增加命中类别 | 4/4 | 全部完成。成功路径没有单列触点类别 |
| 4 `body` 预选正文 | 0/4 | 默认返回超时。实际起点落在正文内的控件，`body=1`、`control=1` |
| 5 `clear` 要求与边缘及控件有至少 24 像素间隔 | 4/4 | 两个入口、两侧服务和两种终端配置均完成 |
| 6 `stable` 在第 5 项基础上等待布局连续稳定 | 4/4 | 同样完成 |

三个超时样本都记录到触摸开始 1 次、移动 6 次、结束 1 次、取消 0 次，未出现 `data-swipe` 属性变更。第 4 次说明预选位置与实际触点可能不同。前两次没有记录命中类别，不能把它们也归因于控件。原样复验仍未通过。

## 键盘边界

[只读计数程序](../../../integration/candidate_timing_order.py)在 `scripts/rust_order_keys.mjs:68–82` 原有监听区间增加事件分类，保留请求列表必须为空的断言。每段检查最近与手动两种顺序，先 ↑ 再 ↓。`boundaries` 按 Python 跨目标、Rust 跨目标、Python 单目标、Rust 单目标排列。`completed` 表示已通过的边界按键数，`writes` 记录该窗口 H114 的提交增量。`counters` 各项为按键序号（0 为 ↑，1 为 ↓）、按键或页面检查阶段、方法和接口类别。未知地址只记类别，不保留请求内容。

两次均完成 4/4。累计 16 个边界观察窗口、32 次越界按键，窗口内请求和排序提交均为 0。窗口外的合法换位和独立设备读回仍按原脚本验证。首次失败记录的 GET 无法据此定位，见 [INT-058](../../issues/INT-058.md)。

## 连接改名

D 首轮 Python 全段完成，Rust 在 `scripts/rust_target_browser.mjs:206–216` 的 rename 阶段报告 Error，原样复验两段完成。[逐步计数](../../../integration/candidate_timing_target.py)按这 11 行记录最后完成的行序号。第 6 步检查改名成功，第 8 步确认列表显示新名，第 11 步比较重新打开详情后的连接代次。只旁观原有 PATCH 和 GET 返回的状态码，不额外发请求或重读响应体。若出现明确的 `Network.getResponseBody` 错误，仅记录类别。

两次均完成 2/2，四段均到达第 11 步，各段改名 PATCH 和重新查看详情时的 GET 均为 200，连接代次保持一致。没有重现首轮的 Error，无法进一步缩小首轮失败步骤或确定其原因。

## 重放和复核

先按[服务方法](service-methods.md)准备已核准的 010 矩阵、完整服务回执和独立的原样复验。脚本从 `docs/acceptance/010/service-D.json` 读取首败和复验摘要。检查同批的原件后运行，保持各次独立。以下使用相同的 Bash 变量，`$space/010D-timing` 和汇总输出必须为新路径。

```bash
base="$space/010D"
args=("$matrix" D "$base-timing"
  --order "$base-ref-remaining" "$base-repeat-order_keys"
  --rename "$base-ref-remaining" "$base-repeat-target_browser")
python -EsB integration/candidate_timing.py run "${args[@]}" || echo '保留失败，按原件检查是否完成'
python -EsB integration/candidate_timing.py verify "${args[@]}" --output "$space/timing-D.json"
```

`run` 只对实际失败且有独立原样复验的项目执行补充输入。若任一输入失败，保留非零退出。`verify` 重新核对源程序、测量脚本、Web、服务、采集日志和分段记录。复核命令成功仅代表原件和记录一致。
