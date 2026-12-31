# 019 增量候选

主线 100b6b2e（产品 6eb027aa）、前端 9e2d8e9e、Rust b00e167a、联调 9a846d1a。查看[完整锁定提交](../../../integration/batches/019.json)、[版本和树摘要](versions.json)、[封存摘要](freeze.json)、[运行号与构建回执](matrix.json)。本批号 ff23fea8d6d2488abcb3e72a2455af0f。没有替换 [018](../018/README.md) 的任何输入。

在独立目录按原生 Devtool 顺序离线执行四次 test-integration，每次 3 个工作线程。四组成功后统一执行 `batch.py verify` 和 `evidence.py`。A/C 各 221 个页面文件，B/D 各 286 个，误将 A 资源用于 B 或 D 均拒绝。A/B 的程序摘要前缀为 50a7e3694698、ea5e0cb73aa9，C/D 为 5b6be138faf7、136e0167b25e。A/B 同一 Python 树，C/D 同一 Rust 树。

与 018 比较，1,442 项 F 定义、7,152 项生效 W 的定义及归属未变。H079 有导入缺证明说明变更，原版、Python、新版矮窗口及 Rust 并发身份观察均需定向验证。主线单向同步，其他两个产品分支均仅通过固定来源装配。本批只作增量核验，不能与 018 拼接为正式全量验收。
