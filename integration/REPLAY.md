# 固定候选的诊断与失败回执

2027-01-01 · 适用 IT056～145。复验以 [017 清单](batches/017.json)、[成品回执](../docs/acceptance/017/matrix.json)和[原复验说明](../docs/acceptance/017/README.md)为例。新候选须先审查夹具摘要和适用行为。

## 调用与边界

1. `batch.py` 用完整提交、子树和公共输入登记批次，装配四个隔离目录，调用仓库正式构建框架。主线提供原版和 Python，两个特性提交各提供一个新实现。保留根目录 Devtool 摘要、锁、配置、镜像和每组运行回执，禁止共享运行库。用 `batch.py verify` 和 `evidence.py` 核对实际成品与负控。离线复验通过不能补发独立审计。
2. `service_lab.py` 负责合成 SSH、Python 参考端与 Rust 配对，`web_lab.py` 负责独立浏览器副本。旧入口可能固定为 007 或 010，按目标批次 README 在私有检出应用对应补丁。不要直接改旧摘要。候选对照、故障注入、历史兼容输入各自保留。
3. `replay.py` 复用 `paired.run`、`rollup.verify`、选择器与原生后置校验。A/B 的 Python 来源完全一致，C/D 启动经核对的单文件。每组核对来源，每条重查页面和程序。观测只插入临时测试夹具。新入口共用参数解析、环境隔离和报告，专用模块只提供输入、附加断言和诊断。没有另起产品实现或打包入口。
4. 每次运行先排双端 clients，按组合、用例、内核、视口顺序执行。先导和业务分别计数。每条使用独立 HOME、TMPDIR、测试库、浏览器上下文和子进程组。单次调用内只复用同批同一 Web 源树和成品摘要的干净离线依赖副本，复制在选择器注入前完成。A/C 实测准备耗时 3043/428 ms，两个先导、两次 events 全部通过，另起目录单跑 A 仍通过。样本不能推算整批加速比例。

在非 root 私有虚拟环境中准备与原候选一致的 Node、离线依赖和浏览器，M 指向已验证矩阵，OUT 指向私有目录内尚不存在的子目录。输出不得在矩阵内或受跟踪目录内。

```sh
python -EsB integration/replay.py integration/batches/017.json "$M" "$OUT" --groups A C --cases clients events --engines chromium --views desktop
python -EsB -m unittest discover -s integration -p 'test_replay.py'
```

## 读报告与定责

- 先读 run.json，按 attempt 和 batch 找到输入全集、工具摘要、固定提交、各组构建运行号、前端与程序摘要、夹具和观测能力。保存采用同目录替换。仅 state=finished、程序退出零且逐条通过才能认作本轮输入通过。硬中止后 running 或缺终态按不完整处理。复测始终另建目录。
- attempts.jsonl 以 attempt、group、case、engine、view 区分一次输入。started 后看终态。passed 要求原断言、报告、资源和附加检查均通过。failed 查 failure、line、checks 与原脚本断言。extra-check-failed 是额外条件不满足。基础结果仅供复算，失败或中止时转存 base-results.jsonl，避免旧汇总器误收。原脚本未标注的后继步骤不能推定已执行。
- timeout、no-report 对照 nodeExit、nodeOutput、clues 与 wrapperClues，先区分 Node 未捕获异常与外层等待报告的失败。port-conflict、startup-error 是环境线索，tool-error 查 phase 和异常类型。interrupted 表示当前输入被打断，not-run 表示未执行。后两者均不计产品失败。SIGTERM 和键盘中断清理本次进程组，不终止共享服务。断电或 SIGKILL 无法保证写入终态。
- private 下的 .trace 用单调毫秒、设备序号、请求或通道序号记录方向和时序。按 Playwright 请求对象配对，响应头到达后正文仍可能失败。H 编号由固定契约匹配，歧义记 unclassified。WSS 帧不留内容，不凭时序判语义。trace=true 的通过项要求有关联的 HTTP 响应且没有 crash。专用夹具改写 registry 时 trace=false，要看该场景独立计数。控制台错误、页面异常仅留类别。失败截图、原始网络内容及服务日志可能含敏感数据，默认不发布。需要图像时仅在合成环境独立采集并人工审查。
- 比较 W 断言、H 回执、原生调用和实际文件，再回查 [现行规则](../docs/issues/recheck-rules.tsv)与功能清单。不能从相同 URL、首个同址响应或页面隐藏推出写入和资源释放。证据不足时记录未定和最小补验，保留第一份失败。

## 维护审查

旧脚本含本地端口预选、固定索引、历史字段及基于源码锚点的替换。端口释放至重新监听期间仍有竞争窗口。受支持的运行使用独立网络或串行，端口冲突单列。页面等待优先观察新请求、控件和修订。保留手势、五帧、实际超时等有行为意义的窗口。旧版选择器和按摘要绑定的故障输入用于重放，不批量删除。审查未发现需要继续支持的 v1 网络入口或可安全淘汰的整套旧构建。合并了新专项重复命令行和结果处理，未改正式产品依赖。对旧版脚本的裸超时、未留 stderr、晚到事件和首轮退出分别增加反例。持续关注并发 CPU、可用内存、磁盘、残留进程与回执缺口，短时重复不替代长稳验收。

### 018 / 019 证据复核

`replay_evidence.py` 从候选矩阵重核浏览器版本、失败编号、失败行、原因分类与错误边界。已执行的组须有采样设置。基准通过的条目即使附加检查失败也须有完整轨迹，且文件摘要、事件个数和请求归属均要匹配。原始报告无输出的失败不补造响应。未启动任何组的参数错误只允许原样导出未执行条目。运行中断与单条判定分开。

文档刷新只在两个已核验批次启用新读取器。保留取消、重载、其他三个阶段及八类资源标号。早期页面失败可以没有后续待办计数，通过则须有完整的前后文档计数。详见[刷新与导航证据](../docs/acceptance/019/refresh.md)。

017 后续复审中 notice、order-confirm、order-live 和 order-raw 在引入通信轨迹之前执行。只有已登记的四份运行号、原始索引、流水、导出和原报告摘要同时相符，读取器才允许重读这四次历史记录。它们不能提供逐请求证明。其他运行不得以旧工具标记绕过轨迹检查。
