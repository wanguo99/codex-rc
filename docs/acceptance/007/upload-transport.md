# 007 · 工程文件上传切换会话的 WebKit 传输诊断

[固定来源](matrix.json) · [计数及摘要](upload-transport.json) · [F11-026](../../product-inventory/features/F11.md#f11-026) · [W16-193](../../product-inventory/interactions/W16-02.md#w16-193) · [W16-195](../../product-inventory/interactions/W16-02.md#w16-195) · [H101](../../product-inventory/reports/protocols.md#h101)

**首轮 WebKit 停在等待回执的原因已定位到测试转发环节。** 四组两种视口均已向真实 XHR 传入 20 字节的合成文件，许可和分派各执行一次，但 Playwright 的 `postDataBuffer()` 返回 `null`。沿用[原转发](../../../integration/transition_upload.mjs#L18)后，服务返回 422，两个合成目录都没有文件。原检查要求 201 且名称、字节数相符才会进入 `held`。这些失败不能直接认定实际用户通过 WebKit 上传也会丢失文件。

## 保留原结果，另列诊断

[原测试](../../../integration/transition_review.py)首轮 Chromium、Firefox 合计 16/16。WebKit 四组桌面和模拟触摸首轮 0/8，原样复验 0/8。下表只列 WebKit，每组各两场。所有诊断均重新创建合成服务和浏览器状态，未计入首轮。

| 组合 | WebKit 原始证据 | 只加观察 | 直通后真实 201、准确写入和切换中止 | 直通后含页面错误检查 |
| --- | --- | --- | --- | --- |
| A 原版 Web / Python 源码 | [首轮](transitions/upload-switch-A.json) · [复验](transitions/upload-switch-A-repeat.json) | 2 次 422 | 2/2 | 1/2 |
| B 新版 Web / Python 源码 | [首轮](transitions/upload-switch-B.json) · [复验](transitions/upload-switch-B-repeat.json) | 2 次 422 | 2/2 | 2/2 |
| C 原版 Web / Rust 单文件 | [首轮](transitions/upload-switch-C.json) · [复验](transitions/upload-switch-C-repeat.json) | 2 次 422 | 2/2 | 2/2 |
| D 新版 Web / Rust 单文件 | [首轮](transitions/upload-switch-D.json) · [复验](transitions/upload-switch-D-repeat.json) | 2 次 422 | 2/2 | 2/2 |

1. [只加观察](../../../integration/upload_transport_trace.mjs)时，8 场 WebKit 27.2 均记录一次 `error` 和一次 `loadend`，没有 `abort`。在同一 A 组增加 1 场 Chromium 158.0.8127.18 桌面对照，拦截器读到 20 字节，服务返回 201，首目录原件核对一致，七项检查通过。[Python](../../../backend/codex_rc/server/project_files.py#L168)和 [Rust](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/operations/project.rs#L358)均要求正的内容长度。诊断未记录服务端具体报错正文，也未测量线上浏览器的上传。
2. [独立直通](../../../integration/upload_transport_bridge.mjs)只在上述九份原件核对后运行。仅对原许可已通过、拦截器未提供请求体的那一次请求，取 `XMLHttpRequest.send` 实际收到的同一个 `File`，读取其 `arrayBuffer()` 作为原 `route.fetch` 的 `postData`。保持请求地址、设备、文件名和类型的原检查。未另造有效载荷、回包或中止事件，未发第二次 HTTP 请求。保留 4 秒等待、禁重试及禁重定向，继续由本组服务写文件和发出 201。
3. 直通的 8 场均通过[六个业务检查](../../../integration/upload_switch_pair.mjs#L119)。服务写入首件后暂存响应，切换到第二会话时原生 XHR 依次发生 `abort`、`loadend`，没有 `load`。放行原回执后新稿未被覆盖，切回原会话保留旧稿与内联附件，再次切走观察一秒，没有补传或第二件请求。三个握手点和结束时都核对原目录仅有内容一致的首件，第二目录为空。
4. **直通完整通过 7/8。** A 组模拟触摸在六个业务检查后仍有一次 `resize` 页面错误，未拦截额外写入。保留 [INT-029](../../issues/initial.tsv#L30)，现象与[原版服务暂停回执对照](../001/upload-switch.md)一致。该场仅有页面与落盘观察，最终原生调用核验未执行，不能将空回执记作零次。另一种页面或服务通过不关闭这条错误。

## 复算和范围

使用[既有隔离环境](../../../integration/README.md#双客户端和业务专项)、007 矩阵以及仓库外权限 0700 的新目录。执行[串行驱动](../../../integration/upload_transport.py)时，第一条命令保留 WebKit 失败，预期退出 1。第二条根据首轮原始观察判断是否具备直通前提，保留页面错误时也退出 1。分别核对两组目录后再生成去敏计数，不覆盖原件。

```bash
umask 077
python -EsB integration/upload_transport.py "$matrix007" "$space/observe"
python -EsB integration/upload_transport.py "$matrix007" "$space/relay" --relay "$space/observe"
python -EsB integration/upload_transport_results.py "$matrix007" "$space/observe" "$space/relay" "$space/report.json"
python3 -EsB -m unittest discover -s integration -p 'test_upload_transport.py'
```

[复算程序](../../../integration/upload_transport_results.py)校验固定对象、服务和页面资源摘要、原始尝试及原样复验、观察副本、浏览器内核和视口、脚本断言位置、原始日志与文件计数。相同原件可逐字节复算。独立重放会生成新的日志摘要。诊断未验证无拦截的直连上传、真实手机、真实文件或外部目标，也未修改产品、浏览器或原测试。

## 历史复核

`b5713e40` 扩展了 A 组报告。007 和 010 的原始上传记录使用此前的 `baseline_profiles.py`，直接取当前脚本摘要会令三项归档检查失败。[离线核对](../../../integration/transition_sources.py)从 `559ec773` 读取当时的文本，检查完整摘要和三种浏览器版本，两次运行和两批证据分别校验。原始报告、执行脚本和检查标准均保留。运行 `python3 -EsB -m unittest discover -s integration -p test_transition_sources.py` 可检查版本、脚本、批次和页面摘要变化被拒绝的情况。
