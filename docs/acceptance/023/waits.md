# 023 · INT-092、INT-093 双设备等待和首次错误

2027-01-01。[锁定提交](../../../integration/batches/023.json) · [022 首次失败、串行复测与机制验证](../022/paired.md) · [运行号](waits/runs.json) · [逐项状态](waits/paired.jsonl) · [输入指纹、双端登录和控制台线索](waits/diagnostics.json)

本专项核对前端 `f37e0895` 提交的夹具改动。H045 在导航前注册，H027 在点击登录前注册。新的 `heldResponse` 会立即接收成功或失败结果，仍在原读取点返回响应或抛出同一异常。原 10 秒等待、步骤和断言均保留。Node 22.23.5 在严格拒绝模式下执行该提交的两项独立 JS 测试，验证了拒绝对象、成功响应对象，以及主动操作先失败后页面关闭的错误顺序。

## 固定输入

[批次](matrix.json) `9c1010a622fe47028f65f421caf1ce2a`。B 加载固定的 Python 源码和成品 Web，D 使用该组的 Rust 单文件。两组 Web 均为 286 个资源，摘要前缀 `17d7153e`。隔离网络和进程空间，单槽串行，每轮单独创建数据、账号、设备和模拟 SSH。Chromium 158.0.8127.18，首台桌面 1360×840，第二台触摸模拟 390×844。故障输入在第一台设备注册目标列表等待之后、导航开始之前抛出异常，未到第二台设备，也没有登录操作。

|输入|独立副本的测试脚本|判据|
|---|---|---|
|normal|023 原始等待，追加同一份去敏传输观察器|原顺序完成 clients 15 个检查、selection 6 个检查，各有触摸与桌面作用域回执|
|before|仅将 interaction_pair、fe11_selection_pair、registry_fixture 换成 022 前端 `529256d7` 原件，再注入导航异常|退出 1、closed 和 uncaught，无 Node 报告|
|after|023 实际等待，注入相同导航异常|退出 1、报告保留 start、exception 和原始出错行，零检查点|

产品始终为 023。旧、新 registry 原件摘要分别以 `db203bce`、`f51c8f48` 开头，加入观察器后分别为 `fb710d0a`、`a2b21ad1`。before 副本中仍有新 helper 文件，三个旧脚本均未引用它。各组运行分别锁定对应摘要，不扩展历史入口接受的指纹。

## 结果

两组共 12 条诊断输入。正向 4 条通过，导航故障下 4 条旧等待全部缺报，4 条新等待全部保留首个失败且返回非零。后 8 条均没有 API 或 WSS 轨迹。INT-092 对应 B 的 selection，INT-093 对应 D 的 clients，另两项用来交叉对照。12 条均不计入产品覆盖。

|组别|场景|正常检查|故障下旧等待|故障下新等待|
|---|---|---:|---|---|
|B|clients|15/15|缺报|失败行 122|
|B|selection|6/6|缺报|失败行 49|
|D|clients|15/15|缺报|失败行 122|
|D|selection|6/6|缺报|失败行 49|

正向登录按页面关联请求和响应。H020 返回 200 后，按顺序核对首个 H027 和首个 H045 返回 200，拒绝响应头到达后又失败的读取。启动阶段的 H027 及后续刷新不能替代首读。诊断中的 login 每项依次记录相对毫秒、页面号、事件、请求号、接口或状态码。scopeChecks 为实际作用域检查的完成顺序，嵌套的触摸设备先结束。

控制台仅记时间相邻事件。B 的 clients、selection 各有一次，分别紧随 H092、H074 的 409，间隔 1、0 毫秒。D 的 clients 有两次，分别紧随 H074、H092 的 409，间隔 0、1 毫秒。D 的 selection 有一次，与 H074 的 409 在同一毫秒。相邻关系不能独立说明错误来源。

浏览器导航故障未直接触发登录阶段 H027 拒绝。[离线反例](../../../integration/test_waits_023.py)另取新旧夹具的原始 login 函数，用模拟页面使点击先失败，随后拒绝未完成的会话读取。两者均先接到原点击错误，旧版进程随后因未处理的拒绝退出 1，新版可继续到测试的报告标记。该反例不涉及真实网络。

该专项只核对等待和报告机制。保留 022 的首次异常，B 首次启动为何失败及 D 首次超时的具体等待点仍无确定证据。本次不扩大为设备兼容性、产品功能覆盖或完整收录结论。

## 复验

[运行入口](../../../integration/waits_023.py)和[独立复核](../../../integration/waits_023_results.py)分别处理执行和核验。设置 PY 为准备好的私有解释器、M 为 023 矩阵、T 为独立私有根、BROWSERS 为只读浏览器目录。G 依次为 B、D，MODE 各依次为 normal、before、after，每次在独立临时目录及隔离网络内执行。两条故障命令的非零退出须分别留存。以下命令中的目录均指当前隔离环境可见的路径。

```sh
P=integration/batches/023.json
"$PY" -EsB integration/waits_023.py "$P" "$M" "$T/$G/$G-$MODE" --browsers "$BROWSERS"
```

仅用原件只读复核归档。在新目录重建时去掉第一条的 `--check`，为第二条加 `--export`。新运行号和原归档分开保存。

```sh
OUT=docs/acceptance/023/waits
"$PY" -EsB integration/replay_evidence.py "$P" "$M" "$OUT" \
  "$T/B/B-normal" "$T/B/B-before" "$T/B/B-after" \
  "$T/D/D-normal" "$T/D/D-before" "$T/D/D-after" --check
"$PY" -EsB integration/waits_023_results.py "$M" "$T" "$OUT"
(cd integration && "$PY" -EsB -m unittest test_waits_023 test_waits_022)
```
