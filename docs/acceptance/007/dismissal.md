# 007 · INT-047 同号待办恢复后的详情

**A 三轮中有一轮未通过，C 三轮均通过。** 在原版页面打开同一合成线程的两个设备。第二台设备用旧版本关闭时先被拒绝，按新版本确认关闭，再交付同号的新问题。核对两台设备是否都取得最新有效详情并能操作。每轮分别启动 A、C，使用 Chromium 桌面。只测试设备关闭和恢复，没有自动作答。

| 独立诊断 | A 第一台 | A 第二台 | C 第一台 | C 第二台 |
| --- | --- | --- | --- | --- |
| [第 1 轮](dismissal-1.json) | 1 / 1 | 2 / 1 | 1 / 1 | 1 / 1 |
| [第 2 轮](dismissal-2.json) | 1 / 1 | 2 / 1 | 1 / 1 | 1 / 1 |
| [第 3 轮](dismissal-3.json) | 3 / **0** | 3 / 5 | 1 / 1 | 1 / 1 |

每格先列观察窗口内新增的 H070 待办索引成功响应，再列 H091 详情成功响应。第三轮 A 第一台设备只保留了先前待办为零的旧详情，没有出现恢复后的问题和操作按钮。第二台取得同键新版本且可以操作。与 [001 的独立诊断](../001/dismissal.md)方向一致。没有新增成功响应无法区分请求未发、被取消或服务端未返回。保留 F15-058、W18-490 的主线排查，不凭两次通过先行关闭。

本表仅计独立诊断，使用 A 的实际 Python 源码和已核验的 Web，C 使用 Rust 单文件。观察点在两个版本上的代码相同。原始 `pending-dismissal` 及另一个 `coalesced` 场景均单独统计，不合并失败数。

```bash
python -EsB integration/dismissal_observation.py --batch 007 "$matrix" \
  "$fe/.local/history-A-0758f07e88b04e8ab9c79280b0d73ac0/frontend" \
  "$browsers" "$space/dismissal-007"
python3 -EsB -m unittest discover -s integration -p test_dismissal_observation.py
```

每轮换新路径。记录浏览器和构建来源、运行脚本、观察标记及计数。实测失败返回非零，完整回执仍保留。
