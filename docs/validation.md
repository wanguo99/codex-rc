# 开发验证记录

## v0.1.0 基线（2026-12-02）

- 初始实现及设计方案提交：`8065193`，已推送 `main`。
- 后端 20 项 unittest、Vue 类型检查/生产构建、Playwright Chromium 模拟回归以及 pip check 通过。
- 真实验证范围及尚未验证项见 README；本轮回归未访问实际会话。
- 目标 Codex CLI 0.173.0，生成协议：`codex app-server generate-json-schema --experimental --out .local/protocol`。生成目录仅用于核对，不提交运行时数据。
- `requirements.lock` 记录开发机 Python 3.13 已通过测试的依赖，前端使用 package-lock.json。CI 使用模拟上游及合成 fixture；CI 云端结果须独立核对。
- 开源许可证待仓库所有者选定，暂不代替其决策。
