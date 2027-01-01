# FE13.13 前端性能与资源释放

2026-12-29，按[计划](frontend-fe13.md#fe1313-性能与工程质量)比较新版前端自身的两个版本。前为 `1c34001d`，后为 `d6419043`。两组都使用 `9b68fa97` 的 Python 源码投影，以下浏览器负载使用合成响应。Node 22.23.5、同一锁文件、同一台共享 Linux 主机、Playwright Chromium 构建 1254。各项串行执行，未隔离其他用户的 CPU 和磁盘负载。

## 改动与边界

`SessionClock.vue` 每行显示短标签和完整本地时间，跨日时每行最多执行三次本地格式转换。`MessageTimestamp.vue` 还要求结束时间、年份、秒和时区。`conversationTime.ts` 按需创建五种格式化器，使用已绑定的 `format`，在微任务内清空引用。只在同步批次内复用，不缓存日期、用户、消息或 DOM。行排序、可见性监听、拖动和消息增量归并逻辑保持原实现。

[用例](../../rust-frontend/tests/fe13/performance-clock.test.mjs)校验 500 轮输入只创建 5 个格式化器，跨越微任务再执行相同输入累计创建 10 个。页面用旧的本地化方法独立生成期望值，检查当日、跨年、仅完成、未知、ISO、精确时区、可访问名称、展开和收起后的焦点。

## 生产构建

| 字节 | 前 | 后 | 上限 |
| --- | ---: | ---: | ---: |
| 工作台传输量 | 180074 | 180141 | 190000 |
| 加控制器 | 191800 | 191867 | 200000 |
| 非终端排除任务原始体积 | 1445778 | 1445644 | 1449521 |
| 干净构建目录 | 3306838 | 3306822 | 3400000 |

两次 `quality:budget` 均通过。剩余空间最紧的一项还可增加 3877 字节，后续涉及常驻代码的变更仍须检查完整图。

## 目录 500 / 2000 行

四个合成目标，每个含 500 行，跨目标复用原始线程 ID。每种回收设置交替执行前后、后前、前后。下表给出三次原始毫秒值和中位数，长任务为加载、拖动的个数中位数，帧 P95 合并同一设置的全部间隔。GC 指夹具在采样时主动请求回收。

| 组别 | 首批三次 | 首批中位 | 全量三次 | 全量中位 | 长任务 | 拖动帧 P95 ms |
| --- | --- | ---: | --- | ---: | --- | ---: |
| 常规前 | 311 / 473 / 500 | 473 | 2124 / 2257 / 2567 | 2257 | 19 / 2 | 65.0 |
| 常规后 | 353 / 299 / 332 | 332 | 2312 / 1883 / 2040 | 2040 | 11 / 1 | 50.0 |
| GC 前 | 490 / 595 / 497 | 497 | 2716 / 2320 / 3034 | 2716 | 12 / 3 | 74.8 |
| GC 后 | 416 / 297 / 344 | 344 | 1976 / 1858 / 2365 | 1976 | 22 / 1 | 47.4 |

四组的 DOM 节点中位数均为 36146，布局读取 80 次。夹具未请求历史续页，未写入排序、生命周期或指令。两种设置的加载中位数、拖动间隔 P95 均下降，GC 组加载长任务由 12 增至 22，常规首轮全量反而慢 188 ms。三次样本不足以证明普遍改善。常规全量 2040 ms、拖动 50 ms 仍高于 FE12 历史参考 1959 ms、28.8 ms。没有调整预算、引入虚拟化或省略权限校验。

## 切换、阅读和发送

每个视口对同一组 20 个会话做三轮切换，60 次切换对应 60 次订阅，1 个套接字。三次采样间，桌面始终为 1746 个 DOM 节点、315 个监听，模拟手机为 1638、295。末次减首次均在 1048576 字节、5 个监听预算内。

| 组别 | 三次堆字节 | 增量 | 显示 / 回显 P95 ms | 发送长任务 |
| --- | --- | ---: | --- | ---: |
| 前桌面 | 7880892 / 8067976 / 8271580 | 390688 | 33.8 / 107.0 | 8 |
| 后桌面 | 7877884 / 8064940 / 8270988 | 393104 | 27.0 / 94.7 | 6 |
| 前模拟手机 | 7829276 / 8099444 / 8334448 | 505172 | 36.2 / 120.2 | 10 |
| 后模拟手机 | 7925776 / 8165240 / 8409156 | 483380 | 17.3 / 68.9 | 0 |

阅读四组锚点漂移 0.375 px，按游标补读，无缺口、重复或意外跳转，恢复跟随。每组 100 次普通发送，另有一次结果未知，共 101 次写入。未观察到消息丢失、重复、空白、替换或错误未读，发送期间目录、正文和待办 GET 均为零。100 ms 上限针对显示 P95。保留私有预检的失败记录，早先 4 次发送的模拟手机样本曾达到 158 ms，同输入重试 31.2 ms，20 次样本为 16 ms。未做长稳，不据此承诺持续运行下无泄漏。

## 复验

在含所列提交和依赖的仓库根目录，选全新私有目录，禁用时间线基线豁免。测试程序采用后版本，旧版本仅提供静态资源。

```bash
set -eu
umask 077
unset RC_TIMELINE_BASELINE RC_TIMELINE_ASSETS PLAYWRIGHT_BROWSER_EXECUTABLE PLAYWRIGHT_CHROMIUM_EXECUTABLE
export PLAYWRIGHT_BROWSER=chromium
mkdir -p "$PWD/.local"
work=$(mktemp -d "$PWD/.local/clock-XXXXXXXX")
for rev in 1c34001d d6419043; do
  .venv/bin/python -B scripts/frontend_acceptance/fe13_lab.py --lab "$work/$rev" \
    prepare --frontend rust --commit "$(git rev-parse "$rev")"
done
old="$work/1c34001d/frontend"
cd "$work/d6419043/frontend"
cmp "$old/package-lock.json" package-lock.json
nice -n 10 npm run quality:performance
for gc in 0 1; do
  RC_CATALOG_SAMPLES=3 RC_CATALOG_GC=$gc nice -n 10 node tests/catalog-pressure.mjs "$old/dist"
done
for path in "$old/dist" "$PWD/dist"; do
  RC_TIMELINE_ASSETS="$path" RC_TIMELINE_HEAP=1 RC_TIMELINE_SENDS=100 nice -n 10 npm run test:timeline
done
for suite in interaction-performance interaction-latency auth-baseline; do
  nice -n 10 npm run "test:$suite"
done
```

## 请求和延迟

`quality:performance` 五种场景各三次。快速、120 ms、150 ms、慢目标并行、活跃优先的消息可见中位数分别为 176、982、1095、1179、1092 ms。启动最多 21 个请求，独立身份基线也通过。`test:interaction-performance` 打开耗时 63 ms，帧 P95 为 19.9 ms，内联突发读取 0，短审批按需加载且草稿保留。

`test:interaction-latency` 首次在第 113 行等待 `window.fixture` 30 秒超时，尚未进入弹窗行为断言。相同命令复验通过，确认场景从点击到关闭 4 ms。另两份去掉 Vite 缓存的隔离副本启用 `DEBUG=vite:deps` 均通过，关闭均为 6 ms。最初制作诊断副本时有两次因漏复制 Vite 依赖目录在 Node 导入阶段失败，补全依赖后才进入浏览器。首次等待的原因未定位，未改等待时限。

## 回归

构建预算、身份读取预算（16 处 18 个引用）、类型、格式、架构、构建依赖、领域、会话列表和性能阈值检查均通过。三种浏览器环境各跑 18 项，其中含一次格式化器计数，覆盖排序期间拖动取消、撤权、行焦点、长消息跳转、未读和阅读锚点。分别用 `fe13_lab.py --lab <后版本目录> browser --suite history --jobs 1 --match catalog-status.test.mjs,render-messages.test.mjs,mid-render.test.mjs`，设置 `PLAYWRIGHT_BROWSER` 为 `chromium`、`firefox`、`webkit`。匹配含 `proof-mid-render.test.mjs` 在内的四份历史脚本，每核 24 项通过，0 跳过。W08-095～097、W13-007～020、W13-189 的新增断言范围见[本轮观测](frontend-fe13-results.jsonl)。前后两份 lab 终检均通过。

<a id="fe13-ab-production"></a>

## 2026-12-30 · FE13.14 两代候选与原版对照

原版 A 和 Python 固定为 `e31dde22`。第一轮的新版 B 为 `0a2e3791`，修订版为 `026708b9`，区别见[弹窗加载修复](frontend-fe13-acceptance.md)。两个版本各从干净提交准备 A 和 B，分别安装各自的锁。后续 `f9fc042b` 同步了 `315a1e8b`，再建 A 和 B，两组各自公开资源及压缩文件摘要均与修订轮一致。下面按实际受测提交记录，工具链带提交标记的正式构建摘要见[构建复查](frontend-fe13-build16.md)。

### 首屏与工作台

[生产预算](../../rust-frontend/scripts/check-build-budget.mjs)按字节统计。两轮四个构建均通过各自的门限。A 的登录统计按指定块取数，B 还计算同步依赖，不能把两列直接相减来判断登录变慢。

| 项目 | A | 首轮 B | 修订 B | B 上限 |
| --- | ---: | ---: | ---: | ---: |
| 启动 | 5125 | 4949 | 4952 | 10000 |
| 登录 | 48062 | 88924 | 88906 | 90000 |
| 工作台指定块 | 188981 | 180443 | 180321 | 190000 |
| 指定块加控制器 | 200322 | 192169 | 192046 | 200000 |
| 工作台完整增量 | 未单列 | 184392 | 184270 | 190000 |
| 完整增量加控制器 | 未单列 | 196118 | 195995 | 200000 |
| 非终端排除任务原始量 | 1448858 | 1446763 | 1446358 | 1449521 |
| 干净构建目录 | 3334716 | 3309267 | 3308753 | 3400000 |

A 加控制器的上限为 200500。B 修订版登录剩 1094 字节，非终端排除任务剩 3163 字节。间接依赖 `workspaceShared` 与 `sessionOrder` 合计 3949 字节，距离单列门限 3974 仅 25 字节。新增同步依赖前须复查。

[浏览器读取](../../rust-frontend/tests/startup-assets.mjs)按同一路径实测。每轮两组、三内核、桌面与触摸模拟各三次，共 36 次。每次新建上下文，禁用服务工作线程，打开后完成登录、改密，进入首个会话直到正文和附件按钮可用。以登录 POST 为分界，用夹具实际响应的编码和对应文件长度计首页、JS、CSS。排除 API、网络头与协议开销。两种视口与三次重复得到相同字节数。没有加载终端或任务面板，未出现静态资源失败或命令写入。

| 浏览器 | A 登录前 + 后 | 首轮 B 登录前 + 后 | 修订 B 登录前 + 后 | 修订 B 总量相对 A |
| --- | ---: | ---: | ---: | ---: |
| Chromium、Firefox，Brotli 与未压缩 | 125585 + 192573 | 78369 + 173173 | 78442 + 173096 | 318158 → 251538，减少 20.9% |
| WebKit，gzip 与未压缩 | 133061 + 227593 | 88924 + 196118 | 88906 + 195995 | 360654 → 284901，减少 21.0% |

请求数从 A 的 17 + 18 减至两版 B 的 14 + 9。此处只统计上述静态文件。共享主机上字节减少没有稳定换来更短的消息可见时间。`quality:performance` 每种场景三次，按快速、120 ms、150 ms、慢目标并行、活跃优先列出中位数，单位 ms。首轮 A 为 209、889、1093、1110、1217，B 为 210、1137、1090、1154、1227。修订轮 A 为 426、1132、1110、1200、1078，B 为 404、989、1146、1124、1122。各组自身交互性能、延迟与身份请求基线均通过。

### 冷开弹窗的代价

[成功路径](../../rust-frontend/tests/menu-latency.mjs)只比较两版 B 的会话菜单。每核每版在 0 和 120 ms 各三次，交替先后顺序。延迟施加到各个脚本和样式响应，API 无额外延迟。键盘打开，等菜单可见，关闭再开，保留未发送草稿，累计恰好一份样式和一份脚本，未写入命令、生命周期或交互。

| 引擎 | 无延迟首次，前 → 后 | 120 ms 首次，前 → 后 | 120 ms 同页再开，前 → 后 | 120 ms 脚本与样式起始差，前 → 后 |
| --- | ---: | ---: | ---: | ---: |
| Chromium | 40 → 38 | 207 → 310 | 29 → 21 | 0 → 126 |
| Firefox | 79 → 53 | 245 → 346 | 38 → 34 | 0 → 128 |
| WebKit | 78 → 95 | 238 → 342 | 23 → 20 | 0 → 126 |

中位数单位 ms。修复 FE13-I054 后，入口脚本在样式完成后加载，模拟慢链路第一次多 101～104 ms。保留一次失败只请求一次、明确提示并由用户刷新恢复的行为。该时差只在本菜单测量，其他九个入口有失败请求专项，未逐个测时。

### 大目录、阅读与释放

[目录夹具](../../rust-frontend/tests/catalog-pressure.mjs)使用四目标各 500 行，交替三次。下表为中位数。首批、全量与拖动帧 P95 单位为 ms。回收仅在测量点主动触发。

| 轮次与组别 | 主动回收 | 首批 | 全量 | 拖动帧 P95 | 拖动长任务 | 布局读取 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 首轮 A | 否 | 526 | 8358 | 1783 | 20 | 212000 |
| 首轮 B | 否 | 334 | 1840 | 64.8 | 0 | 80 |
| 首轮 A | 是 | 663 | 10054 | 1787.8 | 20 | 212000 |
| 首轮 B | 是 | 309 | 1905 | 44.4 | 1 | 80 |
| 修订轮 A | 否 | 452 | 8162 | 1831.7 | 17 | 212000 |
| 修订轮 B | 否 | 278 | 1475 | 94.8 | 0 | 80 |
| 修订轮 A | 是 | 429 | 8427 | 2522.9 | 20 | 212000 |
| 修订轮 B | 是 | 282 | 1660 | 98.4 | 2 | 80 |

修订轮主动回收后的堆分别为 66712728 和 49736944 字节。DOM 中位数仍有 36158 和 36146 个节点。B 的布局读取大幅减少，密集目录拖动仍会掉帧。这里同时存在产品、构建和锁文件差异，单独考察时间格式复用看前一节的同锁对照。

[时间线夹具](../../rust-frontend/tests/timeline-performance.mjs)两轮均从各自 B 的同一套脚本读取相应 A、B 产物。八组每组切换 60 次，观察到 60 次订阅、1 个连接、计时器增长 0，三个采样点各组自身的 DOM 节点和监听数不变。阅读锚点漂移 0.375 px，三次读取含游标，顺序正常，无缺口、重复或意外跳转。各组 100 次发送另加一次结果未知，101 次写入，无丢失、重复或空白。

| 修订轮 | 节点 / 监听 | 首末堆差，字节 | 显示 / 回显 P95 ms | 发送长任务 |
| --- | ---: | ---: | ---: | ---: |
| A 桌面 | 1824 / 341 | +442756 | 38.4 / 99.3 | 7 |
| B 桌面 | 1746 / 315 | +433228 | 21.0 / 86.7 | 0 |
| A 模拟手机 | 1713 / 321 | +510032 | 37.6 / 118.4 | 7 |
| B 模拟手机 | 1661 / 300 | +489540 | 36.1 / 74.6 | 7 |

首轮模拟手机的回显 P95 为 A 71.5、B 96.7 ms，长任务 1 和 6 个，修订轮顺序变化。保留两轮结果，不推断明确的移动端速度优势。堆有小幅增长，有限次数的切换只能说明采样时连接及监听数量稳定。未做真机、真实业务或长稳测试。

### 重跑两轮对照

在前端分支完整检出，安装项目 Python 依赖、Node 22 和相应 Playwright 浏览器。`startup-assets.mjs` 首轮补测脚本来自 `f50d35ea`，`menu-latency.mjs` 来自 `fd67b722`。下列命令把后加的两个探针置于独立目录，与原候选的锁和夹具共用依赖。原候选实验目录不增删受控文件。

```bash
set -euo pipefail
umask 077
root=$PWD
mkdir -p "$root/.local"
work=$(mktemp -d "$root/.local/fe13-perf-XXXXXXXX")
unset RC_TIMELINE_BASELINE RC_TIMELINE_ASSETS PLAYWRIGHT_BROWSER_EXECUTABLE PLAYWRIGHT_CHROMIUM_EXECUTABLE
export NO_PROXY=127.0.0.1,localhost,::1 no_proxy=127.0.0.1,localhost,::1
for rev in 0a2e3791 026708b9; do
  for web in origin rust; do
    .venv/bin/python -B scripts/frontend_acceptance/fe13_lab.py \
      --lab "$work/$rev-$web" prepare --frontend "$web" --commit "$(git rev-parse "$rev")"
  done
  a="$work/$rev-origin/frontend"
  b="$work/$rev-rust/frontend"
  probes="$work/$rev-probes"
  mkdir "$probes"
  git archive fd67b722 rust-frontend | tar -x -C "$probes"
  ln -s "$b/node_modules" "$probes/rust-frontend/node_modules"
  ln -s "$b/dist" "$probes/rust-frontend/dist"
  (
    cd "$probes/rust-frontend"
    for engine in chromium firefox webkit; do
      for sample in 1 2 3; do
        PLAYWRIGHT_BROWSER="$engine" node tests/startup-assets.mjs "$a/dist"
      done
      if [[ $rev == 026708b9 ]]; then
        PLAYWRIGHT_BROWSER="$engine" node tests/menu-latency.mjs "$work/0a2e3791-rust/frontend/dist"
      fi
    done
  )
  (
    cd "$b"
    export PLAYWRIGHT_BROWSER=chromium
    for gc in 0 1; do
      RC_CATALOG_SAMPLES=3 RC_CATALOG_GC=$gc nice -n 10 node tests/catalog-pressure.mjs "$a/dist"
    done
    for path in "$a" "$b"; do
      RC_TIMELINE_ASSETS="$path/dist" RC_TIMELINE_HEAP=1 RC_TIMELINE_SENDS=100 nice -n 10 npm run test:timeline
    done
    for path in "$a" "$b"; do
      for suite in quality:performance test:interaction-performance test:interaction-latency test:auth-baseline; do
        nice -n 10 npm --prefix "$path" run "$suite"
      done
    done
  )
done
```

<a id="fe13-perf-frozen"></a>

## 2026-12-30 · FE13.15c · 固定候选的短时性能

原版 A 及 Python 固定 `315a1e8b`。先后对照 `2a380d0d`、`ba54348a`、`0c923c75` 三版 B。各版 24 个入口全部退出 0。下表是末版重新取得的数据。每组使用自身依赖、同版夹具与独立生产构建，菜单另与上一个新版比较。共享 Linux 主机上还有并行测试。以下是固定输入下的观测，未做长稳，未以性能检查证明权限或真实业务成功。

### 首屏和分包

[首屏测试](../../rust-frontend/tests/startup-assets.mjs)按实际请求的文件与协商编码统计字节，不含 HTTP 头和接口载荷。每核每版桌面和模拟触摸各三轮，六次文件数与字节数相同。登录前未请求工作台，显示首条会话后仍未请求工作计划或终端包。

| 内核 | 组合 | 登录文件数 / 字节 | 工作台追加文件数 / 字节 | 合计 |
| --- | --- | ---: | ---: | ---: |
| Chromium、Firefox | A | 17 / 125585 | 18 / 192573 | 318158 |
| Chromium、Firefox | B | 15 / 79187 | 9 / 175095 | 254282 |
| WebKit | A | 17 / 133061 | 18 / 227593 | 360654 |
| WebKit | B | 15 / 86909 | 9 / 197283 | 284192 |

末版 [B 构建预算](../../rust-frontend/scripts/check-build-budget.mjs)中，登录、工作台指定块及加控制器分别为 86909 / 90000、181914 / 190000、193407 / 200000 字节。计入间接依赖的两项为 185790 / 190000、197283 / 200000。干净目录 3299476 / 3400000。**非终端排除任务原始量仅余 609 字节**，1448912 / 1449521。会话偏好 gzip 2276 / 2300。增加常驻逻辑前须重看整张依赖图，尤其留意无意间提前加载的模块。

### 目录与拖动

[固定夹具](../../rust-frontend/tests/catalog-pressure.mjs)为四个合成目标，每目标 500 行，跨目标复用会话号。Chromium 每个回收设置交替运行三轮。毫秒值为首批、全量中位数及拖动帧间隔 P95。长任务、布局读取和堆差值为中位数。堆差值为夹具的前后采样，未主动回收时尤其易受采样时点影响。

| 回收 | 组合 | 首批 500 | 全量 2000 | 拖动 P95 | 加载 / 拖动长任务 | 读取几何 | DOM 节点 | 堆差字节 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 自然 | A | 569 | 7450 | 1806.6 | 24 / 16 | 212000 | 36158 | -2816704 |
| 自然 | B | 282 | 1594 | 52.9 | 18 / 0 | 80 | 36147 | 32254556 |
| 主动 | A | 504 | 7428 | 1342.9 | 27 / 21 | 212000 | 36158 | 2123792 |
| 主动 | B | 287 | 1571 | 44.7 | 12 / 1 | 80 | 36147 | 329604 |

三版 B 在自然回收下的全量中位分别为 1303、1576、1594 ms，同轮 A 为 6534、8506、7450 ms。末版 B 的拖动帧间隔仍明显超过 60 Hz 的一帧时长。自然回收时 B 堆差超过 30 MiB，主动回收后差值很小。三轮不足以排除泄漏，亦不能据此确定相邻修订的因果关系。保留大量行渲染和拖动的后续优化项。

### 切换、发送和交互

每组每种视口均有 60 次切换、60 次订阅，最多一条实时连接，首末快照中文档、节点和监听器数量一致。B 桌面和模拟手机分别有 315、295 个监听器，堆首末增加 398800、497168 字节。四组阅读位置偏移均为 0.375 px。每组 100 次正常发送后再单独丢一次回执，均有 101 笔写入且不重发。正常发送中未见漏项、重复、替换、空白或误未读。夹具刻意压制了一次轮询。

| 组合 | 桌面绘制 / 回显 P95 ms | 模拟手机绘制 / 回显 P95 ms | 交互打开 / 提交 ms |
| --- | ---: | ---: | ---: |
| A | 16.8 / 69.6 | 16.4 / 69.3 | 326 / 422 |
| B | 16.4 / 65.1 | 16.9 / 58.7 | 329 / 435 |

交互延迟是另一次 Chromium 专项的单次读数。两版均保留短审批按需挂载和草稿，连续内联布局读取 0。固定性能及身份夹具各 5 个场景、每场景 3 轮，启动身份读取峰值均为 1。150 ms 慢目标场景中，身份夹具的工作台、健康目标、消息中位时间分别为 A 的 446 / 929 / 1097 ms 和 B 的 429 / 910 / 1071 ms。

[菜单对照](../../rust-frontend/tests/menu-latency.mjs)的上版为 `ba54348a`，末版为 `0c923c75`。三次中位数，单位 ms。120 ms 延迟下末版 Firefox、WebKit 冷开略慢，不能外推普遍提速。

| 内核 | 无延迟上版冷 / 热 | 无延迟末版冷 / 热 | 120 ms 上版冷 / 热 | 120 ms 末版冷 / 热 |
| --- | ---: | ---: | ---: | ---: |
| Chromium | 49 / 19 | 49 / 19 | 307 / 23 | 307 / 21 |
| Firefox | 94 / 40 | 73 / 44 | 341 / 39 | 353 / 42 |
| WebKit | 101 / 27 | 88 / 26 | 329 / 28 | 335 / 29 |

### 复验末版

在前端分支根部准备三个独立目录。下列命令使用各自冻结文件，沿用默认预算。

~~~bash
set -euo pipefail
umask 077
mkdir -p .local
dir=$(mktemp -d "$PWD/.local/fe13-short-XXXXXXXX")
unset PLAYWRIGHT_BROWSER_EXECUTABLE PLAYWRIGHT_CHROMIUM_EXECUTABLE RC_TIMELINE_BASELINE
for rev in 0c923c75 ba54348a; do
  for web in rust origin; do
    if [[ $rev == ba54348a && $web == origin ]]; then continue; fi
    .venv/bin/python -B scripts/frontend_acceptance/fe13_lab.py --lab "$dir/$rev-$web" \
      prepare --frontend "$web" --commit "$(git rev-parse "$rev")"
  done
done
a="$dir/0c923c75-origin/frontend"
b="$dir/0c923c75-rust/frontend"
cd "$b"
for engine in chromium firefox webkit; do
  export PLAYWRIGHT_BROWSER=$engine
  for i in 1 2 3; do node tests/startup-assets.mjs "$a/dist"; done
  node tests/menu-latency.mjs "$dir/ba54348a-rust/frontend/dist"
done
export PLAYWRIGHT_BROWSER=chromium
for gc in 0 1; do
  RC_CATALOG_SAMPLES=3 RC_CATALOG_GC=$gc node tests/catalog-pressure.mjs "$a/dist"
done
for path in "$a" "$b"; do
  RC_TIMELINE_ASSETS="$path/dist" RC_TIMELINE_HEAP=1 RC_TIMELINE_SENDS=100 npm run test:timeline
done
for path in "$a" "$b"; do
  for suite in quality:performance test:interaction-performance test:interaction-latency test:auth-baseline; do
    npm --prefix "$path" run "$suite"
  done
done
~~~

<a id="fe13-perf-5cc8"></a>

## FE13.16 · 最终选定的前端源码

候选 `5cc8be9c91411479e6b0c547964b2a0d14447521`，产品最后修改 `8f0048f8`。以下直接读取两组 package 的原有日志和 B 的独立构建报告。A 用原版包第二次过程，B 用新版包首次过程。保留 A 初次在服务关闭阶段的异常。网络请求按各自夹具模拟或注入时延，具体条件见下表。

### B 构建预算

| 维度 | 字节 | 上限 | 剩余 |
| --- | ---: | ---: | ---: |
| 工作台 | 181,962 | 190,000 | 8,038 |
| 工作台含控制器 | 193,455 | 200,000 | 6,545 |
| [`nonTerminalWithoutTasksRaw`](../../rust-frontend/scripts/check-build-budget.mjs#L129) | 1,449,086 | 1,449,521 | **435** |
| 清洁构建目录 | 3,299,713 | 3,400,000 | 100,287 |

[原预算脚本](../../rust-frontend/scripts/check-build-budget.mjs)所有项目满足约束。`nonTerminalWithoutTasksRaw` 是 JS 和 CSS 原始字节合计减去终端、图片查看器、会话菜单编辑、任务进度、输入状态、计划控制和方案发布分组。这个分项只余 435 字节。下一次引入组件或依赖前先看这部分增量，保持现有限额。旧包兼容资源、从浏览器实际协商获得的字节与干净构建目录应分开计。

### 现有打包过程的短时测量

Chromium，每个条件各三次，以下是工作台出现、健康会话行出现、首条消息出现的中位时间，单位 ms。每个样本都只有一次身份请求。总计 A、B 各 15 个启动样本。两套构建同时进行，执行顺序未为排名安排，不据此判断微小差值有统计意义。

| 合成条件 | A 工作台 / 行 / 消息 | B 工作台 / 行 / 消息 |
| --- | ---: | ---: |
| 快速 | 144 / 190 / 209 | 120 / 149 / 162 |
| 120 ms | 370 / 754 / 889 | 362 / 744 / 877 |
| 150 ms | 414 / 893 / 1,056 | 406 / 893 / 1,064 |
| 150 ms 加慢目标 | 415 / 895 / 1,059 | 415 / 889 / 1,053 |
| 活跃目录先到 | 421 / 899 / 1,065 | 439 / 914 / 1,084 |

B [时间线夹具](../../rust-frontend/tests/timeline-performance.mjs#L464)在桌面与模拟手机各切换 60 次，每组均有 60 次有效订阅，最多一条实时连接。`growth` 取首次和最后一次切换后仍登记的 `setInterval` 数量之差，两组都为 0。手机刷新未重新打开会话。

| 三轮各 20 次切换 | 每轮文档 / 节点 / 事件监听器 | 堆快照，字节 | 首末堆差，字节 |
| --- | --- | --- | ---: |
| 桌面 | 3 / 1,747 / 315 | 7,940,192 / 8,127,548 / 8,340,808 | +400,616 |
| 模拟手机 | 3 / 1,639 / 295 | 7,882,932 / 8,156,592 / 8,372,376 | +489,444 |

每组的三次文档、节点和监听器计数都相同。首末堆差和事件监听器增量均在[固定负载限制](../../rust-frontend/tests/performance-limits.mjs#L5)以内，分别为最多 1 MiB 和 5 个。短样本有堆增长，不能下无泄漏结论。

两组阅读偏移均为 0.375 px，缺口与重复均为 0。各正常发送 100 次，另发送一次模拟回执丢失的输入，总写入各 101。桌面绘制、回显 P95 为 17.1、62.1 ms，手机为 16.6、58.6 ms。没有漏项、重复或空白。短审批确认单样本 A/B 点击至关闭为 4/6 ms。

保留[上一版 500 与 2,000 行交替采样](#fe13-perf-frozen)和更早的回退记录。本次只复用已经产生的指标，未重复上版全矩阵、实体设备或长稳。不要把上一版数据标成此次新测值。

## 联调 017 前端体积复验

2027-01-01。取交接 `7b4db3e5` 的独立副本，分别构建原树及仅含本节优化的副本。两次都用 Node 22.23.5、npm 10.9.9、相同锁定依赖、相同注入值 `VITE_CODEX_RC_BUILD=622b30619b1193ba8b018ed0fb907b541629dc52` 对照，避免构建标识不同干扰测量。该值只用于差异实验。两次 `npm run build` 和 `npm run quality:budget` 均通过，未调整限制、排除项、分组及统计脚本。

| 维度（字节） | 优化前 | 优化后 | 预算 |
|---|---:|---:|---:|
| nonTerminalWithoutTasksRaw | 1,449,365 | 1,439,738 | 1,449,521 |
| nonTerminalRaw | 1,515,762 | 1,506,135 | 1,522,850 |
| 工作台 gzip | 182,051 | 181,991 | 190,000 |
| 工作台含所有间接依赖 | 185,927 | 185,870 | 190,000 |
| 再含控制器 | 197,420 | 197,375 | 200,000 |
| 登录壳 | 87,042 | 87,103 | 90,000 |
| 数学模块含 CSS | 72,746 | 73,057 | 100,000 |
| 完整目录 | 3,300,131 | 3,291,325 | 3,400,000 |

原始预算余量从 156 增至 9,783 字节。最大 JS 是工作台（475,617 字节），其次为按需终端。数学渲染原本因不包含大量 Vue `.value` 访问而跳过属性键复用。现在按每个键本身的使用频次判断，保留原阈值、语法树检查及可选链、源映射、纯第三方块的排除规则。数学脚本原始体积 219,598 → 210,866，代价是 gzip 增加 311、Brotli 增加 357 字节。用户资料改用已有的 WorkspaceModal 统一焦点、遮罩和关闭处理。仅删除没有引用的两处 `--shadow-card` 声明，保留图表内部使用的颜色变量、高亮动态类、八种语法、20 个 WOFF2 字体和按需入口。三个计划图标的尺寸、描边与加载分组不同。保留既有共享错误分类及时间格式，未发现可安全移除的运行依赖。

`test:build-dependencies` 6/6，`test:assets` 12/12，`quality:architecture` 11/11，418 源文件。新增无 Vue 引用的访问语义与缩小断言，KaTeX 的字形、符号和 16 组渲染输出经真实数学入口构建后与锁定包对照。Chromium、Firefox、WebKit 各跑 `tests/startup-assets.mjs <优化前 dist>`、`test:rail-focus`、`node --test --test-name-pattern='chat: streaming Markdown' tests/workspace/chat-refresh.mjs`，三核合计 75 项侧栏焦点检查和三次流式 Markdown、代码、表格、公式及字体加载通过。两套构建分别在桌面、模拟手机上均为登录 15 个文件、工作台 9 个文件，未提前加载任务和 SSH 终端。Chromium 和 Firefox 本次协商的总量 254,372 → 254,557，WebKit 为 284,462 → 284,478。

`node tests/menu-latency.mjs <优化前 dist>` 在同一共享 Linux 主机交替三轮，合成 API。冷开/热开中位数，单位 ms。两版均未丢失输入或额外写入。

| 内核 | 无延迟前 → 后 | 每资源 120 ms 前 → 后 |
|---|---|---|
| Chromium | 47/24 → 53/16 | 314/28 → 308/15 |
| Firefox | 95/45 → 64/41 | 346/47 → 359/51 |
| WebKit | 75/29 → 74/23 | 332/19 → 343/20 |

小样本有快有慢，Firefox 和 WebKit 的延迟冷开分别增加 13 和 11 ms。未新增请求或突破现有预算。不能据此认定所有设备提速或排除长期退化。

> 2027-01-01　本文保留原阶段证据。当前前端产品为 [`5e171cf3`](frontend-017-delivery.md)，请先查看[联调 017 更新](frontend-017-performance.md)。
