# 010 · 编辑保留和新建会话

[本批构建](matrix.json) · [逐场对照](../../comparison/010/pairs/profiles.tsv) · [007 输入说明](../007/drafts.md)

三种浏览器各自分桌面和模拟触摸。数字为本批实测，链接包含具体输入、检查和服务运行号。先导是另起的双端接入检查，不计入主体。

| 主体场景 | A | B | C | D |
| --- | ---: | ---: | ---: | ---: |
| [两端保存提示词后保留新输入](draft-loss.jsonl) | 0/6 | 6/6 | 0/6 | 6/6 |
| [目标目录迟到，保留退出 Plan 后的新草稿](goal-input.jsonl) | 0/6 | 6/6 | 0/6 | 6/6 |
| 目标目录先同步 | 6/6 | 6/6 | 6/6 | 6/6 |
| [首条消息回执后立即刷新](blank.jsonl) | 4/6 | 4/6 | 6/6 | 6/6 |
| 先等首条消息渲染 | 6/6 | 6/6 | 6/6 | 6/6 |
| [目录订阅和退避](discovery.jsonl) | 12/12 | 12/12 | 12/12 | 12/12 |
| [初始等待](wait.jsonl) | 6/6 | 6/6 | 6/6 | 6/6 |

## 原始失败和重复观察

- [INT-006](../../issues/INT-006.md) 的 A、C 各六条均同时出现 `INT.prompt.lost.1`、`INT.prompt.lost.2`。双端均丢失后输的内容，最终止于重新打开编辑器。首轮独立先导 21/24。A Chromium 两个视口没有有效先导回执，D Chromium 桌面在 W18-647 超时。[原样复测](prompt-replay.jsonl)含桌面和触摸，四个先导均通过，A 两个主体均再次丢失，D 两个主体均完成。B、D 本轮未出现 [INT-050](../007/drafts.md) 的后续主动保存问题，不能由此关闭偶发问题。
- [INT-048](../../issues/INT-048.md) 的 A、C 在目录迟到时共 12 次命中 `INT.goal.draft.gap`。尽管观察进程退出码为零，编辑器已不再保留新草稿，记未通过。每组 6 个独立先导均通过。
- [INT-035](../001/blank.md) 的 A、B 在 WebKit 27.2 两个视口均已检查到 F16-011.read，随后出现一次刷新期待办访问错误，最终止于 FE3.account.scope。[重放](blank-repeat.jsonl)四次主体均在相同步骤失败，另四次先导均通过。不能据此认定首条消息丢失或原生调用次数已核实。首轮空白、目录订阅和初始等待的三套独立先导各 24/24。

按[同批命令](../../../integration/README.md)在新的私有目录运行 `joint.py`，指定 `--number 010` 及 `draft-loss goal-input blank discovery wait`。补测仅以 `paired.py` 各自另选 A、D 的 Chromium 双视口 `prompt-server` 和 A、B 的 WebKit 双视口 `blank-immediate`，由 `rollup.py` 逐条再读。
