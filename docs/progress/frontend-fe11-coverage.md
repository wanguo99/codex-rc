# FE11.10 编号、实现和证据的复核口径

## 版本分开

统一清单为 `9b68fa97`，产品为 `6cf115d1`。复核使用四类证据。

1. [实现位置](frontend-fe11-features.jsonl)取第十轮 `a739f687`。1,442 个 F 中 942 个关联生效交互，去重覆盖 7,152 个 W。余下 500 个 F 不关联生效 W，其中 166 个有独立前端入口。合计 1,094 个 F 标明前端位置，1,071 个标明后端位置，两个集合有重叠。所有声明侧都找到了可追踪的源码或候选，148 项另带补充审阅。101 项原定义没有直接检查引用，97 项待补，4 项是专项场景。
2. [独立入口](frontend-fe11-independent.jsonl)核对 166 个 F，含服务 108、协同 43、浏览器 2、工程 13。运行部分取第八轮 `0f7d36ab`。75 个有浏览器观测，另有 9 个带独立专项标题。映射口径中，浏览器侧直接 33、局部 51、无 82，单元侧直接 96、局部 48、无 22。Python A/B 中 206 个相关方法均通过，另各跑 6 个补充服务测试。命中不等于实现已覆盖全部异常分支。
3. W 全量观察以第八轮和当时的四组对照为基准。其后只对发现实际回归的 W14-004、008 与 W18-297 追加第十轮复验。逐行以 commit、inventoryCommit、stage 和证据文件为准。第九、十轮没有重新运行其余全部编号。不能将第八轮整批数字当作第十轮整批结果。
4. FE0 至 FE10 的原记录和历史验证资源保留，按[冻结工具](../../scripts/frontend_acceptance/fe11_snapshot.py)重建旧清单、逐树对 Git、验证进度历史前缀。6 个旧号不再分配独立结论，W19-346 转 772、773、774，521 转 517、785，523 转 522，525 转 524，528 转 527，530 转 529。

[映射检查器](../../scripts/frontend_acceptance/fe11_features.py)追踪原提交的路径与行，区分原行、迁移、已改、歧义和消失。主线原始引用中有 2566 处前端路径不能直接在分支定位，另有 124 处行范围已失效。通过组件职责、替代实现和补充锚点反查。映射文件中的候选、复核位置和历史测试编号均仅用于定位。一个 F 可以有多个 W，也可能完全没有 W，不对下属 W 取多数、最高状态或最低状态来伪造 F 的验收结果。

## 主线七批改动

[前六批逐号表](../../scripts/frontend_acceptance/fe11_delta_index.tsv)包含 14 F、50 W，行内别名由[路径表](../../scripts/frontend_acceptance/fe11_delta_files.tsv)解析。以表的 code、checks、serviceChecks、limit、device 分别表示实现、运行断言、服务检查、局限与设备条件。另核对 W19-020、022，不重复计入变化数。第七批 6 F、12 W 见[手机浮窗与慢偏好](frontend-fe11-mobile.md)，其中 F21-022 的 Python 并发限制另查，不能从相关的 W09-224 直接推定。

