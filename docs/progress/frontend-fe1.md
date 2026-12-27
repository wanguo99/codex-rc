# FE1 启动、身份及运行时联验

2026-12-28，以清单 `96bfb982`、前端与测试 `a0aa36d0` 为准。运行时源码止于 `ab1c2c44`。Python 代码与主线基线一致。当前结论见[逐号记录](frontend.jsonl)，断言和环境见[本次归档](frontend-fe1.jsonl)。

## 范围和结果

| 范围 | 本轮观察 |
| --- | --- |
| W01 / W02 / W22 | 31 / 55 / 224。310 条均命中登记的结果断言，另 117 条核对了 264 个补充位置。 |
| 前端判定 | 按可单独验证的行为，152 条在所列夹具内通过，158 条部分验证。236 条至少与另一编号共用一处断言。 |
| JS 证据 | 148 条含构建页直接观察，23 条只在 Node 夹具观察。其余含单组件、适配器、回调或共享辅助函数。 |
| Python | 25 个关联服务用例覆盖 41 个编号的相关路径。实际浏览器配对在 53 个编号下有 68 个不同的分支断言。两组有交集。 |
| Rust | 工具链准备中，实包待验。拒绝路径模拟单独记录，不计入支持项成功。 |
| 设备 | Chromium、Firefox、WebKit 均在 Linux 上无头运行。手机为视口或触控模拟。未做 iOS 或 Android 真机、自然过期和长期网络切换。 |

`snapshot` 记录构建及清单摘要。20 条 `suite` 固定浏览器、测试、采集程序、运行时间和日志摘要。`interaction.checks` 逐个列出原断言或新增探针对应的测试行。`focus` 标明需要核对的字段、下标、时间点或动作，含未覆盖的待查边界。`additional` 只保留实际命中、与复核文本匹配的补充断言。`relatedPython` 引用 `case`。`pair` 按场景与分支号查找对应服务、视口和断言行，同一分支在不同内核或窗口运行只算一份。适配器测试不能证明真实传输、权限和后端数据已同步。

## 重点复核

- 主线三条部分验证均补测。W01-025 在工作台分包失败后用键盘重载原地址。W22-013 单验适配器过滤与页面刷新，包括最大安全整数。W22-224 单改阶段排序时保留草稿及订阅，服务端再用同一所有者两台设备和另一所有者确认修订隔离。同值写入及过期冲突均未再通知，排队提醒仍到达模拟出口。没有外部推送。
- 临时 HTTPS 服务对照 105 个公开文件及两个页面入口。身份测试每内核 46 个分支，两个合成 SSH 目标在各内核桌面验证 34 项、窄屏 36 项，每次另验 6 项服务状态。冷启动慢目标不阻挡另一目标。手动断开、换密钥材料、撤权后旧作用域失效，另一目标仍收正文。撤权时在途正文可能返回 409 或 503。
- Chromium 历史 187 项、工作台 386 项、操作 58 项，三内核恢复各 17 项。另跑领域、认证、会话目录、HTTP、资源、登录、回执、增量、完整浏览器流程、无障碍、横屏和身份采样。早期 `4c8d6511` 批次一次触控排序写入成功后等候顺序超时。当前批次通过，FE4 保留该复验条件。
- 时间线在桌面与触控模拟各 100 次发送中，首绘 P95 为 19.9 / 19.0 ms。分别切换 20 次，仅一条工作台连接，定时器净增长为 0。阅读位置漂移均为 0.4 px。审批浮窗展开耗时 79 ms，点击后关闭 10 ms。以上均为本地夹具。
- 待补的例子包括 W22-146 调用前已取消的 GET、W22-152 安装阶段单独的 25 秒时限，以及不同摘要字段分别经三种入口拒绝。阶段统计不外推至全量交互。

## 在隔离环境复验

先按[复验方法](frontend-assertions.md#复验方法)准备对应构建。历史及 workspace 用 `--owner FE1 --conditions`。其他套件按归档中的 `suite` 分别运行。`recovery` 需以三种 `PLAYWRIGHT_BROWSER` 各跑一次。将成功的私有目录传给 `archive.py --commit a0aa36d0 --owner FE1`，对照主断言与补充位置。附加的配对结果和逐号结论须单独核对。

```bash
export PYTHONPATH=backend:tests:scripts
.venv/bin/python -B scripts/frontend_acceptance/python_cases.py --owner FE1
.venv/bin/python -B -m unittest -v frontend_acceptance.layout_events
for engine in chromium firefox webkit
do
  export PLAYWRIGHT_BROWSER="$engine"
  .venv/bin/python -B scripts/frontend_acceptance/runtime_pair.py || break
  .venv/bin/python -B scripts/frontend_acceptance/runtime_pair_targets.py || break
  .venv/bin/python -B scripts/frontend_acceptance/runtime_pair_targets.py --narrow || break
done
```

只使用临时数据库和回环模拟目标。Rust 配对给三条浏览器命令分别追加 `--rust-binary` 与嵌入同一构建的本地二进制路径。业务失败时保留差距及安全拒绝证据，不更改请求格式来规避拒绝。
