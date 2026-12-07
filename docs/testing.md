# 测试体系与分域执行

[项目首页](../README.md) · [维护开发计划](maintenance-refactor-plan.md) · [发布验收](release-checklist.md)

本测试体系使用隔离状态库、合成用户/线程/请求及模拟 App Server；不连接维护部署的实际 Codex、SSH 或 FRP。永久删除及其他会话写入验收只作用于合成夹具。正式真机、授权只读、独立安全复核及实际长稳另按发布清单执行。

## 前端

先安装锁定依赖及 Playwright 对应浏览器，然后构建：

```bash
cd frontend
npm ci
npx playwright install --with-deps chromium
npm run build
```

| 入口 | 范围 |
| --- | --- |
| `npm run test:domain` | 无浏览器的领域纯函数 |
| `npm run test:session-list` | 会话控制模块、分页、排序、批量及交互状态 |
| `npm run test:auth-coordinator` / `test:auth-inventory` | 身份恢复与调用预算 |
| `npm run test:workspace:domains` | 七个全新浏览器/账号/服务夹具的独立功能验证 |
| `npm run test:workspace` | 九阶段完整有状态工作台回归 |
| `npm run test:browser` | 标签页、主题、工单、注销及完整工作台 |
| `npm run test:auth-baseline` / `test:interaction-performance` / `test:interaction-latency` | 固定网络、读取、几何与交互延迟基准 |

独立领域测试可选择单个用例，不需要运行前序用例：

```bash
node --test --test-name-pattern='lifecycle:' tests/workspace-domains.mjs
node --test --test-name-pattern='interactions:' tests/workspace-domains.mjs
PLAYWRIGHT_BROWSER=firefox npm run test:workspace:domains
PLAYWRIGHT_BROWSER=webkit npm run test:workspace:domains
```

七个领域分别为 `catalog`（活跃/历史分页）、`chat`（同 ID 环境隔离）、`preferences`、`lifecycle`（显式恢复）、`interactions`（关闭而非应答）、`accounts and devices`（身份及数据隔离）、`registration`。每个用例通过 `withWorkspaceFixture` 创建独立回环静态服务、浏览器上下文和合成 HTTP/WSS 状态，退出释放资源；`loginWorkspace` 明确核对强制改密前不读取私有目录。CI 默认运行全部七项及完整工作台，独立短测试不替代完整回归。

完整工作台有状态流程拆为 `tests/workspace/` 下的九个阶段：`session-list` → `shell` → `catalog-chat` → `preferences-commands` → `interactions-settings` → `lifecycle` → `recovery-markers` → `account-devices` → `registration`。各场景接收显式公共上下文；模拟状态通过同一夹具管理。原完整流程、操作次数、安全及未知结果核对断言继续按原顺序执行；如需定位阶段，可通过以下命令运行指定阶段及必要的前序阶段：

```bash
npm run test:workspace -- --through lifecycle
```

这是有状态前缀，而不是从空环境独立执行后半段；只在全部九阶段通过时打印完整工作台通过。独立用例使用前面的 `--test-name-pattern`。

## 后端

`tests/central_catalog_fixture.py` 持有隔离双目标、匹配/不同所有者与合成原生协议夹具。原 33 个综合测试按职责拆分为：

| 文件 | 数量 | 职责 |
| --- | ---: | --- |
| `test_central_catalog.py` | 7 | 目录、分页、读取预算、搜索 |
| `test_central_catalog_authorization.py` | 6 | 所有者/设备授权、连接代次及撤权 |
| `test_central_catalog_journal.py` | 6 | 操作日志、未知结果及防重 |
| `test_central_catalog_lifecycle.py` | 6 | 创建、归档、删除及批量生命周期 |
| `test_central_catalog_control.py` | 3 | 消息控制、设置、偏好 |
| `test_central_catalog_events.py` | 5 | 待交互、WSS、推送与增量事件 |

自助登记及 SSH-only 套件复用同一 `FakeWire`，不依赖其他测试文件的类或顺序。每个测试仍使用各自临时库与独立原生模拟连接。

在仓库根目录执行：

```bash
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -p 'test_central_catalog_lifecycle.py' -v
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -p 'test_central_catalog*.py' -v
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -v
```

单域测试用于调试；提交和发布验收保留全量发现、Ruff、构建及契约检查。测试拆分不改变运行 API、配置、数据库或依赖。
