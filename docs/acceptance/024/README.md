# 024 · 两版 Web 与同一 Python 服务

2027-01-01。继承 [023 交接](../../issues/023-handoff.md)。本批只验 A/B。保留 [019](../../issues/019-decisions.md) 与 [023](../../issues/023-decisions.md) 的判据、首次失败、额外观察和未执行范围。真实设备、外部署名材料及暂停的长稳不计入通过。

## 固定输入

[四来源](../../../integration/batches/024.json) · [树及工具](versions.json) · [冻结摘要](freeze.json) · [A/B 运行号和成品](matrix.json)

|来源|选取依据|
|---|---|
|主线 `2ab9702431b708f46ea636a9225fc4d8af698f6a`|与产品 `53cfda7dd5369fd3bb5b3d6826224322796b6f40` 的 backend、frontend/src 相同。A 额外包含 2063b727 的测试。两包 Python 树同为 `995db587c0f44a1c87b8b8eaa34eb324f61801f4`。|
|新版 `90e3a952567c0bccb6085f6fe9eb43f6c52cc92f`|交接来源。产品 `952f45a8bbd427c349880fcb5db3833b169d740c`、测试 `7c4a4cc2920620dfca1c40301699d59e27944de5` 与交接的 rust-frontend 树同为 `6aa06abad1a765f0e6ff3e2724e45059fff5a521`。|
|联调 `7a46710d6c48019301c29b3fdaea11d7f3b78661`|从 13c9bd2d 单向合入主线，保留两方索引。批次清单 SHA-256 为 `d63eec4600697ddbd452815a096af46e4384bf15d022c1137f3ec7d4d71cc977`。|
|后端 `02af3be0b6539fb27aace87ca7b5974a66a9702d`|用于提取对照夹具。没有在此批构建 Rust。后续已读控制脚本独立注明版本。|

首次目录 `e3dafbb7836b470292a2fb3dcfd3706f` 未带离线 npm 缓存，A 安装 yargs-parser 退出 ENOTCACHED。保留现场，按构建指南复制下载缓存到全新目录。此处成品固定在 `607cbdfa3bd34190974181cecfcc5796`，A/B 各一次 test-integration，两个 Web 均未命中构建缓存。两包验证 Linux x64 首启、HTTPS、WSS、改密重启、双端待答重放和 Windows 代理替身。分别核对 221、286 次资源应答。把 A 资源配给 B 清单的负例按预期拒绝。合成环境没有访问真实账号。

## 复验边界

- [INT-069、070、100 成品接口](services.md)与[两套页面、触摸 SSH、续页、矮窗和长答复](pages.md)分别观察服务和用户操作。[INT-086 两段 TLS](transport.md)独立统计到达、落盘和提示。
- [INT-060 和 INT-104](quota-policy.md)保留原 10 秒时限、首次派发口径与同修订拒绝。[INT-049 已读](seen.md)保留两套驱动的顺序和原五秒判据。
- [H029、H053、H054 成品记录](receipts.json)覆盖 INT-071、089、090。每包分别在登录、未登录、API Key 模式下制造两目标重叠读取。新核验未知时新旧统计均隐藏，正常目标继续返回。每包 7 类损坏先读再重提均 404，不展示成员、不追加派发，修复夹具后读回原值。独立备份中的 confirmed、非法 awaiting_confirmation、unknown 重启后保持原值，分别返回 200、404、200。每次两次归档、一次取消归档，无额外答复或启动。首次解码沿用 D 的四行格式，误拒 Python 启动两行。保留两条 tool-error，按原运行号、夹具、程序和日志摘要重读，严格匹配启动头和三个状态。六个输入均符合。另在 2ab97024 源码运行诊断、批次、交互、上传失败和目录查询五模块，共 83 项通过。
- [INT-072](assets.json)用两包各 12 次夹具加载、4 次直达与 2 组受控故障。Chromium 158.0.8127.18，桌面和触摸模拟，普通 32 次无自然静态中断，故障对照不计为普通通过。首次准备被私有目录权限检查拒绝，改为 0700 后执行。没有补签旧 CSS 首败。
- [A→B→A](switch.jsonl)使用相同 Python 源码、合成临时库、Chromium 配置和本批两套静态资源，三个阶段重新创建应用。检查每个文件及压缩副本，入口先变后还原，用户和设备不变，设置修订 0→1→2，累计写入 2→3→3，外源与页面错误均为零。该路径只验证同库切回 Web，独立签发包与恢复升级前全库另验。

