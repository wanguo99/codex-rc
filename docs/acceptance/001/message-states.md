# A 组 · 页面收到旧格式增量或不完整终端状态

[001 记录](message-states.json) · [007 记录](../007/message-states.json) · [浏览器脚本](../../../integration/message_states.mjs) · [协议表](../../comparison/001/protocols/websocket.tsv)

两批各测试 Chromium、Firefox、WebKit。每个内核两项，分别完成 6/6。使用 A 组固定网页和主线工作台测试夹具，模拟服务端消息，未启动真实服务。两项均核对页面加载了构建后的脚本资源，无命令、会话生命周期或人工答复写入。

| 表中序号 | 场景 | 核对结果 |
| --- | --- | --- |
| 23 · E05 | 390×844。已协商恢复协议，已有正文、正常增量和未发草稿，再收到旧格式正文 | 保留可读版本，同一连接只重订一次，目标与代次不变。旧订阅晚到和新订阅重置前的普通增量都未渲染。接到新重置后能继续追加，草稿仍在。历史 HTTP 只读一次 |
| 65 · T07 | 1280×800。会话管理中的终端清单回复缺少 `slots` | 提示状态未知，仍显示上次记录，检查按钮可操作。再次检查获得完整清单后显示前台空闲。只有两次检查，无交互式终端面板或资源加载 |

上述补测各给出一类输入的局部观察，保留原协议表的服务配对结论。没有验证任意格式异常、真实终端或真实服务产生这些回复的条件。另见[受控的 Python 状态帧](terminal-states.md)。

在隔离环境按批次选择已经核验的矩阵，输出目录必须新建。记录的 `serviceStarted` 为假。仅保留脚本、资源与运行摘要和已完成的检查名。

```bash
python -EsB integration/message_states.py 001 "$matrix001" "$space/messages-a-001" --browsers "$browsers"
python -EsB integration/message_states.py 007 "$matrix007" "$space/messages-a-007" --browsers "$browsers"
python3 -EsB -m unittest discover -s integration -p test_message_states.py
```
