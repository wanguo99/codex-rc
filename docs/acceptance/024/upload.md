# 024 A/B · INT-054、INT-055 首件上传后的目录变化

2027-01-01 · [固定来源](../../../integration/batches/024.json) · [矩阵](matrix.json) · [018 历史记录](../018/upload.md) · [023 调用点分析](../023/upload-request-origin.md) · [本轮驱动及重读](../../../integration/ab024_upload.py)

## 取证方法

此次沿用 [018 的目录、回执及逐件断言](../../../integration/upload_018_paths.py)、[023 的逐请求观察器](../../../integration/upload_request_origin.py)和[调用点检查](../../../integration/upload_request_origin_results.py)。每场在独立网络和进程空间启动主线 `2ab97024` 的 Python 源码服务、临时用户和合成 SSH/SFTP。用 HTTPS 核验服务实际提供的 024 成品 Web 文件及压缩副本。单文件服务的独立验证见[接口复核](services.md)。浏览器为 Chromium 158.0.8127.18，桌面 1360×840，保留 10 秒控件等待。

只在首件之后扣住第二件真正的逐件目录核验 H086。限定同一选择、同一会话、发起和返回时已发送件数均为 1，且未与 H067 配对，另核对调用栈所在方法。对应原版 `frontend/src/adapters/apiV2.ts` 第 699、727 行和新版 `rust-frontend/src/adapters/v2/commands.ts` 第 108、132 行。成品应用脚本用完整摘要锁定，下表为各脚本第 2 行实际调用栈列号。

|组|脚本|逐件 H086|命令 H067|命令 H086|
|---|---|---:|---:|---:|
|A|`RcApp-BGnB83er.js`|23372|23787|23735|
|B|`RcApp-Cuz6bR8r.js`|35801|37047|37020|

先导 A `32b175c0636e4bef8c5e616a13ca97ec`、B `409a84c031744ba1b8f8f80032786ffb` 的原页面和存储断言均完成，追加的调用点重读均退出 1。两条异步 H086 在 Chromium 栈中指向调用方的 `await`，初版读取器误用了被调用方法名所在列。核对两份实际脚本后只校正这四个精确列号，逐件筛选、方法范围、交互、时限、回执和落盘判据均未改。保留两组先导，不计入下表。

## 复跑和独立重读

**4/4 通过。** 两组均只在原目录留下 15 字节的首件，文件名和内容完整。变化后的目录为空。每场的第一件 H101 第 4 步发起，第二件的 H086 第 5 步发起、第 7 步收到旧目录、第 8 步扣住。数字为观察器的事件顺序，只在各自场内比较。

|输入|组|第二件 H086 放行 / 交付|H101 回执|实际结果|
|---|---|---|---|---|
|INT-054 `visibleAfterFirst`|A|30 / 31|201|目录变更已可见，未发第二件|
|INT-054 `visibleAfterFirst`|B|28 / 29|201|目录变更已可见，未发第二件|
|INT-055 `afterFirst`|A|9 / 10|201、409|旧版本第二件被拒|
|INT-055 `afterFirst`|B|9 / 10|201、409|旧版本第二件被拒|

可见变化时，两组第 24 步发出命令刷新 H067，第 25 步发出命令 H086，后者均为 `paired=false`。命令 H086 在 A 第 29 步、B 第 31 步交付。B 放行时已看到标题和目录列表变化，命令 H086 尚未返回。仅凭配对标记不能确认是哪次目录读取。迟到变化时，页面放行前未看到目录变化，两组都在第 11 步派发 16 字节第二件，第 12 步收到 409 `PROJECT_DIRECTORY_CHANGED`，未派发第三件。

|组|尝试号|私有运行记录 SHA-256|
|---|---|---|
|A|`d1b27c81a6a44c97a1bf153273ed8a4b`|`1bcef483308dc0de80b85c61fd5ebc13af54ee37dedb4c9cead16ee9eed22ce7`|
|B|`e270262042e54808b34ed3ce19ccd8cf`|`7746ecd6c8cec5615068ecf694627ccbd08c75856b1b45e9642b90143c794f7a`|

另用私有输出副本逐项改坏原件内容匹配数、新目录落点、任务启动计数、被扣请求归属、列号和放行记录。共 24 个反例均被拒绝。上传、请求归属和回执中断的历史判据单元测试合计 22/22。

复核同时检查浏览器回执与逐个 XHR 状态相同。每场只恢复 1 次原会话，未新建会话，未触发任务启动、追加、中断或应答。页面提示目录变化和重新选择，入口恢复可用，草稿保留。每次双目录核验都把分片等意外条目计入总数。

本轮只覆盖上述两种首件后时序，没有重跑 018 其余场景、主动干扰、其他内核、触摸视口、Rust 或实际设备。保留 [017 销号依据](../../issues/review.md)、018 旧失败和 023 诊断记录，不重算历史结论。

## 复验

在普通用户的配套虚拟环境及独立网络命名空间执行。令 `PY` 指向解释器，`M` 指向本批冻结矩阵。每次运行使用新目录，`--read` 重读私有日志、尝试顺序、脚本和构建摘要，不重启服务。

```sh
umask 077
T=$(mktemp -d "$PWD/.local/upload024.XXXXXXXX")
export TMPDIR="$T"
for g in A B; do
  "$PY" -EsB integration/ab024_upload.py integration/batches/024.json "$M" "$T/$g" "$g" || exit 1
  "$PY" -EsB integration/ab024_upload.py integration/batches/024.json "$M" "$T/$g" "$g" --read || exit 1
done
PYTHONPATH=integration:. "$PY" -B -m unittest test_upload_request_origin test_transport_022 test_upload_018
```
