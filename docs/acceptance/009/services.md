# 008、009 · 终端及相邻操作的服务对照

[008 选择与回执](../008/selected-services.json) · [009 选择与回执](selected-services.json) · [008 诊断](../008/timing.json) · [009 诊断](timing.json) · [007 全服务对照](../007/services.md)

两版均使用 `315a1e8b` 的 Python 源码作为同网页参照，分别运行各批独立的 D 组 Rust 单文件。只取终端、目标范围、角色、聊天控件、迟到结果、排序与在场等 14 个专项。每个专项可能使用多个全新网页和服务。另列额外内核和诊断，不与 007 的 234 项混算。

| 组合 | 首轮 | 原条件重放 | 仍须解释 |
| --- | ---: | --- | --- |
| 008 D | 13/14 | chat_controls 通过 | 关闭终端入口的 Python 参照从菜单进入计划后，右滑返回曾超时 |
| 009 D | 12/14 | chat_controls、late 各一次仍失败 | 前者同样止于 Python 参照。后者通过 Python 后，Rust 等待迟到的邀请响应时中断 |

[008 双设备相邻操作](../008/adjacent.jsonl)独立于服务脚本，B、D 各 60 场业务和 6 场先导均通过。覆盖事件、竞答、目录、工具连接与工作区、发送时绑定、权限、代次、会话和修订变化。

## INT-038 · 迟到邀请

对应 F03-024、W04-057。先建立回环合成用户，暂缓向网页交付邀请操作的真实 201，再切换当前身份。保持原超时和身份检查。008 首轮以及独立计数诊断均完成。009 首轮、复验和两次计数诊断均在同一阶段中断。两次诊断均完成 Python 参照。

009 的两次 Rust 观察都记录转发完成 1、浏览器响应匹配 0、相同请求网络失败事件 0、超时 1。原断言要求转发和浏览器收到回执都完成。该次未执行后续内容检查，不能据此断言页面显示了旧邀请，也不能记为已通过。继续由联调、前后端核对交付时序。参见[初次问题及目标行为](../../issues/README.md)。

## 手势与终端

- [INT-053](../../issues/INT-053.md)保留触点、控件、布局稳定性及按入口返回的独立观察。两批在布局稳定且确认非控件起点时完成全部四段检查。原位置的失败仍开放。
- Firefox 和 WebKit 的 workspace_presence 四次均通过。两批 Firefox 的终端首轮都停在 Python 系统粘贴，合成输入后完成。保留 INT-027 的系统剪贴板限制。
- 两批 WebKit 在 Rust 替换旧终端实例时均失败，原样重放仍失败。每批额外两次关闭观察，四次 Python 正常关闭，四次 Rust 均记录一次错误后关闭。保留 INT-026。此处与[只读清单帧](terminal-review.md)为不同检查。

## 复核方式

使用[服务对照](../../../integration/README.md#服务对照)的受控环境。以本批的固定提交和已核实的构建目录运行。每次均用全新的私有目录。所选的 14 项见 [SUITES](../../../integration/frontend_increment.py)。按原样重放表中失败输入。浏览器补充组按[事件与终端](../../../integration/README.md#事件与终端)运行。各条独立执行，保留非零退出。

```bash
python3 -EsB integration/frontend_increment.py --number 009 services "$matrix009" "$space/services.json" \
  "$first" "$firefox" "$webkit" --repeat "$late" --repeat "$controls" --paste "$paste" \
  --webkit-repeat "$replace" --trace "$close1" "$close2"
python -EsB integration/timing_review.py 009 "$matrix009" "$space/delay" late
python -EsB integration/timing_review.py 009 "$matrix009" "$space/touch" chat_controls
python -EsB integration/timing_review.py 009 "$matrix009" "$space/content" chat_controls --locate --body --clearance --settled
```

008 仅重放一次 chat_controls，去掉 `--repeat "$late"`。先按 [原触点、命中观察、正文坐标、控件距离和稳定布局](../../../integration/timing_review.py)分别取样。后四种依次累加命令行选项，各创建新目录。每次由 `verify_trace` 重读原脚本、产物、日志、退出码及计数。日志中没有完成记录的后续检查不计为零。
