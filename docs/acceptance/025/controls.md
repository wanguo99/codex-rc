# 025 C/D · INT-073 触摸连接表单与 INT-077 目录续页

2027-01-01。使用 [025 成品](matrix.json)中 C 的原版 Web 和 D 的新版 Web，分别启动两份实际 Rust 单文件。[独立入口](../../../integration/controls_025.py)核对与 [024 A/B](../024/pages.md) 相同的六份表单、分页及观察脚本摘要。通过[隔离启动器](../../../integration/controls_025_probe.py)使用对应夹具原有的 `--rust-binary`。全程 Chromium 模拟触摸，私有回环、临时登录、合成 SSH 和模拟 App Server。HTTPS 原字节与压缩资源摘要均已核对。

## INT-073

按 [observe 输入](../../../integration/ssh_touch_review.mjs)，保留 10 秒原时限。先桌面 1360×840 后触摸 390×844。两组各 22/22，三个目标的输入密码、临时私钥和保存密码连接均完成，账号作用域及后置认证、主机、代次和凭据版本核验通过。

|组|首个触摸关闭按钮按下 / 点击|tap / 等待撤下（毫秒）|观察窗内新增受跟踪请求|标准输出 SHA-256|
|---|---|---|---:|---|
|C|1 / 1|60 / 4|0|`eb4181f1a0eb008e65ef5403b23b961e8c81d2e69b42cff389642e2071fa1885`|
|D|1 / 1|71 / 6|0|`1bbab28c1fa494e8962dfb8ddb01e6d6caae04485bfca98719bb5b385225ede0`|

两组均见 H056、H079 返回 200，H055 一次 202 后 H045 返回 200。关闭前按钮可命中，关闭后角色和实体按钮均撤下。本次未重现 [018 首败](../023/ssh-touch.md)，不能还原当时焦点和实际落点。

## INT-077

沿用 [019 point](../../../integration/supplement_019_scroll.py) 和 024 的 390×844、16 行、可见性控制、真实触摸事件及 12 秒期限。第一次续页的真实回复在超时后交付，不接纳迟到行。超时提示可见，手动重试收到 503 替换原提示，再直接点按按钮可见区域，成功后仅新增一行、提示撤下。除登录外无写入。

|场次|超时毫秒|超时前后 px|末次直触到三帧后 px|续页数 / 原生页深|服务退出 / 严格回读|标准输出 SHA-256|
|---|---:|---|---|---|---|---|
|C 首次|11994|601 → 601|638 → 638|3 / 2、2、2|0 / 1|`2d80c1e693be96ee9c63acfbcc15dcaee14bf22090eb9e1dd580000f6ced1a81`|
|C 唯一复验|11993|601 → 601|638 → 677|3 / 2、2、2|0 / 0|`cf7543bd5ce59075bd20e219b0e686bcc2ae6417ed6928a270a3d7336a2920f3`|
|D 首次|12006|601 → 601|638 → 677|3 / 2、2、2|0 / 0|`c3d6ca1558a40ec2a6bdb5a6b858cfc685db94b4b71d2b513c06b2f707c9bba2`|

**C 首次未命中后续滚动条件。** 末次直触后三帧内列表仍距底部 39 像素，[严格回读](../../../integration/controls_025_results.py)报 `No post-click scroll`。仅在新目录按相同条件复验该输入一次，未增加等待或手势。C 复验与 D 首次均观察到无新输入的后续滚动，三次续读始终使用同一游标，未触发第 3、4 页。保留 [019 额外请求](../019/scroll.md)，未覆盖前台目录替换、其他内核、头像主动上滑或真实设备。

## 复核

两组各在私有副本中把关闭点击次数改为 2、追加第 4 次原生续读，四项反例均被拒绝。以下 `M` 为本批矩阵，`PY` 为配套解释器，`ORIGINAL`、`NEW` 为与各自锁文件相同且已安装依赖的 Web 目录。首次环境检查对 D 使用相对矩阵路径被拒，改用绝对路径后重读原件。后续入口统一解析绝对路径并提供与本次单独选择续页相同的 `--history-only`。重读命令不会启动服务。

```sh
umask 077
T=$(mktemp -d "$PWD/.local/controls025.XXXXXXXX")
export TMPDIR="$T"
"$PY" -EsB integration/controls_025.py "$M" "$T/C1" C --modules "$ORIGINAL"
"$PY" -EsB integration/controls_025.py "$M" "$T/D1" D --modules "$NEW"
"$PY" -EsB integration/controls_025_results.py "$M" "$T/C1" C --case forms
"$PY" -EsB integration/controls_025_results.py "$M" "$T/C1" C --case history
"$PY" -EsB integration/controls_025_results.py "$M" "$T/D1" D
"$PY" -EsB integration/controls_025.py "$M" "$T/C2" C --modules "$ORIGINAL" --history-only
"$PY" -EsB integration/controls_025_results.py "$M" "$T/C2" C --case history
```
