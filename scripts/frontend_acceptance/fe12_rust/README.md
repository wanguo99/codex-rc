# 隔离配对复验

从前端 Git 仓库只读导出 Rust 和验收脚本。构建使用已经冻结的前端 dist，不执行 npm 安装、打包、推送或部署。要求本地 Python 虚拟环境、Node、匹配锁文件的 Playwright 依赖、Rust 工具链和离线 Cargo 缓存。只对临时目录与回环合成服务运行。不要把参数指向实际服务配置。

## 复用本次隔离缓存

以下命令从前端仓库根目录执行。首次示例重现 FE11 末版，替换 SOURCE 和 FRONTEND 即可配对新的提交。C 组把 PAIR 改为 C，SOURCE 改成主线冻结树，FRONTEND 使用对应主线提交。保留固定 HARNESS 即可核对历史原断言。换了脚本时应另记 HARNESS。名称应保持简短，合成目标使用有路径长度限制的 Unix Socket。

~~~bash
set -eu
umask 077
BASE="$PWD/.local/fe12/rust"
export CARGO_HOME="$BASE/cargo"
export PATH="$PWD/.local/fe11/toolchain/rustup/toolchains/stable-x86_64-unknown-linux-gnu/bin:$PATH"
PAIR=D
SOURCE="$PWD/.local/fe11/q10"
FRONTEND=0811b40ddc0f66ff140390f69662b10f91b983ac
BACKEND=bc1da31e75f139088af9270e4e1139179c645477
HARNESS=0811b40ddc0f66ff140390f69662b10f91b983ac
OUT="$BASE/retest/$PAIR"
.venv/bin/python -B "scripts/frontend_acceptance/fe12_rust/build.py" --repo "$PWD" --source "$SOURCE" \
   --output "$OUT" --target-dir "$BASE/$PAIR/target" --group "$PAIR" \
   --frontend "$FRONTEND" --rust "$BACKEND" --harness "$HARNESS" \
   --modules "$BASE/D/frontend/node_modules" --jobs 12
.venv/bin/python -B "scripts/frontend_acceptance/fe12_rust/run.py" "$OUT" "$OUT/observations" --jobs 2
~~~

- 新一轮换用新的 OUT，不覆盖原有产物。复用私有 target 缓存时，同一目标目录不要同时构建。C/C-rust、D/D-rust 是独立拷贝，与 target/release 中的文件无硬链接。原服务与当前候选的前端静态资源目录都不会被替换。
- build.py 以完整提交核对已跟踪前端与 Rust 源文件，逐件核对 dist、release 依赖路径、二进制内嵌原字节，输出 logs/provenance.json、logs/assets.json 及本地可执行程序。运行过程会再对服务实际取回的原件和编码变体进行比较。
- run.py 默认重放 16 组短测，其中 timeout 真实等待 60 秒。每组使用独立临时实例。附加 --with-entry 可再运行三核空目标 runtime_pair。只跑单项可重复指定 --case appearance12、--case rows、--case sort 等。原始测试不变，链路观测只对独立副本插入前置结果检查，保留原断言。
- 任何断言失败、明确差距、诊断性能力观测或没有报告的测试都会令批次退出 1。看 observations/results.jsonl 中的 code、outcome、observations 和原始断言 ID，不能把 gap、rejected、不同预期或早退当作产品通过。H016 新的单字段 200 会与旧脚本期望 422 形成真实分歧。
- 在无既有目录的机器可用新的私有 CARGO_HOME 和 target 目录、预先安装好锁文件对应的离线依赖。脚本不拉取外部依赖，不访问共享 Codex。不要入库包含本地路径的编译日志、异常栈和二进制。
