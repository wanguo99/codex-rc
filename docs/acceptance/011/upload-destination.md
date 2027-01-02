# 011 · 新版工程上传目的地回归

[增量提交](../../../integration/batches/011.json) · [本次 B、D 构建](increment.json) · [独立计数](upload-destination.json) · [010 的四组比较与复验](../010/upload-destination.md)

**INT-055 仍未解决。** 两组在选件时都拿到了旧的 H086。服务随后切换目录，页面还未收到变化就发起 H101。两组都显示成功，均返回一次 201，合成原目录为空，新目录出现了与所选文件同名、同字节的原件。页面已看见变化时，INT-054 对应的单件和待确认场景都拦住了上传。

本次固定页面为 `64dd5213`，摘要前缀 `659b001754cf`。B 使用主线 `315a1e8b` Python 源码，D 使用 `cae2643a` Rust 单文件，程序摘要前缀 `184c5d55635f`。只做两组 Chromium 桌面 1360 × 840 的 12 条同输入回归，使用[直接选择器](../../../integration/upload_destination_pair.mjs)及[补充动作](../../../integration/upload_destination_extra.mjs)。每次新建独立网络和进程环境，限同一个合成用户、同一目标、代次和空闲会话的两个临时目录。

| 观察项 | B · Python | D · Rust |
| --- | --- | --- |
| 双件稳定，W16-160、163、186 | 两次 201，原目录两件正确。页面两次写入前后共观察 3 个旧 H086，首件前多 1 个 | 两次 201，两件正确，严格按旧 H086、H101 各一次交替 |
| 单件，变化已显示，W16-162 | 提示重选，未发 H101 | 同 B |
| 单件，变化未显示，W16-162 | 单个旧 H086 后 H101 201，实物写入新目录 | 同 B |
| 超限待确认，W16-179 | 转存禁用，点击取消，无 H101 | 同 B |
| 核对期间取消，W16-191 | 已取消，未发 H101，1 个旧 H086 | 已取消，未发 H101，2 个旧 H086 |
| 第一件已存原目录，第二件开始前切换，W16-186 | 旧 H086、H101 201、新 H086，保留第一件，第二件未发，提示重选 | 同 B |

所有场景均保留草稿。每场恢复当前会话 1 次，新建会话、启动、追加、中断及答复均为 0。B 的稳定场景保留 `unconfirmed`，准确落点不证明逐件读取次数。额外读取不能直接归因于某个调用者。本次没有执行其他浏览器或视口、首次确认后控制响应迟到、真实移动设备或 A/C。010 的首轮、复验和 011 的独立计数均保留。未据此调整整个 F、W 或模拟脚本的结论。

## 核查

仓库根目录执行第一条即可只读复算。独立复验使用[隔离准备](../../../integration/README.md)中的虚拟环境，`matrix` 必须指向 011，`space` 是仓库外全新私有目录。生成结果时存在业务错落或未证实时返回 1。`--check` 核对已有记录的来源及计数。

```bash
python3 -EsB integration/upload_destination_extra_results.py 011 --check docs/acceptance/011/upload-destination.json
umask 077
python -EsB integration/upload_destination_extra.py 011 "$matrix" "$space/extra011"
python -EsB integration/upload_destination_extra_results.py 011 --matrix "$matrix" --first "$space/extra011"
```
