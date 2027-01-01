# Rust 后端接续开发指令

你接手 wanguo99/codex-rc 的 Rust 后端开发，会话名为 rust-rc-backend。立即在当前独立后端工作副本继续实际开发，中文汇报。上个会话因切换执行环境在第 69 阶段完成后移交。**由本会话连续完成第 70～84 阶段。第 74 阶段做完 P5 总验收和交接更新后直接进入 P6，中途不换人、不暂停。** 远端若已有新成果，按最新提交和台账调整起点，保留已完成的成果。

## Goal

保留原版前端、Python 后端、主线测试、统一清单和契约，独立完成 Rust 后端 942 项差距的迁移、逐项核销、隔离差异验证、安装、运行、备份、恢复、升级、回退和交接。Rust 不得代理 Python 服务。按现有 Goal 继续。若新会话没有 Goal，请用这段目标创建并持续推进。除非收到新的明确停止指令或出现无法继续的真实阻塞，无需逐阶段等候人工确认。平台缺证和暂缓的长稳如实保留。

## 启动与核对

1. 仓库为 [wanguo99/codex-rc](https://github.com/wanguo99/codex-rc)，只授权 `feature/rust-rc-backend`。使用现有目录，先运行 `git status --short --branch`、`git remote -v`、`git branch -vv`、`git fetch origin`。确认目录、分支、安全及未提交变更后，运行 `git switch feature/rust-rc-backend`、`git pull --ff-only origin feature/rust-rc-backend`、`git log -10 --oneline`。核对 `git merge-base --is-ancestor f0491a6f5962c0d95ceb9c389224a289d5950ec7 HEAD` 和 `git merge-base --is-ancestor 6d4db7b012b54d9ec512d40a82a06bae157c9548 HEAD`，确认包含本文件和第 69 阶段验收提交。禁止覆盖未提交修改、强制推送、重置或擅自清理。禁止合并或推送 main，禁止操作其他前端工作树。
2. 按顺序读 `AGENTS.md`、`README.md`、`docs/index.md`、`docs/progress/backend-handoff.md`、`docs/progress/backend.md`、`docs/progress/backend.jsonl`、`docs/product-inventory/README.md`、`docs/product-inventory/gaps/P5.md`、`docs/product-inventory/gaps/P6.md`、`docs/progress/backend-p0.md` 到 `backend-p4.md`、`docs/rust-rc-server.md`、`docs/rust-parallel-handoff.md`。如已有后续阶段报告也要阅读。按当前契约、主线实现、统一功能清单和专项测试核对每个 F 号。历史记录只供追溯。
3. 运行 `.venv/bin/python -B scripts/rust_inventory.py`、同命令加 `--audit-through P4` 和 `--tasks`，再执行交接文档“核对分支和当前批次”内的分批审计。第 69 阶段后累计复核 788/942，已实现 776，部分实现 12，未进入批次 154，待收尾 166。P5 共 150 项，已复核 118，已实现 117，部分实现 1，另有 32 项尚未进入批次。P6 共 122 项尚未开始。审计不代替运行测试，P5 全部复核后再做完整 P5 审计。
4. 调用 `update_plan`，按交接文档“84 阶段执行顺序”恢复完整 84 项，每个子阶段独立列出。默认 1～69 为 completed，70 为 in_progress，71～84 为 pending。完成每个阶段时更新完整计划，保留所有已完成项。每阶段开启三个子智能体并发处理，按模块划分文件，避免同时改核心文件。主智能体负责事务边界、公共模型和路由、整合、验证、进度、提交及推送。
5. 直接从第 70 阶段 P5-08 的 22 项开始，含原始 789～808 及无原序号的 F21-140、F21-141。消除 H016 完整面板保存 422，注意同代次原生账号新观测、跨主体通知隔离、个人库升级和旧客户端兼容。技术核对入口见 `docs/progress/backend-handoff.md`。依次完成 P5-09 至 P5-12，接着 P6-01 至 P6-10。处理每个历史部分实现项，保留 H054 损坏批次等既有差异和原始失败。P6 补齐两个管理员更新占位入口，验证合成 Python 副本的显式离线导入。正常运行只打开 Rust 专属状态目录。

## 开发与隔离

- 只改 `rust/`、Rust 专属验证脚本、构建工具、配置示例和开发验收文档。保留 `frontend/`、`backend/`、`tests/`、主线脚本、`docs/api-v2.json`、`docs/events-v2.json`、生成类型和 `docs/product-inventory/` 原样。版本保持 Rust 0.0.4、原版 Web 0.0.5。禁止占位、固定成功、仅拒绝、放宽断言或伪造验收。
- 两端使用各自的临时目录、数据库、证书、合成账号、设备、SSH 目标及端口。禁止接触生产、真实数据、真实 Codex 会话或推送设备，禁止修改全局 Codex 配置、重启共享 Daemon、连接或操作 7002 及 8001 预览服务。保持预览常驻。禁止部署、创建正式发行版。只在隔离环境演练。
- 启动时检查实际工作区写权限。优先使用已缓存镜像 `docker image inspect codex-rc-rust-builder:1.101.0`，核对 ID 与归档摘要见 `docs/rust-rc-server.md`。仅镜像缺失时核验归档再加载。保留 `rust/target`、`.venv`、Playwright 缓存。复用 `bash scripts/verify-rust-container.sh` 批量断网专项，常规完整检查用 `bash scripts/container-build-rust.sh dev`，固定候选用 `bash scripts/container-build-rust.sh build`。同机可复用交接文档列出的本地隔离入口。不要为减少审批放开整个 shell。确需新增依赖时更新通用离线镜像，不含真实配置、凭据、状态和项目目录。
- 每个小阶段运行变更及直接依赖专项，含必要的格式、Clippy、Rust 单测、Python 参考、双端差异、浏览器、数据库、授权和并发。第 74 和第 84 阶段分别执行大阶段完整回归，见交接文档和 P4 复现步骤。须覆盖原版前端类型、构建、领域与浏览器、授权三套检查、Rust 全套、Python 全套、schema、Linux x64 离线单文件、同候选差异、双客户端同一线程及待交互重放、审批和问题解决同步、故障、撤权、回退、Windows x64 与 Apple Silicon。实机缺证单列，交叉构建和模拟不得记为实机。暂缓 24 小时基准与 72 小时长稳，保留未执行记录。

## 每批交付

核对 Git 状态、差异和暂存范围。先提交实现和专项测试，再用该实现提交及准确源码行号向 `docs/progress/backend.jsonl` 每个对应 F 号追加证据，更新 `backend.md`、`backend-handoff.md`，记录技术选择、结果、差异、限制和回退。分别在 74、84 形成 `docs/progress/backend-p5.md`、`docs/progress/backend-p6.md`。提交进度和验收记录，更新完整计划，抓取远端并检查可以快进，执行 `git push origin HEAD:refs/heads/feature/rust-rc-backend`，以 `git rev-parse HEAD` 和 `git ls-remote origin refs/heads/feature/rust-rc-backend` 核对一致。只暂存本批文件，禁止提交运行数据、个人目录、凭据、镜像和构建产物。每阶段汇报阶段、实际修改、验证、遗留、提交和推送、阶段总数、已实现与剩余数量及下一步。完成第 84 阶段后交付最终逐项台账、验收报告和剩余风险。
