# 007 · 合成终端处理后双端撤卡与轮次完成

[四组来源](matrix.json) · [A 组证据](completion.json) · [A 组步骤](../001/completion.md) · [B、C、D 首轮证据](completion-groups.json) · [联调场景](../../progress/frontend-fe13-integration.md#必跑场景)

这次增加 B、C、D 三组共 18 场，首轮全部通过，未重试。A 组引用同批已有的 6 场。每场在一个内核中打开两个独立浏览器上下文，第一台为 1360 × 840 桌面，第二台分别用同规格桌面和 390 × 844 模拟触摸。使用 Chromium 158.0.8127.18、Firefox 159.0、WebKit 27.2。桌面与模拟触摸各占三场。

| 组别及服务 | 实际网页资源数，原件 + br + gzip | 双端撤卡及无代答 | 两设备 H052 运行中转空闲 | 完成通知去重与后台投递 |
| --- | --- | --- | --- | --- |
| A 原版 Web，主线 Python 源码 | 105 + 58 + 58 | 6/6 | 本专项未单独检查 | 6/6 模拟接收器 |
| B 新版 Web，主线 Python 源码 | 113 + 81 + 81 | 6/6 | 本专项未单独检查 | 6/6 模拟接收器 |
| C 原版 Web，Rust 单文件 | 105 + 58 + 58 | 6/6 | 6/6 | 未测 |
| D 新版 Web，Rust 单文件 | 113 + 81 + 81 | 6/6 | 6/6 | 未测 |

## 逐项判断

- [F15-011](../../product-inventory/features/F15.md#f15-011)、[W18-731](../../product-inventory/interactions/W18-08.md#w18-731) 的单项已处理场景。两设备均在同一目标、代次、运行会话看见同一条审批。检查两端的红点、卡片、[详情](../../product-inventory/reports/protocols.md#h091)和[完整待办索引](../../product-inventory/reports/protocols.md#h070)。合成原生端直接发出 `serverRequest/resolved`。两端分别收到新完整空索引，修订不低于各自订阅看到的值，卡片、红点消失。复核两台设备未发起作答请求，原生端收到零条网页答复。未覆盖兄弟请求、子代理、撤权、竞答或真实终端。
- C、D 每场原生端重放已有待办 1 次，收到的网页答复为零。[双端观察](../../../integration/completion_groups_pair.mjs#L50)还在原生端[发送相同的两帧完成事件](../../../integration/completion_groups_probe.py#L30)前后，以两个设备身份分别主动读取 [H052](../../product-inventory/reports/protocols.md#h052)。确认同目标、代次和会话保持接入，待办数为零，活动轮次从存在到消失，状态从 `active` 到 `idle`。末次订阅仍在，完成后未恢复待办。这里核对的是设备读取到的服务状态，不证明页面自动呈现空闲标签，也未逐帧确认服务消费次数。
- [F22-013](../../product-inventory/features/F22.md#f22-013)、[W24-397](../../product-inventory/interactions/W24-04.md#w24-397)、[W24-399](../../product-inventory/interactions/W24-04.md#w24-399) 的同轮次完成通知。B 复用 A 的[服务观察](../../../integration/completion_probe.py#L95)和[页面检查](../../../integration/completion_pair.mjs#L15)。同账号两台前台设备和一个后台设备各登记合成订阅。每场通知入口收到 2 次相同完成，队列消费 1 次，内存接收器仅收到后台设备的 1 次调用，标题、提示和票据归属吻合。未调用外部提供方或系统推送。
- C、D 运行对应的 Rust 单文件，未安装通知订阅。[固定投递夹具](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_push_delivery.py#L459)需监听 443，普通隔离进程不具备此条件，未提高权限或调整网络。服务专项 `push_delivery` 单独核对，不能代替本场双端完成后的通知投递。

## 重放与复算

按[隔离前提](../../../integration/README.md#双客户端和业务专项)准备已核验的 007 矩阵、浏览器、只读虚拟环境及仓库外权限 0700 的新目录。使用该虚拟环境的 Python 执行[串行驱动](../../../integration/completion_groups.py)。离线依赖准备及每场运行均隔离网络和进程，重新建立私有合成状态。B、C、D 分别绑定本批构建回执，C、D 另校验可执行文件摘要，禁用 Python 服务回退。

```bash
umask 077
python -EsB integration/completion_groups.py "$matrix007" "$space/first"
python -EsB integration/completion_groups_results.py "$matrix007" "$space/first" "$space/output.json"
python3 -EsB -m unittest discover -s integration -p 'test_completion*.py'
```

[复算程序](../../../integration/completion_groups_results.py)校验原始日志摘要、网页及压缩件摘要、服务种类、内核版本、视口、输入方式、断言顺序、脚本行号及原生计数。相同私有原件能复算出相同摘要。独立重放只对照业务结果，保留新的日志摘要。首轮固定为 18 场。若有失败，用 `--profiles` 在新目录仅重测未通过组合，复算时用 `--retry` 追加该目录。首轮结果始终单列。原始日志留在私有目录。
