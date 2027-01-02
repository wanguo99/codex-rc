# INT-061 控制拒绝、气泡恢复与旧终端清退

2027-01-01 · 联调用例已拆分。A 组的原版 Web 仍有暂隐差距，交主线核对。新版 B 组在本次范围内通过现行断言，未销号。保留[原始问题](INT-061.md)、[010 对照](../acceptance/010/receipt-guard.md)和 [016 观察](../acceptance/016/adjacent.jsonl)。

使用 [017 固定提交](../../integration/batches/017.json)和[构建回执](../acceptance/017/matrix.json)，A、B 共用主线 `e1f4650e` 的 Python 源码。私有测试目录、合成 SSH 目标、独立数据库和回环端口。Firefox 159.0 桌面，1360 × 840。四次双设备先导均通过。[逐例结果](recheck-scope.jsonl)含 12 行，保留当前断言失败、旧断言失败和完整通过的独立执行。每次核对页面资源与固定构建，未修改候选。

## 消息预览

| 观察 | A 原版 | B 新版 |
| --- | --- | --- |
| 首次执行，行 2、5 | FE13.guard.W17-086 失败 | 10 项完成 |
| 增加失败前计数，行 8、11 | `cards=1`、`unknown=1`，暂隐仍失败 | 两值为 0，10 项完成 |
| 旧版组合断言，行 9、12 | 旧版要求保留本地气泡，5 项完成 | W21-007 组合断言失败，前三项完成 |

- 两组先收到 H096 未知状态，经核对作用域的真实 H086 读取后，仅将页面接收的副本改为 403。两组都显示控制错误、撤掉旧等待标记，保留未决号、独立草稿和核对入口，禁发，仅发出一次消息且无人工核销。计数由[脚本](../../integration/scope_recheck.py)在原暂隐断言前采集，原断言继续执行。
- [W17-086](../product-inventory/interactions/W17.jsonl) 对应 F12-032。A 的旧版断言与暂隐要求冲突。固定主线的 `frontend/src/workspace/outgoingMessages.ts:57–61` 以输入核验和当前选择过滤预览，`transcriptStore.ts:353–358,518–523` 在快照恢复和重置时更改核验标记。请主线核对控制读取拒绝时的预览显示条件。A 的新检查停在暂隐，恢复、第二目标和原生后置未在这条路径执行，旧例成功不能补计。
- B 在新 H086、H067、H045 到达后拦住同号 H068，仍不显示旧内容，禁止重复核对和发送。放行真实未知回执后恢复一份预览，旧错误消失。再将浏览器接收的同号回执改为明确拒绝，页面显示未执行、保留独立草稿。切换至同会话号的第二目标后无旧预览、错误、待处理入口和旧稿。模拟端核对 alpha、beta 的 `turn/start` 分别为 1、0，原操作仍未知且未核销。这里没有模拟真实服务端撤权。

## 终端与退出

[W23-014](../product-inventory/interactions/W23.jsonl) 对应 F20-038。仅向浏览器交付同一代次的目标配置修订变化。两组先确认旧面板、摘要和槽位消失。A 手动关闭仍存在的管理菜单，B 自动卸载。重新打开均没有旧状态或额外通道。重新连接时核对新实例与旧实例不同。

行 3、6 的 T03 观察分别记录 2 次开始、接收、发起关闭和返回，均收到两次 1005 断开通知。模拟端 2 个连接均关闭，两个输入接收器共 0 字节。浏览器 stderr 为空、退出码 0，服务后置完成。仅从面板消失无法判断通道回收或进程退出。旧版无报告的个别运行缺少进程证据，保留原结论。C/D、真实账号变更、移动端、其他浏览器和正式新候选均待独立复验。

## 重放

按[联调环境说明](../../integration/README.md)准备锁定环境和矩阵 M，D 为全新私有父目录。每个命令单独运行，预期 A 的两个命令和 B 的旧断言对照返回非零。不要忽略非零退出或覆盖原始输出。

```bash
umask 077
python3 -EsB -m unittest discover -s integration -p test_scope_recheck.py
"$PY" -EsB integration/scope_recheck.py integration/batches/017.json "$M" "$D/guard-A" --group A
"$PY" -EsB integration/scope_recheck.py integration/batches/017.json "$M" "$D/guard-B" --group B
"$PY" -EsB integration/scope_recheck.py integration/batches/017.json "$M" "$D/detail-A" --group A --detail
"$PY" -EsB integration/scope_recheck.py integration/batches/017.json "$M" "$D/detail-B" --group B --detail
```

实测脚本摘要前缀依次为 `a0f5dce5cadaa` 和 `47f2fc7759a2`，运行器版本见每行 runner。随后复用公共参数入口、收紧结果核验，离线重新检查原始结果及两项工具测试。反例覆盖未关通道、错误断连、额外输入、菜单路径不符、服务后置失败、子进程异常和混用旧断言。
