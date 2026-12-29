# FE11.9 第八候选短程性能与资源复验

2026-12-29，主线 `9b68fa97` 与第八候选 `0f7d36ab` 的 Chromium 时间线和构建预算均通过。2,000 行目录每次拖动的行布局读取从 212,000 次降至 80 次，和[第五候选](frontend-fe11-performance.md)一样。八号仍需渲染 36,146 个 DOM 元素，四次普通拖动中一次记录到长任务。大目录依然有卡顿风险。

本次只做固定工作量短测。[原始记录](frontend-fe11-performance-eighth.jsonl) 中七个独立进程均首次完成，退出码和标准错误字节数均为零。两次时间线输出另经[堆复核程序](../../scripts/frontend_acceptance/fe11_heap.mjs) 验证。未运行长稳，不满足 F24-110 时长条件。范围不包括其他浏览器、实体手机、Rust 服务、真实 SSH、Codex 业务或线上部署。

## 输入与证据范围

| 版本 | Git 提交 | JS、CSS、HTML 的 SHA-256 |
| --- | --- | --- |
| 主线 A | `9b68fa976d734ff71ae3ac42d74d9a41b14510c9` | `74aa41ec42ebfe25c47830c193909441c6becffacfdf97a9cfa43c75bd772719` |
| 八号 B | `0f7d36abaeb9396d601aa7a9a6b046bb763d4f23` | `7fe4d8bc406848633e21bb8ecebc8f88aa1a7833777de3f3320eb3c425cecffe` |

- 各版均使用隔离副本，核对 HEAD、Git 工作区、源码、锁文件及完整静态产物。八号输入目录额外有未跟踪的 `.venv`，未复制到测量仓库。两个测量仓库均干净。两版浏览器固定使用八号夹具与依赖，只替换生产静态资源。预算检查使用各自版本的源码和规则。
- 表中指纹沿用第五候选算法，对 `dist` 中指定后缀按相对路径排序，依次拼接 UTF-8 路径、零字节和文件内容。`sourceSha256` 对 Git 跟踪的 `frontend`、`backend`、`scripts`、`tests` 和 `requirements.lock` 应用同一算法。`bundleSha256` 覆盖全部静态文件，按键排序的相对路径到文件 SHA-256 映射经 Python `json.dumps(sort_keys=True)` 编码后再取 SHA-256。
- 原始记录首行给出版本、工具、环境及指纹。其余行含相对命令、参数和 UTC 时间，`raw` 保留原始标准输出，只有容量测试取原始结果文件。`testCommit` 指受测仓库内的夹具或构建检查。外置容量、离线复核及负控脚本按 `instruments` 的文件摘要单独绑定。7 个主进程不含离线复核和负控。
- 测量窗口 09:42:00 至 09:48:43（UTC+8）。Linux x86_64，96 个可用逻辑 CPU、128,581 MiB 内存，Node 22.23.5、npm 10.9.9、Vite 7.3.8、Playwright 1.65.0、Chromium 158.0.8127.18、Python 3.13.5。

**并发负载**　各组串行，进程 nice 值 12。另有并行负载，启动和结束时 1 分钟平均负载范围 45.18 至 55.46。该值不是 CPU 忙碌百分比。时间线各版只跑一次，目录按交替顺序各四次，不能从样本推断稳定加速比例或低负载下的绝对耗时。

## 时间线、发送和回收

[原夹具](../../rust-frontend/tests/timeline-performance.mjs) 每个视口都执行切换、阅读和发送。P95 的单位为毫秒，首显取动画帧回调观察到气泡可见的时点，回显来自合成实时帧。堆和监听器取切换场景，帧数和长任务取发送场景。

| 版本与视口 | 首显 / 回显 P95 | 帧数 / 长任务 | 三次回收后堆 B | 末次减首次 B | 节点 / 监听器 |
| --- | ---: | ---: | --- | ---: | ---: |
| 主线桌面 | 15.5 / 56.2 | 634 / 0 | 7617208、7795728、8062332 | +445124 | 1824 / 341 |
| 主线触摸 | 16.3 / 56.4 | 622 / 0 | 7660924、7940224、8171608 | +510684 | 1713 / 321 |
| 八号桌面 | 15.8 / 58.9 | 631 / 0 | 7784440、7966728、8214996 | +430556 | 1746 / 313 |
| 八号触摸 | 15.9 / 56.5 | 632 / 0 | 7828976、8092760、8316304 | +487328 | 1638 / 293 |

