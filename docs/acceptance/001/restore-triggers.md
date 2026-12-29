# 001 · INT-016 登录和工作台订阅分步复核

[原始浏览器结果](migration.md) · [09 核查](migration-audit.md) · [固定矩阵](matrix.json) · [本轮逐项回执](restore-triggers.json) · [问题单](../../issues/README.md)

**Python 导入 Rust 后，首次登录和保持登录的工作台重订阅都未恢复目标。** C、D 两个单文件各使用 3 套独立状态，首轮 4 个对照通过，2 个导入场景失败。每个导入场景的两次 E00 都完成握手并收到 `workbench.pong`，但服务端未向合成目标拨号。此前的浏览器超时在本轮可以复现到服务侧。

## 各步骤的直接证据

表内每格为该阶段新增 SSH 密码认证次数和状态观察毫秒数。观察时长从开始轮询前计，H020 已完成登录、身份和授权读取，E00 已收到 pong。时长不含这些操作的往返，不能用于比较登录性能。

| 页面来源及实际服务 | H020 后不订阅 | 同进程追加 E00 | 重启后只发 E00 | 连接尝试表行数 |
| --- | --- | --- | --- | --- |
| C 资源配主线 Python | 1 次，48 ms | 0 次，407 ms | 1 次，57 ms | 1 → 2 → 3 |
| C 单文件自建 | 1 次，181 ms | 0 次，405 ms | 1 次，138 ms | 1 → 2 → 3 |
| C 单文件接收 Python 副本 | 0 次，5001 ms | 0 次，5001 ms | 0 次，5001 ms | 1 → 1 → 1 |
| D 资源配主线 Python | 1 次，52 ms | 0 次，409 ms | 1 次，34 ms | 1 → 2 → 3 |
| D 单文件自建 | 1 次，190 ms | 0 次，405 ms | 1 次，159 ms | 1 → 2 → 3 |
| D 单文件接收 Python 副本 | 0 次，5001 ms | 0 次，5001 ms | 0 次，5001 ms | 1 → 1 → 1 |

- 每个对照仅在首次登录和独立重订阅时各观察到一次 SSH 建链、一次认证、一次合成 App Server `initialize`。每次均取得新的连接代次和操作号。同进程追加订阅保持原代次，三个计数增量均为 0。
- 导入组 6 次观察均达到 5 秒时限，状态始终未观察到在线，末次状态离线且无错误，未产生新代次。每次轮询取得 113 或 114 个状态响应。拨号、认证、`initialize` 增量始终为 0。记录的 5001 ms 包含超时取消与调度开销。三步共用一条服务链，不作三次独立重试。
- 连接尝试表依次在待测状态首次启动前、H020 和追加 E00 完成停机后、独立 E00 完成停机后核对。移交前后目标授权和已保存密码各 1 条，登录行从 1 条降至 0 条。导入后以全新设备登录，重启后该登录仍有效。六组均无需重认证。

## 复核方法和边界

1. [登记合成目标](../../../integration/restore_triggers_probe.py#L59-L92)。每次使用独立网络、服务、目录和回环 SSH 及 App Server 夹具，通过开放注册入口新建普通用户，登录后确认该工作区为空，登记本人目标，要求保存密码、首次验证在线。自建对照重启原实现。导入组停止 Python 服务，使用 `import-python` 25 → 25 生成独立 Rust 目录，预览无授权差异后显式放行。原始状态全程核对未变。
2. [观察 H020](../../../integration/restore_triggers_probe.py#L103-L157)。新登录只读本人身份、工作区、所有者授权及 H027 目标状态。每 40 ms 尝试读取一次，沿用[原脚本在线等待](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_manual_stop.py#L23-L29)的[默认 5 秒](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/rust_fixture.py#L374-L382)，到时保留失败。随后额外打开一个 E00，使用[原脚本 6 秒 pong 时限](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/scripts/test_rust_restore_triggers.py#L25-L29)。已在线先观察 400 ms 再确认代次，离线则按同一 5 秒预算等待恢复。
3. [隔离 E00 的作用](../../../integration/restore_triggers_probe.py#L193-L250)。关闭首次订阅和服务，保留本次实验新建的普通用户客户端，重启到同一私有目录。只读核对原登录和设备仍有效，静候 400 ms 后目标仍离线，确认没有新增拨号、认证和初始化。此时仅重建工作台订阅，不再执行 H020。若需重新登录则另列重认证路径，不能据以认定单独订阅通过。
4. [F07-020](../../product-inventory/features/F07.md#f07-020) 和 [F07-021](../../product-inventory/features/F07.md#f07-021) 对应 W06-174、177、178 的服务触发条件。本次没有手动重连、管理员操作、改密、撤权、真实目标或浏览器页面操作。没有重放会话或启动轮次。参考 Python 使用主线 `315a1e8b` 模块和各自固定 Web 资源，不计作 A、B 单文件运行。

[登录](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/rust/src/auth.rs#L616-L630)和[工作台事件](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/rust/src/events.rs#L385-L400)进入[同一恢复筛选](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/rust/src/connections.rs#L1416-L1459)。默认策略下，[候选判断](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/rust/src/targets.rs#L316-L357)要求有与保存版本匹配的恢复证明。Rust 自建组的 `target_recovery` 始终为 1，Python 和导入组始终为 0。结果符合该筛选逻辑。未修改记录或绕过核验，尚需后端和主线确认可信迁移条件或首次确认交互。[006 单独复验](../006/restore-triggers.md)。

## 重放

按[隔离环境说明](../../../integration/README.md)准备普通用户、Linux、Bubblewrap 和 Python 3.13 私有环境。使用 001 已验证矩阵，在仓库和矩阵以外的新私有目录运行。

```bash
umask 077
python -EsB integration/restore_triggers_lab.py 001 "$matrix" "$space/triggers-001"
python3 -EsB -m unittest discover -s integration -p test_restore_triggers.py
```

[专用驱动](../../../integration/restore_triggers_lab.py)核对实际构建、两份资源树和 13 份固定脚本的组合摘要。命令返回 1 对应本批已完整记录的产品差距，0 代表全部达标，2 表示实验未取得完整记录。输出文件为 `report.json`。保留每次结果，复测另开新目录。[回执自检](../../../integration/test_restore_triggers.py)从公开的计数重建去敏输出摘要，不运行产品。
