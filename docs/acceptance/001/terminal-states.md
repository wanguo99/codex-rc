# A 组 · 终端错误提示、空闲计时与清理

[001 结果](terminal-states.json) · [007 结果](../007/terminal-states.json) · [协议位置](../../comparison/001/protocols/websocket.tsv) · [运行入口](../../../integration/terminal_states.py) · [合成条件](../../../integration/terminal_states_probe.py)

两批各运行 7 项，均得到预期帧与清理结果。使用主线 `315a1e8b` 的 Python 源码和实际 ASGI 路由，内存客户端和受控传输替身。每次用各自的 A 组构建记录核验版本。下表给出每批各自的结果，不合并分母。

| 协议表序号 | 条件 | 观察 |
| --- | --- | --- |
| 46、62 | T08 提醒和 T07 空闲错误 | 模拟单调时间在 1,739 秒无提醒、1,740 秒一次提醒，1,741 和 1,799 秒不重复。1,800 秒产生 idle 错误，释放后同页可重新进入 |
| 51 | T07 容量 | 同页重复、同一所有者第 5 页、全局第 33 页均收到 capacity。释放 1 页后原来受限的新所有者可进入。累计 36 个客户端，33 次模拟连接和 33 次释放 |
| 52、53 | T07 仅控制连接和平台限制 | restricted 与 platform 各在建立模拟传输前返回。取消条件后可再次进入。平台项只核对 Windows 标志下禁止检查 |
| 56 | T07 主机状态 | 替身报告主机核验失败时返回 host，未产生可用传输。另一次进入正常 |
| 63 | T07 连接中断 | 就绪后模拟中断，返回 connection，记录关闭，随后可重新进入 |

七个位置均补充为**部分验证**。保留[首份通道报告](../../comparison/001/protocols/README.md)的原始判定。未等待 30 分钟，未进行耐久测试。未测实际主机或 Windows、真实网络、浏览器文案及单文件在这些条件下的响应。不得将本组证据用于 Rust。

在普通用户隔离环境，从两个固定矩阵重新提取各自的主线。每个命令需要独立的新目录。报告中的 `run` 是对应矩阵的 A 组来源标识。

```bash
python -EsB integration/terminal_states.py 001 "$matrix001" "$space/terminal-states-001"
python -EsB integration/terminal_states.py 007 "$matrix007" "$space/terminal-states-007"
python3 -EsB -m unittest discover -s integration -p test_terminal_states.py
```
