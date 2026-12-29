# 006 · INT-016 后端基线更新后的复验

[固定增量](increment.json) · [本批回执](restore-triggers.json) · [001 方法与对照](../001/restore-triggers.md) · [后端变更范围](../../comparison/006/backend.md) · [问题单](../../issues/README.md)

**INT-016 仍可复现。** 主线 `315a1e8b`、前端 `b302558d`、后端 `c8e29306`。C、D 单文件摘要前缀分别为 `6ab4af55359e`、`625c511402fa`。本批新建 6 套独立状态，首轮 4 个对照通过，2 个导入场景失败，没有沿用 001 的运行结果。仅使用合成普通用户公开注册、本人登录及本人回环目标登记。没有管理员会话、手动重连、真实用户或真实目标。

## 登录与订阅的边界

[分段观察](../../../integration/restore_triggers_probe.py#L103-L157)中，表内每格为该阶段新增合成 SSH 密码认证次数和状态观察时长。登录、身份读取及订阅握手本身的用时不在表内。`extraE00` 与 H020 位于同一服务进程。`restartE00` 在停服、重启后，只用本轮仍有效的普通用户登录重新建立工作台订阅。

| 页面来源及实际服务 | H020 后不订阅 | 同进程追加 E00 | 重启后只发 E00 | 连接尝试表行数 |
| --- | --- | --- | --- | --- |
| C 资源配主线 Python | 1 次，52 ms | 0 次，407 ms | 1 次，7 ms | 1 → 2 → 3 |
| C 单文件自建 | 1 次，200 ms | 0 次，405 ms | 1 次，185 ms | 1 → 2 → 3 |
| C 单文件接收 Python 副本 | 0 次，5001 ms | 0 次，5001 ms | 0 次，5001 ms | 1 → 1 → 1 |
| D 资源配主线 Python | 1 次，48 ms | 0 次，409 ms | 1 次，59 ms | 1 → 2 → 3 |
| D 单文件自建 | 1 次，239 ms | 0 次，405 ms | 1 次，190 ms | 1 → 2 → 3 |
| D 单文件接收 Python 副本 | 0 次，5001 ms | 0 次，5000 ms | 0 次，5001 ms | 1 → 1 → 1 |

- 全部 12 次工作台订阅均在 6 秒内收到 pong。所有对照在 H020 和重启后的 E00 分别新建一次连接、认证和原生初始化，操作号与代次更新。同进程追加订阅保持健康连接和原代次，没有重复认证。
- [离线移交](../../../integration/restore_triggers_probe.py#L80-L90)采用独立 Python 25 停服状态和全新 Rust 25 目录，核对授权无差异后显式放行。保存密码与授权各 1 条，旧登录从 1 条清为 0 条。由普通用户重新登录，确认工作区、本人所有者授权、默认策略和既有成功验证时间。再次重启后各组登录仍有效，先静候 400 ms 并确认目标离线且没有新建连接，再单独订阅。
- 导入组的三段观察均到达 5 秒时限，每段取得 112～114 次状态响应，末次仍离线、无错误、无新代次。拨号、认证和合成 App Server `initialize` 均无增量。计时包含取消与调度开销。连接尝试行数按导入或自建完毕、第二次停服、最后一次停服顺序核对。三个阶段属于同一场景，不能当作三次独立重跑。

[H020](https://github.com/wanguo99/codex-rc/blob/c8e2930646b3843bef6442ae21f1761d38f58888/rust/src/auth.rs#L616-L630) 与 [E00](https://github.com/wanguo99/codex-rc/blob/c8e2930646b3843bef6442ae21f1761d38f58888/rust/src/events.rs#L385-L400) 都使用[恢复候选判断](https://github.com/wanguo99/codex-rc/blob/c8e2930646b3843bef6442ae21f1761d38f58888/rust/src/connections.rs#L1433-L1476)。[匹配保存版本所需的持久化证明](https://github.com/wanguo99/codex-rc/blob/c8e2930646b3843bef6442ae21f1761d38f58888/rust/src/targets.rs#L316-L357)仍在。Rust 自建组的 `target_recovery` 始终 1 条，Python 及导入组始终 0 条。当前证据支持保留 [F07-020](../../product-inventory/features/F07.md#f07-020) 和 [F07-021](../../product-inventory/features/F07.md#f07-021) 的导入后触发差距。W06-174、177、178 仅按所述服务子条件引用。未覆盖改密、权限或凭据变化、手动断开和浏览器实际刷新。

## 重放

[专用入口](../../../integration/restore_triggers_lab.py#L121-L160)为两个后端分别固定提交和批次。两批 13 份调用脚本逐一相同，组合摘要 `7cec469e34f4…`。006 另核对后端的 `backend-baseline-refresh.json` 摘要 `2f8ce5f2d51e…`。参考服务使用对应单文件的 Web 资源和主线 Python 模块。本批没有构建或运行 A、B 单文件。原有服务套件及其校验入口保持原状。

按[隔离环境说明](../../../integration/README.md)使用普通用户、Linux、Bubblewrap 和私有 Python 3.13 虚拟环境。传入 006 已验证矩阵，输出到仓库和矩阵外的新私有目录。

```bash
umask 077
python -EsB integration/restore_triggers_lab.py 006 "$matrix" "$space/triggers-006"
python3 -EsB -m unittest discover -s integration -p test_restore_triggers.py
```

本批命令退出码 1，`report.json` 中保留两条产品失败。所有 6 条均有完整观察结果。原始输出只留在私有目录，程序与回执摘要由[自检](../../../integration/test_restore_triggers.py)逐一复核。
