# 019 增量候选

[追加决定](../../issues/019-decisions.md) · [四组服务状态补验](decision-services.md) · [待答内容清退与手动重读](decision-069.md) · [上传停队与重选](decision-070.md)。以下原记录保留冻结时判据。

主线 100b6b2e（产品 6eb027aa）、前端 9e2d8e9e、Rust b00e167a、联调 9a846d1a。查看[完整锁定提交](../../../integration/batches/019.json)、[版本和树摘要](versions.json)、[封存摘要](freeze.json)、[运行号与构建回执](matrix.json)。本批号 ff23fea8d6d2488abcb3e72a2455af0f。没有替换 [018](../018/README.md) 的任何输入。

在独立目录按原生 Devtool 顺序离线执行四次 test-integration，每次 3 个工作线程。四组成功后统一执行 `batch.py verify` 和 `evidence.py`。A/C 各 221 个页面文件，B/D 各 286 个，误将 A 资源用于 B 或 D 均拒绝。A/B 的程序摘要前缀为 50a7e3694698、ea5e0cb73aa9，C/D 为 5b6be138faf7、136e0167b25e。A/B 同一 Python 树，C/D 同一 Rust 树。

与 018 比较，1,442 项 F 定义、7,152 项生效 W 的定义及归属未变。H079 有导入缺证明说明变更，原版、Python、新版矮窗口及 Rust 并发身份观察均需定向验证。主线单向同步，其他两个产品分支均仅通过固定来源装配。本批只作增量核验，不能与 018 拼接为正式全量验收。

## 增量证据

- [成品服务和协议](service.md)与 [H091 页面处置](pending.md)区分设备撤权、临时不可读、真实缺失及迟到身份。另见[主线交互与分页](web.md)及[额外续读定位](scroll.md)。
- [换题和发送](supplement.md)、[刷新与长按排序](refresh.md)、[附件、模型与跟随](view.md)、[矮窗口与长回复](layout.md)保留旧输入、停止条件和当前样本。
- [分批覆盖](../../comparison/018/README.md)与[逐项复验](../../issues/recheck.tsv)按实际批号读取。[020](../020/README.md)另查悬钮边缘命中与分页测试交接。

[INT-086 服务重送与停机对照](decision-086.md)补充浏览器重复送达的调查，保留首次状态差异与退出异常。
