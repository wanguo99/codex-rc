# FE11.9 第五候选短程性能与容量对照

`e6015c02` 在两个 Chromium 视口都通过现有的三轮切换堆和监听器门槛。与主线对照时，2,000 行目录一次拖动的行布局读取从 212,000 次降至 80 次。合并前已经是 80 次。第五候选仍渲染 36,144 个 DOM 元素，每次完整加载约需 3 秒，拖动最差一轮记录到 8 个长任务。大目录仍有明显卡顿风险。

本页只报告 8 个已完成的独立短程进程，退出码均为 0，未跳过样本。短测只能验证以下固定工作量。按本轮要求停止的长稳不计入统计，F24-110 的持续时间条件没有得到验证。本页也不覆盖后续的工作计划修复、真机、其他内核、真实 SSH 或 Codex 会话、Rust 服务和线上部署。

## 输入与复核边界

[原始记录](frontend-fe11-performance.jsonl) 第一行给出版本、工具及指纹，随后按启动时间记录进程。`raw` 保存原始标准输出，只有 `capacity` 保存原始结果文件。`load1` 为进程启动和结束时的 1 分钟系统平均负载。`command` 和 `env` 用相对路径标明当时参数，隔离复验命令见文末。

| 输入 | Git 提交 | JS、CSS 和 HTML 的 SHA-256 |
| --- | --- | --- |
| 合并前 | `68b918a5dd50b7dfe09cfb6b86717233c935f515` | `019b55eb9bd5dfbf973cd7b3a217f3eaf67f5d1eada0fcbc8d36e0b96b0cfb81` |
| 主线 | `da458a803aaf7f6df15401a7d52d39b51d5a1ed5` | `08039947c6774f90dab4661fd305852f93b4fc39fdda0efa48e4a308a37067d3` |
| 第五候选 | `e6015c029c3c1f2e615755a08203f800f76d9ffd` | `4706a591a89740f0e374b71be229a49c8497959abb37df7ce892921f5dd3d3c9` |

三版使用同一份 `frontend/package-lock.json`。浏览器测试固定采用第五候选的夹具和断言，只替换各版生产静态资源。指纹依次拼入 `frontend/dist` 内按相对路径排序的每份 `.js`、`.css`、`.html` 的 UTF-8 相对路径、零字节及原始内容，不包含压缩副本和字体。ASGI 另用 [build_context](../../scripts/soak_metrics.py) 记录后端、夹具与完整静态资源的联合摘要。

测量窗口为 2026-12-29 07:42:03 至 07:54:55（UTC+8，原始时间戳为 UTC）。环境为 Linux x86_64，96 个可用逻辑 CPU，内存 128,581 MiB，Node 22.23.5，npm 10.9.9，Vite 7.3.8，Playwright 1.65.0，Chromium 158.0.8127.18，Python 3.13.5。各组依次运行，机器另有并行负载，进程起止的 1 分钟平均负载范围为 60.08 至 83.98。对照适合比较请求、布局读取和计数，少量计时样本不足以推断稳定加速比例。

## 时间线、切换与回收

[时间线夹具](../../rust-frontend/tests/timeline-performance.mjs) 每版执行一次，桌面为 1280×800，触摸模拟为 390×844。每个视口独立执行切换、阅读、发送三个场景。表中 P95 单位为毫秒，首显取输入气泡可见时的动画帧回调，未测量屏幕实际出光时间。回显来自合成实时帧。帧数和长任务取发送场景，堆、节点和监听器取切换场景。

| 版本 | 视口 | 首显 / 回显 P95 | 帧数 / 长任务 | 三轮堆字节 | 第三轮减第一轮 B | 节点 / 监听器 |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| `68b918a5` | 桌面 | 28.0 / 88.8 | 701 / 0 | 7744068、7922172、8144248 | +400180 | 1744 / 321 |
| `68b918a5` | 触摸 | 32.4 / 112.4 | 700 / 0 | 7694588、7955252、8250104 | +555516 | 1633 / 301 |
| `da458a80` | 桌面 | 36.3 / 104.0 | 697 / 1 | 7601236、7792432、8060272 | +459036 | 1823 / 341 |
| `da458a80` | 触摸 | 31.1 / 93.1 | 666 / 0 | 7656516、7957136、8230144 | +573628 | 1712 / 321 |
| `e6015c02` | 桌面 | 19.5 / 68.7 | 658 / 0 | 7766764、7952864、8197584 | +430820 | 1744 / 313 |
| `e6015c02` | 触摸 | 25.0 / 92.9 | 703 / 1 | 7907880、8144624、8359384 | +451504 | 1636 / 293 |

