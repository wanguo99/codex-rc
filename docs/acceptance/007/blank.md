# 007 · 首条消息后的两种刷新时点

[四组构建](matrix.json) · [同批首轮](blank.jsonl) · [WebKit 触摸复验](blank-repeat-w.jsonl) · [Chromium 桌面复验](blank-repeat-c.jsonl) · [非页面逐项核对](../../comparison/007/nonweb/README.md)

同一批的四组均在三内核与桌面、触摸两种视口下执行 [001 的目录、空会话与刷新条件](../001/blank.md)。双端先导 24/24 通过。48 次独立业务流程中，消息确认后立即刷新 22/24 通过，等页面显示原生条目并清空输入框后刷新 23/24 通过。结果可按组、场景、内核和视口检索。

- WebKit 触摸，A、B 的 `blank-immediate` 均已通过 `F16-011.read`，随后在 `FE3.account.scope` 失败。两次均有 1 个刷新期间的待办请求访问错误，未取得完整的原生收尾断言。独立重跑 A 仍失败且同类计数为 1，B 通过。继续保留 INT-035。这几次已读回唯一消息。
- Chromium 桌面，B 的 `blank-rendered` 没有生成浏览器运行报告，无法确定停在哪个页面操作。独立重跑取得 18 个断言并通过。首轮仍按未核实处理。

两份复验的双端先导均保留，未合并进首轮。重建时在 [配对入口](../../../integration/paired.py) 使用 007 固定来源和独立新目录，分别指定 `--groups A B --cases blank-immediate --engines webkit --views touch` 与 `--groups B --cases blank-rendered --engines chromium --views desktop`，再由 [汇总程序](../../../integration/rollup.py) 按原范围提取。
