# 候选版本发布验收清单

版本：**1.0.0-rc.3**；目标 Codex CLI 0.173.0。此为候选版本，不代表生产安全认证或正式稳定发布。请与 [开发计划](development-plan.md)、[验证记录](validation.md) 一并使用。

## 验收范围

| 项目 | 当前依据 / 状态 |
| --- | --- |
| A-01 连接/发现 | 共享后台双客户端、只读实际允许列表及当前账户目录验证；事件驱动扫描和周期核对。目标源码证实最后订阅离开后空闲卸载风险，保持保守订阅，不主动唤醒历史、不取消已加载订阅。 |
| A-02 人工交互 | 已有真实指定会话审批解决同步记录；合成多请求、过期、红点、快捷关窗与权限检查。真实结构化提问仍需专项。 |
| A-03 网络/重复操作 | 操作持久记录、请求代次、断网未知不重放；浏览器待核对 ID 跨刷新、不存输入；会话摘要快照/增量。 |
| A-04 生命周期 | 模拟冷恢复、归档/取消归档、删除、安全状态校验及派生范围；真实曾验证暖恢复。**按用户明确选择，永久删除仅做模拟验收，不删除任何真实会话。** 真正未加载冷恢复、真实归档仍需独立授权会话。 |
| A-05 模型 | 真实目录、指定会话推理强度修改/恢复读回；模型切换 UI 与白名单模拟通过，真实模型切换及终端显示双向专项未完成。 |
| A-06 额度与状态栏 | 账户额度与用量真实只读；多窗口/账户变化合成测试；上下文剩余估算核对 0.173.0 [协议源码](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/protocol/src/protocol.rs) 与 [TUI 调用](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/tui/src/chatwidget.rs)，基线计算有单元测试。 |
| A-07 安全 | HTTPS、Host/Origin、角色/授权、撤销、秘密隔离、操作与审批保护；真实 WSS 撤销已验证。新增每设备/全局 WS 和历史预算、读取时限、安全头及可选 HSTS。[安全复核](security-review.md) 与依赖扫描不代替正式 ASVS 审计。 |
| A-08 UI/体验 | 当前真实会话文字/执行分离、最新定位及分页只读通过；超过 120 条实测高度虚拟化、完整渲染选项、手机视口、表格及焦点；Chromium/Firefox/WebKit 合成用例与选定无障碍规则。真实 iOS Safari/Android Chrome 与完整 WCAG 审查未完成。 |
| A-09 队列/PWA | 真实原生队列只读；模拟队列写入、安装清单、静态壳缓存与 API 不缓存，推送密钥、订阅、撤销与模拟投递。真实队列启动语义、真机安装/外部推送仍待验证；不默认启用推送。 |
| A-10 安装长稳 | 版本化安装、备份和回滚工具、原子指针测试；rc.3 干净安装构建、59 项测试及 systemd 单元校验、开发服务 doctor 已通过。新版 72 小时隔离合成测试从已验证发布构建启动，结果待完成。正式 persistent 用户服务迁移不自动替换开发服务。 |

## 安全与正式发布门槛

- [x] 私有配置、认证 Cookie、账户/设备角色及请求范围、防止重复和过期交互。
- [x] 永久删除模拟验收及用户授权边界，真实删除不执行。
- [x] Python/NPM 锁定依赖、静态检查、CI 接口契约生成、已知漏洞扫描。
- [ ] 可信 CA HTTPS 或用户选定的可信私网正式入口；当前 6201 开发证书只用于已显式信任的环境，FRP/其他项目未改动。
- [ ] 完整 ASVS 安全验收与长期并发异常恢复、实际移动设备验收。
- [ ] 72 小时隔离浸泡测试结果达到目标；rc.3 已启动，不能以短时合成压测或 rc.2 部分结果替代。
- [ ] 正式安装/升级/回退实际环境验收；现有 Codex/FRPC 服务保持不变。
- [ ] 项目许可证由所有者明确选择。

## 复现命令

```bash
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/ruff check backend tests scripts
.venv/bin/ruff format --check backend tests scripts
npm --prefix frontend run build
npm --prefix frontend run test:browser
PLAYWRIGHT_BROWSER=firefox npm --prefix frontend run test:browser
PLAYWRIGHT_BROWSER=webkit npm --prefix frontend run test:browser
PYTHONPATH=backend .venv/bin/python -B scripts/export-openapi.py
npm --prefix frontend run api:generate
.venv/bin/pip-audit -r requirements.lock --no-deps --disable-pip --progress-spinner off
npm --prefix frontend audit --omit=dev
codex app-server generate-json-schema --experimental --out .local/protocol
PYTHONPATH=backend .venv/bin/python -B scripts/verify-protocol.py
```

模拟性能/72 小时测试不接入真实 Codex、FRP 或公网：

```bash
PYTHONPATH=backend .venv/bin/python -B scripts/soak.py --seconds 120 --threads 30 --devices 5
PYTHONPATH=backend .venv/bin/python -B scripts/soak.py --seconds 259200 --threads 30 --devices 5 --interval 2 --output .local/soak-72h.json
```

性能指标是同进程 ASGI 的 API 投影及合成状态归并延迟，不是公网 RTT 或真实模型执行性能。正式验收必须保留这一差异。安装工具提供 `install --build-only`，可在隔离 XDG 目录构建已提交的发布源码，无服务注册或端口占用。长稳、安装及实际网络结果应附到验证记录，不提前升级为稳定标签。

当前开发机已运行独立的 `codex-rc-soak.service` 测试单元，使用 `.local/soak-72h.json` 保存聚合检查点。通过 `systemctl --user status codex-rc-soak.service` 及 `cat .local/soak-72h.json` 查看进度；直到完整运行结束、复核结果后才能关闭长稳门槛。该运行记录仅保存在本地。

## 双模式 rc.5 候选增量

中心模式的专门发布门槛见 [rc.5 双模式验收记录](central-m8-candidate.md)。 local 与 central 分别构建、隔离启动和开发 HTTPS 核验；不得削弱原 local 候选门槛。24 小时中心基准与 72 小时候选运行均以实际测试结果为准，未通过时不能发布稳定版本或擅自迁移。

### 2026-12-05 双模式候选验收范围

候选提交 `41b6cfc`。三个浏览器引擎均通过双模式合成回归，真机键盘及专项无障碍待验。Local `7002` 保留界面基准 `6fdc465`，Central `7003` 的 `45f8a2f` 已部署相同的候选前端。两端的回环、LAN 和 FRP 通过部署 CA 的 HTTPS、readiness、首页及认证保护核对。

独立启动、升级和回退演练使用 `PYTHONPATH=backend .venv/bin/python -B scripts/verify-dual-mode.py`，传入两模式的候选和上一版发布树。备份及恢复用独立私有数据进行。记录见[前端阶段验证](frontend-unification-progress.md)。

正式发布前需完成真实授权目标联调、真机、实际长度 24/72 小时长稳及正式安全与运维验收。真实写入专项和稳定版本发布按各自授权执行。永久删除保持合成验收。
