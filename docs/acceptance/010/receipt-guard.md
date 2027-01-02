# 010 · INT-061 · Firefox 桌面补查

[本批版本](../../../integration/batches/010.json) · [构建](matrix.json) · [四次观察](receipt-guard.json) · [额外一次进程观察](receipt-guard-runtime.json) · [001 的独立记录与方法](../001/receipt-guard.md)

只运行本批 B，加载前端 `7b73c57c` 和主线 `315a1e8b` 的 Python，后端及联调来源分别固定在 `cae2643a`、`8ec1d1c8`。未使用 Rust 服务，没有 A、C、D 的新结果。临时复制的脚本只用独立合成目标，历史失败和当前新增观察相互独立。

| 回执位置 | 观察与界限 |
| --- | --- |
| `attempts` 第 1、3 项 | [W21-007](../../product-inventory/interactions/W21.md#w21-007) 两次均在交付 H086 403 后没有看到原来的未知气泡。旧断言未过，核对入口、未决号、禁发和后续草稿均保留。第 3 项另证旧等待标记已撤下，气泡离开页面，按号核对 H068 并交付拒绝后原气泡重新出现，错误提示与未知状态已区分。两次均在换到另一目标的同号会话后独立观察到新正文、空输入，没有原消息或原错误，两个目标的原生启动次数分别为 1、0。 |
| 第 2 项 | [W23-014](../../product-inventory/interactions/W23.md#w23-014) 仍按原脚本要求手动关闭。浏览器子进程退出 1，没有标准输出，无法从报告确认页面阶段。模拟连接、内存接收器、输入字节、准备第二实例次数为 1、1、0、0。原后置检查失败。没有浏览器报告中的页面摘要，保留 `assets=false`。 |
| 第 4 项 | 使用与 001 相同的附加对照。点击前原菜单节点已自动脱离，确认菜单确实消失后再独立重开，验证新实例、页面写入范围和服务后置条件。通过，计数为 2、2、0、1。这里允许原菜单自动关闭，不能补记第 2 项通过。 |
| 额外一次 | 原点击条件再次无报告，进程退出 1。结束时到第 8 步 `retired`，已核到模拟旧通道关闭、页面旧面板与摘要移除，未到 `dismissed`。错误管道同时命中 `uncaught`、`routeFetch`、`targetClosed`、`bindingFrame`。固定 `scripts/frontend_acceptance/terminal_binding_pair.mjs:72–105` 的在途路由读取与目标关闭相关，未确认发生顺序。原服务后置仍为 1、1、0、0，未通过。 |

[进程观察](../../../integration/receipt_guard_runtime.py) 使用原来的手动关闭条件。浏览器退出时仅向已有错误管道写入已完成步骤数，Python 就地匹配固定类别，保存布尔值、退出码与步数，不保留错误正文。分类为假仅表示未匹配固定片段。额外一次的观测条件不同，不能倒推第 2 项或 001 两次空输出的原因。

建议继续按 P2 维护两条独立检查。脚本退出前需收回在途拦截并单独核对请求结束，始终保留先发生的浏览器断言。控制读取失败时分开核对 [W17-086](../../product-inventory/interactions/W17.md#w17-086) 的预览可见性、草稿是否保留和实际重发次数。配置变化时验证旧面板、通道、摘要与绑定失效，新实例不复用旧标识。尚未核定主线要求、修复提交和原条件复验，暂不关闭。这里没有检查账号变化、真实终端、真实目标撤权或其他内核。

## 重放

环境与 001 相同，`M` 指向 010 完整矩阵，`PY` 为隔离虚拟环境 Python，`D` 为另建私有父目录。每条命令单独执行，失败时保留对应输出，复核前确认各目录已写完索引。输出路径须不存在。已有同一次私有证据时在最后两条命令末尾加 `--check` 逐字核对对应文件。

```bash
umask 077
args=(--group B --cases guard binding --engines firefox --views desktop --diagnostic)
"$PY" -EsB integration/receipt_guard_run.py 010 "$M" "$D/observed-B" "${args[@]}"
"$PY" -EsB integration/receipt_guard_detail.py 010 "$M" "$D/details-B" "${args[@]}"
"$PY" -EsB integration/receipt_guard_runtime.py "$M" "$D/runtime-B"
"$PY" -EsB integration/receipt_guard.py 010 "$M" "$D/review.json" "$D/observed-B" "$D/details-B"
"$PY" -EsB integration/receipt_guard_runtime.py "$M" "$D/runtime-B" --audit "$D/process.json"
```