六组视口的共同结果如下。

- 同一批 20 个会话连续切换 3 轮，每组 60 次切换、60 次订阅，最多 1 个套接字。首末定时器数量差为 0。触摸视口退回列表后刷新未自动重开，桌面未执行此步。
- [空闲采样](../../rust-frontend/tests/idle-heap.mjs) 要求连续 3 帧至 CDP 强制回收和计数结束都没有在途或新增 API GET。各组内 3 次文档数均为 3，表中节点数与监听器数各轮不变。堆均逐轮增长，但第三轮减第一轮未超过 [固定门槛](../../rust-frontend/tests/performance-limits.mjs) 的 1,048,576 B，监听器增量为 0，上限为 5。这些数据不能排除更长时间的增长。
- 阅读锚点漂移 0.375 像素，未意外跳转，随后可跟随，顺序和游标校验通过。跳转前 2 次、合计 3 次正文读取，共 1,612 B，缺口和重复均为 0。
- 每组 100 次普通发送，HTTP 回执先到和实时帧先到各 50 次，每条再注入一次重复帧。另有一次结果未知，650 ms 观察期内保持待核对且未自动重发。每组 101 次 POST，合计 606 次。普通发送的缺失、重复、气泡替换、空白和未读异常均为 0，首显 P95 均低于 100 ms 门槛。回显 P95 单列观察。
- 仅发送夹具替换了 10 秒周期回调，各组各抑制 1 次。GET 统计覆盖普通发送与随后 650 ms，不含结果未知步骤。每组控制、操作、其他各 200 次，目录、正文和待处理均为 0。`bytes=0` 只描述这个窗口内的正文响应量。此处保留了 600 次 GET 的实际成本。

## 2,000 行目录与拖动

沿用 [FE4](frontend-fe4.md) 的 [目录压力夹具](../../rust-frontend/tests/catalog-pressure.mjs)。4 个目标各复用相同的 500 个原始 ID，各有 30 行历史与活跃行重叠。每轮等待 2,000 行可排序、4 个阅读标记，核对 2,000 个不同作用域键，所有目标都读取过活跃和历史目录。自动续页、排序写入、生命周期写入、命令写入和取消后拖动预览残留均为 0。

每个对照版本为 A，第五候选为 B。分别在普通计时和强制回收两种模式下执行 AB、BA、AB、BA，共 32 次加载与拖动。`index=0` 对应 A，`index=1` 对应 B。首批在这 32 次均为 500 行。首批和全部行计时从目标列表请求开始，截止到 DOM 行数达标后的帧回调，不包括登录前页面启动。拖动用浏览器鼠标按下，再向行元素派发 14 组、每组 6 次移动，最后 Escape 取消。布局读取只计量拖动窗口内对行的 `getBoundingClientRect` 调用。

### 普通计时，`RC_CATALOG_GC=0`

帧间隔 P95 取每组 4 轮合计 56 个间隔的升序第 54 个值，其余汇总列按原脚本取 4 轮升序第 2 个值。时间单位为毫秒。

| 对照组 | 版本 | 首批 | 全部 | DOM 元素 | 加载长任务 | 拖动长任务汇总 | 拖动长任务逐轮 | 帧间隔 P95 | 行布局读取 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| 合并前 | `68b918a5` | 472 | 3092 | 36144 | 13 | 3 | 2、4、3、3 | 113.0 | 80 |
| 合并前 | `e6015c02` | 454 | 3060 | 36144 | 14 | 1 | 1、1、3、0 | 55.8 | 80 |
| 主线 | `da458a80` | 802 | 8910 | 36157 | 25 | 18 | 18、18、20、17 | 2141.8 | 212000 |
| 主线 | `e6015c02` | 435 | 3209 | 36144 | 14 | 0 | 0、3、8、0 | 91.8 | 80 |

两组第五候选采用同一构建，帧间隔 P95 仍有明显波动。8 次普通计时中 5 次至少出现 1 个拖动长任务。主线对照第五候选的汇总值为 0，仅由取序方式产生。

### 堆诊断，`RC_CATALOG_GC=1`

加载后、取消拖动后各强制回收一次。差值列先逐轮相减，再取 4 轮升序第 2 个值。此处未使用时间线夹具的空闲窗口和堆门槛。

