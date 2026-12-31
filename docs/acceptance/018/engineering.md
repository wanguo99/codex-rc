# 018 · 工程检查和审计

[七次尝试的摘要](engineering.json) · [四组固定来源](matrix.json) · [回执校验](../../../integration/engineering_018.py) · [独立封装](package.md)

**A、B 的 Devtool test 末次成功，C、D 在可信审计步骤停止。INT-018 保持阻塞。** 只对 018 A/B 的已授权锁文件进行 npm 和 pip-audit 查询。下表保留每轮退出码，同组的旧归档与当次回执分开计算。

|组|尝试和退出码|具名 TAP 通过|Chromium 日志检查|后端结果|
|---|---|---:|---:|---|
|A|离线 2，联网 0|495|18|Python 1,014 项含 10 跳过|
|B|离线 2，联网 1，同锁另建副本联网 0|1,479|18|Python 1,014 项含 10 跳过|
|C|可信审计不完整 2|495|18|Python 同上。Rust 512 通过、4 忽略|
|D|可信审计不完整 2|1,479|18|Python 同上。Rust 512 通过、4 忽略|

- A/B 首次在前端需要联网审计时停止，后端未执行。B 第一次联网在 npm quick 收到 HTTP 400、Invalid package tree，前端未通过且后端未执行。保留首败，无法确定服务端拒绝的原因。末轮 A、B 的 npm 与 pip-audit 都产生了可核对的回执。新旧资源和尺寸见[浏览器与工程专项](browser.md)。
- 两份 pip-audit 报告各显示同一条未解决告警 **Pillow 13.0.0，CVE-2026-137940**。按本批构建日志，Linux 构建排除 ImageMath，仓库的临时例外于 **2027-01-15 UTC** 到期。校验器要求原始告警、范围和截止日期都存在，未推断当前安全性或允许新版本继续豁免。发布前复核修复版本、受影响模块和实际包，重跑相应审计。
- 四次 Python 结果各来自 104 个模块，模块计数和跳过摘要相符。A/C 的 66 与 429 项、B/D 的 9 个套件含 FE13 430 和工作台 698 项，逐份比对执行次序、唯一名称、无跳过、完整测试计划和日志位置。Chromium 的 18 行标记是后续脚本的输出，不能作为 18 个额外功能。Firefox 另见[选择器首败](picker-trace.md)。
- C/D 的 4 个忽略项为个人库 Python 参考、签名下载互操作、已安装探针和发布签名互操作，完整名称见各自 rust.ignored。两次均在 test-backend/trusted-audit 停止。须由独立签发方针对对应源码、配置、镜像与 npm、Python、Rust 锁摘要生成可验证的证明，再分别在同一来源完成原生 test 和完整 package。A/B 回执、编译成功、离线补跑均不能补签。未向外部服务发送 C/D 清单。

## 复核方式

每个 profile 使用隔离装配目录和对应的完整提交，保留 check、test-framework、前后端构建、契约、整包联调及前后端测试的原始回执。离线运行 `OFFLINE=1 ./devtool build test -b "$PROFILE" --jobs 3`。已授权的 A/B 联网查询另在各自副本增加 RC_ONLINE_AUDIT=1，保留 offline 和 quick-400 中断的原始目录。只有旧归档与原件逐文件相同才从汇总中扣除重复文件。

已有七份输入时执行 `python -EsB integration/engineering_018.py "$SPACE" "$fresh"`，新输出与 engineering.json 比对。脚本出口表示七份证据是否一致，分组结论看每轮的 exit、mode 和 suites。主框架版本、装配快照、缓存键、成品和来源均按各组核验。本结果只适用于 018。