- 八号独立补充题三核分别 65/65、63/63、63/63。组合工作台和组件后，前六批的 UI 断言位置及成功返回数分别是 821/2705、788/2626、788/2626。两个数字分别为位置数和调用数。输入法和部分模式快捷键只在 Chromium 有专门断言。Python 19 个方法分别作普通和记录断言两次运行，112 处断言共 165 次成功返回。七号 Firefox 旧首跑曾缺 8 行证据，原失败保留，八号独立采集。
- W18-566 旧展开优先判据在 B/D 各 0/6。用户确认按新版设计执行。首次可用时聚焦同意本次，手动移走、输入和组字不得被抢焦，从详情主动返回空编辑框也应保留焦点。W18-567 的历史移焦脚本固定在 `b0d28770`，用八号前端和双后端分别 6/6，旧记录器没有记录二进制散列，保守记部分。W18-654 的空请求用例 B 为 5/6，D 为 6/6，详见[服务诊断](frontend-fe11-pairs.md)。
- W19-491、495、499、503 的旧 Shift 移动与当前 Shift 调整尺寸冲突。W19-700 的静默复查成功仍保留读取错误与 FE8 的修复方向不同。以上 5 条单列，需由主线维护者核订，分支未修改正式定义。新版优先的交互证据见 [FE11.7](frontend-fe11.md#当前验收以新版设计为准)。

## W 判定

- 浏览器数据须有同版构建、执行日志、完整注册组和成功的结果断言。被取消、跳过、未执行、仅到达驱动、只命中辅助方法或不能区分具体编号的共用检查，都不足以证明该号。多内核按交集判定，不取各轮最好的并集。
- 常规 W 在三个内核都须有可定位的直接断言。存在接口的 W 还需要 B 和 D 分别具备三核同号直接观察，遇到负向证据、同场差距或未观察时降为部分。增量按专项表逐项要求检查点，对明确未达到产品定义的后端能力记录差距。未到达的后续检查不按业务失败计入。全无可归号运行证据时只记静态。补修只登记实际验证的部分。
- 环境和设备作为独立维度。没有真实用户、真实 SSH 目标、真实 Codex 任务或实体手机验收。长稳按用户指令取消。测试设备范围与真机验证分别登记。真实服务程序使用隔离账号、临时证书、临时库和合成原生端。

## 逐号结果与历史差异

2026-12-29。以[进度](frontend.jsonl)每条生效记录的最新更新为准。[证据](frontend-fe11-results.jsonl)首行含输入摘要和统计，后续保存逐号断言、运行摘要、服务引用及差距。R49、R50 既保留第八轮问题，也保留三条第十轮复核。因此 7,155 条更新涉及 7,152 个生效编号。

| 原末条判定 | 本轮通过 | 部分验证 | 仅静态 | 明确差距 | 原合计 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 已验证通过 | 3419 | 1274 | 95 | 4 | 4792 |
| 部分验证 | 598 | 520 | 20 | 0 | 1138 |
| 存在功能差距 | 327 | 883 | 2 | 10 | 1222 |
| 合计 | 4344 | 2677 | 117 | 14 | 7152 |

旧版与本轮的构建、产品定义、判据和证据范围不同。原通过转明确差距的 W19-108、358、517、778 都涉及本次变化。历史差距转部分的 883 条不能当成已修复。没有足够的运行断言时也不能直接推断功能缺失。

- 2,677 条部分验证中，1,995 条已有前端运行断言但缺少一端或两端同号服务观察，662 条三核直接断言不齐或需核对共用检查。其余 20 条涉及负向或同场差距 7、定义分歧 5、补测范围受限 2、偏好跨设备 2、服务内核不齐 1，以及 W18-471、567、654 各 1。117 条仅静态核对，均待补可归号运行断言。
- 14 条明确差距均在 Rust 组合复现。W11-044 常用路径及 W14-049 执行列表重复游标未识别。W24-098、789、790、792 的 H016 新字段被拒。W19-105、108、349、350、356、358、517、778 的新版计划与上报存在契约差距，关联 F18-012、015、060、061、109、113。详见[四组诊断与原题结果](frontend-fe11-pairs.md)。这些是依赖同一能力的编号，不能推断有 14 个独立后端缺陷。
- [前六批原始汇总](frontend-fe11-delta.jsonl)逐行保留 source、原文件散列和 record。对应 50 W 中通过 38、部分 4、差距 8。服务检查含跨行复用，B 观察 402 次，D 观察 300 次和差距 102 次，各另有 1 个需回放的历史入口。第七批 12 W 中通过 7、部分 5。合计 62 W 通过 45、部分 9、差距 8。部分为 W08-073、074，W09-096、097、100、104，W18-567，W19-107，W22-094。
- R01 至 R50 是按修复或证据改进归组的事项，与 W 判定分别计数。所有运行通过都受输入和环境约束。实机、实际 SSH 与用户业务不在本轮验证范围，长稳已取消。

## 复核方式

在具有完整 Git 历史的仓库根目录运行。历史核对工具只读历史视图，当前分布看 fe11_current。下面最后一步核对所有逐号状态和证据集合，无需重新运行浏览器。

```bash
set -eu
export PYTHONPATH=backend:tests:scripts:scripts/frontend_acceptance
tools=scripts/frontend_acceptance
.venv/bin/python -B "$tools/fe11_snapshot.py" --git
.venv/bin/python -B "$tools/check_ledger.py" --all
.venv/bin/python -B "$tools/review_ledger.py"
.venv/bin/python -B "$tools/fe11_current.py" --require-delta
.venv/bin/python -B "$tools/fe11_features.py" --strict --mapping --commit "$(git rev-parse a739f687)" |
  cmp - docs/progress/frontend-fe11-features.jsonl
.venv/bin/python -B - <<'PY'
from pathlib import Path
from hashlib import sha256
from collections import Counter
import json
root = Path("docs/progress")
def rows(file):
    return list(map(json.loads, (root / file).read_bytes().splitlines()))
entries = [r for r in rows("frontend.jsonl") if r["life"] == "生效"]
head, *proof = rows("frontend-fe11-results.jsonl")
def key(name, item):
    return name, item["commit"], item["status"]
assert __debug__ and len(entries) == len({r["id"] for r in entries}) == 7152
assert Counter(key(r["id"], u) for r in entries for u in r["updates"]
               if u["evidence"]["stage"].startswith("FE11.")) == Counter(key(r["id"], r) for r in proof)
assert head["totals"] == Counter(r["updates"][-1]["status"] for r in entries)
for tag, name in (("servicesSha256", "services"), ("mobileSha256", "mobile"), ("diagnosticsSha256", "diagnostics")):
    assert sha256((root / f"frontend-fe11-{name}.jsonl").read_bytes()).hexdigest() == head[tag]
for r in rows("frontend-fe11-delta.jsonl"):
    if r["source"] != "python.json":
        assert r["sha256"] == head["inputs"][r["source"]]
features = rows("frontend-fe11-features.jsonl")
assert len({r["id"] for r in features}) == len(features) == 1442
assert {w for f in features for w in f["activeW"]} == {r["id"] for r in entries}
print(head["totals"])
PY
```

重建[进度导出](../../scripts/frontend_acceptance/fe11_progress.py)还需要原始验收副本，私有浏览器日志和服务目录不提交。将 FE11_DELTA_COMMIT 设为 `git rev-parse 0f7d36ab` 的完整结果，FE11_DELTA_MOVE_ROOT 设为第七轮独立检出目录。输入目录仅放以下文件。

- 每核的 review-ENGINE.jsonl、paging-ENGINE.jsonl 由 fe11_browser 的 observations 模式与 fe11_paging 的复核输出提供。另放第十轮每核 14 项的 approval-ENGINE.log 原始 TAP。
- fe11_delta_review 输出 ui.jsonl，fe11_delta_services 输出 services-b.json 和 services-d.json，fe11_delta_move 输出 move-b.json 和 move-d.json。运行定义见各脚本的帮助和版本检查。
- 将 [四组结果](frontend-fe11-services.jsonl)与[第十轮补测](frontend-fe11-tenth.jsonl)分别命名为 comparison-eight.jsonl 和 comparison-ten.jsonl。在根目录执行 `.venv/bin/python -B scripts/frontend_acceptance/fe11_progress.py "$inputs"` 逐字节复核。指定 `--output` 和一个尚不存在的私有目录可另行导出。独立重跑产生的新时间、日志及散列须另行归档。
