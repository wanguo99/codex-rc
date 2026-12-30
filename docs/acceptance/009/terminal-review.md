# 009 · Firefox 桌面切换会话后的只读回包

用 [009 固定提交](../../../integration/batches/009.json)和[本批 B、D 构建](increment.json)，各跑一次 [008 首次发现差异的切换条件](../008/terminal-review.md)。两次均是 1280 × 800、正常授权的合成会话和浏览器真实 HTTPS/WSS。[完整回执](terminal-service.json)仅对应这个条件，未重跑 008 的其他范围。

| Firefox 桌面 | 主动只读核对 | 原生关闭后协议层观测到的 inventory | 原生关闭后页面收到的 message | 页面验收 | 附加的「无迟到帧」条件 |
| --- | ---: | ---: | ---: | --- | --- |
| B · Python 固定源码服务 | 2 | 0 | 0 | 通过 | 通过 |
| D · Rust 本批程序 | 2 | 1 | 0 | 通过 | 未通过 |

首次主动核对在选择改变时仍等待加载脚本，脚本返回后没有连接。重新选择原会话，再次点击才核对同槽的新实例。最后一次点击发起第二次核对，[合成目标](../../../integration/terminal_review_probe.py)暂缓返回。切换后，浏览器已调用原生关闭且只观察到前一次成功回包，才允许合成目标继续。两条只读连接都触发原生关闭事件。等候关闭后再观察 250 毫秒，另一会话无旧摘要和无效警告，没有打开交互窗格、TTY 或输入。

D 和 [008](../008/terminal-service.json) 同条件均出现一次协议层迟到，页面没有消费。原生关闭调用、浏览器协议事件与服务端收到关闭的时刻不同。该用例不测服务端收包时刻，也无法判断其他浏览器是否只是不展示关闭过程中的帧。此项保留 `pageVerified=true`、`wireQuiet=false`、`passed=false`，不据此认定 009 引入前端回归。

按 [008 的隔离环境](../008/terminal-review.md)准备 `PY`、`MATRIX` 和新输出目录的父目录 `OUT`，将 `MATRIX` 指向 009。执行器核对已发布矩阵及同一批次文件。严格条件未通过时保留非零退出码。

```bash
"$PY" -EsB integration/terminal_review.py 009 "$MATRIX" "$OUT/firefox-switch" service \
  --groups B D --engines firefox --views desktop --conditions switch
```
