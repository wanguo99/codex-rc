# 候选版本发布验收清单

版本：**1.0.0-rc.2**；目标 Codex CLI 0.173.0。此为候选版本，不代表生产安全认证或正式稳定发布。请与 [开发计划](development-plan.md)、[验证记录](validation.md) 一并使用。

## 验收范围

| 项目 | 当前依据 / 状态 |
| --- | --- |
| A-01 连接/发现 | 共享后台双客户端、只读实际允许列表及当前账户目录验证；不默认启动或重启 Daemon。事件驱动扫描和周期核对已实现；空闲订阅释放仍采用保守策略，防止影响原终端。 |
| A-02 人工交互 | 已有真实指定会话审批解决同步记录；合成多请求、过期、红点、快捷关窗与权限检查。真实结构化提问仍需专项。 |
| A-03 网络/重复操作 | 操作持久记录、请求代次、断网未知不重放；浏览器待核对 ID 跨刷新、不存输入；会话摘要快照/增量。 |
| A-04 生命周期 | 模拟冷恢复、归档/取消归档、删除、安全状态校验及派生范围；真实曾验证暖恢复。**按用户明确选择，永久删除仅做模拟验收，不删除任何真实会话。** 真正未加载冷恢复、真实归档仍需独立授权会话。 |
| A-05 模型 | 真实目录、指定会话推理强度修改/恢复读回；模型切换 UI 与白名单模拟通过，真实模型切换及终端显示双向专项未完成。 |
| A-06 额度与状态栏 | 账户额度与用量真实只读；多窗口/账户变化合成测试；上下文剩余估算核对 0.173.0 [协议源码](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/protocol/src/protocol.rs) 与 [TUI 调用](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/tui/src/chatwidget.rs)，基线计算有单元测试。 |
| A-07 安全 | HTTPS、Host/Origin、角色、对象授权、配对及撤销、秘密/日志隔离、操作状态与审批保护；真实本地 WSS 快照及撤销后断开、HTTP 401 已验证。依赖扫描无已知漏洞不代表完整 ASVS 审计。 |
| A-08 UI/体验 | Chromium 合成桌面/390px/320px、键盘、触控布局和操作回归、主题设置；Codex 气泡正文、标题、代码 4.5:1 对比检验通过。长会话最新消息定位和 30 条展示项按需分页在真实当前会话的只读 Chromium 桌面及移动布局验证通过。真实 iOS Safari/Android Chrome 与完整 WCAG 审查未完成。 |
| A-09 队列/PWA | 真实原生队列只读；模拟队列写入、安装清单、静态壳缓存与 API 不缓存，推送密钥、订阅、撤销与模拟投递。真实队列启动语义、真机安装/外部推送仍待验证；不默认启用推送。 |
| A-10 安装长稳 | 版本化安装、备份和回滚工具及原子指针测试。rc.2 干净发布源码隔离安装构建、47 项测试及 systemd 单元校验通过。6201 开发服务本机及公网 HTTPS 就绪检查通过；正式 persistent 用户服务迁移不自动替换现有开发服务。72 小时隔离合成长稳已启动，结果待完成。 |

## 安全与正式发布门槛

- [x] 私有配置、认证 Cookie、账户/设备角色及请求范围、防止重复和过期交互。
- [x] 永久删除模拟验收及用户授权边界，真实删除不执行。
- [x] Python/NPM 锁定依赖、静态检查、CI 接口契约生成、已知漏洞扫描。
- [ ] 可信 CA HTTPS 或用户选定的可信私网正式入口；当前 6201 开发证书只用于已显式信任的环境，FRP/其他项目未改动。
- [ ] 完整 ASVS 安全验收与长期并发异常恢复、实际移动设备验收。
- [ ] 72 小时隔离浸泡测试结果达到目标；不能以短时合成压测替代。
- [ ] 正式安装/升级/回退实际环境验收；现有 Codex/FRPC 服务保持不变。
- [ ] 项目许可证由所有者明确选择。

## 复现命令

```bash
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/ruff check backend tests scripts
.venv/bin/ruff format --check backend tests scripts
npm --prefix frontend run build
npm --prefix frontend run test:browser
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
PYTHONPATH=backend .venv/bin/python -B scripts/soak.py --seconds 259200 --interval 2 --output .local/soak-72h.json
```

性能指标是同进程 ASGI 的 API 投影及合成状态归并延迟，不是公网 RTT 或真实模型执行性能。正式验收必须保留这一差异。安装工具提供 `install --build-only`，可在隔离 XDG 目录构建已提交的发布源码，无服务注册或端口占用。长稳、安装及实际网络结果应附到验证记录，不提前升级为稳定标签。

当前开发机已运行独立的 `codex-rc-soak.service` 测试单元，使用 `.local/soak-72h.json` 保存聚合检查点。通过 `systemctl --user status codex-rc-soak.service` 及 `cat .local/soak-72h.json` 查看进度；直到完整运行结束、复核结果后才能关闭长稳门槛。该运行记录仅保存在本地。
