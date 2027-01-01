# FE12.1 原 117 条静态项补证

主线和清单 9b68fa976d734ff71ae3ac42d74d9a41b14510c9。冻结基线 0811b40d。补测及代码位置仅对 18cf4a091b7aa601aad2a08fa34fdb489743e0d1 生效，HTML SHA-256 为 fdb16bfb661715da1b0b5e1ef84a476abc33baf72257079d5aa2da73aefbe064。无需启动真实服务或访问用户数据。主线只比较代码，未为本表另跑主线浏览器。

每行包含固定清单编号、主线与当前源码、触发条件、要求、运行观察及证据边界。requirements 的冒号后是成功断言的行号，x 后为执行次数，无 x 表示一次，@ 后为具体分支的结果断言。桌面和模拟触屏由各测试原条件指定。W19 按原 stages.test.mjs 276 至 321 实际 26 次按键、5 次复位核验；新版 Shift 加方向键调整尺寸，旧移动预期单列，不覆盖 W19-491/495/499/503。W09-122..125、251 对应 R51 保持部分。W24-788、794 是合成 ASGI/SQLite 回读和回滚，未验证 Rust。13 条有传输依赖，均不在此升为通过。

已在原仓库的 .local 下使用隔离归档副本，不变更工作树或分支。从已提交复核脚本的仓库根用 Bash 执行以下命令。依赖为仓库锁文件的 Node 22 依赖、Playwright 三核和现有 Python 虚拟环境。为避免其他线程正在写入的资源，实际复验使用已有的同锁文件只读依赖副本。

```bash
set -euo pipefail
umask 077
root="$PWD"
py="$root/.venv/bin/python"
dest=$(mktemp -d "$root/.local/fe12-static-XXXXXXXX")
git archive 18cf4a091b7aa601aad2a08fa34fdb489743e0d1 -- frontend backend tests scripts docs | tar -xC "$dest"
cp scripts/frontend_acceptance/{fe12_static.tsv,fe12_static_*.py,test_fe12_static.py} "$dest/scripts/frontend_acceptance/"
cp -a --reflink=auto frontend/node_modules "$dest/frontend/"
cd "$dest"
mkdir -p private tmp
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}"
export HOME="$dest/private" TMPDIR="$dest/tmp" NO_PROXY=127.0.0.1,localhost,::1
npm --prefix frontend run build
tools=scripts/frontend_acceptance
PYTHONPATH=$tools "$py" -B -m unittest test_fe12_static -v
"$py" -B "$tools/fe12_static_legacy.py" > legacy.json
runs=()
for engine in chromium firefox webkit; do
  "$py" -B "$tools/fe12_static_probe.py" "$engine" > "$engine.log"
  runs+=("$(head -1 "$engine.log")")
done
"$py" -B "$tools/fe12_static_review.py" --legacy legacy.json "${runs[@]}" > fe12-static.jsonl
```

每核 48 题。实际运行拆成两组各 24 题，使用 --groups click plan drag menu revision prefs order sort 与 --groups nav early proof search，导出时同时交给 review。Chromium、WebKit 前组最初在所有子进程成功退出后，将已插入附加断言的四个工作台夹具与未插桩目录比较，导致工具末端报错。原始日志保留。检查器重新生成完整工具、夹具及前端目录，逐字节比对后再查 TAP、各断言及精确分支，不用这两次最外层的退出码作通过依据。重跑使用修复后的基准。

另保留 0811b40d 原题故障。早期保存定位题在 H073 返回前期待历史账号，当前核验期先置空，释放后才恢复，复核见 fe11_reopen.mjs 第 237–280 行。旧偏好超时题在 5.3 秒中止请求并于 8 秒内期待专门超时提示，主线与分支读取限时均为 15 秒，首次超时还会间隔 2 秒重读。该旧题与 117 条无直接编号对应，不将其纳入通过统计。

后续在 `2a6e7260` 单列拖动切换五个编号、H016 省略排序及非法设置的运行结果。这里的 85 / 32 保留在原提交。[14 项具体补测建议](frontend-fe12-remaining.tsv)列出已观察到部分行为、还需核实的条件。
