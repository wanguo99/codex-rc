# 021 B · 连接详情和三种验证方式

[固定来源](README.md) · [原始顺序](ssh.json) · [单独观察表单](ssh-observe.json) · [详情丢失报告的诊断](ssh-diagnose.md)

2027-01-01。临时数据库、合成 SSH 和两个 Chromium 模拟视口。B 实际单文件 bdfb074740db，页面 554523384ce1。没有操作真实会话。对照 [018 原输入](../018/restart.md)，保留原始时限、设备、写入和凭据清除断言。

- 第一次 d86ec015 顺序为详情桌面、详情触摸、表单双视口。桌面没有生成浏览器报告，不能计作零错误。触摸通过原 23 项检查，验证一个目标，两次 SSH 认证。表单按密码、临时私钥、保存密码顺序验证三目标，桌面点击和窄屏回车合计 22 个检查点。原轮退出 1。
- 第二次 3a731bc6 单独在触摸关闭处加失败观测。表单仍完成全部 22 个检查点，未产生关闭失败详情，退出 0。两轮均未重现 018 的 INT-073 首败，原始时序证据不足。
- 详情使用 connection_pair.mjs。ssh_forms_pair.mjs 才会复用 bfc4fb4a 改过的 ssh_detail.mjs。诊断中复现了相同的桌面缺报，并证明触摸也可能触发。INT-088 另列，保留第一次触摸通过，未推定原轮缺失的 Node 错误内容。

```sh
D=$(mktemp -d "$PWD/.local/ssh021.XXXXXXXX")
python -EsB integration/ssh_021.py "$M" "$D/ssh"
python -EsB integration/ssh_021.py "$M" "$D/ssh" --read
python -EsB integration/ssh_021.py "$M" "$D/observe" --observe-forms
python -EsB integration/ssh_021.py "$M" "$D/observe" --observe-forms --read
```

M 为 021 绝对路径，使用私有 Python 3.13 虚拟环境。读取器复查运行号、夹具、动作、日志摘要和实际服务资源。任一输入失败或缺报返回 1。
