# 014 · FE13 第 27 项如何选中旧目录

**[INT-062](../../issues/INT-062.md) 保持待修。** 原测试单独运行 9 次全部通过。将一个已生成的旧目录响应留到状态变化后交付，三内核各两次均在原管理标记断言失败。6 次失败中，随后到达的新响应均触发了面板移除和模拟连接关闭。工程首报没有记录响应顺序，无法确认首报同因。

[固定来源](../../../integration/batches/014.json) · [014 装配](increment.json) · [B 工程首报](engineering-B-first.json) · [D 工程首报](engineering-D-first.json) · [逐次去敏记录](revoke.json)

主线 `315a1e8b`、前端 `c7f0c646`、后端 `cae2643a`、联调 `33a243c8`。本专项只加载 B 组 281 文件的 Web 成品 `f1866f7019f7`。普通用户断网隔离，桌面鼠标 1280 × 800。工作台在浏览器内模拟 H045、E04 和终端通道，不连接实际目标，不验证服务端授权，不计入后端实测。[原夹具](https://github.com/wanguo99/codex-rc/blob/c7f0c6467a8d7840a8f326a979396f692605a3a6/rust-frontend/tests/workspace/fixture.mjs#L243-L278)初始两个目标均在线，管理标记均为真。

## 工程与原件

B 首轮 FE13 通过 381/382。第 27 项 [revoked 分支](https://github.com/wanguo99/codex-rc/blob/c7f0c6467a8d7840a8f326a979396f692605a3a6/rust-frontend/tests/fe13/access-terminal.test.mjs#L67-L104)将当前目标的管理标记改为假，推进修订并改变另一目标的代次。第 89 行仅按 URL 等候目录，第 93 行取到真。用例结束后另报未处理的 `AbortError`。原检查在验证关闭和移除之前中断，首报无法给出其结果。D 首轮 FE13 通过 382/382，后续浏览器回执异常另计。

[原件选择器](../../../integration/terminal_revoke.py)仅按完整标题选中该项，原文件、超时、断言和夹具不变。Chromium、Firefox、WebKit 各独立执行 3 次，各 3/3 通过。原件只给出断言和退出状态，不提供目录序号。专项结果不得覆盖工程首报。

## 临时副本的对照

[副本](../../../integration/terminal_revoke_probe.py)和[观察器](../../../integration/terminal_revoke_observer.mjs)仅记录顺序、布尔与计数。每行每个浏览器各执行一次，表中是监听选中的响应序号 / 本次全部目录响应数，按夹具生成顺序编号。编号从页面加载时开始，初始读取次数在各进程间不同。

| 条件 | Chromium | Firefox | WebKit | 管理标记断言 |
| --- | ---: | ---: | ---: | --- |
| passive 原触发，只计数 | 3 / 3 | 5 / 5 | 5 / 5 | 3 次通过 |
| early 旧响应先交付，再变更 | 4 / 4 | 5 / 5 | 6 / 6 | 3 次通过 |
| late 先变更，再交付旧响应 | 3 / 4 | 3 / 4 | 5 / 6 | 3 次失败 |
| matched 同样迟到，独立筛选新状态 | 6 / 6 | 4 / 4 | 6 / 6 | 3 次通过 |
| late 独立复验 | 3 / 4 | 5 / 6 | 5 / 6 | 3 次失败 |

除被动观察外，先改变同伴目标的代次并发布原夹具的目录事件，引发页面自行读取。夹具保存已经生成的真实合成响应副本，只控制它的交付时点。额外准备阶段每次等待上限 6 秒。原页面等待 6 秒和通道关闭 9 秒均保留。当前目标始终在线、同代次、配置修订 1，终端专用限制为假。旧响应和新响应均为 HTTP 200。故仅按成功状态或修订号仍无法区分它们。

- late 的 URL 监听选中旧标记。诊断副本保存原断言异常，执行原有的关闭检查，随后重新抛出异常，退出 1。没有继续发送操作。
- matched 单独采用[相邻测试中的目录条件](https://github.com/wanguo99/codex-rc/blob/c7f0c6467a8d7840a8f326a979396f692605a3a6/rust-frontend/tests/fe13/access-boundaries.test.mjs#L67-L88)，核对成功 GET、当前目标、修订、在线状态、管理标记和终端限制。保留全部旧响应计数。
- 共 15 次诊断均在新响应交付后收到一次通道关闭，面板数为 0。每次模拟连接 1、open 和 close 各 1、输入 0 字节。按[原断言口径](https://github.com/wanguo99/codex-rc/blob/c7f0c6467a8d7840a8f326a979396f692605a3a6/rust-frontend/tests/fe13/access-terminal.test.mjs#L9-L63)排除 resize，命令、生命周期和设置写入均为 0。变更后至检查完成的非 GET 写入与扫描也各为 0。未观察检查完成之后的行为，未核对远端实例存续。
- 记录中 `phase` 和 `delivery` 用 0、1、2 区分初始、额外准备和状态已改变。生成、交付、变更及通道关闭字段均为同一次试验内的事件序号，并非计时值。

## 复算与复验

在[隔离环境](../../../integration/README.md)用已核验的普通用户虚拟环境。第一条只核对公开来源、各次记录和顺序，第二条另需首次工程日志和三份专项原始目录，逐条验算日志与 TAP。两条均不启动浏览器。

```sh
python -EsB -W error integration/terminal_revoke_results.py
python -EsB -W error integration/terminal_revoke_results.py --matrix "$matrix" --root "$space" --log "$first_log"
python -EsB -W error -m unittest discover -s integration -p test_terminal_revoke.py
```

如需独立复验，另选仓库外 0700 新目录为 `$space`，使用同批矩阵 `$matrix`。逐条执行并保留退出码。本次后两条均退出 1。仅对本次实际失败的原序标签另跑，结果单独保留。复算器只接收已审的 014 结果类型，其他异常应另行核查。

```sh
umask 077
python -EsB -W error integration/terminal_revoke.py "$matrix" "$space/original"
python -EsB -W error integration/terminal_revoke_probe.py "$matrix" "$space/observer"
python -EsB -W error integration/terminal_revoke_probe.py "$matrix" "$space/observer-retry" --retry B-chromium-late B-firefox-late B-webkit-late
```
