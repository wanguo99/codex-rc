# INT-010 · 控制读取交错与失败预览

018 B 的[冻结页面](matrix.json)在三个浏览器中均通过原始工程文件 `rust-frontend/tests/workspace/delivery-boundaries.mjs`。每核 10 项，共 30 项，其中 15 项是 W17-086 的直接 403、404、在途成功或拒绝先到、未接入检查。另有 6 项独立观察，只重放直接 404 和有旧请求的 404。两者共享功能编号，不将重复输入加到有效交互数中。

采用[原候选](../../../integration/batches/018.json)的 `964504b3`，使用构建回执中 B 的 Web 资源。每次 Node 测试单线程执行，独立网络命名空间只放行自身回环服务。夹具模拟 H086 和 H096。W17-086 的视口为 1280 × 800，不涉及真实设备、SSH、Python 或 Rust 服务、原生任务及权限变化。首次准备时沙箱禁止 esbuild 自检，npm 报 EPERM，六个套件均未运行。保留首次流水，更换私有目录重新离线安装，未改浏览器等待时间。

## 逐请求对照

在[首次记录](../../issues/initial.tsv)中，001 B 的 workspace-domains 第 101 项在脚本第 106 行先收到 200，未执行隐藏断言。`05ab68e4` 第 103、115 行的等待只按路径匹配。`64dd5213` 将修订后的读取限制到新监听的 GET 请求对象。`44429c9f` 记录前端专项复核。本次独立观察在同一页并列执行原路径等待和候选的对象匹配，保留原有断言及 9 秒上限。

|内核|直接 404，拒绝与恢复请求号|有在途请求，首次拒绝|有在途请求，恢复|
|---|---|---|---|
|Chromium 158.0.8127.18|4、5|旧 4 返回 200，新 5 返回 404|旧 6 返回 404，新 7 返回 200|
|Firefox 159.0|5、6|旧 5 返回 200，新 6 返回 404|旧 7 返回 404，新 8 返回 200|
|WebKit 27.2|5、6|旧 5 返回 200，新 6 返回 404|旧 7 返回 404，新 8 返回 200|

直接输入两种等待都选中同一请求。交错输入中路径等待两次都命中旧请求，对象匹配两次都命中新请求。核验失败后，失败入口和本地正文撤下，发送按钮不可用，历史仍可见。恢复后原失败入口、正文及独立草稿均可见。六个观察输入的模拟发送均只返回一次 409，拒绝前、隐藏后及恢复后记录的累计写入数均为 1。

本次证实旧匹配器可在受控交错下选错响应，也确认 018 B 在同一场景中按新请求核验。001 首报未记录对应请求，无法反推当时那个 200 的来源。保留[历史复测](../001/preview-retest.json)、[010 对照](../010/other-B.json)及[010 工程复测](../010/engineering-B-third.json)。本项只提供工程夹具专项证据，INT-004 的产品验证另列。

## 复核

[结果](delivery.json)包括两次流水摘要、实际构建号、脚本与日志摘要、TAP 汇总和观察值。每次刷新的一行 `reads` 依次给出监听起点、发布时的 GET 总数、按路径得到的响应、实际选中响应。每个响应依次给出本页请求序号、HTTP 状态和是否合成旧请求。序号仅在本页内比较。

使用独立 Linux 虚拟环境，`M18` 指向已核验的 018 矩阵。用[驱动](../../../integration/supplement_018_delivery.py)和[读取工具](../../../integration/supplement_018_delivery_results.py)重放时，每次均需新目录。读取工具可以依时间顺序接收多个运行目录。

```sh
D=$(mktemp -d "$PWD/.local/delivery.XXXXXXXX")
python -EsB integration/supplement_018_delivery.py "$M18" "$D/replay"
python -EsB integration/supplement_018_delivery_results.py "$D/report.json" "$D/replay"
python -EsB -m unittest discover -s integration -p 'test_supplement_018_delivery*.py' -v
```
