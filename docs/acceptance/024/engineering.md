# 024 · 工程检查与发行条件

2027-01-01。按[构建指南](../../build-framework.md)分开核对验收成品、工程任务与干净单源预检。没有创建正式发行或执行服务更新。

## 来源和方法

- [验收成品](matrix.json)只包含 `607cbdfa3bd34190974181cecfcc5796` 的两次独立 `test-integration`。互换资源证明的反例均被拒绝。单文件中内嵌的是各自完整页面。
- 工程副本 `ce3e7867c84e4c1289bbb40eefdff67d` 另行从[同一组提交](../../../integration/batches/024.json)装配，分别使用 `config-origin-backend-origin-frontend`、`config-origin-backend-rust-frontend`。在校验 Devtool 摘要后，执行离线 `test`、`all` 和 `check-package`。另以 `OFFLINE=1 RC_ONLINE_AUDIT=1` 单独运行 `test`。各次保留独立运行号和退出，不以重跑结果覆盖首次失败。
- 工程副本两组 `all` 完成。纯离线两组 `test` 都在前端要求在线审计处退出 2。两组混装 `check-package` 都在要求已提交的干净工作树处退出 1。A 第一次允许联网的 `test` 在 npm quick 返回 HTTP 400，退出 1。[锁与安装树摘要](trees.json)只证明本地输入，不能定位远端拒绝。未忽略审计或更改锁文件。
- 在额外的完整 Git 副本中按原提交分离检出。确认 HEAD、干净状态和 `devtool.sha256`，以共同祖先 `91a7096a5f8d24a3277621ad53b84c1f2bfaa533` 作为 `PORTABLE_BASELINE`，执行 `OFFLINE=1 ./devtool build check-package -b "$PROFILE" --jobs 3`。[A 单源 2ab97024](preflight/A.json)与 [B 单源 90e3a952](preflight/B.json)均返回 verified。两者 backend 树与本批一致。B 独立包含对应的构建配置和测试脚本。IT441.01.R 已完成单源预检。这个任务不生成发行包，也不验证正式打包或签发。

## IT440.05.R 与许可正文

[发行清单](../../release-checklist.md)要求核实 http_ece 1.2.1 的来源。两份装配缓存中的源码包与 wheel 均无包内许可正文。以只读 HTTPS 取得既定[上游模块](https://github.com/martinthomson/encrypted-content-encoding/blob/676b0096206abc8b7689ea714c920a3c9a1d32dc/python/http_ece/__init__.py)和[许可文本](https://github.com/martinthomson/encrypted-content-encoding/blob/676b0096206abc8b7689ea714c920a3c9a1d32dc/LICENSE)，仅比对字节。许可第一次读取 TLS 中断，同址再读成功。未执行或提交上游代码。

|对象|SHA-256|
|---|---|
|本地源码分发包|`8c6ab23116bbf6affda894acfd5f2ca0fb8facbcbb72121c11c75c33e7ce8cff`|
|本地 wheel|`8b955106de955c2b02429c11e8da720a9627b6bdc4ee5f752edbbddb91be3d21`|
|固定上游、上述两包和两份工程测试环境的模块，13,073 字节|`2ddd0f18e1b0c287fe6bea53be7fbab1d950fe15b7184bb80ffabd98c40433f9`|
|固定上游许可，1,082 字节|`717363ac0c7f0883042868db171cfed1f4b423119249eac9bce5131291017ea8`|
|[仓库副本](../../../packaging/notices/http_ece-1.2.1.LICENSE)，1,081 字节|`7d71f48c474da1de82fbdaac7fea5a1eaa41e4ac998dd44fd2897812812138d9`|

仓库副本追加一个 LF 后与上游逐字节相同。保留 [018 的实际交付差距](../018/package.md)。本轮没有正式归档和人工声明复核，正文进入完整发行归档的验收仍待完成。

## 允许联网的工程运行

A 对同一输入另起一次运行，`20270101T044239Z-35a17335a06541188587c75316df990b` 的 `test` 退出 0。框架、契约、单文件联调、前端及后端五项均 verified。前端 7 组 TAP 共 735 通过、0 跳过，包含工作台 478 项。Python 检查 1,055 项，其中 10 跳过。首次 npm 400 仍在前述独立运行中记录。

A 末次及 B 的 npm 审计均显示 0 项。两次 Python 审计均明确保留 Pillow 13.0.0 的 CVE-2026-137940 警告。仓库构建流程记录 Linux 排除 ImageMath，临时例外到 2027-01-15 UTC。工程成功不能推定告警解决，发布前仍需绑定当前锁和实际产物重新复核。

B 的 `20270101T043411Z-ef303a87a2e747f5b9dc27e52d336577` 完整 `test` 退出 0，五项均 verified。前端 21 组 TAP 共 2,283 项通过、0 跳过，其中 FE13 为 492 项，工作台为 713 项。Python 检查 1,055 项，其中 10 跳过。A 首次联网与 B 顺序执行的外层命令因当时 A 的拒绝退出 1。A 的同源独立重跑单列，没有改判该命令。

[工程副本 9 次运行](engineering.json)分别保留每个阶段的原件摘要、状态及适用的退出码。两次最终 `test` 的二进制摘要分别与本批 A/B 相同。各自完整工程日志 SHA-256 为 A `dfa80f2d261d24bef8036809d5a5b4875654ef93e2b4af1076e96a69651c3a6d`，B `fbdbac75fba74d2ec813c816ee4fee472f2f7005dd6e3c0c77e28182cea91cb3`。TAP 按各组终态计数，另核对具名通过行数与之相同。工程入口通过不抵消配对验收中的失败，也不包含真实设备和长稳。