- 桌面 1280 × 800，触摸模拟 390 × 844。各自对同一批 20 个会话执行三轮切换，每组切换和订阅各 60 次，最多 1 个套接字，首末定时器数量差为零。手机返回列表后刷新未自动重开。
- [空闲采样](../../rust-frontend/tests/idle-heap.mjs) 要求连续 3 帧到 CDP 强制回收和计数结束均无在途或新增 API GET。每组三次文档数都为 3，节点及监听器数量稳定。四组堆均逐轮上升，增量未超过 [1,048,576 B 和监听器 +5 的门槛](../../rust-frontend/tests/performance-limits.mjs)，无法排除更长周期的增长。
- 阅读锚点漂移 0.375 px，未意外跳转，可恢复跟随，顺序和游标均正确。跳转前 2 次、合计 3 次正文读取，1,612 B，无缺口或重复。
- 每组 100 次普通发送，HTTP 回执先到和实时帧先到各 50 次，每条再注入一次重复帧。另有 1 次结果未知，650 ms 内保持待核对且未重发。四组合计 404 次 POST。缺失、重复、气泡替换、空白和未读异常均为零，首显 P95 低于 100 ms 门槛。
- 仅发送场景抑制 10 秒周期回调，每组各一次。普通发送及随后的 650 ms 内每组仍有 600 次 GET，控制、操作和其他各 200 次，目录、正文和待处理各零次。此窗口不含结果未知步骤。

## 2,000 行目录

[压力夹具](../../rust-frontend/tests/catalog-pressure.mjs) 中 4 个目标复用相同的 500 个原始 ID。每轮等待 2,000 行可排序及 4 个阅读标记，核对 2,000 个不同的作用域键。普通和强制回收两组均执行 AB、BA、AB、BA，A 为主线，B 为八号，共 16 次加载与拖动。自动续页、排序写入、生命周期写入、命令写入和取消后残留预览均为零。

普通计时从请求目标列表开始，到行数达标后的动画帧回调为止，首批 500 行。鼠标按下后向行元素派发 14 组、每组 6 次移动，最后 Escape 取消。布局读取只计拖动窗口内对行的 `getBoundingClientRect` 调用。帧间隔 P95 按每版共 56 个间隔的升序第 54 个值，其他汇总按原脚本取四轮升序第 2 个值。

| 版本 | 首批 / 全部 ms | DOM 元素 | 加载长任务 | 拖动长任务逐轮 | 帧间隔 P95 ms | 行布局读取 |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| 主线 | 429 / 6556 | 36158 | 16 | 19、18、19、19 | 993.9 | 212000 |
| 八号 | 365 / 2229 | 36146 | 13 | 0、0、0、1 | 40.4 | 80 |

普通组未控制 GC，取消前后堆差的汇总分别为 +103,741,184 B 和 −47,450,080 B。下表来自另一次 `RC_CATALOG_GC=1` 运行，加载后、取消拖动后各强制回收一次。逐轮差值单独排序后取第 2 个值，独立于两列堆汇总。该组没有应用时间线的空闲采样窗口和固定工作量门槛。负值也可能来自临时对象回收。

| 版本 | 加载后 B | 取消后 B | 逐轮差汇总 B | 每轮差值 B |
| --- | ---: | ---: | ---: | --- |
| 主线 | 52,939,296 | 54,271,748 | +1,335,204 | +2,442,984、+1,335,204、+1,077,452、+15,919,240 |
| 八号 | 49,657,408 | 50,424,988 | +760,484 | +407,396、+766,780、+760,484、+802,300 |

主线第四轮增加 15,919,240 B，明显超过前三轮。各轮都在独立浏览器内重新加载，没有连续累积的序列，也没有该时点的对象保留链，无法据此归因为泄漏。八号四次增加 407,396 至 802,300 B，取消后仍有正差值，不能断言已释放所有临时对象。

## 有限容量与构建预算

两版 `backend` 和 `scripts/soak*.py` 之间无 Git 差异。使用八号 [Python ASGI 合成遍历](../../scripts/frontend_acceptance/fe11_catalog_capacity.py) 一次，临时数据库和模拟原生通道。遍历含准备和清理 32.176874 秒，进程共 33.20 秒。

