# FE13 前端目录、来源和构建核对

[开发计划](frontend-fe13.md) · [进度](frontend.md) · [前端架构](frontend-architecture.md) · [联调交接](frontend-fe13-integration.md)

## FE13.1　2026-12-29 分离目录

开始时 `feature/rust-rc-frontend` 与远端同为 `013b64c14359afa1ff67cc3f2345e66a95a7ade4`，受控与未跟踪改动为空。旧工作台目录仅另有已忽略的依赖与构建缓存。主线 `9b68fa976d734ff71ae3ac42d74d9a41b14510c9`，Rust 只读参照 `881b641535ea74a2ae56984523a57f6215a8bd6a`，已比计划基线增加 P6-02。联调分支的计划提交为 `7453d099`。

`539f609e72e65d46df1319c05300ba4623e93d87` 只做目录移动、原版恢复和忽略规则。与来源逐树比较，含文件模式及锁文件。后续测试脚本和功能改动另行提交，不能拿修改后的新版树去验证原样迁移。

| 目录 | 从何处取 | 迁移提交中的 Git 树 |
| --- | --- | --- |
| `frontend/` · 333 文件 | 主线 `frontend/` | `abbd30c607426232d7fecca6b6380eed758032f3` |
| `rust-frontend/` · 649 文件 | 前端 `013b64c1:frontend` | `83f6ba5847ded62b11c2603f244ca57a44b94903` |
| `backend/` | 主线 Python | `9d6cf600fe3771035e6b68b950d2ee3e986f7b24` |
| `docs/product-inventory/` | 主线清单 | `d73e40869623939a7471bf6794d63bc7ce0b801a` |

```bash
test "$(git rev-parse 539f609e:rust-frontend)" = "$(git rev-parse 013b64c1:frontend)"
git diff --exit-code 9b68fa97 539f609e -- frontend backend docs/product-inventory docs/api-v2.json docs/events-v2.json
git diff --exit-code 9b68fa97 HEAD -- frontend backend docs/product-inventory docs/api-v2.json docs/events-v2.json
```

### 构建与页面

Node 22.23.5、npm 10.9.9。分别导出源提交和迁移提交，各自运行 `npm ci --no-audit --no-fund`、`npm run build`、`npm run quality:budget`。未设置 `VITE_CODEX_RC_BUILD`，按下列命令在各自的前端目录核对全部文件，含压缩包。两次同组清单逐行相等。打包时会注入不同的构建号，应另外核验。

```bash
(cd dist && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) | sha256sum
sha256sum package-lock.json
```

| 数据 | A 原版 | B 新版 |
| --- | --- | --- |
| 锁文件 SHA-256 | `4ef7392044e768613e687427022c658b3706a6d12358720e3fc9c1341c38a42d` | `b3a3a66c6fb7ebc66e94da8c53206f93501e657d2579002ac05a1eaf503488e7` |
| 资源清单 SHA-256 | `2841845455771d6cb731796ef5b8fb692662bbc6de35e2aea0bae2d2d895c211` | `88dbb2e00e4f38677fe05b6de5967e89bfb568cb67d11945db6a488cecc36bdc` |
| 文件数 / 预算统计字节 | 221 / 3,334,716 | 275 / 3,346,789 |
| 工作台 / 含控制器字节 | 188,981 / 200,322 | 178,898 / 190,518 |

两套前端各执行 `npm run test:session-list`、`node tests/workspace-read.mjs`、`node tests/logout.mjs` 和下列 Chromium 专项。原版没有独立的 W18 焦点用例，保留两边各自的测试集合。迁移前后两次均有 74/238 项会话检查、95/134 项专项通过。工作台合成旅程覆盖列表、登录、切换、聊天、个人设置、审批、生命周期、恢复、设备和登记。

```bash
node --test --test-concurrency=1 tests/workspace/{session-selection,session-scope,plan-mode,interaction-focus}.mjs
```

### 验证入口

`16ca740bbf75e83414ec353102d2b530df254b2b` 分开 CI 安装、API 生成、工作台检查和报告。分别在本分支项目根选 `RC_TEST_FRONTEND=frontend` 或 `RC_TEST_FRONTEND=rust-frontend`，已构建的前端目录、浏览器脚本和服务读取路径必须一致。以下测试使用临时私有库、回环 HTTPS、合成 SSH 和原生协议替身。两套均通过并发登录、登出、WSS 终端回显和 6 个回执测试。B 另通过 4 个排序及设置用例，其中两个使用模拟 Rust 行为，不能认定 C/D 通过。

```bash
export PYTHONPATH=backend:tests:scripts PLAYWRIGHT_BROWSER=chromium
for web in frontend rust-frontend; do
  RC_TEST_FRONTEND="$web" .venv/bin/python -B -W error scripts/test-shared-login.py --terminal
  RC_TEST_FRONTEND="$web" .venv/bin/python -B -W error scripts/probe-browser-receipts.py
done
.venv/bin/python -B -W error scripts/frontend_acceptance/pair_probe.py --frontend rust-frontend
npm --prefix rust-frontend run quality:architecture
npm --prefix rust-frontend run test:matrix
```

路径预演时，直接从新布局运行旧矩阵有 2 + 6 项错误，涉及旧行号越界、测试缺失及 TypeScript 解析来源。现在 [历史入口](../../scripts/frontend_acceptance/fe13_history.py)在私有临时目录重建 `013b64c1`，核对 TypeScript 版本并执行 33 + 152 项历史检查及 FE12 归档核对，全部通过。保留原 FE12 17 场失败。架构检查 11 项通过，415 个源码文件，适配器外直接请求导入 0。迁移前后 `test:baseline-ui` 在 760×840 对编辑器位置的 4 秒等待均超时，纳入 FE13.11 对照 W18-587，不计成功。

### 已退役试用版

`16dcb47c` 整理了历史代码。前端分支曾带有 `ad33b035` 的早期 Rust 试用程序。其 `rust/`、`examples/rust-rc.toml`、独立构建脚本和数据库导出脚本已退出本分支，历史版本可按 `013b64c1` 重放。当前没有 `rust-backend/`。后端源码由后端会话负责，联调时按来源装配。

`rust_fixture`、`rust_cli`、`rust_contract`、`rust_stubs` 和相关测试保留。模拟 Windows 代理匹配所用的 [探测夹具](../../scripts/fixtures/windows.ps1)与 `013b64c1:rust/src/probes/windows.ps1` 内容相同，原生测试须显式提供隔离可执行文件。`test_obs03*.py` 4 项、`test_rust*.py` 9 项通过，仅核验验收工具。本阶段不执行真实用户操作、实体设备、长稳、部署或跨分支联调。