| 对照组 | 版本 | 加载后 B | 取消后 B | 逐轮差值的汇总 B |
| --- | --- | ---: | ---: | ---: |
| 合并前 | `68b918a5` | 49,451,388 | 49,841,248 | +340,776 |
| 合并前 | `e6015c02` | 49,646,948 | 50,465,636 | +427,384 |
| 主线 | `da458a80` | 63,385,292 | 68,023,108 | +4,624,836 |
| 主线 | `e6015c02` | 60,790,408 | 50,813,036 | −11,436,912 |

第五候选的 8 个加载样本从 49,643,036 到 64,926,588 B 不等，取消后从 50,414,196 到 50,962,472 B。加载时可能仍持有临时对象，差值为负也不能证明没有泄漏。

## Python ASGI 独立目录遍历

[容量脚本](../../scripts/frontend_acceptance/fe11_catalog_capacity.py) 使用 `e6015c02` 的 Python 服务和原合成夹具，临时数据库、进程内 ASGI 客户端和模拟原生通道。模拟器把实际请求的线程 ID 加到目标名后，逐条比对返回正文，防止仅凭 HTTP 成功或命中同名线程判定通过。

| 观测项 | 原始计数 |
| --- | --- |
| 用户、设备、目标 | 5 名用户，每人 2 设备和 2 目标，合计 10 设备、10 目标 |
| 作用域 | 每目标复用 100 个原始 ID，目标与线程组合共 1,000 个，模拟原生正文读取覆盖 1,000 个不同组合 |
| 每用户两设备的核验数 | [200, 200]、[200, 200]、[200, 200]、[200, 200]、[200, 200] |
| H111 聚合目录 | 10 次，分别核对每台设备可见的目标集合、标签、代次和首页 |
| H080 目标目录 | 80 次，含 60 次带游标续读，每目标每设备按 30、30、30、10 行核对 |
| H108 正文 | 2,000 次，每个组合每台授权设备各 1 次 |
| 遍历时间 | 33.999864 秒，含夹具准备与清理，完整进程耗时 34.266241 秒 |

逐页检查标题来源、顺序、已加载集合、游标不重复和终页无游标，逐条检查目标、代次、线程和正文。完成后检查活动连接和用户监听已清空。此次顺序遍历证明合成输入的范围与读取结果一致，没有测量千会话并发、故障恢复、真实后端吞吐或网页呈现。与上面的浏览器 2,000 行试验分开计数。

## 离线核验

在含本报告和两份复核工具的仓库根目录运行。下面的命令只读取已保存数字，检查仪器摘要、八份输出、负控、原始顺序、帧间隔和堆差，无需启动浏览器。四项 Python 和三项 Node 负控均已通过，覆盖目录越界、游标、正文来源、堆与监听器边界、截断记录和非零退出。摘要支持逐字节核对，不能单独证明执行环境或运行归属。

```bash
set -eu
.venv/bin/python -B -m unittest discover -s scripts/frontend_acceptance -p test_fe11_catalog_capacity.py
node --test scripts/frontend_acceptance/test_fe11_heap.mjs
.venv/bin/python -B - <<'PY'
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess

evidence = Path("docs/progress/frontend-fe11-performance.jsonl").read_bytes()
assert __debug__ and sha256(evidence).hexdigest() == "5394796cfa2d257f7997380cc809c88542c07395259e9cddc9733495c220aed7"
header, *runs = map(json.loads, evidence.splitlines())
tools = Path("scripts/frontend_acceptance")
for script, expected in header["instruments"].items():
    assert sha256((tools / script).read_bytes()).hexdigest() == expected
assert len(runs) == 8
for run in runs:
    assert run["exitCode"] == run["stderrBytes"] == 0
    raw = run["raw"].encode()
    key = "reportSha256" if run["stream"] == "report" else "logSha256"
    assert sha256(raw).hexdigest() == run[key]
    name = run["name"]
    if name == "capacity":
        r = json.loads(raw)
        assert r["complete"] and r["build"]["clean"] and r["build"]["commit"] == header["commit"]
        assert r["nativePairs"] == r["uniqueTargetThreadPairs"] == 1000
        assert r["pairsPerOwnerDevice"] == [[200, 200]] * 5 and r["continuations"] == 60
        assert r["verifiedReads"] == {"H111": 10, "H080": 80, "H108": 2000}
    elif name.startswith("heap"):
        assert run["validatorExit"] == 0
        with TemporaryDirectory() as d:
            log = Path(d) / "raw.log"
            log.write_bytes(raw)
            subprocess.run(["node", tools / "fe11_heap.mjs", log, "--exit-code", str(run["exitCode"])], check=True)
    else:
        rows = list(map(json.loads, raw.splitlines()))
        assert name.startswith("catalog-") and len(rows) == 10
        assert all(r["collect"] is name.endswith("-1") for r in rows)
        order = [(i, n) for n in range(1, 5) for i in ([0, 1] if n % 2 else [1, 0])]
        assert [(r["index"], r["iteration"]) for r in rows[:8]] == order
        for i in range(2):
            samples = [r for r in rows[:8] if r["index"] == i]
            assert all(r["heap2"] - r["heap1"] == r["heapDelta"] and len(r["gaps"]) == 14 for r in samples)
            report = rows[8 + i]
            assert sorted(g for r in samples for g in r["gaps"])[53] == report["dragFrameP95"]
            assert sorted(r["heapDelta"] for r in samples)[1] == report["heapDelta"]
            print(name, i, report, "heap2", sorted(r["heap2"] for r in samples)[1],
                  "dragLong", [len(r["dragLong"]) for r in samples])
PY
```

