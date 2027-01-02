# 010 · 两台设备同时看见同一待办

[固定矩阵](matrix.json) · [A 六场](completion.json) · [B、C、D 各六场](completion-groups.json) · [联调场景](../../progress/frontend-fe13-integration.md#必跑场景)

2026-12-30 重新执行四组共 24 场，首轮均通过。每场使用两套独立浏览器上下文，同一合成账户、不同设备。第一端是 1360 × 840 桌面，第二端分别为同尺寸桌面和 390 × 844 模拟触摸，三个内核各测一遍两种组合。内核为 Chromium 158.0.8127.18、Firefox 159.0 和 WebKit 27.2。

| 组别 | 网页及后端 | 原件、br、gzip | 双端撤卡且无代答 | 双设备主动读取 H052 | 后台模拟接收器去重 |
| --- | --- | --- | --- | --- | --- |
| A | 原版 Web 与主线 Python 源码 | 105、58、58 | 6/6 | 未单测 | 6/6 |
| B | 新版 Web 与主线 Python 源码 | 115、83、83 | 6/6 | 未单测 | 6/6 |
| C | 原版 Web 与 Rust 单文件 | 105、58、58 | 6/6 | 6/6 | 未测 |
| D | 新版 Web 与 Rust 单文件 | 115、83、83 | 6/6 | 6/6 | 未测 |

## 实测范围

- [F15-011](../../product-inventory/features/F15.md#f15-011) 与 [W18-731](../../product-inventory/interactions/W18-08.md#w18-731) 的单项完成路径。两个页面在同一目标、代次和会话看到同一审批项，核对红点、详情 H091 和完整待办索引 H070。合成原生端发出 `serverRequest/resolved` 后，两个页面均收到新的空索引、撤卡并去掉红点。随后发送同一轮的两帧 `turn/completed`，未出现重复待办。网页作答和原生端收到的网页答复均为零。
- A、B 另查 [F22-013](../../product-inventory/features/F22.md#f22-013)、[W24-397](../../product-inventory/interactions/W24-04.md#w24-397)、[W24-399](../../product-inventory/interactions/W24-04.md#w24-399)。两台前台设备和另一台后台设备各登记合成订阅。[通知观察](../../../integration/completion_probe.py#L94)逐场核实完成入口收到 2 次、队列消费 1 次、内存接收器只收到后台设备的 1 次调用，并核对标题、提示与票据归属。
- C、D 的[原生夹具](../../../integration/completion_groups_probe.py#L22)每场还重放已有待办 1 次。[两端主动读取](../../../integration/completion_groups_pair.mjs#L89)同会话 H052，在撤卡后看见运行中，完成后看见空闲，轮次消失，待办仍为零，最后的订阅仍在。未验证页面能否自动呈现空闲标签，未计算服务逐帧消费次数。

这些结果只适用于单待办、模拟原生端和上述桌面、模拟触摸组合。没有接入真实终端或外部推送服务，也未在本专项覆盖竞答、兄弟待办、子代理、撤权、实体移动设备及系统推送。

## 重放与复核

按[隔离前提](../../../integration/README.md#双客户端和业务专项)准备 `matrix010` 所指的已核验四组矩阵、只读浏览器依赖、非特权虚拟环境和仓库外 0700 目录 `space`。在仓库根执行。`python` 指该虚拟环境的解释器。每次准备依赖与启动浏览器均隔离网络及进程，仅用合成数据。[驱动](../../../integration/candidate_completion.py)核对原脚本及 007 公开回执中的脚本摘要，实际输入限 010 的四个提交、构建标识、网页原件和压缩摘要，C、D 另核对二进制。

```sh
umask 077
python -EsB -W error integration/candidate_completion.py completion "$matrix010" "$space/a"
python -EsB -W error integration/candidate_completion.py completion-groups "$matrix010" "$space/bcd"
python3 -EsB -W error integration/candidate_completion_results.py capture completion "$matrix010" "$space/a" "$space/completion.json"
python3 -EsB -W error integration/candidate_completion_results.py capture completion-groups "$matrix010" "$space/bcd" "$space/completion-groups.json"
python3 -EsB -W error integration/candidate_completion_results.py verify completion docs/acceptance/010/completion.json
python3 -EsB -W error integration/candidate_completion_results.py verify completion-groups docs/acceptance/010/completion-groups.json
```

[复算程序](../../../integration/candidate_completion_results.py)从原件重核网页摘要、脚本行号、视口、输入、断言次序和计数。上述两份首轮回执均以同一批私有原件复算两次，逐字节一致。独立重放的日志摘要可变。若有失败，在新目录使用 `--profiles` 仅复测失败组合，A 每个组合单独一份目录，B、C、D 用同一份复测目录。复算时每轮追加一个 `--retry` 及该轮全部目录，保留首轮。原始日志不入库。
