# 025 · Rust BASE-12 独立复核

2027-01-01。承接 [024 A/B](../024/README.md) 后单独固定 C（原版 Web）与 D（新版 Web），两者均使用同一 Rust 树。在私有网络空间、临时状态库及合成目标上运行，未部署。两批的运行号、审核、问题复验和实际覆盖单独计算。

## 固定来源

[四来源](../../../integration/batches/025.json) · [装配](versions.json) · [冻结摘要](freeze.json) · [成品](matrix.json)

- [BASE-12 交接](https://github.com/wanguo99/codex-rc/blob/f3d9e0a78954985fc8a460bee39cf844a6bfed08/docs/progress/backend-023-final.md)为 `f3d9e0a78954985fc8a460bee39cf844a6bfed08`，与产品 `4130e02a88deb0b7bf2158957c85706646ec09d6` 的 rust 树同为 `3981b5d58a4a3da684f2883ca7e16de198ec5465`。交接较最后脚本 `6d3eff3dcb2590884cf36631bbeb3bfe8296fa1e` 只改文档。024 所用 `02af3be0` 夹具之后改了已读顺序、故障切回和移交合法待答样本。测试用例按本批固定提交核查。
- 主线为 `2ab9702431b708f46ea636a9225fc4d8af698f6a`，新版交接为 `90e3a952567c0bccb6085f6fe9eb43f6c52cc92f`，对应产品分别为 `53cfda7dd5369fd3bb5b3d6826224322796b6f40` 和 `952f45a8bbd427c349880fcb5db3833b169d740c`。两个 Web 源树与 024 对应组相同，未用 A/B 的通过项代替 C/D。
- 构建框架来自联调 `6f0a2d2c1c17f592a333a1426f3069936fd17e56`，四来源清单 SHA-256 为 `2a901bc049e7b0d2366b235ed8b774507759f01904e95e278e6385631f23723c`。构建号 `1910942b042c4e80bdb51bd77d85bfe7`。禁止借用其他运行或在此装配中追加工程任务。

## 核验命令

依照[联调说明](../../../integration/README.md)准备私有目录和离线依赖，使用两个不同的 `config-rust-backend-*-frontend` 配置各运行一次 `test-integration`。以下 M 指矩阵，T 为新的私有输出根，PY 是独立校验环境的解释器。

```sh
P=integration/batches/025.json
"$PY" -EsB integration/evidence.py "$P" "$M" C D
"$PY" -EsB integration/increment.py "$P" "$M" "$T/verified" CD
"$PY" -EsB integration/receipts_024.py "$P" "$M" "$T/receipts" CD
"$PY" -EsB integration/receipts_024.py "$P" "$M" "$T/receipts" CD --read
```

## 成品与服务边界

|组|运行号|单文件 SHA-256|HTTPS 响应|
|---|---|---|---:|
|C|`20270101T045505Z-7947e693c43f4a40a94deaae515d1cdc`|`ac69dbd660568e41c258ba01115b52af28cde3418a9b4d28e545760c769b8f53`|221|
|D|`20270101T050006Z-f0cbc0db98d74d97bdc8a2b937ad0f70`|`eff208060fa39f27d98f0b988f03404f68dc784ea17124211b78c73a2bb668d1`|286|

两次离线 `test-integration` 都以 0 退出。各自验证身份核验前拒绝错误主机指纹、两路 WSS、活跃会话、实时增量和审批完成同步。两份 Web 独立构建，资源摘要分别与 024 A、B 一致，四份单文件摘要互异。互换目录反例首次传入相对路径，在资源根校验处被拒。改用实际绝对路径，在两份独立副本中交换成品资源和清单，两个方向都在摘要比较处被拒绝。成品目录未写入。

[回执交叉核验](receipts.json)在原输出、脚本、来源、运行号和文件摘要重读后 6/6。每组各三项，不能计为全量接口覆盖。

- INT-071 的 H029 在登录、未登录和 API Key 三类身份下制造新旧读取交错。无法确认身份时隐藏旧计数，另一目标仍正常。
- INT-089、090 的 H053 和 H054 逐个复核设备、成员及批次损坏。7 种异常均返回 404，未返回成员或重新派发，合法对照另验。
- INT-089 独立状态副本重启后，confirmed、非法 awaiting_confirmation 和 unknown 保持原值，按序返回 200、404、200。仅覆盖所列组合，更多缺成员、并发和真实断电场景未验。

[单源 C 预检](preflight/C.json)对干净检出的 `f3d9e0a7` 及其原有 `config-rust-backend-origin-frontend` 执行，状态 verified，IT487.03.R 已复验。此检出没有新版 Web 或 D 的完整配置，不能作为 D 的单源预检。独立工程装配的两份 `check-package` 均因多来源工作树退出 1。没有生成、签发正式安装包或操作维护部署。

## 按专项复核

- [浏览器双端与交互](browser.md) · [F/W 证据对照](../../comparison/025/README.md) · [已读时序](seen.md) · [历史读取取消](history.md)
- [触摸表单与续页](controls.md) · [上传断流与实际落盘](transport.md) · [更新恢复的时钟对照](poll.md)
- [启动、旧库、目录、账号和在途拒绝](services.md) · [独立工程检查](engineering.md) · [责任清单](../../issues/025-review.md)

各项按本批原始输入判断。套件间有重叠，触摸为模拟。正式签发、完整发布回退、真实设备及长稳均未验。

## Rust 收录意见

**暂缓正式收录或替换 Python 服务。** 可继续使用本批 C、D 的固定成品作隔离复验。两组各 24 套服务检查及回执重读通过，覆盖导入、恢复、分页、授权与 H064/H091/H101 拒绝。登录失效优先返回 401，单纯代次变化的 Python 503 与 Rust 409 均不返回额度，当前判据接受此项差异。

- 工程方面，独立可信审计未就绪。C 的实例锁首败在同参数复跑未复现。D 没有包含对应 Web 的干净单一来源。还需对交付包、组件许可、前序程序及整套私有状态恢复进行独立审核。
- 功能方面，INT-086 两段 TLS 重复到达仍然开放。C 的额外提示词读取和 D 的停服重查需分别交主线、新版前端及联调，不能单凭其出现在 Rust 组合判定服务缺陷。H108 切换预取本轮无额外页，旧异常尚无直接归因。
- 本批没有用正式签发包演练旧版到新版再切回的整套操作。不能拿合成库导入成功、已读时序或 A/B 之间的切回作替代。真实 Linux、Windows SSH，手机和暂停的长稳均未补签。