- 5 位用户，每人 2 台设备和 2 个目标。每目标复用 100 个线程 ID，合计 1,000 个目标与线程组合。每台设备验证各自 200 个组合，模拟原生请求覆盖 1,000 个不同组合。
- H111 聚合目录 10 次。H080 目标目录 80 次，含 60 次游标续读，每组页大小依次为 30、30、30、10。H108 正文 2,000 次。核对目标、代次、可见范围、顺序、游标和正文来源，结束时活动连接与用户监听均已清空。仅证明顺序读取容量，不代表千会话并发或真实服务吞吐。

两版 [构建检查](../../rust-frontend/scripts/check-build-budget.mjs) 分别通过 38、46 条命名预算。JS/CSS 总量和干净产物表中同时给出实际值及各自上限，单位为 B。

| 版本 | JS/CSS 原始 | JS/CSS 使用 gzip 或原文件 | 单个最大 JS | 完整产物 |
| --- | ---: | ---: | ---: | ---: |
| 主线 | 1903742 / 1904200 | 638884 | 502521 | 3334716 / 3400000 |
| 八号 | 1883691 / 1897000 | 632514 | 473203 | 3343599 / 3400000 |

八号按完整同步依赖计量的工作台 182188 / 190000 B，含控制模块 193805 / 200000 B，间接依赖 3852 / 3974 B。会话偏好分包余量 33 B、时间线存储分包余量 52 B。主线登录壳按已知分包名称求和，八号另计传递依赖，不能将 48062 与 88611 直接解释为实际传输增量。

## 复核与复跑

以下离线命令在当前仓库根目录运行，核对原始记录摘要、工具摘要、两次时间线、目录顺序、帧间隔、堆差和容量。四项 Python、三项 Node 负控均通过。

```bash
set -eu
.venv/bin/python -B -m unittest discover -s scripts/frontend_acceptance -p test_fe11_catalog_capacity.py
node --test scripts/frontend_acceptance/test_fe11_heap.mjs
.venv/bin/python -B - <<'PYTHON'
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
import json
import subprocess

evidence = Path("docs/progress/frontend-fe11-performance-eighth.jsonl").read_bytes()
assert __debug__ and sha256(evidence).hexdigest() == "6874b35af35b0c15eba0cdb442a62dfacb4bfa06e4f4e668b6dd4e0c12df1f8a"
head, *runs = map(json.loads, evidence.splitlines())
tools = Path("scripts/frontend_acceptance")
for name, expected in head["instruments"].items():
    assert sha256((tools / name).read_bytes()).hexdigest() == expected
assert [r["name"] for r in runs] == ["heap-a7", "heap-eight", "catalog-0", "capacity", "budget-a7", "budget-eight", "catalog-1"]
for r in runs:
    name, raw = r["name"], r["raw"]
    assert r["exitCode"] == r["stderrBytes"] == 0
    digest = "reportSha256" if r["stream"] == "report" else "logSha256"
    assert sha256(raw.encode()).hexdigest() == r[digest]
    ref = head["refs"]["a7" if name.endswith("-a7") else "eight"]
    assert (r["commit"], r["build"]) == (ref["commit"], ref["build"])
    if name.startswith("heap-"):
        assert r["validatorExit"] == 0
        with TemporaryDirectory() as folder:
            log = Path(folder) / "npm.log"
            log.write_bytes(raw.encode())
            args = ["node", tools / "fe11_heap.mjs", log, "--exit-code", str(r["exitCode"])]
            result = json.loads(subprocess.check_output(args))
        print(name, result["desktop"]["heapDelta"], result["mobile"]["heapDelta"])
    elif name == "capacity":
        item = json.loads(raw)
        assert item["complete"] and item["build"]["clean"] and item["build"]["commit"] == head["commit"]
        assert item["probeSha256"] == head["instruments"]["fe11_catalog_capacity.py"]
        assert item["nativePairs"] == item["uniqueTargetThreadPairs"] == 1000
        assert item["pairsPerOwnerDevice"] == [[200, 200]] * 5 and item["continuations"] == 60
        assert item["verifiedReads"] == {"H111": 10, "H080": 80, "H108": 2000}
        print(name, item["verifiedReads"])
    elif name.startswith("budget-"):
        info, end = json.JSONDecoder().raw_decode(raw, raw.index("{"))
        assert raw[end:].strip().startswith("PASS ")
        checks = {k: v for k, v in info.items() if k not in ("full", "indirect")}
        assert checks["cleanDist"]["actual"] == ref["buildBytes"]
        assert all(v["actual"] <= v["max"] for v in checks.values())
        for key, count in info.get("full", {}).items():
            assert count <= checks[key]["max"]
        print(name, len(checks), checks["jsCssRaw"], checks["cleanDist"])
    else:
        data = list(map(json.loads, raw.splitlines()))
        assert name.startswith("catalog-") and len(data) == 10
        assert all(row["collect"] is name.endswith("-1") for row in data)
        order = [(i, n) for n in range(1, 5) for i in ([0, 1] if n % 2 else [1, 0])]
        assert [(s["index"], s["iteration"]) for s in data[:8]] == order
        for i in range(2):
            group = [s for s in data[:8] if s["index"] == i]
            assert all(s["heap2"] - s["heap1"] == s["heapDelta"] for s in group)
            assert all(0 < s["first"] <= s["full"] and len(s["gaps"]) == 14 for s in group)
            gaps = sorted(g for s in group for g in s["gaps"])
            summary = data[8 + i]
            assert len(gaps) == 56 and gaps[0] > 0 and gaps[53] == summary["dragFrameP95"]
            for key, field in (("first", "firstFrameMs"), ("full", "allRowsMs"), ("reads", "rectReads"),
                               ("heap1", "heapBytes"), ("heapDelta", "heapDelta"), ("dom", "dom")):
                assert sorted(s[key] for s in group)[1] == summary[field]
            print(name, i, summary, "dragLong", [len(s["dragLong"]) for s in group])
PYTHON
```

