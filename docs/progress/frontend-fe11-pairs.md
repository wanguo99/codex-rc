# FE11.8 四组服务对照

## 第七候选的固定输入

2026-12-29。主线前端与 Python 服务均取 `9b68fa976d734ff71ae3ac42d74d9a41b14510c9`，前端分支取 `b0d28770005b7a04d531484ca880cb068217c9d2`。Rust 从 `6d4db7b012b54d9ec512d40a82a06bae157c9548` 导出 rust 子树，各自嵌入一份前端产物。环境只用回环、临时账户、隔离数据库和合成的 SSH 与原生响应。浏览器在两种视口分别独立登录。全部为短程功能测试。

| 组 | 前端 | 服务 | 资源清单 SHA-256 前缀 | 服务文件 SHA-256 前缀 |
| --- | --- | --- | --- | --- |
| A | 主线 | Python | d69bf4ab4847 | 552c80d0b77c |
| B | 第七候选 | Python | 2ff56b08b478 | a70ed9e2c197 |
| C | 主线 | Rust | d69bf4ab4847 | 5538fe8a6186 |
| D | 第七候选 | Rust | 2ff56b08b478 | 9211ad8d7af1 |

- A、B 的 Python 服务分别使用源码和从干净检出构建的单文件，C、D 用固定 Rust 可执行文件。三内核执行 [runtime_pair](../../scripts/frontend_acceptance/runtime_pair.py) 和 [packaged_python](../../scripts/frontend_acceptance/packaged_python.py)，共 18 个进程各返回 46 条检查。主线 105 个公开文件，每种编码各 58 个压缩件。候选 115 个公开文件，每种编码各 82 个压缩件。这 18 次只验证空服务和资源等入口，无 SSH 或会话正文。代理服务实际返回的资源由脚本校验，未用开发服务器替代。运行边界以每次报告中的 limits 为准。
- H114 的历史 Rust 负例仍要求拒绝写入。另用[排序正例](../../scripts/frontend_acceptance/fe11_order_commit_pair.mjs)在 C、D 分别跑三核乘两视口，每组 6/6。逐次确认单合成目标、H073 修订与账号、H114 写入和回读顺序。此结果不代替多目标拖动、回滚或 H016。
- 原始双设备、计划、审批等入口在 [fe11_services.py](../../scripts/frontend_acceptance/fe11_services.py)。A 标准组 234 项，另外三组各 228 项，A 另有本轮提前结束的 6 项反例。补充组各 306 项，重启和设备选择组各 12 项。独立的 Python 连接排空诊断不混入总数。旧探针保留原参数及预期，新功能通过专用入口执行。
- 每个服务目录下保持原始 snapshot、结果、日志及响应摘要。用 [fe11_service_review.py](../../scripts/frontend_acceptance/fe11_service_review.py) 核对实际资源、参数、浏览器、断言与结束状态。带 `--partial` 的中间记录不能用于结论。用 [fe11_comparison.py](../../scripts/frontend_acceptance/fe11_comparison.py) 的 `--services-only` 合并完整输入。相同设备名、线程名或 W 编号均不能跨版本复用一次观察。

## 复验顺序

1. 在互不共享状态的目录分别准备两份已构建的候选和主线。Python 服务使用主线后端，联验脚本及合成夹具统一用本阶段提交。分别将这两份静态资源嵌入同提交的 Rust 服务，核对启动时返回的 manifest 与对应目录相同。
2. 设置 `PYTHONPATH=backend:tests:scripts`，执行 `python -B scripts/frontend_acceptance/fe11_services.py A --jobs 3`，再分别加 `--supplement` 或 `--retention`。其余组替换组名，C、D 还须指定相应的 `--rust-binary`。对 Rust 正向排序另跑 `fe11_order_commit_pair.py` 的默认与 `--narrow` 两种输入，各指定三个 PLAYWRIGHT_BROWSER。
3. 比较器接收 JSON，顶层键为 A、B、C、D。每组设置 standard、supplement、retention 指向上述打印的完整目录，C、D 增加 binary。比较器拒绝漏组、换包或重复输入。observed 表示达到检查终点，明确观察到的负向行为或能力缺口仍单列，failed 不获得部分断言分数。
