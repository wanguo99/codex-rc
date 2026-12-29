# FE9 独立 SSH 终端联验

2026-12-28（北京时间）。按 [W23](../product-inventory/interactions/W23.md) 核对 676 个生效交互，关联 71 项功能。清单为 `96bfb982`，Python 产品树对应 `ee625a36`，Rust 对照 `e568f091`。源码与构建取 `a081244e`，测试工具取 `4c6a7a41`。

## 逐项结论

| 归属 | 生效 | 已验证通过 | 部分验证 | 存在功能差距 |
|---|---:|---:|---:|---:|
| FE9.1 入口和授权 | 15 | 3 | 2 | 10 |
| FE9.2 只读状态 | 44 | 26 | 0 | 18 |
| FE9.3 独立通道和视口 | 104 | 41 | 0 | 63 |
| FE9.4 输入与触摸 | 443 | 152 | 2 | 289 |
| FE9.5 终端生命周期 | 70 | 38 | 1 | 31 |
| 合计 | 676 | 260 | 5 | 411 |

Rust 仅验证默认关闭。显式启用后依赖独立终端的 411 个直接操作均受阻，未把关闭或握手被拒计作启用后的业务成功。另有 184 个编号的前置条件涉及终端协议。仅对这些编号的本地交互、显示或条件结果作判定，相关的 Rust 前置缺口逐条注明。其余 81 个编号没有直接终端操作或终端协议前置依赖。

- W23-001、002 在两端实测关闭，Python 另验启用。Rust 缺少启用态，两项仍为部分验证。
- W23-196 在独立组件核对 Windows 默认端点与 PowerShell 参数。W23-227、237 核对右键与长按的浏览器处理。三者均保留部分验证，没有操作系统菜单、真机选择柄或 Windows 原生会话证据。
- W23-035、037、038、039、084、196 六项使用独立组件结果，覆盖本页缓存、按会话和目标作废、卸载、更新遮罩以及参数拼接。没有伪造按号网络往返。另有 670 个编号在 Python 隔离服务上取得同号结果，包含全部 36 个原部分验证项。
- W23-206 单击刷新只读核对同一作用域，保留输入焦点。三内核确认没有输入字节或剪贴板读取。W23-659 保留过期读取失败时的提示，迟到文本不会注入当前终端。
- W23-352、353 在 Chromium 拖入和拖出均由遮罩取消。Firefox 选择标题文本后移向遮罩，点击留在对话框，预览保留，需明确取消。反向拖动仍取消。三种内核均未误发。

Chromium、Firefox、WebKit 各通过工作台 37 项、历史 142 项、增量 16 项及隔离登录与回显验证。三内核另补跑入口探针所在的历史文件，覆盖 494 个独立分支编号中的 W23-001、002。禁用、归档、明确未加载、无选择、有阻塞弹窗或有效性校验失败时不准备握手。允许时连续打开只准备一次。标题偏好与菜单独立验证。全部 676 个编号均取得可定位的结果。

Python 终端 23 项，清单关联服务测试 8 项。Rust 隔离构建检查 18 项。默认 Chromium 浏览器回归、领域 63 项、列表 133 项、身份预算、运行时、类型、依赖、构建、格式、资源、请求、横屏和可访问性检查通过。终端原始资源 370,559 / 370,800 B，工作台及控制器 199,840 / 200,000 B。

原列为部分验证的 36 项，本轮 20 项通过、2 项部分验证、14 项存在功能差距。全部编号均有三内核可定位断言。

## 同一构建与运行边界

前端目录摘要 `7b97e151d0928af76e81d4b3657d8291bbe1f84a373d5f096caf5af65ac4275b`。两端逐份读取 111 个公开资源、gzip 和 Brotli 各 79 份，公开清单摘要 `de2c7541ea4ed68e8cdaebe3279a30a9679c7a42ae626e6aeedefda090b710a2`，压缩内容摘要 `6ab37eab3baad4ececa375f34dc51e1271dbcb36cfc9714b99b58c3cea7bfc97`。Rust 隔离包 SHA-256 为 `c0b6a33a3b427ffbee7ee4348938f371008602f0464b4653b219147f0df8bc0e`。Python 后端目录树 `87777da5`，Rust 后端树 `eb5f1a54`。

| 环境 | 组合次数 | 检查 | 其中 W23 同号命中次数 |
|---|---:|---:|---:|
| Python 默认关闭 12 次、模拟启用 237 次 | 249 | 2,957 | 2,666 |
| Rust 默认关闭 | 12 | 36 | 12 |
| 合计 | 261 | 2,993 | 2,678 |

[场景入口](../../scripts/frontend_acceptance/terminal_scenarios.py)列出 44 种变体。每个组合独立核对初始视口、输入、内核、公开资源、压缩清单、断言位置及退出状态。另计 315 次账户隔离、无探测、握手拒绝和复制次数等辅助检查。默认关闭时既无面板也不触发状态探测。持合成设备身份尝试终端握手被关闭，未发送终端帧，工作台事件流正常。

[双端接回](../../rust-frontend/tests/workspace/terminal-handoff.mjs)用两个不同设备的浏览器上下文和受控通道核对同一已确认实例、状态更新与撤权。只检查输入量、动作类型和槽位元数据。另有 [Python 桥接](../../scripts/frontend_acceptance/terminal_pair.py)、[受控终端](../../scripts/frontend_acceptance/terminal_probe.py)与隔离 SSH 回显用例。没有访问真实会话、用户命令行、保存的凭据或系统剪贴板。未用模拟结果推断所有 SSH、tmux、Windows 或手机设备可用。

## 证据与复验

[逐号归档](frontend-fe9.jsonl)记录每个 W 的正式定义、功能、前置依赖、直接操作、实现位置、浏览器和服务验证。按 `pair` 中的组名和从 1 开始的检查序号定位同号结果。`relatedPair` 仅提供相关边界，不能替代业务结果。前端资源和运行依据见[进度记录](frontend.md)及[断言复验说明](frontend-assertions.md)。

在仓库根目录准备好依赖和三种测试浏览器，`RUST_BINARY` 指向同一前端构建的独立测试包。使用临时注册表和合成目标。全部执行可按内核、视口和场景分别选择，修改后重建相同来源的前端及隔离包。

```bash
npm --prefix frontend run build
python3 -B scripts/frontend_acceptance/check_ledger.py FE9
PYTHONPATH=backend:tests .venv/bin/python -B -m unittest discover -s tests -p 'test_terminal*.py'
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER="$engine" python3 -B scripts/frontend_acceptance/run_browser.py --suite workspace --match terminal,accessible-controls --jobs 2
  PLAYWRIGHT_BROWSER="$engine" python3 -B scripts/frontend_acceptance/run_browser.py --suite history --owner FE9 --conditions --cases --jobs 3
  PLAYWRIGHT_BROWSER="$engine" python3 -B scripts/frontend_acceptance/run_browser.py --suite delta
  PLAYWRIGHT_BROWSER="$engine" python3 -B scripts/frontend_acceptance/run_browser.py --suite login
done
runner=scripts/frontend_acceptance/terminal_scenarios.py
.venv/bin/python -B "$runner" list
.venv/bin/python -B "$runner" run --backend python --engine all --scenario all --viewport all
.venv/bin/python -B "$runner" run --backend rust --engine all --scenario off --viewport all --rust-binary "$RUST_BINARY"
```