## 复核入口

按[批次说明](../../../integration/README.md)使用私有虚拟环境、0700 临时目录和固定来源装配。下列 M 指成品矩阵，D 指矩阵外本次新建的私有目录。原结果重读使用保留的私有目录。其他组别不得借用本批回执。

```sh
P=integration/batches/024.json
"$PY" -EsB integration/evidence.py "$P" "$M" A B
"$PY" -EsB integration/increment.py "$P" "$M" "$D/pair" AB
"$PY" -EsB integration/receipts_024.py "$P" "$M" "$D/receipts" AB
"$PY" -EsB integration/receipts_024.py "$P" "$M" "$D/receipts" AB --read
"$PY" -EsB integration/assets_024.py "$M" "$D/assets"
"$PY" -EsB integration/web_switch_024.py "$M" "$D/switch"
```

## 历史 P0 复验

[逐输入回执](priority/paired.jsonl)与[驱动摘要](priority/runs.json)按调用分列。两套成品 Web 加 Python 源码。原双端先导各 6/6，覆盖 Chromium、Firefox、WebKit 桌面与触摸模拟。各专项的额外先导不累计。

|编号|024 证据与限制|
|---|---|
|INT-006|提示词直接成功和冲突读回两端都保留编辑与焦点。B 原判 6/6。A 原判 0/6，均在 W15-165.followup1 失败，第二端后续保存未执行。两设备各自首个 PUT 前各有三个 H042，原要求两个。独立 Chromium 拆分观察中，打开管理面板前 A 已两读、B 一读。A 第一端列表顺序、编辑器退出及两个明确 PUT 都成立，额外读取仍令原断言失败。未证实丢字或重复写入。请主线检查登录后与面板打开前的读取触发，联调保留原计数。|
|INT-048|Chromium 桌面和触摸，目录先后到达两种情形各组 4/4，检查重入、旧稿清退、新稿保留和原生意图。其他引擎未在本次专项重跑。|
|INT-054、055|[上传顺序与目录变化](upload.md)两组各 2/2。只覆盖 Chromium 桌面两项，不代替旧批目录全套。|

首次安装记录器拒绝未审查的登录等待脚本。核对 `held_response.mjs` 只提前接住等待失败并在原读取点重抛，未延长时限。原始调用在加入两份摘要后执行。工具全测发现通用白名单会污染历史范围，随后改为[按已发布矩阵绑定](../../../integration/pair_024.py)，保留原执行的工具摘要。绑定入口首次缺关键字参数，在进入业务前退出，修复后另作先导核验。补充观察只拆开断言，不能顶替原用例。

```sh
"$PY" -EsB integration/pair_024.py "$P" "$M" "$D/clients2" --groups A B --cases clients prompts-current --engines chromium firefox webkit --views desktop touch
"$PY" -EsB integration/prompt_024.py "$P" "$M" "$D/promptdebug"
"$PY" -EsB integration/guard_024.py "$P" "$M" "$D/guards" --groups AB
"$PY" -EsB integration/replay_evidence.py "$P" "$M" "$D/priority" "$D/clients2" "$D/promptdebug" "$D/guards"
```

## 追加核验

- [INT-001、034 等待与乱序](waiting.md)核对首次清单晚到、同轮追加和重新生成，区分旧等待脚本失败与实际请求。
- [INT-100 换号与双设备](late.md)区分模拟页面的旧请求迟到与真实 HTTPS 设备失效。
- [完整单文件切回及临时库恢复](binary-switch.md)按 A→B→A 启动并核验同一设置，再单独从升级前私有副本启动 A。与前面的源码换 Web 分开计证。覆盖合成数据与本批两程序，未验证真实用户迁移、正式归档或线上更新。
- [工程和交付条件](engineering.md)保留离线中止、联网拒绝、单源预检与许可复核结果。
- [Chromium 业务配对](business.md)单列两视口的交互、会话、上传和权限挑战，保留重复先导。
