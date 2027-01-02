# INT-078　018 D 原页面上的 H086 自动清退与 H067 并发读取

[原始失败与 023 对照](input.md) · [018 成品](../018/matrix.json) · [本次观测和两端回归](input-route-origin.json)

**已在原页面上受控复现联调工具竞态。** 一次性 H086 拦截器自动清退时，足以使并行 H067 在原来的上下文回调中抛出相同异常。该次失败发生在第二次 Python 浏览器调用，尚未注册该次网页的 H101 拦截器。仅收窄 H101 匹配会留下这条独立路径。建议 Rust 测试所有者同时收窄两处匹配，保留同源写保护、原断言和并发反例。未发现足以归因产品重复上传的证据。

重新读取 [018 首轮与重放](../018/service-full-D.json) 和 [023 原脚本、H101 私有改动及四场合成对照](input.json) 的私有记录，均与先前摘要相符。018 首败只留下 `rust_input_browser.mjs:57:30` 和 Python 第 107、61 行，没有记录是哪次浏览器调用、哪个请求以及撤下拦截器的时间。本次收窄了可复现机制，不能唯一还原旧事件。保留原始失败，待交接后复验。

## 对照结果

只使用 018 固定来源。前端 `964504b3` 的 D 组成品，主线 `69cb0b49` 的 Python 源码，Rust 脚本和 D 组单文件来自 `974c4124`。下表前两项仅用 Python，后两项先 Python 再 Rust。每项单独在 bwrap 私有回环网络运行，使用临时 SSH、SFTP、账号、会话和工作目录。所有 JS 变更只在私有测试副本，文件摘要见报告。

|JS 副本和改动行|H086 / H101 页级匹配|Python|Rust|退出|
|---|---|---|---|---|
|`58ddef2a` 第 48 行加观测与延迟|原函数 / 原函数|H067 继续时出现已处理异常|未执行|1|
|`26ecc1fa` 第 48、95 行|精确 / 原函数|H067 与 H086 均获 200，全部后置通过|未执行|0|
|`f1b7a48e` 第 91、95 行|精确 / 精确|通过|通过|0，29.8 秒|
|`3650f976` 第 48、91、95 行|精确 / 精确，保留延迟|通过|通过|0，29.9 秒|

第一项回执中，第二次调用先收到页面自行发起的 H067 并等待，H086 的处理器返回后触发自动撤下。确认撤下完成才让 H067 调用原有 `route.continue()`。记录到 H086 200 和 H067 的 `Route is already handled!`，原栈首帧及 Python 调用点与首败一致，多出观测助手帧。没有捕获到这一次 H067 的最终 HTTP 状态，未推断服务器次数。仅改变 H086 的第二项及双精确带延迟的两端，均按相同次序恢复 H067，出现一次继续成功、一次 H067 200 和一次 H086 200。时序只约束两条原有并行读取，没有额外注入请求。

判据采用原 `test_rust_input_browser.py` 的两次调用和服务端后置。通过时两端均检查五个文件内容及唯一目录、移目录后 409、无原生启动或追加、正文和附件边界。模型采样只涉及 H020、H022、H027、H030、H105，H067 与 H086 时序来自单独的浏览器观测。无延迟版输出和原重放相同，必须结合实用脚本、驱动、服务回执与候选核对。未运行 `--last-control`，未复跑 023 两端的双精确版。此次不增加其他批次覆盖数。

## 依据与复验

- `964504b3:rust-frontend/src/adapters/v2/commands.ts:75–96,125–134` 并行发起 H086、H067 与目标列表。第 113–117 行 H101 使用当前连接代次查询串。H086 按当前接口无附加参数。本次两条精确地址只针对该输入。
- `974c4124:scripts/rust_input_browser.mjs:49–61,91–109,116–150` 由上下文兜底，页级 H086 只处理一次。Playwright 1.65.0 的 `coreBundle.js:62117–62130,63485–63505,63830–63836` 将函数匹配序列化为通配，未命中也可进入上下文，最后一个监听器处理完会主动关闭页级拦截。后续在途请求再分派路径见[原分析](input.md)。
- [观测助手](../../../integration/input_route_origin.mjs) 在锁定 Playwright 摘要下调用并等待原 `_disableInterception`，只记录预定事件与错误类别。升级需重新核对。服务和用户界面断言沿用原脚本。原 H067 异常继续抛出。驱动退出 0 仅表示前两次子进程退出序列满足预期，仍需 [归档校验](../../../integration/input_route_origin_results.py) 检查实际事件、栈帧与后置条件。

使用私有 Python 3.13 测试环境、018 矩阵、已缓存离线依赖与 Chromium。复核既有证据可在归档命令中指定原私有目录，末尾增加 `--history "$INITIAL" "$REPEAT" --check`，使用已提交 JSON 路径。下列重放省略历史私有重读，新结果另存。

```sh
umask 077
T=$(mktemp -d "$PWD/.local/input-route.XXXXXXXX")
export TMPDIR="$T"
python -EsB integration/input_route_origin.py "$M18" "$T/first"
python -EsB integration/input_route_origin_pair.py "$M18" "$T/combined"
python -EsB integration/input_route_origin_pair.py "$M18" "$T/held" --hold
python -EsB integration/input_route_origin_results.py "$M18" "$T/first" "$T/combined" "$T/held" "$T/result.json"
python -EsB -m unittest discover -s integration -p test_input_route_origin.py
```
