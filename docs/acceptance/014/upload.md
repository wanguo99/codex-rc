# 014 · 工程上传的目录核对与文件落点

**[INT-056](../../issues/INT-056.md) 的测试修订通过专项复验。[INT-055](../../issues/INT-055.md) 仍阻塞放行。** 模拟工作台能分清每件上传前的核对与独立的会话刷新。接入同批 Python 和 Rust 后，最后一次核对与提交之间换目录，两组均显示成功，文件却写到了新目录。两个问题分别判定。

[固定提交](../../../integration/batches/014.json) · [增量装配](increment.json) · [工程模拟](upload-controls.json) · [服务与文件回查](upload-destination.json)

014 的主线为 `315a1e8b`，前端 `c7f0c646`，后端 `cae2643a`，联调 `33a243c8`。与 [013](../013/increment.json) 相比，前端产品树 `5d801c4d` 及两组 Web 成品 `f1866f7019f7` 均相同。B 接主线 Python 源码，D 只用 014 Rust 单文件 `b9910e88bf2a`，与 013 的 `a750b9ea2bd6` 摘要不同。每次执行单独隔离网络、进程和临时数据。A、C 未纳入本次增量。

## B 组工程模拟

[修订提交](https://github.com/wanguo99/codex-rc/commit/5cf8d78df9ce419ed3d6878bf400a328d1b95afc)仅改三份测试。工作台为 1280 × 800 桌面鼠标，接口由夹具响应。**各行分开计数**，诊断副本、控制组和复验均不计入新版原件的 108 项。

| 输入 | Chromium | Firefox | WebKit | 单独复验 |
| --- | ---: | ---: | ---: | --- |
| 014 原脚本，每轮 12 项，三轮 | 36/36 | 36/36 | 36/36 | 无失败 |
| 014 额外记录调用方法及顺序，后六项各一次 | 6/6 | 6/6 | 6/6 | 无失败 |
| 013 旧脚本原文，四项各三轮，加载 014 成品 | 10/12 | 12/12 | 12/12 | Chromium 两个失败轮次，6/8 |
| 013 触发条件，另加调用方法观察，四项各三轮 | 10/12 | 未跑 | 未跑 | Chromium 两个失败轮次，7/8 |

新版[前六项](https://github.com/wanguo99/codex-rc/blob/c7f0c6467a8d7840a8f326a979396f692605a3a6/rust-frontend/tests/fe13/upload-catalog-race.test.mjs#L40-L164)覆盖超限等待、已点确认、直接选件三种动作，在旧控制响应迟到时分别发布新目录和保持原目录。原时限 8 秒。[后六项](https://github.com/wanguo99/codex-rc/blob/c7f0c6467a8d7840a8f326a979396f692605a3a6/rust-frontend/tests/fe13/upload-catalog-race.test.mjs#L166-L288)保留 7 秒时限，先触发并等一次独立会话刷新，再选择文件。取消改为挂起目录核对的返回。此处改变了调度条件，故加跑同 Web 的旧脚本，保留它的触发方式。

[两个读取方法](https://github.com/wanguo99/codex-rc/blob/c7f0c6467a8d7840a8f326a979396f692605a3a6/rust-frontend/src/adapters/v2/commands.ts#L75-L122)都请求 H086。[新版观察器](https://github.com/wanguo99/codex-rc/blob/c7f0c6467a8d7840a8f326a979396f692605a3a6/rust-frontend/tests/fe13/upload-observer.mjs#L21-L77)先把所有调用与 GET、POST 逐一对应。随后才剔除独立的 `readCommandControl`，逐项检查 `readProjectDirectory` 与 `uploadProjectFile` 的起止顺序、目录、取消和回执。额外记录使用原断言取到的同一批调用，在断言全部执行后才打印去敏结果。

| 后六项 | 每个内核各有一次独立刷新，以下仅列其后动作 | 模拟 H101 次数 |
| --- | --- | ---: |
| before | 核对取到新目录，要求重选 | 0 |
| between | 核对原目录，首件回执完成，再核对取到新目录，停止第二件 | 1 |
| other thread | 核对返回会话不匹配 | 0 |
| cancel | 核对挂起，取消后返回已中止 | 0 |
| stable | 两次原目录核对，各自收到本件回执才继续 | 2 |
| refresh first | 仅独立刷新已见新目录，拒绝旧选择，未发起上传核对 | 0 |

18 项观察合计独立刷新 18 次、目录核对 21 次、模拟上传 9 次。三核都核对了交给 XHR 的 File 字节、文件名、大小、连接代次、回执、草稿及无额外命令。WebKit 的 3 个请求均未从拦截器取到请求体，保留缺失计数。只证明交给浏览器的内容，不能从模拟回执推断已保存。

独立 [Node 顺序反例](https://github.com/wanguo99/codex-rc/blob/c7f0c6467a8d7840a8f326a979396f692605a3a6/rust-frontend/tests/fe13/upload-sequence.test.mjs#L41-L60) 3/3。相同 GET、GET、POST、GET 顺序中，正确串行可以通过，目录尚未返回就启动写入、回执尚未完成就读下一件均被拒绝。仅刷新不能代替目录核对，多读或少读一次也会被检出。

## 旧条件对照

[010](../010/upload-controls.json) 工程首轮 374/375，第 319 项 before 多一次 GET。三核专项 88/90，[011](../011/upload-controls.json) 为 87/90。两批与 [013 旧脚本](https://github.com/wanguo99/codex-rc/blob/2a380d0d4dd50d10ca2ea0b78e104c8e25c71215/rust-frontend/tests/fe13/upload-catalog-race.test.mjs#L164-L225)的上传测试摘要相同。历史[调用观察 010](../010/upload-callers.json) 与 [011](../011/upload-callers.json)仅供对照。

- `prior` 只运行旧脚本中的 before、between、other thread、cancel。Chromium 第 2 轮 before、第 3 轮 cancel 均在原第 212 行预期一次 GET，实际两次。原样复跑这两轮，第 2 轮 between 的 POST 前多一次 GET，cancel 也多一次 GET。第 3 轮全部通过。旧原件没有记录发起者。
- `callers` 使用独立副本，加装 014 观察器，不强制触发刷新。首轮第 1 组 other thread 的目录核对后接了一次会话刷新。第 2 组 between 在首件核对、写入、第二次核对之后又有一次会话刷新。两次均触发旧顺序断言。
- 复跑上述两组时，第 2 组 other thread 在原第 205 行等待会话变化提示 7 秒超时，尚未执行顺序断言。观察窗口内仅见一次会话刷新，无目录核对、无上传。这是旧条件加观察器时的独立异常。观察可能影响调度，不能把这些发起者反推给所有旧失败，也不能据此判断产品原因。

## B、D 服务和文件回查

复用 [012 独立目录选择器](../012/scope-and-upload.md)的 12 个 Chromium 桌面输入，1360 × 840。未重复 147 项前端服务脚本。使用全新同一合成用户、同一会话及其两个临时目录，隔离 SSH 与合成 App Server，实际服务处理 H101。按[页面顺序](../../../integration/upload_destination_pair.mjs#L208-L273)和[文件回查](../../../integration/upload_destination_results.py#L56-L135)共同判定。

| 动作 | B · Python | D · Rust |
| --- | --- | --- |
| 稳定双件 | 读、写、读、写，两个 201，原目录两件完整 | 同 B |
| 变化已显示 | 提示重选，无上传 | 同 B |
| 最后一次读取仍旧 | 首轮及复验均一次旧 H086 后 H101 返回 201，原目录 0 件，新目录 1 件，显示成功 | 同 B |
| 超限待确认 | 转存禁用，可取消，无上传 | 同 B |
| 核对中取消 | 已取消，无上传 | 同 B |
| 首件回执后换目录 | 第一件 201 落原目录，第二次核对读到新目录后停止 | 同 B |

首轮 **10/12**，两次错写独立复验均再现。14 场都保留草稿，每场恢复原会话一次，无新建、启动、追加、中断或答复。B 两件之间变更时在首件前有两次旧 H086，D 取消时也读到两次旧 H086。服务观察没有挂载调用来源，保留这些计数。012 的 D 稳定双件曾未证实严格顺序，最后一次读取仍旧时曾等待提示超时，014 的结果不改写历史。

[H101 发送参数](https://github.com/wanguo99/codex-rc/blob/c7f0c6467a8d7840a8f326a979396f692605a3a6/rust-frontend/src/adapters/v2/commands.ts#L102-L111)仍只携带连接代次，无法传递选件时的目录依据。前端能在已经看见目录变化时停止，仍需单独解决最后一次读取与服务处理间发生变化的情形。

## 复算

在仓库根目录和已核验的 Python 环境中，以下命令只核实去敏回执与固定对象。

```bash
python -EsB -W error -m unittest discover -s integration -p test_check_014.py
python -EsB -W error integration/check_014_results.py upload-controls
python -EsB -W error integration/check_014_results.py upload-destination
```

从原始记录复算时给两条校验命令追加 `--matrix "$matrix" --root "$space"`。另做试验须在[隔离环境](../../../integration/README.md)创建新的仓库外私有目录 `$space`，使用同批私有矩阵 `$matrix`。依次启动以下四组，保留每一组原始退出码。旧脚本有失败时会非零退出，服务观察进程成功也需要检查落点。

```bash
python -EsB -W error integration/check_014.py mock "$matrix" "$space/mock"
python -EsB -W error integration/check_014_prior.py "$matrix" "$space/prior"
python -EsB -W error integration/check_014_callers.py "$matrix" "$space/callers"
python -EsB -W error integration/check_014.py directory "$matrix" "$space/directory"
```

每组用对应校验命令带私有参数与 `--retry "$lane"` 获取原序标签，`directory` 使用 `upload-destination`，其余使用 `upload-controls`。有失败才另开 `"$space/$lane-retry"`，在该组原命令末尾附 `--retry` 及所有返回的标签。新试验单独保留，不覆盖原回执。