使用已有 Python 虚拟环境和 Chromium 的 Bash 复跑命令。临时目录中分别检出两个固定提交。各轮构建独立，只在回环和进程内模拟环境运行。完整计时可能因同机负载不同而变化。

```bash
set -euo pipefail
repo=$(git rev-parse --show-toplevel)
tools="$repo/scripts/frontend_acceptance"
out=$(mktemp -d)
printf '结果目录 %s\n' "$out"
for version in a7 eight; do
  case "$version" in
    a7) revision=9b68fa976d734ff71ae3ac42d74d9a41b14510c9 ;;
    eight) revision=0f7d36abaeb9396d601aa7a9a6b046bb763d4f23 ;;
  esac
  git clone --quiet --local --no-checkout "$repo" "$out/$version"
  git -C "$out/$version" checkout --quiet --detach "$revision"
  npm --prefix "$out/$version/frontend" ci
  npm --prefix "$out/$version/frontend" run build
  test -z "$(git -C "$out/$version" status --porcelain)"
done

cd "$out/eight"
export PLAYWRIGHT_BROWSERS_PATH="$(printenv PLAYWRIGHT_BROWSERS_PATH || printf '%s' "$HOME/.cache/ms-playwright")"
export HOME="$out/home" TMPDIR="$out/tmp"
mkdir -p "$HOME" "$TMPDIR"
export PLAYWRIGHT_BROWSER=chromium npm_config_update_notifier=false
unset RC_TIMELINE_BASELINE RC_TIMELINE_ASSETS PLAYWRIGHT_BROWSER_EXECUTABLE PLAYWRIGHT_CHROMIUM_EXECUTABLE

for version in a7 eight; do
  code=0
  RC_TIMELINE_ASSETS="$out/$version/frontend/dist" RC_TIMELINE_HEAP=1 RC_TIMELINE_SENDS=100 \
    nice -n 12 npm --prefix frontend run test:timeline > "$out/heap-$version.log" || code=$?
  node "$tools/fe11_heap.mjs" "$out/heap-$version.log" --exit-code "$code"
done

measure_catalog() {
  (cd frontend && RC_CATALOG_SAMPLES=4 RC_CATALOG_GC="$1" \
    nice -n 12 node tests/catalog-pressure.mjs "$out/a7/frontend/dist") | tee "$out/catalog-$1.log"
}
measure_catalog 0
PYTHONPATH=backend:scripts nice -n 12 "$repo/.venv/bin/python" -B "$tools/fe11_catalog_capacity.py" \
  --result "$out/capacity.json"
cat "$out/capacity.json"
for version in a7 eight; do
  nice -n 12 npm --prefix "$out/$version/frontend" run quality:budget -- --full
done
measure_catalog 1
```
