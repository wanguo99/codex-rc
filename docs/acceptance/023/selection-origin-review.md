# 双端会话选择与先导缺报复核

2027-01-01 · [17 条输入及三次首败轨迹](selection-origin-review.json) · [核对器](../../../integration/selection_origin_review.py) · [离线反例](../../../integration/test_selection_origin_review.py)

**INT-068 首台桌面已经发出会话正文和已读请求。** 没有第二台设备的 API 或 WSS 记录。INT-092、093 在启动阶段留下不同线索。三个原输入都缺少 Node 首个错误的堆栈，继续保留定位缺口。本次只复核归档，没有运行新服务或增加浏览器通过数。

## 018 C · INT-068

[首轮第 43 行](../018/paired/paired.jsonl#L43)对应 `first-CD/private/C-selection-chromium-desktop.trace`，摘要前缀 `cca06662`。75 条全部来自页面 1。36 个请求中 33 个收到 200 响应头。WSS 19 建立，发 2 帧、收 3 帧。没有请求失败、控制台错误、页面异常、崩溃、套接字错误或关闭事件。**closed 与 uncaught 来自 Node 标准错误的分类**，记录器没有保存错误原文、发生位置或两个标记的先后。父进程的 assertion 是缺少浏览器报告。

|设备一事件|请求号|收到 200 的毫秒数|
|---|---|---|
|H020 登录、H027 登录后读取、H045 目标列表|4、5、10|1263、1271、1446|
|H108 会话正文、H102 阅读位置、H074 偏好写入|24、27、29|1655、1671、1695|

H074 的请求体和响应体未保留，不能据此确认最终已读。最后三条为 1822 毫秒 H080 #35、1825 毫秒 H073 #36 和 H080 #37。轨迹到此结束，三条都没有对应响应或失败事件。

[原夹具](https://github.com/wanguo99/codex-rc/blob/964504b387198efb5afef52341ca5fa4bc0f709d/scripts/frontend_acceptance/fe11_selection_pair.mjs#L106-L168)要核对正文、订阅、样式和唯一当前行，完成 W08-131.desktop 才进入第二台设备。首轮没有检查点报告，不能确认该断言已完成或第二台已开始导航。可排除首台在首次导航即中止。两次独立复测分别有 [263 条](../018/paired/paired.jsonl#L240)、[266 条](../018/paired/paired.jsonl#L242)，第二台设备首次观测分别为 1894、2097 毫秒，均完成 6 项断言。各次时钟独立，不能按时间差填补首轮缺失动作。

## 022 原输入与等待反例

018、022 的 `fe11_selection_pair.mjs` 字节相同，摘要前缀 `0274c94b`。018 C 使用原版 Web、两台桌面。022 B 的 selection 和 D 的 clients 第一台仍是桌面，第二台才是触摸模拟。

- [INT-092 首轮](../022/paired/paired.jsonl#L16)的轨迹为 `[]`，Node 退出 1，closed、uncaught。未记录 API 和 WSS，不能确定是否发起文档导航。
- [INT-093 首轮](../022/paired/paired.jsonl#L32)有 15 条事件。设备一 H027、H028 在 939 毫秒失败，重新读取分别在 1596、1554 毫秒收到 200。另有 7 个控制台错误标记，未见 H020、H045 或 WSS。Node 退出 1，timeout、uncaught。[脚本第 121 行](https://github.com/wanguo99/codex-rc/blob/529256d7ae5b4dce1200e725f1a1b69c1feeed3e/scripts/frontend_acceptance/interaction_pair.mjs#L121-L125)在导航前已挂起 H045 等待。原件未记录哪个等待先超时。

[串行原样复测](../022/paired/paired.jsonl#L42-L43)分别完成 6、15 项。[022 诊断](../022/paired.md)和 [023 交付脚本验证](waits.md)各抽取 B selection、D clients 的 before、after、normal。注入首次导航异常时，旧等待均无报告且标记 closed、uncaught。新等待均保留第 49 或 122 行异常且退出 1。这些受控异常的轨迹都为空，不能解释 INT-068 已发生的传输、INT-093 的超时或证明 INT-092 起因相同。

## 复核

`records` 保留去敏的相对毫秒、页号、事件、请求或套接字号、接口编号或状态码。离线单测可用紧凑 JSON 重新计算首败轨迹摘要。原件重导另核对公开归档、批次及观察器提交、运行及流水摘要、原始报告和轨迹、Node 分类。使用 018 和 022 私有根、023 的 waits 根及尚不存在的输出文件。

```sh
"$PY" -EsB -m unittest discover -s integration -p test_selection_origin_review.py
"$PY" -EsB integration/selection_origin_review.py "$RC18" "$RC22" "$WAITS23" "$OUT"
cmp "$OUT" docs/acceptance/023/selection-origin-review.json
```
