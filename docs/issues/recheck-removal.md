# INT-008 工程上传期间移除、取消和重新选择

2027-01-01 · [固定 017 输入](../../integration/batches/017.json)的 B、D 专项各 6/6，另有双设备先导 12/12。历史首败未再现，保留 P1 等待正式候选。适用 [W16-228、229、230 和 191、192、216](../product-inventory/interactions/W16.jsonl)。按[当前映射](../product-inventory/mappings/interaction-feature.jsonl)分查 F13-012、F11-023、F12-013 和 F11-026。

## 历史断点与本轮输入

- [001 B 首败](../acceptance/001/core.jsonl#L44)在第 52 项之后，W16-229 同时检查普通文件消失、草稿不变和进度可见。未留下哪个条件失败的证据。[独立重试](../acceptance/001/control.jsonl#L7)及[后续对照](../acceptance/014/feedback.md)无法证明原故障已修复。
- [017 原入口](../acceptance/017/priority.jsonl)四组 24 例均在 W16-167 后超时。前端 `622b3061` 的 `attachment_pair.py:38` 使用根目录，`attachment_pair.mjs:100` 要求工程入口可用。根目录没有可用目录版本，这些运行没有到达上传中移除。保留原入口和原判。
- [017 补充夹具](../../integration/batches/017-removal.patch)分开检查[原件回执待交付](../acceptance/017/removal.json)及[改名前临时文件](../acceptance/017/removal-staged.json)，两组专项各 12/12。两者都在切目录后验证首件落点，未执行取消和人工重试。
- [本轮脚本](../../integration/removal_recheck.py)只从前端 [44429c9f](https://github.com/wanguo99/codex-rc/commit/44429c9f4331235f6ecae61f744668103734005b) 提取 5 个验收文件，逐个核对原 017 内容和新夹具摘要后在临时副本装入。产品仍使用 [017 矩阵](../acceptance/017/matrix.json)对应的新版 Web。B 用固定主线 Python 源码，D 用已核对的 Rust 单文件。回环 HTTPS、独立库和账号、合成 SSH/SFTP 目标和模拟原生服务。

## 结果

[24 行回执](recheck-removal.jsonl)按 Chromium 158.0.8127.18、Firefox 159.0、WebKit 27.2 排列。每组两个视口，桌面 1360 × 840、触摸模拟 390 × 844。每条先导 15 个检查，每个上传输入 83 个页面检查和 1 个服务后置。按请求对象核对单件上传及重选响应，再按独立目标的真实文件字节验证重选结果。

1. 根目录入口禁用，无目录版本，未选件、未发 H101。合法目录下的另一个会话禁止消息输入，但允许独立选择工程文件。切回后草稿、图片和文本文件仍在。
2. 首件已收到真实 201、浏览器完成回调挂起时逐项检查移除图片、保留文本文件、移除文本文件。第二次在临时文件已完整写入、改名前三秒核验窗内重复操作。两次都保留原文、100% 进度和不可重复选件状态，无提前成功提示。第二次还实测可编辑、合法草稿可发送。上传中未点击发送，同时发送另验 INT-041。
3. 改名前目录漂移得到 409 和 `PROJECT_DIRECTORY_CHANGED`，切回重新核验。取消当前 XHR 后同一请求失败，停发剩余件，恢复选择入口，提示核对目录。等原核验窗结束仍保留取消提示，无自动重放。重新加入附件后，核对文字、图片、文件与进度收尾。
4. 用户明确重新选择同名文件后，B 六次均返回 409，实际保留原件 262,144 字节。D 六次均返回 201，实际为从头上传的重试内容。未出现部分文件、残留临时件或变化目录写入。W16-191 已说明取消无法保证远端尚未写入。两种结果均需对照本次回执和实际文件，不把状态码固定为跨候选预期。
5. 每例 9 次 H101 依次为非法名称 422、原件 201、批次首件 201、同名保护 409、两件超限原件各 201、漂移 409、取消、人工重选。工程阶段无 H096。最后明确发送混合内容，H096 一次返回 200，原生 `turn/start` 仅一次，操作号、文字、两份文件、解码图片均匹配。

`counts.retry` 是重选 HTTP 状态码，`saved` 是由实查内容推得的对应状态码，`cancelled` 是已按请求对象核对的中断次数，`confirmed` 是服务端核对的消息数。http 仅保留 H086、H101、H096，字段为相对毫秒、设备号、事件、请求序号及接口或状态。H086 的数量本身不证明逐件预检归属。未覆盖实机、真实账号或新候选。

## 重放

按[联调环境说明](../../integration/REPLAY.md)准备锁定依赖、可读取上述交接提交的仓库、已核验的矩阵 M 和私有父目录 D。各次使用新的输出目录。对照旧入口时另用 `--original`，预期保留根目录的失败。

```bash
umask 077
python3 -EsB -m unittest discover -s integration -p test_removal_recheck.py
"$PY" -EsB integration/removal_recheck.py integration/batches/017.json "$M" "$D/chromium" --engines chromium --groups D B
"$PY" -EsB integration/removal_recheck.py integration/batches/017.json "$M" "$D/firefox" --engines firefox --groups D B
"$PY" -EsB integration/removal_recheck.py integration/batches/017.json "$M" "$D/webkit" --engines webkit --groups B D
```

实测工具摘要前缀 `3b47fe1b85bc`，运行器 `c33f835506ac`。后续对原报增加视口、9 次上传与计数字段核验，离线复算全部通过。4 个工具测试复核旧输入、夹具、范围和反例、实际矩阵与逐请求结果。下个正式候选需按其夹具提交、目录契约及实际文件重新验证。
