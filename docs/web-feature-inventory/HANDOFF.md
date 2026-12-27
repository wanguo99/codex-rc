# 主线 Web 清单阶段交接

2026-12-27，按用户要求在整体复验期间先移交。只在 `feature/rust-rc-frontend` 维护盘点材料、核销工具和隔离测试。保留现有工作台，不改产品、不推主线、不部署。先读仓库 README、[文档索引](../index.md)和[并行交接](../rust-parallel-handoff.md)。

## 从哪里接续

- 前端分支先在 `9dcef1c2` 合入产品快照 `462e8e2207b156f41b6f9bef44c13a683e8217d3`，后在 `28bfc346` 同步主线 `6b5d862248131275082fecf044dde9658d6fee20`。最后一笔仅更新部署交接。所有新版运行记录绑定实际运行的产品快照。请先完成这一轮，再单独处理后续主线。
- [pending.jsonl](pending.jsonl) 是本轮完整输入，每行一个入口。共 24 域、7,118 条。对照 `3d136291` 的旧清单，原 6,046 个编号未丢失，新增 1,072 个编号，修订 520 条，另有 2,875 条调整定位和引用。新增编号含既有行为拆分及合成条件。验证边界另见 [boundaries.txt](tools/boundaries.txt)。
- 上一轮已验收的 `entries.jsonl`、分域页、源码核销表和运行证据仍保留在原处，均对应 `427337c0`。本轮通过后用下文命令一次生成新版。不要把两轮证据拼在一起，也不要直接用旧表运行新版 `capture`。
- [24 次提交说明](tools/changes.txt)含手机命令键盘、会话菜单、跨设备排序、已读协调、目标重拟及计划浮窗收起。共 114 个 HTTP 操作、两条 WSS 通道。H114 为新增的 `PATCH /api/v2/session-order`。W19-701 至 W19-768 分别核对点按落点、焦点、待办优先级和关窗时的在途操作，W19-769 至 W19-771 核对普通目标编辑。
- [静态复查脚本](tools/checkpoint.py)已在独立副本实际重放。332 个前端文件，831 条模板绑定，1,280 个职责段，20,542 段移除，剩余 0 个文件。对照 73 个前端与 26 个后端文件，共 725 段差异。静态归属不代表运行断言已全部通过。

## 本次验证进度

- 已通过类型检查、构建、体积预算、主线格式检查、领域 57、会话列表 68、身份协调器 8、Chromium 工作台分域 376、完整浏览器旅程、操作 58、无障碍、身份启动、大历史和性能专项。WebKit 与 Firefox 专项各通过 47 项、各跳过 1 项 Chromium CDP 触摸测试，另有横屏专项通过。
- Python 主线夹具 754、页面补测 4、通知和排序等补测 21、双页联调 6、共享登录、独立终端回显均通过。另行运行构建诊断 8 项通过。所有涉及写入和 SSH 的检查均使用隔离对象。
- 旧快照 `d2af81d9` 一次通知面板补测误把首读算进按钮请求，已修正等待条件。当前快照首次补测在 `proof-late-sync.test.mjs` 因行号变化遗漏卸载清理而失败，两份失效的补测均已中止。现用 Vue 与 TypeScript 按声明抽取，已逐字核对四段回调和监听器，相关 13/13 通过。第一次带标记的 `marked` 目录不可使用。
- 修正后 `paths` 128/128 通过。先前 `review` 115 项通过，随后增补目标编辑 3 项、阅读边界 12 项，均已分别验证。新版 `review` 按 **130** 项验收，`extra` 按 **1,197** 项验收。移交时普通副本 extra、review 及独立控件观察仍在执行。请核对下列日志和最终采集退出码，若会话切换导致进程停止，按下文处理。手机为模拟视口与触点，未验真机、真实账号、生产服务或长稳。

## 复用同一工作树

下列命令在仓库根目录执行。目录位于 Git 忽略的本地空间，未提交运行数据。命令行会话编号跨会话可能失效，请按日志核对。采集前不要改动已签名的补测、夹具或运行脚本。

```bash
d=docs/web-feature-inventory
tool="$d/tools/inventory.py"
r=.local/web-refresh.kjFczJLy
lab="$r/latest"
probe=.local/web-inventory.hzxx61rh
git status --short --branch
git diff --exit-code 6b5d8622 HEAD -- frontend backend tests docs/api-v2.json docs/events-v2.json
for run in hbase hpython hspor hp2 hr3 he2 k2base ke2; do
  echo "$run"
  grep -E '^(Running|PASS |FAIL )' "$r/forward/run-$run.log" | tail -6
done
for file in "$lab"/logs/{extra,review,auth,history}.log "$probe"/logs/{workspace,browser,operations,extra}.log; do
  if test -f "$file"; then echo "$file"; tail -3 "$file"; fi
done
python3 -B "$d/tools/checkpoint.py" "$lab" --replay
```

`hbase` 最后两项是 auth、history。各组的中途汇总会把并行未完成的组显示为 MISSING，最终以各自退出结果和重新采集为准。若原进程仍在执行，等它结束。若普通副本有中断或失败，查清原因后只重跑受影响的组，例如 `python3 -B "$tool" test "$lab" extra`。补测公共输入变化还要重跑 paths、review。带标记的副本必须一次完成四组，失败或中断则新建 probe，不能拼接或覆盖旧观察。全新工作树或缺少目录时按需使用以下命令，只重建缺失的那一份。

```bash
lab=$(python3 -B "$tool" snapshot)
python3 -B "$tool" setup "$lab"
python3 -B "$tool" test "$lab"

probe=$(python3 -B "$tool" snapshot)
python3 -B "$tool" setup "$probe"
python3 -B "$tool" observe "$probe"
```

## 结束本轮

两份验证全部通过后再执行。首条命令会更新正式控件证据。若后续采集失败，保留错误和 pending 草稿，修正后继续，不以旧证据替代。

```bash
set -e
python3 -B "$tool" capture-observations "$probe"
python3 -B "$tool" compare-observations "$probe"
python3 -B "$d/tools/checkpoint.py" "$lab" --capture
python3 -B "$tool" check "$lab"
python3 -B "$tool" compare "$lab"
python3 -B "$tool" replay "$lab"
python3 -B "$d/tests/test_inventory.py" "$lab"
node "$d/tools/check-reader.mjs" "$lab" chromium webkit firefox
python3 -B "$d/tools/browse.py"
git diff --check
```

检查 7,118 条记录的验证级别、实际服务端证据、控件事件与例外，核对生成的 changes.md、menu.md、changed-files.jsonl、24 个分域及其链接。全部通过后再移除临时 pending 输入和阶段交接入口，更新文档索引与并行交接，保留核销和复查能力。在前端分支单独提交最终清单，不覆盖其他改动。
