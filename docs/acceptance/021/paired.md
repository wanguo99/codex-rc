# 021 B/D · 双设备、切换、归档与排序

2027-01-01 · [来源与成品](README.md) · [三次独立流水](paired/runs.json) · [逐项状态](paired/paired.jsonl) · [异常摘要和控制台事件](paired/diagnostics.json)

B 与 D 分别加载 021 的同份 Web。B 用锁定主线的 Python 测试服务，D 用 Rust 成品，均配临时状态和本地合成 SSH。Chromium 158.0.8127.18，桌面与触摸模拟。每轮按 B、D 顺序逐组执行，每组先运行 clients，再运行 selection、batch、order，各两个视口。首报与两轮复测的 16 个输入完全相同。两个后端的证据单独保留。

|尝试|阶段|结果|
|---|---|---|
|ed103dc0|prepare-B|npm 离线安装 ENOSPC，退出 228。临时文件系统仍有容量，但检查时只剩约 8,500 个可分配文件节点。16 项未运行。|
|6c7a718f|probe|依赖放到仓库私有临时目录后安装成功，合成 SSH 的套接字路径过长，16 份错误流均以 AF_UNIX path too long 结束。没有页面报告，未计为产品失败。|
|d0a2156f|complete|只将长路径下每个探针的临时运行目录分离到独占短路径，安装目录和其他输入不变。B、D 分别 8/8 通过。|

INT-087 记录后两轮的路径问题。新版执行器保留独立 HOME 和每个输入的临时目录，按文件系统字节计算路径长度，套接字过长或存储错误有专用线索。首次磁盘限制仍需选择容量与文件节点充足的私有安装目录。未删除共享缓存，也没有扩大超时或跳过断言。

## 通过的具体范围

每组每个视口分别取得双设备 15 个、切换 6 个、归档批次 12 个、排序 4 个检查点。包括运行中交互回放和已读、重连及过期拒绝，双端选中与刷新读回，归档复核及原生计数，H114 初读、提交与持久化。具体检查编号以逐项记录为准。未覆盖所有损坏批次恢复、真实设备和旧首败环境。

末轮没有页面异常、崩溃和套接字错误标记。8 次输入共计 9 个控制台错误标记，紧邻同页 H074 的 5 次 409 和 H092 的 4 次 409，在其后 0 至 2 毫秒发生。按顺序记录相邻关系，未收集控制台原文，不能确定因果或宣称控制台零错误。诊断数组按试验名、页面序号、时间毫秒、接口、请求序号、响应码、相邻间隔毫秒排列。

在 Linux 私有虚拟环境中选择全新目录，保留单槽顺序。重读合并文件时按尝试编号区分三轮。前两轮的原始执行工具为 8042f7d3 中的 replay.py。

```sh
D=$(mktemp -d "$PWD/.local/paired021.XXXXXXXX")
mkdir -m 700 "$D/temp"
export TMPDIR="$D/temp"
python -EsB integration/replay.py integration/batches/021.json "$matrix" "$D/run" --groups B D --cases clients selection batch order --engines chromium --views desktop touch
python -EsB integration/replay_evidence.py integration/batches/021.json "$matrix" "$D/export" "$D/run"
```
