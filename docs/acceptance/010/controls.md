# 010 · 计划应用、消息和终端状态

[固定版本](matrix.json) · [候选运行入口](../../../integration/candidate_controls.py)

## 计划应用

[四组回执](plan-apply.json)按 A、B、C、D 依次建立独立服务和模拟目标，Chromium 桌面共 24 场。每组的双端先导和五个业务场景都完成。逐项要求计划检查点和原生方法次数一致。

| 情形 | 四组均观察到的结果 |
| --- | --- |
| 立即卸载 | 按编号找回首屏以外的原线程，允许明确恢复 |
| 检查结果未知 | 再次进入时保留未决编号，核对已有操作 |
| 被拒后再提交 | 重新预检并由用户确认，使用新编号，仍需等待卸载 |
| 定位首次失败 | 暂停恢复，完整目录到达后再次查找并手动恢复 |
| 已处理但回执丢失 | 按原编号核对，没有自动重复提交 |

每组五场中的设置更新、原生配置写入和启动新轮调用均为 0。逐场顺序及次数见 `groups.组别.cases[].native`。这批只验证[计划应用流程](../001/plan-apply.md)，工作计划重新生成、并发编辑和后台重连按各自专项记录。

## A 组的两个独立检查

- [消息页面](message-states.json)使用构建后的 A 资源，三种浏览器各通过 E05 和 T07 两项。一次重置后恢复、旧通道重新订阅、草稿保留、缺槽状态与重试回读均完成。此处使用页面夹具，未启动服务。
- [终端状态](terminal-states.json)在主线 Python ASGI 中运行七项，全部通过。覆盖容量、连接、宿主、通知、平台、受限和超时。时钟为合成单调时钟，传输为内存替身，未验证真实空闲时长。

## 复验方法

使用[独立浏览器环境](../../../integration/README.md#双客户端和业务专项)和本批装配目录。每次使用新的输出路径。原测试文件和断言摘要锁定。H100 另查本批前端检出的固定夹具，旧批次只提供一致的源文件摘要。

```bash
for task in terminal messages apply
do
    python -EsB integration/candidate_controls.py "$task" "$matrix" "$space/010-ctrl-$task"
done
python3 -EsB -m unittest discover -s integration -p test_candidate_controls.py
```

原始结果和附带运行工具摘要的 `checked.json` 分开保留。回执中的 `candidate.result` 是本次私有输出摘要。