## 隔离重跑

在仓库根目录使用 Bash。需要以上三个 Git 对象、项目 Python 虚拟环境、锁定的 npm 依赖和相应的 Playwright Chromium。每版在独立临时副本构建，不切换当前工作树。容量工具与堆复核工具来自包含本报告的版本，夹具和被测代码使用表中固定对象。脚本按原顺序执行，输出保留在新建目录。如重建指纹有变化，应另存本次版本与结果。

```bash
set -euo pipefail
repo=$(git rev-parse --show-toplevel)
tools="$repo/scripts/frontend_acceptance"
out=$(mktemp -d)
printf '输出目录 %s\n' "$out"
for rev in 68b918a5 da458a80 e6015c02
do
  git clone --quiet --local --no-checkout "$repo" "$out/$rev"
  git -C "$out/$rev" checkout --quiet --detach "$rev"
  npm --prefix "$out/$rev/frontend" ci
  npm --prefix "$out/$rev/frontend" run build
done
cd "$out/e6015c02"
export PLAYWRIGHT_BROWSERS_PATH="$(printenv PLAYWRIGHT_BROWSERS_PATH || printf '%s' "$HOME/.cache/ms-playwright")"
export PLAYWRIGHT_BROWSER=chromium npm_config_update_notifier=false
unset RC_TIMELINE_BASELINE RC_TIMELINE_ASSETS PLAYWRIGHT_BROWSER_EXECUTABLE PLAYWRIGHT_CHROMIUM_EXECUTABLE
export HOME="$out/home" TMPDIR="$out/tmp"
mkdir -p "$HOME" "$TMPDIR"
PYTHONPATH=backend:scripts "$repo/.venv/bin/python" -B "$tools/fe11_catalog_capacity.py" --result "$out/capacity.json"
cat "$out/capacity.json"

measure_timeline() {
  local rev="$1" code=0
  RC_TIMELINE_ASSETS="$out/$rev/frontend/dist" RC_TIMELINE_HEAP=1 RC_TIMELINE_SENDS=100 \
    npm --prefix frontend run test:timeline > "$out/heap-$rev.log" || code=$?
  node "$tools/fe11_heap.mjs" "$out/heap-$rev.log" --exit-code "$code"
}
measure_timeline e6015c02
for rev in 68b918a5 da458a80
do
  for gc in 0 1
  do
    (cd frontend && RC_CATALOG_SAMPLES=4 RC_CATALOG_GC="$gc" \
      node tests/catalog-pressure.mjs "$out/$rev/frontend/dist") | tee "$out/catalog-$rev-$gc.log"
  done
done
measure_timeline 68b918a5
measure_timeline da458a80
```

构建指纹可在上一个 Bash 会话中重新计算。

```bash
"$repo/.venv/bin/python" -B - "$out" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys

for rev in ("68b918a5", "da458a80", "e6015c02"):
    root = Path(sys.argv[1]) / rev / "frontend/dist"
    files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.suffix in {".js", ".css", ".html"})
    assert "index.html" in files
    h = sha256()
    for name in files:
        h.update((name + "\0").encode())
        h.update((root / name).read_bytes())
    print(rev, h.hexdigest())
PY
```
