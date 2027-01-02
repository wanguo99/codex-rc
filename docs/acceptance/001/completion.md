# A 组 · 终端处理待办、双端撤卡与完成通知

[001 记录](completion.json) · [007 记录](../007/completion.json) · [F22-013](../../product-inventory/features/F22.md#f22-013) · [W24-397](../../product-inventory/interactions/W24-04.md#w24-397) · [W24-399](../../product-inventory/interactions/W24-04.md#w24-399)

两批分别使用本批 A 的 221 份网页资源、主线 Python 源码和该批前端测试夹具。Chromium、Firefox、WebKit 各用两台桌面设备和桌面加模拟触摸设备各测一场。001、007 各 6/6。001 另有一次 Chromium 桌面试跑，保留在 `pilot`，未计入六场。

1. 两个独立浏览器设备登录，同一目标、同代、同一运行中的会话。两端订阅后，各自的完整待办索引均只有同一条待审批项。
2. 由合成原生端发出 `serverRequest/resolved`，模拟该项已在终端处理。两端分别收到新的完整空索引，待办卡片和红点撤下。两页均未调用作答接口，原生端没有收到来自 RC 的答复。
3. 保持两页在前台，第三个设备为建立合成环境时的同账号登录，未打开页面。用受控订阅为三台设备登记模拟通知。向同一会话投递两次相同轮次的 `turn/completed`。每场通知入口见到 2 次完成，消费队列取到 1 次，模拟接收器只收到 1 次。接收的是后台设备。固定标题、完成提示与票据归属均吻合，未包含会话或命令正文。两端仍没有恢复待办或代答。

[测试服务](../../../integration/completion_probe.py)只在内存接收发送调用，主机网络隔离。未使用真实终端、设备订阅、外部提供方或系统推送，未验证工作线程点击票据后的展示。该专项不能代替两端主动竞答、异步问题和真实业务验收。

## 复算

按[双端前提](../../../integration/README.md#双客户端和业务专项)准备各自矩阵、虚拟环境、缓存和仓库外新目录。结果复核重新计算每个页面原件和压缩件的摘要，检查每次日志对应的设备、步骤及计数。仅导出受控字段。

```bash
umask 077
python -EsB integration/completion.py 001 "$matrix001" "$space/pilot" --engines chromium --views desktop
python -EsB integration/completion.py 001 "$matrix001" "$space/full1"
python -EsB integration/completion.py 007 "$matrix007" "$space/full7"
python3 -EsB integration/completion_results.py 001 "$matrix001" "$space/full1" "$space/001.json" --pilot "$space/pilot"
python3 -EsB integration/completion_results.py 007 "$matrix007" "$space/full7" "$space/007.json"
python3 -EsB -m unittest discover -s integration -p test_completion.py
```
