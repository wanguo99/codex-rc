# INT-102 · H064 拒绝响应复核

023 的 B、D 各三次拒绝均通过新增的字段和内容校验。**INT-100 仍未通过**，在途禁用时 B 仍返回 503，D 仍返回 409，判定程序按该差异退出 1。此次校验不能追认历史响应，也未修改产品。

[本次回执](quota-error.json)对应[原矩阵](matrix.json)两份单文件。通过 [独立驱动](../../../integration/quota_error_023.py) 在私有网络中串行运行，使用新的合成 Web 用户、数据目录和 SSH 目标。复用提交 `17156661` 的冷启动步骤和产品探针。[原两次记录](quota-service.json)按该提交逐字节核对，未重写。新运行号前缀为 `2053b52e`。

| 023 成品 | 设备一注销后 | 管理员禁用期间设备二在途 | 禁用完成后再读 | 严格校验 | 原生额度读取 |
| --- | --- | --- | --- | --- | --- |
| B Python | 401 | 503 TARGET_READ_UNAVAILABLE | 401 | 3/3 | 1 |
| D Rust | 401 | 409 STALE_SCOPE | 401 | 3/3 | 1 |

四个 401 的错误码均为 `AUTH_REQUIRED`。禁用之前，确认被扣住的合成原生回包实际携带额度窗口和私有测试标记。禁用完成后，B 的旧 HTTP 任务已结束，模拟端未能再发送回包。D 的旧任务仍在等待，模拟端发送成功。该观察无法直接确定服务内部处理顺序。两组在禁用后重读均未新增原生额度调用。

## 新校验的边界

旧工具按响应原文排除少量字段，遗漏其他字段、转义字段和描述夹带的额度。原模型工具只校验成功响应。新探针保留旧检查，另对拒绝响应作以下限制。

- 要求真实 JSON 响应，拒绝占位标志、重复键、嵌套结构、额外字段和非字符串值。仅接受 `code`、`detail`、`requestId` 三个字段。
- 逐条核对 HTTP 状态和错误码组合。解码后的完整描述须匹配固定源码中相应公开常量的摘要。主线参考 `backend/codex_rc/http_contract.py` 和 `backend/codex_rc/server/catalog.py`，Rust 参考 `rust/src/auth.rs` 和 `rust/src/web.rs`。这些约束只用于本批输入，文案或错误结构改变时须重新审阅。
- 检查各字段均无私有测试标记，编号为规范格式的 UUID v4 且同一组内不重复。编号、描述和回包内容只在内存中核对，公开回执不含实际请求编号或错误原文。
- [离线反例](../../../integration/test_quota_error_023.py)覆盖附加额度分组、窗口、嵌套值、描述夹带百分比和 JSON、私有标记、重复或转义字段、编号复用、错误码错配及归档缺项。四个测试方法均通过。

本次只覆盖注销、在途禁用及禁用后再次读取，未覆盖所有错误路径、真实用户数据、浏览器显示或日志系统。未据此判定其他响应无泄露。

## 复验

`PY` 指向联调虚拟环境解释器，`M23` 为已核验的 023 矩阵。下列最后一条先写入新文件，再按严格检查和登录失效两项结果退出。复查同一轮原始目录时省略 `--output`，逐字段核对公开摘要。

```sh
umask 077
export TMPDIR="$(mktemp -d "$PWD/.local/quota-error.XXXXXXXX")"
"$PY" -EsB integration/quota_error_023.py "$M23" "$TMPDIR/attempt"
"$PY" -EsB -m unittest discover -s integration -p 'test_quota_error_023.py'
"$PY" -EsB integration/quota_error_023_results.py "$M23" "$TMPDIR/attempt" --output "$TMPDIR/receipt.json"
```
