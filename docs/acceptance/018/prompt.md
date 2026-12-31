# 018 INT-006 · 仅管理与保存中的后续编辑

**A、B 各 12/12。** 使用 [018 固定页面](matrix.json)分别在 Chromium、WebKit、Firefox 跑四个新增输入。两版进入「管理常用提示词」后均没有聊天输入框，已有条目不能直接发送。保留原来的编辑值、焦点、列表、成功提示、请求次数和无额外业务写入断言。

[逐次记录](prompt.jsonl)第 1～2 行是此前 Chromium 日志索引，第 3～8 行才是新增输入。A 为原版，B 为新版。仅加载成品页面，使用各自工作台的合成账号和受控 HTTP 回执，未运行 Python、Rust 或原生会话。不能折算为 C、D 服务验收，也未覆盖物理输入法和真机触摸。

| 输入 | 保存期间的操作 | 收到旧回执后核验 | 实测 PUT 修订 |
| --- | --- | --- | --- |
| edited | 改为下一条 | 保留文本与焦点，主动提交后才更新列表 | 0、1 |
| composition | 触发合成开始、修改值并发送合成中的输入事件 | 不打断输入，不允许半成品提交。合成结束后再主动保存 | 0、1 |
| cancel | 取消添加，关闭整个管理窗，再打开，把焦点放回已有条目 | 编辑器保持收起，旧回执不抢焦点，不提示本次新增成功 | 0 |
| retyped | 输入另一条后改回首条原值 | 保留编辑器、原值与焦点，无旧成功提示，不自动再提交 | 0 |

`tap.verified` 依次为输入名、H043 提交修订和消息 POST 数。全部 24 项均未派发消息，命令、生命周期和交互写入均为空。操作过程中接收上线事件，原始脚本对请求日志的精确断言也会拒绝多余的 H042 回读。

## 对应旧证据

[原问题及关闭条件](../../issues/INT-006.md)对应 F21-034、035、040 和 W15-131、158、165。本次用 [018 UI 流水](ui.json)的原始执行目录、脚本和日志摘要复核了两个历史输入。第 1 行索引 A 的 `workspace/prompt-library.mjs` 第 5～13 题，含仅管理、改回、合成开始、取消重开、未再编辑、相同及不同列表回读。第 2 行索引 B 的 `fe13/prompt-save.test.mjs` 第 1～7 题，含合成结束和错误回执。它们计入此前的 [UI 专项](browser.md)，不再累计通过项。双端直存与冲突的 24 条 `prompts-current` 保留原结果，本轮未重复运行。

[补验入口](../../../integration/supplement_018_prompt.py)在私有副本中复用固定前端 `964504b3` 的提示词保存测试，补核管理入口、取消后的关闭和重开、无聊天输入及消息请求。原有检查均保留，新增脚本摘要与原文件摘要分列。除四个明确选择的输入外，没有将其他题纳入本次新运行。导出前用[复核器](../../../integration/supplement_018_prompt_results.py)对照原日志、组别、页面摘要、测试次序、退出码和各修订。此项补强 018 页面证据，017 关闭依据和各批次首败不变。

## 复验

使用锁定 Python 环境和已核验矩阵，UI_ROOT 指向原 `ui-shared` 和 `ui-focus` 的父目录。导出时需要原始日志，离线单元检查只需仓库文件。

```sh
D=$(mktemp -d "$PWD/.local/prompt018.XXXXXXXX")
"$PY" -EsB integration/supplement_018_prompt.py "$MATRIX18" "$D/check"
"$PY" -EsB integration/supplement_018_prompt_results.py "$MATRIX18" "$UI_ROOT" "$D/check" "$D/prompt.jsonl"
"$PY" -EsB -m unittest discover -s integration -p 'test_supplement_018_prompt*.py'
```
