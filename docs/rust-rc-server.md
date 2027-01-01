# Rust 命令行服务试用指南

本分支在 `rust/` 中提供独立的 `codex-rc` 程序。可用现有 Web 工作台监控 Codex，从浏览器发送文字、给运行中的任务追加指令、处理人工审批和结构化提问、手动恢复历史及创建会话。请在独立测试账号和新目录试用。正式版的安装、升级和服务管理仍见[部署指南](getting-started.md)。

| 运行 RC 的系统 | 构建目标 | 本机 SSH 账号 |
| --- | --- | --- |
| Linux x64 | `x86_64-unknown-linux-gnu` | 普通账号可独立授权，RC 进程账号需要指定 Web 所有者 |
| Windows x64 | `x86_64-pc-windows-gnu`，本机可用 MSVC 工具链构建 | 仅限启动 RC 的当前账号和指定 Web 所有者 |
| macOS Apple Silicon | `aarch64-apple-darwin` | 可连接多个普通账号，RC 进程账号需要指定 Web 所有者 |

三个构建目标共用 Linux、Windows 和 macOS 的 SSH 连接代码。本轮在 Linux 上构建和运行隔离测试。Windows 与 Apple Silicon 已用 0.0.5 工作台进行交叉编译，Apple 使用 Zig 补充链接，仍待官方 SDK 构建及两平台原生实机验收。此前 Mac 试用包的最低系统标记为 macOS 13.0。两端试用包均未做开发者签名或公证。此阶段没有桌面窗口、安装器、Intel Mac 构建和旧库接管。不要拿试用程序替换生产服务。

**与 0.0.5 工作台的兼容性**　Rust 试用程序版本仍为 0.0.4。原版 `ee625a36` 的完整设置保存已从 HTTP 422 恢复为 200。单目标及跨目标排序、触摸和键盘操作、冲突回滚、跨设备通知见 [P5 验收](progress/backend-p5.md)。已知差异包括损坏的操作批次在 Rust 返回 404，Python 仍可能返回成员。原始记录见 [P0](progress/backend-p0.md)、[P1](progress/backend-p1.md)、[P2](progress/backend-p2.md) 和[主线增量](progress/backend.md#main-9b68fa97)。

## 首次启动

在普通用户终端运行。不要使用 root、管理员提权终端或把首次启动的输出重定向到日志。程序内置 Web 文件，运行时无需安装 Node.js、Python、Rust 或 Docker。带有平台后缀的二进制可按以下名称放入单独目录。

**Linux 或 macOS**

```bash
./codex-rc --data-dir ~/.codex-rc-rust-test
```

**Windows PowerShell**

```powershell
.\codex-rc.exe --data-dir "$HOME\.codex-rc-rust-test"
```

也可以从第一次启动就用 `-c` 读取[示例配置](../examples/rust-rc.toml)。尤其需要手机访问时，先配置下文的 `lan_host`。相对路径按 TOML 文件所在目录解析，`--data-dir` 按当前工作目录解析。两者同时出现时必须指向同一目录。

仅指定 `--data-dir` 时会读取该目录内的 `central.toml`。该文件须由当前用户独占，内容无效时启动中止。显式 `-c` 优先，程序不会合并两份配置。可用 `origins` 指定受信任的 HTTPS 来源列表，禁止路径、用户信息和通配符。列表会替换两个默认回环来源，请显式保留需要的入口。启用的局域网地址会自动加入。

1. 让程序创建一个全新目录，或使用当前用户独占且仅含私有 `central.toml` 的目录。再次启动时程序检查目录权限、标记、数据库版本和密钥，拒绝打开 Python 服务的数据。
2. 首次启动会显示 Web 所有者 UUID、仅显示一次的 `admin` 初始密码和 HTTPS 证书的 SHA-256 指纹。请私下保管这些信息。在浏览器中核对证书后访问 `https://127.0.0.1:6202/login`，登录后按提示更改密码。端口占用时启动失败，不自动换端口。
3. 按 `Ctrl+C` 停止 RC。按下面步骤添加已核实的 SSH 主机公钥和授权，再用相同目录启动。停止 RC 会关闭它自己的连接，原终端的 Codex 继续运行。
4. 用「连接管理」添加设备，输入 SSH 系统账号和凭据。Web 登录与系统登录相互独立。通过 SSH 认证和原生账号核验后，工作台会显示该目标的会话。

若首次启动中断，请保留原目录和文件，在交互终端使用相同配置重新运行。程序用 `.rust-init-v1` 和 `.rust-ready-v1` 核对初始化阶段、密钥及已提交的数据库镜像。已写入的密钥和已创建的管理员会保留。管理员创建后若初始密码尚未显示就中断，下次不会重印或重设密码。待初始化完成后停止 RC，再按下文创建应急管理员。请勿删除标记或借用 Python 工具打开该目录。

从较早的 Rust 构建试用新版前，先停止对应的测试实例，在私有位置备份程序和完整专属状态目录。P2-03 增加会话删除标记，P3-05 增加异步问题关闭标记，P4-02 增加加密的阶段记录。P5 陆续增加菜单、勿扰归属、终端状态、计划阶段顺序、手机左滑目标与聊天按钮。新版在核验主库和个人库结构后，在启动事务中将原有 Rust 个人库从版本 0～7 升至 8，保留外观、阅读位置、计划、关闭与删除记录。`--check` 只核验，不升级。旧程序拒绝新版个人库。需要回退时，保留新版目录，改用旧程序和升级前成套备份。

假设将示例复制为当前目录的 `rust-rc.toml`，可以用以下命令检查和启动。Windows 将程序名换为 `.\codex-rc.exe`。

```bash
./codex-rc --package-info
./codex-rc --list-stubs
./codex-rc -c rust-rc.toml --check
./codex-rc -c rust-rc.toml doctor
./codex-rc -c rust-rc.toml
```

已初始化的 Rust 专属目录支持 `--check` 和 `doctor`。前者验证可启动条件，后者只读检查主库完整性、外键、个人库、凭据保管、证书与私钥，并向配置端口发出两次回环 HTTPS 请求。存活与就绪的等待时间各为 3 秒，服务已停时仍会显示离线诊断。两条命令均不发起 SSH 登录。

### 检查密钥版本与独立恢复密钥

在停止的 Rust 副本上使用明确路径。若数据库带有活动的 WAL 等伴随文件，先通过受支持的快照流程生成一致副本，保留原始数据和伴随文件。查看版本时不会读取密钥内容。

```bash
./codex-rc --version
./codex-rc key-status --database "$STATE/central.sqlite3"
./codex-rc backup-keys --backup-dir "$SNAPSHOT" --recovery-key "$KEY"
```

`backup-keys` 验证私有目录内的格式 1 封套及对应主库。仅在独立离线工具已于 `$STATE/backups/` 下创建私有暂存目录并放入同一实例的完整主库副本后，才使用 `--data-dir "$STATE" backup-keys --backup-dir "$STAGE" --seal`。首次建立的 `$STATE/backup-key` 应另行保管。存在旧备份而密钥丢失时停止操作，避免误以为新密钥能读旧备份。封套验证不替代恢复演练。

管理员能否看到更新控制项取决于当前身份和 Rust 专属策略。托管模式须明确列出管理员 ID。仅开启便携检查时不能执行安装。公共就绪探针需要可用管理员，详情和负例见 [P6-01](progress/backend.md#p6-01)。

### 在线快照和离线轮换

用服务所有者账号在私有目录内执行。以下 `$STATE` 和 `$SNAPSHOT` 都是绝对路径，后者是成功结果中 `backup` 对应的 `$STATE/backups/` 子目录。运行中的 RC 可以继续处理请求。

```bash
./codex-rc backup --database "$STATE/central.sqlite3"
./codex-rc verify-backup --backup-dir "$SNAPSHOT" --recovery-key "$STATE/backup-key"
```

程序分库使用 SQLite 在线备份接口，每批 128 页，每库最多 60 秒。Rust 主库和个人库各自一致，两者的快照时刻可能不同。主库沿用格式 1 封套，Rust 另外核对个人库。发布前重新比对原始密钥和暂存文件，在独立目录验证恢复，然后以新名称发布。验证或轮换检查失败时保留旧快照。备份、恢复密钥和旧程序分开保管，另行保存原配置与证书。发现存储损坏时不要替换现场文件。

轮换 Web 会话密钥前停止该测试实例，先运行 `key-status`。将查询到的当前版本赋给 `$VERSION`。

```bash
./codex-rc rotate-web-sessions --database "$STATE/central.sqlite3" --from-version "$VERSION"
```

首次成功会撤销原设备和登录。旧版本号仅可重试紧邻的一次轮换，返回零次新增撤销。原安装根密钥和已加密的 SSH 材料不随 Web 轮换更换。正常运行时 `operational-central.json` 每 15 秒更新，只有进程、时间和汇总计数。日志提示观测写入失败时检查私有目录权限与空间。

### 分批轮换 SSH 凭据密钥

仅对停服的 Rust 合成实例执行。先核验独立备份和恢复密钥，从 `key-status` 取得 SSH 凭据库的当前版本 `$VAULT_VERSION`。每批可选 1～1000 项，默认 100。

```bash
./codex-rc rotate-vault --database "$STATE/central.sqlite3" --from-version "$VAULT_VERSION" --batch-size 100 --one-batch
```

`remaining` 非零时仍处于轮换中。用相同起始版本续跑，去掉 `--one-batch` 可以继续到完成。旧密钥迁移窗口为 24 小时，到期暂停。核对原密钥和待生效密钥后，可追加 `--renew-window` 明确续期。全部密文复查成功才切换主密钥。保留现场，不手动删除待生效文件。确认 `complete` 且版本已递增，再核对登录与保存的连接。

### 暂存恢复目录

先预演，再选取备份目录之外尚不存在的私有路径 `$NEW`。下面使用 Rust 快照，不启动服务。

```bash
./codex-rc stage-restore --backup-dir "$SNAPSHOT" --recovery-key "$KEY" --dry-run
./codex-rc stage-restore --backup-dir "$SNAPSHOT" --recovery-key "$KEY" --restore-dir "$NEW"
./codex-rc inspect-restore --restore-dir "$NEW"
```

如需在独立副本预演结构升级，给暂存命令增加 `--upgrade-schema`，来源必须已有结构 18 的撤权记录。原版 Python 的结构 25 中央快照需要显式 `--python-backup`，只对已确认来源的独立合成快照使用。不能用该参数忽略 Rust 个人库缺失。正式暂存会撤销旧登录、设备、推送和一次性材料，并将未确认的写入隔离为未知状态。`authorization` 为 `isolated` 时禁止启动，配置和 TLS 需另行核验。

### 离线准备旧版副本

仅对停服的合成副本使用。首个参数须为 `prepare-upgrade`，两个目录都是绝对路径。来源限主库结构 21～24，目标必须是来源之外、父目录已存在的新位置。

```bash
./codex-rc prepare-upgrade --data-dir "$SOURCE" --restore-dir "$NEW"
```

此命令持有旧版实例锁，在源目录建立可独立验证的备份，必要时首次建立恢复密钥。它另行复制个人库，读取已提交的 WAL，升级暂存主库至 25，撤销副本设备和一次性材料并核对授权。失败时保留已通过验证的回退备份。正常启动只接受已核验的 Rust 状态。新目录仍保留旧版格式及隔离检查点，未完成后续显式导入和授权放行前不能用它启动服务。返回 2 表示用法不符，业务检查失败返回 1，均无成功报告。

成功时标准输出只有一行紧凑 JSON。`sourceSchema` 和 `schema` 分别给出源、目标结构，`personalCopied` 表示有无实际复制个人库。`backup` 是 `$SOURCE/backups/` 内的单个目录名。先在原版环境核验这份回退备份，另存恢复密钥。报告应同时包含 `authorization=isolated`、空的 `conflicts` 和五项均为零的 `changes`。不能把准备成功当作已放行。再次准备必须另选新目录。

在断网验证环境运行 `bash scripts/verify-rust-container.sh --binary "$RC" transfer upgrade_rehearsal`，其中 `RC` 指向待测的 Linux 单文件。自动升级演练的分流比命令本身更窄。结构 25 只确认版本，24 在备份和试恢复后调用 `prepare-upgrade`，保留两份经核验的备份。21～23 用无个人库的合成样本，从单份备份显式执行 `stage-restore --upgrade-schema`。跨结构路径都要重新预览、显式应用、确认放行并复核来源未变。首次备份默认调用原版 Python 维护 CLI。如另有受信的旧版 Python 可执行程序，可在同一隔离环境运行 `scripts/rust_upgrade_rehearsal.py --replacement "$RC" --previous "$OLD"`。脚本不接收外部数据库，不启动服务。

要在 Linux x64 同时验证旧程序和替换程序，可以运行 `bash scripts/verify-rust-python-upgrade.sh verify "$RC"`。它仅在私有副本中从冻结参考 `ee625a36` 重建原版 Python 单文件，再于另一断网容器分别运行旧版备份和 Rust 离线维护。构建、旧程序和合成数据库随测试清除。需要与参考 `requirements.lock` 一致的隔离 Python 3.13 依赖。

优先使用已缓存的 `codex-rc-rust-builder:1.101.0-python`。缺失时，可用 `bash scripts/verify-rust-python-upgrade.sh image "$WHEEL_DIRECTORY"` 从原 Rust 镜像增加一个只含五个公开 wheel 的通用缓存层。`WHEEL_DIRECTORY` 提供 [原版探测构建清单](../requirements-package-probe.txt) 中适用 Linux x64 的五个锁定版本，文件名和 SHA-256 由[验证脚本](../scripts/verify-rust-python-upgrade.sh)在构建前及容器内各核对一次。该入口不下载依赖，不向镜像加入项目文件。首次构建记录为 `sha256:a75a40c4d6db9136de276a0210133914fe32741e7d4c78a927b840131fe0b799`，重建时另行核对父层和五个摘要。

### 合成跨环境移交

`bash scripts/verify-rust-transfer.sh "$RC" "$(git rev-parse HEAD)"` 用两个断网 Linux 容器分别生成、接收一次性合成移交包，要求程序和内嵌 Web 与指定提交一致。接收方只读挂载包，从发送回执独立取得 SHA-256。此处显式允许同系统演练。回执列出两端平台、程序摘要和验证项，同系统结果不能作为另一平台的实机证据。

在独立隔离环境之间使用 `scripts/rust_transfer.py source "$PACKET" --binary "$SOURCE_RC" --commit "$COMMIT"` 和 `scripts/rust_transfer.py destination "$PACKET" --binary "$TARGET_RC" --commit "$COMMIT" --sha256 "$DIGEST"`，分别用本平台的 Python 和 Rust 可执行程序。设置私有临时目录及 `PYTHONPATH=backend`，使用同一完整提交。同系统演练需在接收时追加 `--allow-same-host`。仅使用脚本生成的合成库。包内含测试恢复密钥，须私密传送并在演练结束后清除，不能写入仓库或日志。核验旧登录、已撤权对象和未决写入后丢弃副本，不切换服务目录。

### 显式导入 Python 合成副本

只在隔离环境操作已停服的测试副本。正常启动始终只接受 Rust 专属状态目录。导入命令不启动 Python，也不改变配置中的运行目录。与 `prepare-upgrade` 分开演练，直接以已核验的 Python 原始副本为来源。不要把尚未放行的暂存目录用作来源。

下列命令的 `$SOURCE` 是结构 21～25 的独立 Python 副本，`$NEW` 是原目录之外尚不存在的私有目标。两个路径均须为绝对路径。先备妥原版程序、完整来源及独立恢复材料，确认没有其他进程使用这些目录。

```bash
./codex-rc import-python --data-dir "$SOURCE" --restore-dir "$NEW"
./codex-rc inspect-restore --restore-dir "$NEW"
./codex-rc reconcile-restore --data-dir "$SOURCE" --restore-dir "$NEW"
```

检查返回的 `sourceSchema`、`schema`、`personalCopied`、`backup` 和 `authorization`。结构 21～24 有提交中或待确认的操作时拒绝升级。结构 25 按直接恢复规则保留操作号，将仍未确定的结果标为未知。个人库独立转换，保留已提交的 WAL 内容。来源没有个人库时创建空的 Rust 个人库，`personalCopied` 为假。旧设备、旧登录和一次性授权在新目录失效。

导入产生的旧版中央快照位于 `$NEW/python-rollback/backups/` 下，子目录名见 `backup`，配套密钥是 `$NEW/python-rollback/backup-key`。该快照只包含旧版中央库。保留原始副本及个人库，分别私密保管回退材料和密钥。未经复核不要修改新目录内的数据库、密钥、`rust-preview-v1` 或 `rust-import-v1`。导入校验记录将本次目标的两份库和密钥绑定到原身份。

预览只读对账。出现冲突时退出 1，保留隔离与报告。确认来源仍为最新授权依据，核对 `changes` 和空的 `conflicts` 后，才可在两边都停服的条件下明确放行。

```bash
./codex-rc reconcile-restore --data-dir "$SOURCE" --restore-dir "$NEW" --apply
./codex-rc inspect-restore --restore-dir "$NEW"
```

应用时重新比较两库，在同一事务中合入撤权和账本变化，复核无剩余差异后才将检查点改成 `released`。放行不会自动启动服务、改写来源或切换路径。先核验独立的 TLS、配置和授权，再用 Rust 程序指向已放行的新目录并重新登录。回退时先停止新实例，核对两个目录在切换后的写入及撤权，保留原始副本，用原版程序在独立位置验证对应的旧版备份，避免重放未确定操作。

### 登记托管更新

在独立 Linux x64 试验安装中，`$ROOT` 应包含已核验的 `codex-rc`、`config` 和已初始化的 `state/central`。安装目录与用户单元暂存目录 `$UNITS` 应由当前用户独占。以下命令写入仅限当前用户的更新单元和计时器，默认不激活。可多次传入 `--admin`，每个账号必须仍是有效平台管理员。

```bash
"$ROOT/codex-rc" --install-github-update --root "$ROOT" --unit-dir "$UNITS" --admin "$ADMIN" --channel stable
```

可选通道为 `stable` 和 `preview`。指定 `--local-publisher` 时要有相应 `config/binary-publishers/<名称>.source` 和 `.pem` 文件，分别保存私有候选目录的规范绝对路径和 Ed25519 验证公钥。登记将来源、名称和公钥绑定。重新登记须明确管理员，旧候选与自动授权会清空。活动任务和未完成的程序切换都会阻止登记。工作台投递以操作号核对原用户、动作和目标。状态为排队时仍须查看后续回执。单独运行 `update-worker --root "$ROOT"` 会按策略尝试访问固定发布源。验收只在断网命名空间进行，不激活实际用户单元。

定时检查同时核验本地与 GitHub 候选，只比较已验签且匹配当前安装的版本。同版本优先 GitHub。自动安装须有管理员显式委托，每次尝试先写入策略修订和清单摘要，再核验管理员状态。注销浏览器不会撤销该委托，撤销管理员权限、变更策略或登记将阻止沿用旧授权。手动查新不会连带执行自动安装。下载只允许固定发行源及受限跳转，按实际接收字节报告进度。这里的远端交互由断网合成响应验证。

### 只读巡检和恢复预演

在合成实例运行期间使用私有配置。巡检以 JSON 输出可用性、实例锁、运行指标、扫描和事件流停滞、失败连接、未核对的未知写入、证书余期及最近完整备份的时间。出现告警或观测不完整时退出 1。报告不包含目标、正文和凭据。只有 Linux 支持读取进程锁的持有者。

```bash
"$RC" -c "$CONFIG" monitor --cert-days 30 --backup-hours 24
"$RC" backup --dry-run
"$RC" verify-backup --backup-dir "$SNAPSHOT" --recovery-key "$KEY"
```

预演备份只显示计划。独立恢复验证在私有位置解封并检查数据库，不放行恢复副本。备份仍须私有保管，密钥封套不加密库内所有数据。

### 核对运行版本和更新来源

`--export-public-assets "$NEW_DIR"` 将本程序的公开资源导出到全新目录，不打开用户状态。`-c "$CONFIG" --probe-service` 逐个访问配置的 HTTPS 来源，使用配置证书核验资源、就绪和匿名接口边界，不读取 Web 凭据。只在全部来源均为隔离测试地址时演练。构建与校验方法见 [Linux 候选](rust-rc-linux.md) 和[私有核验](rust-rc-linux-verify.md)。

Linux 便携版只检查发布和显示提醒。可用 `CODEX_RC_UPDATE_CHECKS=0` 关掉后台查新。托管版另需绑定发布者、签名公钥和管理员。手动安装前会重新核对请求者的会话、设备、权限和目标。以下只验本地发布者的候选，不执行切换。

```bash
"$ROOT/codex-rc" verify-update --root "$ROOT"
(cd "$ROOT" && ./codex-rc publish-local --publisher "$PUBLISHER" --check-only)
```

第一条验证清单、签名、归档、内嵌资源、前版及目标程序。第二条还要有对应的受管用户服务和空闲实例。私有候选必须经过独立的签名程序，见 [签名与独立复验](../scripts/rust_release_sign.py)。[固定入口模板](../examples/rust-publish) 接受安装器确认的调用者和固定动作。可用 [入口安装工具](../scripts/rust_shared_release.py) 的 `rehearse` 在空目录检查模板与策略，本次验收不安装系统入口。正式授予系统权限前需另行审查。

管理员在原版 Web 点击更新时，GitHub 来源提交所见的完整版本。本地来源展示提交的前八位，实际请求绑定完整提交。候选改变、不可安装或通道不匹配时须重新检查。工作器在执行前继续核对当前程序、签名清单、授权和通道。重复提交同一操作号不会把已排队任务改到另一个清单。

切换要求 `config/central.toml`、`codex-rc-rust.service` 和已核对的服务进程。停服后持实例锁再次检查授权与在途操作，建立并验证恢复备份，原子换包。若新程序无法通过探测，工作器核对并尝试恢复旧程序。留下进行中的事务时，先核对程序、状态与备份，不直接重试或删除记录。

工作器在换包期间持有新旧程序的只读文件句柄。停服后、替换前、启动后、回退与清理前都核对文件身份。若同名文件被另一份内容相同的文件替换，或数据库结构已经改变，自动回退可能不安全。保留 `publish-transaction.json`、现场程序和独立备份，核对已验证摘要与事务阶段后再处理。仅在旧程序重新启动并通过验收后才报告回退成功。

在受管目录内以已安装程序执行 `--probe-service` 时，另看 `switchLog` 和标准错误中的 `RC_SWITCH_LOG` 摘要。程序只核对最近一次匹配的切换记录和用户服务日志，最多 500 条，不返回日志正文。摘要为 `clean` 表示这个窗口未见告警，`diagnostics` 给出分类计数，`unverified` 表示证据不足。服务探测通过不代表日志核对通过。普通便携程序没有该字段。

### 离线管理 Web 管理员

在运行 Rust 服务的普通系统账号下操作。先停止对应的 RC 实例，核对 Rust 专属目录。以下命令分别用于三种场景，不需要依次执行。

```bash
./codex-rc --data-dir ~/.codex-rc-rust-test init-admin
./codex-rc --data-dir ~/.codex-rc-rust-test transfer-platform-admin --from-user former --to-user successor
./codex-rc --data-dir ~/.codex-rc-rust-test recover-platform-admin --new-user emergency
```

- `init-admin` 仅用于首次初始化。在交互终端选择用户名，按配置手动输入两遍密码或生成一次性初始密码。推荐使用独立的强密码。只有显式初始化时的默认管理员可使用默认初始口令。使用该口令登录和首次改密时，配置了 `lan_host` 就必须直连该局域网入口，未配置时则要求仅允许回环来源并直连回环入口。
- 交接前将 `former` 和 `successor` 换成当前管理员及已改密的接任者。交接会撤销双方登录和相关票据，保留各自工作区。交接完成后两人都须重新登录。
- 应急恢复会创建全新的管理员，不能覆盖已有账号。将 `emergency` 换成未使用的用户名。在交互终端私下收好仅显示一次的临时密码，登录后立即改密。

这三个离线命令也接受显式的 `CODEX_RC_CENTRAL_DIR`。若同时提供多个目录设置，它们必须一致。正常服务启动仍需显式指定 `--data-dir` 或配置文件中的 `config_dir`。

### 配置优先级和 HTTP 限制

支持的环境变量优先于同名 TOML 配置，例如 `CODEX_RC_PORT`、`CODEX_RC_ORIGINS` 和 `CODEX_RC_HSTS_SECONDS`。环境变量中的相对路径按启动目录解析。服务启动时请始终用 `--data-dir` 或 `config_dir` 指定 Rust 独立目录。如果环境中已有 `CODEX_RC_CENTRAL_DIR`，它必须与显式目录一致，不能单独选择运行库。仅允许原有的 `central` 声明，旧模式和 Local 直连配置会阻止启动。

`hsts_seconds` 的范围为 0 至 63072000 秒，默认 0 时不发送 HSTS。普通写请求最多 128 KiB，消息请求最多 18 MiB。部署信息中的 `messageLimits` 反映实际设置。可通过 `max_message_chars` 降低文字上限。工程文件按部署上限单独检查，请先接入会话并核对工作目录。

### 登录与公开注册

每个进程同时执行至多两项口令计算。每分钟按用户名、来源、全局分别限制 8、20、40 次登录尝试。首次成功登录可在签发设备时更新旧口令摘要。

默认关闭公开注册。仅在允许所有可访问登录页的用户创建账号时，才将 `public_registration` 设为 `true` 或设置 `CODEX_RC_PUBLIC_REGISTRATION=1`。访问 `/?register=1` 打开注册表单。请私下保存仅显示一次的恢复码，注册后需要自行登录。新账号只有独立的空工作区，接入目标仍需授权。注册每分钟同一来源最多 5 次，全服务最多 20 次。自助找回单独计数，每分钟同一来源或同一账号最多 5 次，全服务最多 20 次。

登录后，在用户资料中设置恢复码、辅助问题或同时启用两项。管理员必须保留恢复码。忘记密码时，在登录页选择「忘记密码」，选择与设置一致的恢复方式。联合方式必须同时提供恢复码、问题和答案。新密码不能与原密码、用户名或找回答案相同。成功重设后，旧设备和已用的找回方式都会失效。请用新密码登录并重新设置找回方式。

### 停止服务

前台运行时使用 Ctrl+C。Linux 服务管理器也可向 RC 进程发送 SIGTERM。服务停止接收新连接，给在途 HTTPS 请求保留 5 秒宽限。已经发送的操作可能在此期间完成，重新登录后请按原操作 ID 核对回执。停止 RC 只关闭 RC 的客户端，不会向共享 Codex 后台发送停止、重启或中断指令。

普通停服不显示更新提示。独立程序识别到同一运行文件的旧版本链接和已准备好的发布事务时，才会尝试向仍获授权的工作台发送更新通知。通知最多等待 350 毫秒。此行为不提供自动安装或正式发布入口。

### 本机审计

服务启动时读取 `CODEX_RC_AUDIT_DAYS`（1 至 3650，默认 30）和 `CODEX_RC_AUDIT_CAPACITY`（100 至 1000000，默认 10000），按时间和数量裁剪审计记录。调低任一限制前请先核对保留需求。`--check` 只校验配置，不应用新策略。

部署所有者可在本机使用只读命令导出一页脱敏记录。指定已初始化的 Rust 专属库，不能与 `-c` 或 `--data-dir` 混用。导出仍含操作时间、结果和匿名标识，应按私有数据保管。

```bash
./codex-rc export-audit --database ~/.codex-rc-rust-test/central.sqlite3 --limit 100
```

翻页时沿用上页的 `stream` 和 `nextAfter`，分别传给 `--stream` 和 `--after`。有事件时还可用 `--last-event` 传入末项的 `eventId`。遇到 `retentionGap` 须标记历史缺口。只读导出接受具备 Rust 私有标记和所需审计表的结构版本 15 至 25，版本 22 起必须有批次成员表。服务及 `--check` 仍要求版本 25。

### 离线核验 SSH 凭据库与 Socket 归属

先停止对应的 Rust 实例，并核对专属状态目录。常规首启会初始化凭据库。对于已完成初始化、凭据库为空的 Rust 实例，可单独初始化或核验密钥。已有验证标记或密文时必须使用原密钥。密钥丢失、密钥不匹配或轮换未完成时命令会拒绝继续，请保留状态和私有备份。

```bash
./codex-rc --data-dir ~/.codex-rc-rust-test init-vault
```

可只读核对现有登记与 Socket 清单的对应关系。省略两个文件参数时使用当前已激活清单。提供文件时两者必须同时指定。命令不会发起 SSH、更新绑定或激活新清单。

```bash
./codex-rc --data-dir ~/.codex-rc-rust-test check-socket-owners
./codex-rc --data-dir ~/.codex-rc-rust-test check-socket-owners --inventory ./socket-owners.toml --known-hosts ./known_hosts
```

### 离线激活归属策略与核准 Linux 目标

服务停止后，先运行上面的只读检查。确认归属清单与冲突项后再激活。激活会禁用有冲突的旧绑定及目标，不把绑定转移给新所有者。核准时使用有效 Web 用户名、数字地址、SSH 账号和已独立核对的 Ed25519 主机公钥文件。以下为文档示例，需按隔离环境替换。

```bash
./codex-rc --data-dir ~/.codex-rc-rust-test activate-socket-owners --inventory ./socket-owners.toml --known-hosts ./known_hosts
./codex-rc --data-dir ~/.codex-rc-rust-test approve-target --user worker --address 192.0.2.10 --port 22 --linux-user worker --host-key-file ./host_ed25519.pub
```

可用 `--label` 指定名称，特殊的固定路径通过 `--socket-path` 明确指定。命令独占 Rust 实例，不发起 SSH 连接。核准后返回批准标识并移除对应的本人待办。尚未核准的申请可由申请人撤回。在非直接登记模式下，登录本人账号可在连接管理中选择「添加已核准连接」。认领只创建获授权的离线设备，随后须在详情中通过 SSH 验证。重复认领不会添加第二个设备。

### 离线撤销 SSH 批准

部署者可在 Rust 服务停止后运行 `./codex-rc --data-dir ~/.codex-rc-rust-test revoke-target APPROVAL_ID`。将 `APPROVAL_ID` 替换为核对过的批准 UUID。操作会禁用绑定及其已认领的目标，旧批准不能重新启用。重复撤销不会再次记账，未知编号、目录正在使用或审计写入失败时拒绝操作。该命令不会启动 SSH。

## 配置 SSH

即使目标与 RC 在同一台机器上，也需要 SSH 服务、已核实的 Ed25519 主机公钥、系统账号认证以及目标账号可使用的 Codex CLI。新建时浏览目录需要该账号能访问 SFTP。目标端先确认既有终端使用的是共享 App Server。RC 只接入该后台，不直接打开本机控制 Socket。

### 登记主机公钥

请通过目标设备本机控制台或可信管理员取得并核验 `ssh_host_ed25519_key.pub`。按目标平台写入独立的 UTF-8 文本文件，每行包含 IPv4 地址与端口、公钥类型、Base64 公钥。示意中的占位符需要替换。

```text
[127.0.0.1]:22 ssh-ed25519 <核实过的公钥内容>
```

在首次创建的状态目录内新建这些文件，使用 `known_hosts.linux`、`known_hosts.windows`、`known_hosts.macos` 中实际需要的文件名。Linux 和 macOS 将权限设为 `0600`。Windows 请直接在该目录创建文件，继承该目录的私有 ACL。不要写入私钥、指纹摘要、SSH 登录密码或 Web 密码。

在示例配置中启用相应字段。每个 SSH 端点只能属于一个平台，同一 Mac 的多个账号共用一个端点。

```toml
ssh_direct_only = true
macos_ssh_known_hosts = "~/.codex-rc-rust-test/known_hosts.macos"
```

Linux 试用版还读取当前进程用户的 `~/.ssh/known_hosts` 与系统的 `/etc/ssh/ssh_host_ed25519_key.pub`。系统公钥仅用于回环检查。用户文件接受确切或哈希匹配，通配项不授予权限。部署指定的固定公钥优先。同服务账号仍须单独授权。

连接远端设备时可以用相应的 `ssh_known_hosts`、`windows_ssh_known_hosts` 和 `macos_ssh_known_hosts`。仅对明确允许的私网，可选用 `ssh_auto_first_use_networks`，允许远端 SSH 22 端口首次确认。`ssh_first_use_networks` 仅限 Linux。首次确认先展示主机指纹，在另一可信渠道核对并选择正确系统后，RC 才进行 SSH 凭据认证。确认绑定当前 Web 账号、工作区、设备、目标端点和系统账号，有效期两分钟，使用后失效。本机必须预置公钥，不能走首次确认。

服务重启后仍按当前网段和平台复核已确认的公钥。同一地址从 Windows 调整到仅允许 Linux 时，需要单独确认 Linux 主机公钥。已有 Windows 记录不会被覆盖。主机公钥与当前固定值不符时，认证前即停止。

**用主线工作台连接 Mac 前，请先登记 Mac 的主机公钥。** 目前工作台的平台提示和首次确认选项仅列出 Linux 和 Windows。已核验的 Mac 仍从「新增 SSH 连接」填写地址、端口和账号。Rust 根据该端点已有的 Mac 公钥绑定，使用 Mac 代理和固定的 `macos-default`。如果出现需要手选系统的指纹确认框，请取消并检查公钥配置。不要将新 Mac 确认为 Linux 或 Windows。主线的复制终端恢复命令功能暂不识别 Mac 默认端点。

### 允许启动 RC 的系统账号

默认拒绝访问运行 RC 的系统账号。若要开放，除本机平台的主机公钥文件外，还要在示例中同时指定 Web 所有者、回环 SSH 端点和固定控制 Socket。以下是 Windows 的配置片段。将 UUID 换成指定 Web 账号的实际 ID，初始管理员的 ID 在首次启动时显示。

```toml
windows_ssh_known_hosts = "~/.codex-rc-rust-test/known_hosts.windows"
self_ssh_owner_user_id = "00000000-0000-0000-0000-000000000000"
self_ssh_endpoint = "127.0.0.1:22"
self_ssh_socket = "windows-default"
```

- **Windows** 使用 `windows-default`。本机仅允许启动 RC 的用户，按 SID 校验，仍须 SSH 认证。目标端须能在 SSH 非交互环境中运行 `cmd.exe /d /c codex app-server proxy`。可使用 npm 或独立 CLI，需确保 SSH 账号的 PATH 能找到 `codex`。
- **macOS** 将字段换成 `macos_ssh_known_hosts` 和 `macos-default`。远程登录须允许相应的测试用户。普通账号无需服务账号授权。一个 Web 账号可分别添加多个系统账号，多个 Web 账号也可分别验证同一普通系统账号并共享其原生会话。各自保存的凭据、目标和设备独立。Mac 使用 SSH 执行固定的 `codex app-server proxy`。
- **Linux** 使用 `ssh_known_hosts` 和实际的控制 Socket 绝对路径。普通账号使用 `/home/<login>/.codex/app-server-control/app-server-control.sock`。SSH 服务须允许打开指定的 StreamLocal 通道。

本机均使用回环地址。RC 在 SSH 认证后再核验实际 UID 或 SID。管理员角色不会授予其他用户目标的访问权。首版登录名限 1 到 64 个 ASCII 字符，以字母或下划线开头，后续可用字母、数字、点、下划线和短横线。暂不支持域名、域账号写法及带空格的登录名。

如果 Linux 端的 SSH 认证成功但固定 Socket 通道仍被拒绝，请让服务管理员核对目标账号的有效转发策略。经隔离测试，OpenSSH 10.0p2 在开放 StreamLocal 的同时配置 `AllowTcpForwarding no` 或 `PermitOpen none` 时，仍可能拒绝指定路径。可参考 OpenSSH 的[通道请求检查](https://github.com/openssh/openssh-portable/blob/V_10_0_P2/serverloop.c#L413-L450)和[路径权限检查](https://github.com/openssh/openssh-portable/blob/V_10_0_P2/channels.c#L4606-L4642)。RC 不会替用户修改 sshd 配置或绕过 SSH 访问本机 Socket。

### 凭据、会话与恢复

- 服务共用 128 个 SSH 连接名额，在线连接、正在验证的连接和正在登记的新目标都会占用。已登记目标每五分钟允许 4 次普通验证，自动恢复另计 5 次。超额会返回等待时间。重复查询连接状态不会拨号。
- SSH 密码可单次使用，只有明确勾选记住且连接验证成功后才加密保存。一次性的 OpenSSH Ed25519 私钥可以使用口令解锁。私钥和口令只用于本次认证。已支持查询凭据元信息、更新或忘记已保存的密码、创建加密保管的连接专用 Ed25519 密钥以及仅登记已有公钥。单独登记公钥无法用于签名。将生成的公钥通过已授权的管理方式配置到目标 SSH 账号后，可在连接详情选择专用密钥验证。旧版本或仅有公钥的凭据不可用于专用密钥连接。准备更换时生成独立的候选公钥，重复准备会返回同一个候选，当前密钥仍可用。请在目标账号授权候选公钥，再点击验证。SSH 和 Codex 目录核验都成功后才替换现用密钥。若验证失败，可以继续使用原密钥。取消会停止这个候选的在途验证，随后重新准备将得到新标识。交互式 SSH 终端仍待验证。
- 通过已保存凭据重连时，以最近成功验证时间为界，优先使用已保存密码，其次使用符合条件的专用密钥。新生成但尚未验证的密钥不会触发恢复。首选凭据无法读取时停止本次尝试。卡片提示缺少可用凭据时，可在同一目标的详情中重新验证。自动恢复正在等待时可以手动连接，手动请求成功登记后会取消原等待。
- 手动连接、登录和设备认证的工作台 WSS 恢复优先复用已有共享后台。仅当固定探测确认标准路径的默认 Socket 缺失、授权仍有效时，才允许在同一 SSH 链路上尝试一次官方 `codex app-server daemon start`。后台无响应、公钥变化或权限不明时不得重启或接管后台。
- 验证 SSH 连接期间，发起设备须保持登录。上线后优先沿用原设备，原登录失效时选择同一用户在同一工作区最近签发的有效登录。最后一个有效登录消失后，RC 关闭自己的连接。
- 重新登录或建立设备认证的工作台 WSS 时，只会尝试恢复当前所有者已验证的连接。查询列表和状态不会发起 SSH。启动后 15 秒内，普通会话偏好读取可短暂等待自动连接，最多 1.5 秒。刚失败的认证不会因同一设备刷新而重复。意外掉线后，默认在首次断线后的第 3、5、15、30、60 秒依次尝试，每一步检查有效的 Web 登录、授权、SSH 绑定和凭据版本。短暂连上又掉线仍沿用原来的期限和剩余次数。连续在线 30 秒后，下次掉线才重新计次。默认掉线恢复不会启动后台。在「连接详情」启用扩展恢复需要当前在线、原生账号核验成功、已保存并验证的凭据版本不变。切回默认会取消原扩展计划。关闭自动恢复后，已在线的连接仍可使用，重新登录或刷新页面也不会自动连接。需要时可手动重连。手动断开跨登录和重启持续生效，显式重连失败仍保留该意图，验证成功后才解除。原生账号变化时请在「连接管理」核实后手动重连。
- 只有明确启用扩展恢复后，RC 才会在重启时接续此前的恢复计划。没有有效登录时先暂停，重新登录后核对原授权、账号与凭据版本。前五次后，下一次等待 120 秒，此后每次等待 300 秒，分别另加 0 至 10 秒。若每五分钟五次的恢复额度尚未释放，采用更晚的期限。确认标准后台缺失时，同一故障最多尝试一次官方启动命令。即使回包丢失或 RC 重启也不会重复启动。手动连接新账号后，需重新明确授权扩展恢复。
- 已加载的会话要先通过当前账号的目录核验才能自动订阅。历史记录需要点击恢复，保持原 `threadId`，不会自动开始新任务。工作台只向当前订阅的会话推送正文。打开会话不会清除仍待处理的请求。与当前活动轮次匹配的完整保密提问使用遮罩输入，表单变化后须重新填写。不支持的原生交互请回到原终端处理。
- 新建会话可选当前账号的常用目录，或通过 SFTP 浏览并在选定的非根目录下新建一级子目录。RC 对选择进行签名，在调用 `thread/start` 前用原生 `fs/getMetadata` 复核。改名和模型设置是创建后的独立操作。后续设置失败时先核对原会话与操作回执，避免重复创建。支持文本、文本附件和模型允许的栅格图片。单独上传到工程目录不会发送消息。
- 已接入会话支持逐题回答和关闭原生异步提问。关闭只移除本题，不会发送回答或批准其他请求。同轮有待审批时，可以明确选择排队，取消排队不会发送回答。已核验账号按 SSH 绑定与会话保留最近 512 条关闭摘要。题目内容变化后会再次展示。未登录和 API Key 模式只在当前连接代次记忆，最多缓存 128 个会话。

### 工作台会话与阅读

连接确认后的首次发现只接入经当前原生账号和已加载目录共同核验的主会话。一个所有者的多个工作台共享后续扫描，最后一个页面退出后停止周期发现。超过 30 秒没有新扫描，原快照会变为待核验。重新打开工作台或手动扫描可重新确认。打开未加载历史只会读取内容，明确恢复后才能向该会话发送消息。

自动扫描连续失败时依次等待 1、2、5、10、20 秒。用尽这五次机会后请手动扫描，成功后恢复自动发现。单个会话暂时无法核验时，原来的待办只保留一次最长 30 秒的匿名提示，不能通过提示提交应答。

历史列表每个目标默认显示 30 条。普通首屏会另查本账号的置顶会话。历史索引可能滞后，服务会另查原生加载列表，最多核对 16 页，每页 100 项。归档视图只读归档目录。列表续页需要沿用原设备、筛选条件、页长和连接代次。换设备后请从第一页重新查询。

打开历史时先显示最近一轮，向上翻页可读更早的内容。单页预览保留条目标识。长消息和命令输出可分段查看原文，每次最多读取 30,000 个字符。暂不提供原图预览。后台补读较早消息超时或中断时，已接入会话仍能接收实时消息和待办。历史不完整时可稍后重新打开。

工作台只接收当前选中会话的实时正文，最近两轮合计最多 30 条。打开执行活动后，可同步查看当前轮最近 8 项命令、文件变更或工具活动。重试时显示可识别的进度，最终失败时才显示处理后的原因。切换会话或失去接入状态会清除原实时内容。

服务会通过工作台事件通道声明 `transcriptRecoveryV1`。每个页面独立协商，未启用的订阅继续接收普通快照和增量。切换会话或重新连接时会重新建立快照。服务端按每个会话 2 MiB、1,000 个条目、单轮 250 个条目的预算回收展示内容，优先保留当前轮和待处理请求的锚点。阅读窗口中被裁剪的部分可手动重载。

断线后，新快照与当前记录有共同消息时，工作台无需补读。仍有缺口且页面可见时，工作台会尝试自动补读，连同预取最多请求两页。缺口未补齐时可点击「加载中间记录」，临时失败后可点击「重试读取」。页面隐藏、阅读内容超出预算或已有手动重试入口时，自动补读会暂停。省略后的文字不会直接拼到可见前缀，查看完整内容请打开对应条目的详情。

搜索历史消息需主动发起。在会话列表中每批最多检查 6 个候选会话。单会话每次最多检查 20 个条目，可能没有命中但仍能继续搜索。搜索位置有效期为 15 分钟，每次查询最多翻到第 100 页。达到上限后请缩小搜索范围。

跨设备阅读位置限定在本人的目标、原生账号和会话范围内，归档与普通视图分别保存。回到最新会清除当前位置。关闭同步后原有位置保留。本人的另一设备关闭同步后，旧页面不能继续覆盖阅读位置。重新开启后可读回原进度。

极长的原生分页位置会在加密后超过接口长度限制。此时服务向浏览器返回短引用，每个连接最多保留 64 个此类密文，合计不超过 1 MiB。连接更换或超出容量时，旧引用可能失效，请重新打开对应目录或会话。

对已有接入的会话，普通文字连发按会话排队，包含正在发送的消息最多 4 条，每条等待最多 10 秒。队首结果未知时请先核对，后面的消息不会自动补发。

批量归档、取消归档和删除会先原子登记批次及成员，再按顺序逐项提交。批次登记成功不代表各项均成功。可通过原批次 ID 核对成员状态。永久删除要求明确确认。无法核实当前账户、目录归属或活动引用时禁止派发。永久删除仅在合成目标验证。

### 操作回执和中断恢复

已支持的会话写操作使用独立的操作 ID。切换设备后可用原 ID 核对结果。同一 ID 不能改为另一条指令。目标当前最多允许四项提交中操作，单个会话有提交中、等待确认或未经核对的未知操作时，请先查看原记录。每目标最多保留 10000 个操作和未转为正式操作的批次成员，不能通过等待一段时间来复用 ID。

若发送后断线或服务中断，结果可能显示为 `unknown`。先在原终端或恢复连接后核对实际结果。人工核对会保留未知状态并标记已核对，不会重新发送或视为成功。离线时仅允许原所有者按准确 ID 查询受限的未知记录，响应不含会话 ID。已识别原生账号的记录通常需要重新连接原账号才能标记已核对。服务重启不会补发遗留指令。

已提交的交互应答等待原生解决事件。断开连接或等待满 60 秒仍未确认时，系统会将结果标为未知。当前连接收到与原请求匹配的迟到确认后，结果可更新为已确认，之前的人工核对记录保留。工作台近期记录按会话显示，省略会话时只列出创建操作。历史列表可以按状态过滤，切换账号、连接代次或筛选条件后请从首页重新查询。

若已投递操作的回执或审计写入失败，服务会暂停所有目标的新投递。恢复存储后，请按原操作 ID 核对，必要时分次刷新。诊断界面按目标显示容量，未决分类仅统计当前原生账号。存在未决记录且账号暂时无法核实时，分类数量显示为未知。在线目标的扫描健康指标包含上次成功时间、过期状态、连续失败次数和错误类别。

## 手机访问

默认仅通过回环 HTTPS 提供服务。若要在可信局域网内访问，在首次启动前将 `lan_host` 设为本机网卡的实际私网 IPv4 地址，例如 `192.168.50.20`。程序同时绑定回环和该地址，手机打开 `https://192.168.50.20:6202/login`。只允许信任的设备和网络访问该端口，不要把试用服务转发到公网。

局域网访问须同时指定 `tls_cert` 和 `tls_key`，使用设备信任的证书链与匹配的私钥。叶证书的 IP SAN 必须覆盖所配置的私网地址。仅回环模式下才会自动生成包含 `127.0.0.1` 和 `localhost` 的自签证书，新证书从签发前 5 分钟到签发后 365 天有效。请通过受信任渠道核对指纹。证书或网卡变化后，先用 `--check` 核验。程序不会自行更换已有证书或改用 HTTP。

<a id="pending-api"></a>

## 主线工作台与接口验证范围

工作台保留冻结的原版资源，功能入口取决于当前身份、环境、设备和部署策略。执行 `./codex-rc --list-stubs` 可直接输出 JSON，无需登录或初始化状态目录。Windows 使用 `.\codex-rc.exe --list-stubs`。

| 清单字段 | 如何理解 |
| --- | --- |
| `routes` | 整个操作仍为占位。按 `method` 和 `path` 定位。`reply` 为 `refuse` 时拒绝执行，其余值对应一种空结果或不可用状态。 |
| `partial` | 已有实现中仍待补齐的部分，如有尚未接通的参数会列出名称。 |
| `websocket` | 仍未接通的 WebSocket 路径。独立终端入口已接通，默认关闭。 |

冻结契约的 94 条 HTTP v2 路径、114 个操作均已注册。`--list-stubs` 中的路由、部分实现操作和 WebSocket 三个清单为空。[逐项核对及 P6 总验收](progress/backend-p6.md)分别说明管理员更新控制面、签名安装和失败回退。5 项实机验证仍未完成，清单为空不能证明平台验证通过。`PATCH /api/v2/session-order` 的原 405 记录见[排序专项](feature-inventory/crosscheck.md#会话排序与原版接口回归)。

工作区与成员查询仅返回当前用户的个人工作区和唯一所有者。平台管理员也不能列出其他工作区成员。写入前会在事务内复核角色、设备、工作区及登录签发时间。

在允许申请的部署中，连接管理可以提交待核准的 Linux 环境申请。提交申请不会保存凭据或拨号。重复提交相同的 SSH 端点、账号和路径会复用已有申请或批准。当前账号可查看待核准申请及已批准的绑定。未认领的批准也会列出，展示主机指纹。目标列表按名称和编号排序，最多返回 128 项。只有读取权限或批准失效的目标仅显示离线摘要，不显示核验时间。未启用独占策略时，不同 Web 所有者可对完全相同的 SSH 端点、主机公钥、系统账号和固定路径各自认证。两人可看到同一原生账号的会话，各自管理自己的连接、凭据和偏好。

已登记环境的连接请求返回 HTTP 202 后，请等待相同操作和连接代次的状态变为在线，再使用会话。检查、启动和等待恢复的进度来自该环境当前的连接尝试。刷新状态不会拨号。手动断开时若代次已变化，请先刷新再确认。

Rust 可核验状态库内已激活的 Linux Socket 归属清单。登记时核对获准的主机及别名、固定路径、SSH 账号、工作区和 Web 所有者，并在目录验证后与目标一起提交归属记录。已有目标须与该记录匹配。离线激活与冲突处理已在合成夹具验证。请勿手工修改数据库。

管理员可创建、停用和重新启用账号，变更角色、重设临时密码或永久关闭账号。角色变更会撤销原设备和相关授权。永久关闭后不能重新启用。服务会保护最后一名已完成初次改密的可用管理员。创建用户时，`initial_password_policy` 默认 `manual`，改成 `random` 后只能生成初始密码。生成结果只在创建响应中返回一次。

管理员可签发、查询和撤销自己的定向票据与开放邀请。邀请默认有效一天，可在 5 分钟至 30 天内指定有效期。给已启用普通账号签发的恢复码固定有效 15 分钟。凭据只在签发时显示一次，领取成功后失效。管理员签发的一次性恢复码和用户自行保存的恢复码使用不同入口。

账号、额度窗口、最近 90 个有效日桶和模型目录按当前连接读取。模型可按提供方选择，设置支持模型、推理强度和服务档位。权限和协作模式按原生能力及当前会话核验。删除诊断按账号核对派生和关联会话。无法证明归属或读取完整列表时隐藏标题，引用数显示未知。

创建会话和查看已有会话的模型目录时，隐藏项、缺少有效标识或只有空白的行不占用续页额度。累计可见模型达到 500 个且后台仍要求翻页时返回 409。末页正好 500 个可正常显示。读取额度期间若服务已确认原 Web 登录失效，返回 401 并丢弃本次额度。服务重启时若页面提示「暂时无法核验登录」，待服务恢复后点击「重新连接」。见[模型与额度复核](progress/backend-023.md)和[自动恢复验证与限制](progress/backend-023-final.md)。

通过 `PUT /api/v2/appearance` 可同时保存 `sessionMenuActions`、`sessionMenuOrder`、`planStageOrder`、`chatSwipeLeft` 和 `chatButtons`。旧客户端省略字段时保留原值。明确提交空的聊天按钮数组会隐藏全部快捷控件。P5-02 可按设备投递 Web Push 和 Bark，固定 HTTPS 直连，不读取环境代理。已在断网容器通过模拟服务验证加密投递、前台抑制和失败后备用投递，未向实际设备发送。

`ssh_terminal_enabled` 默认关闭。开启后，明确请求可以保存的 SSH 凭据单独认证，在会话目录或账号默认目录打开终端。权限由目标系统账号决定。Windows 使用临时终端并提示核对 UTF-8。Linux 可探测 tmux 槽位，未安装时新开请求可回退到临时终端，指定旧实例的请求不会静默替换。独立终端与 Codex 通道隔离。持久状态只保存槽位、实例和状态时间等元数据。

### 原版工作台兼容范围

P4-03 可分别读取已接入会话的子智能体、目标及阶段。子智能体只提供经过当前账号完整派生链校验的历史阅读。当前原生轮次的清单按整表替换，下一轮可查看上轮记录。稳定账号重连后可查看同一绑定下最近确认的加密清单，不会自动恢复任务。无稳定账号时仅在当前连接内保留。生成中的方案与已完成的原生终稿分别展示。连续读取历史可补回最近完整方案。默认模式可按完整方案暂停创建目标，另保留当时采用的版本。

可创建、编辑、暂停、恢复和清除普通目标，也可明确选择暂停创建。只在当前会话与原生版本仍匹配时提交。未收到确定回执时请用原操作编号核对。超过 4000 字须明确同意使用附件，上限 30000 字。目标文件失效时无法编辑或恢复。允许单独修改可用的命名权限。计划工具确认后只修改当前系统账号的对应配置键，会影响共用该账号的客户端。回读成功不能证明当前轮已加载。P4-04 已可按已核验版本单独切换协作模式。只收到设置回包却未见原生通知时，应核对未知回执。P4-07 已联测按方案切换后启动，可在空闲时重拟，排除在途消息和提交前的状态变化，明确选择创建并开始后先观察原生轮次，必要时只发送一次启动消息。P4-08 可预检并明确退订当前会话，同账号页面暂停订阅。结果未明请查原回执。P4-09 在原生出现新工作、子审批或 75 秒到期后，须经新扫描确认仍加载才能恢复监控。P4-10 已核对目录缺失和恢复。确认卸载后可手动恢复原会话，不会新建轮次。个人库由 2 升到 3，回退请使用升级前完整状态。见 [P4 验收](progress/backend-p4.md)。

保留旧书签 `/central/`、`/central/login` 和工作线程地址 `/central/sw.js`。常规入口仍为 `/login`。带构建指纹的 JS 和 CSS 按浏览器声明的压缩偏好返回 Brotli、gzip 或原件，并允许一年不可变缓存。入口、工作线程和私有 API 禁止 HTTP 缓存。原版工作线程可保留公开离线入口，离线时仍无法访问私有会话。请使用正常资源地址，Rust 不直接提供 `.br` 和 `.gz` 文件路径。

部署信息提供正文、图片数、单图字节数、文本文件数、文本附件总字节数及工程文件大小六项限制。正文去除首尾空白后按 Unicode 字符计数，文本附件按文件名与内容的 UTF-8 总字节数检查。图片发送前核对当前模型，按声明解码 PNG、JPEG 或 WebP，重新编码成 JPEG。文本附件和图片随消息提交。单独上传到工程时，仅可使用已附加会话的当前目录。SFTP 以私有临时文件接收，复核目录后发布，不覆盖已有文件。上传不会发起新轮次。 超出消息附件限制时，核对确认框中的目标、工作目录和文件名，再决定是否改传。上传只返回文件名和长度，若回执不匹配或连接中断，请先核对工程目录，避免重复上传。见 [P3 验收](progress/backend-p3.md)。

## 开发与构建

Rust 在 [`rust/src`](../rust/src/) 独立实现 HTTP、WSS、SSH 和会话逻辑，运行时不启动 Python 服务。构建时直接内嵌主线 [Vue 工作台](../frontend/src/) 的 `frontend/dist`。本阶段保留主线完整的 `frontend/`、Python 服务和 [v2 源契约](api-v2.json)。本轮 Web 版本为 `0.0.5`，Rust 程序包为 `0.0.4`。`--package-info` 可核对 CLI 包信息；固定候选构建还会输出 `rustCommit`、`webCommit` 和 `buildProfile`。包内还包含 Web 版本与完整资源树摘要、示例配置和更新公钥摘要，以及 SQLite 和数据库版本。未注入来源的本地调试程序会拒绝包信息请求。复现时请同时记录程序和前端构建来源。

固定候选的 `SHA256SUMS` 覆盖 `codex-rc`、`package-info.json`、`build-evidence.json`、`component-inventory.json` 和 `notice-review.json` 五份文件。构建脚本用程序只读报告核对 Rust 与 Web 的提交和模式，再记录程序、资源树和报告摘要。来源不符时构建失败。

本分支使用 `git diff --exit-code 315a1e8b HEAD -- frontend backend tests scripts/build devtool devtool.sha256 .github/workflows docs/product-inventory docs/api-v2.json docs/events-v2.json` 核对当前开发基线。旧版 `ee625a36` 的对照见[增量复现](progress/backend.md#main-9b68fa97)。[路由清单](../rust/src/stubs.rs)不代替授权、成功、失败和操作回执测试。

使用本次提交的干净独立副本，在仓库根目录下使用 Node.js 22、Rust 1.101.0（含 rustfmt、Clippy）及相应系统的 C 编译工具链。Windows 原生构建推荐安装 MSVC C++ 构建工具和 Windows SDK，Mac 使用 Xcode Command Line Tools。先生成工作台，再编译带静态文件的 CLI。不要将运行目录或私有的主机文件放进 `frontend/dist`。

下面的 Bash 命令需要已核验的工具链和依赖。固定候选演练继续使用离线容器。原生包信息要求编译期提供两端实际提交和构建模式。

```bash
set -euo pipefail
test -z "$(git status --porcelain --untracked-files=all)"
revision=$(git rev-parse HEAD)
export CODEX_RC_RUST_COMMIT="$revision" CODEX_RC_WEB_COMMIT="$revision" CODEX_RC_BUILD_PROFILE=native
npm --prefix frontend ci
npm --prefix frontend run build
cargo fmt --manifest-path rust/Cargo.toml --check
cargo clippy --manifest-path rust/Cargo.toml --locked --all-targets -- -D warnings
cargo test --manifest-path rust/Cargo.toml --locked
cargo build --manifest-path rust/Cargo.toml --release --locked
./rust/target/release/codex-rc --package-info
```

在 Windows PowerShell 中先检查 `git status --porcelain` 为空，将 `git rev-parse HEAD` 结果同时赋给 `$env:CODEX_RC_RUST_COMMIT` 和 `$env:CODEX_RC_WEB_COMMIT`，将 `$env:CODEX_RC_BUILD_PROFILE` 设为 `native`，再逐条执行上面的 npm 和 Cargo 命令，检查每条命令的退出状态。包信息不能代替实机认证、启动和恢复检查。Windows 的临时恢复检查由进程令牌查询 LocalAppData，并继续校验本地卷、目录和访问权限。

本机构建结果位于 `rust/target/release/codex-rc` 或 `rust/target/release/codex-rc.exe`。内嵌前端之后可单独复制可执行文件。

### 原版 Web 与两种后端

本轮[开发基线](progress/backend-baseline.md#主线增量)固定到主线 `315a1e8b`，内置 Devtool 0.35.14。Linux x64 在同一干净提交上分别运行[主线 Devtool](build-framework.md)的 A（Python `backend/`）和 C（Rust `rust/`），共用原版 `frontend/`。预备好镜像和依赖缓存后，以普通 Docker 用户运行[断网入口](../scripts/rust_devtool_offline.py)。入口核对工具摘要，给断网、只读且固定镜像 ID 的框架容器单独映射临时目录。按[当前版本复现](progress/backend-baseline.md#当前版本复现)准备相应的原版 Web。

```bash
set -euo pipefail
umask 077
export TMPDIR=/builder/RAN TMP=/builder/RAN TEMP=/builder/RAN RUST_TMPDIR=/builder/RAN
app=$(git rev-parse --verify HEAD)
sha256sum -c --strict devtool.sha256
test "$(./devtool --version)" = 0.35.14
devtool_isolated() (
  export RC_BUILDER_IMAGE=sha256:73d4dbfbeb93e5ddac3dfc0d0e3eebb5c961f9a1c02000da265c019569884b42
  export RUST_BUILDER_IMAGE=sha256:990c389a2b730d53a54132f6466fedbe46bdc77c034bc60d5c0afe5a51af6f44
  .venv/bin/python -IB scripts/rust_devtool_offline.py "$@"
)
for profile in A C
do
  devtool_isolated "$profile" check-package
  devtool_isolated "$profile" test-integration --jobs 3
done
python3 -IB scripts/rust_devtool_pair.py "$app"
```

中断时只向本轮离线入口发一次信号。该入口把信号转交 Devtool，等待独立控制进程退出，按本轮随机标签确认容器已消失才清理目录。SIGINT 和 SIGTERM 分别返回 130 和 143。回收检查上限 20 秒，未确认时保留本轮目录并报告原工具状态。遇到该提示，使用另一个干净独立副本重试。不要根据上次任务的文件删除容器。回收未确认会把原 0 或 2 转为 1。并发时的 `output busy` 也返回 2，缺证须从对应审计回执或明确日志判定。

[配对脚本](../scripts/rust_devtool_pair.py)使用完整的后端提交号。由 `767bfc8a` 至 `61ff1bda` 的历史构建使用 Devtool 0.35.13，从 `ee2ec121` 起使用 0.35.14。脚本在当前历史中定位提交，按 Git 归档复算快照，核对执行位、工具及校验文件，并检查 `inputs.json` 中的版本、摘要、来源、契约和依赖锁。两端 Web 摘要须相同，运行编号和程序摘要须各不相同。含 `versions.json` 的多来源试验另验。

每端同一批次的 `builder`、`builder-backend`、`frontend`、`backend`、`test-integration` 五份回执须均为 `verified`。配对时两端共用基础镜像，C 的 Rust 编译层另验。脚本复算镜像输入，检查 A 的帮助及维护命令探针、`target/reports/integration/report.json` 的批次、基础镜像和 Web 摘要，并要求 `test-integration/integration.json` 与后端 `build-evidence.json` 一致。

同配置的后续任务可能替换输出，先配对并留存两端产物和回执。复核副本时，`--origin`、`--rust` 分别指向 `output/config-origin-backend-origin-frontend/target` 和 `output/config-rust-backend-origin-frontend/target` 的完整副本，`--reports` 指向保留 `<run>/<配置名>/` 层级的 `.local/acceptance` 副本。三者均用无符号链接的绝对路径。

[BASE-05](progress/backend-baseline.md#来源与受测程序) 在 `1db7ead5` 两端各核验 221 份 HTTPS 资源，即使 Web 相同也拒绝跨提交配对。该批 C 与独立 `build` 的程序和包信息逐字节相同，组件与许可记录仍有差异，分别按各自来源核验。[增量复验](progress/backend-baseline.md#主线增量)先用 `2b235c16`，修正[账号切换时的终止原因](progress/backend-baseline.md#账号切换与目录扫描)后另用 `87275764`。`c654bc63` 继续核对[重连上线前的账号变化](progress/backend-baseline.md#重连上线前的账号变化)。独立采集提交 `e99790ce` 只加强[筛选顺序核对](progress/backend-baseline.md#筛选排序和历史通道)，继续使用 `c654bc63` 原始受测程序。

[接收端复验](progress/backend-baseline.md#接收端复现)使用 `c8e29306` 同版构建和采集。请按受测提交核对程序、包信息和测试报告。跨提交时即使前端资源或 A 程序相同也须分开配对。

第 6 阶段的[复现程序](progress/backend-baseline.md#当前版本复现)取 `2f7e0e27`，独立采集取 `bf49fd6a`。两者之间仅调整 Rust 验证入口。`2afa50f6` 核对[筛选重载](progress/backend-baseline.md#筛选重载时的行时间请求)，`3621ea5e` 核对[重试授权](progress/backend-baseline.md#恢复授权夹具的独立端口)，`6268b7ad` 对 Python 测试[按模块核对](progress/backend-baseline.md#质量入口按模块运行原版后端测试)，`bf49fd6a` 要求[外观首读](progress/backend-baseline.md#登录首读与外观面板)和面板复读分别完成。SSH 连接独立检查合法登录、目标授权、绑定与专用密钥版本，空闲密码连接也会在撤权后退役。已开始的目录读取可继续到下一次核验或扫描上限。后续自动附着须有正在订阅的有效工作台，接替页重新核验线程。独立普通构建与配置 C 程序和包信息逐字节相同。Rust 0.0.4、原版 Web 0.0.5。

`check-package` 仅做预检，配对不授予发布许可。完整 C 测试在同一 Bash 进程另跑 `devtool_isolated C test`。断网 A 不做实时审计，C 缺少独立可信的 Python 或 npm 审计回执时，质量验收仍未通过。

### 独立 Rust 容器

独立工具使用另一套镜像和缓存。首次准备基础镜像及依赖需要网络，已有完整离线镜像时从 `build` 开始。`build` 只使用已提交源码，断网执行前端构建、Rust 格式检查、Clippy、测试和发布优化构建。不会发布或部署服务。

```bash
bash scripts/build-image.sh
bash scripts/container-build-rust.sh prepare
bash scripts/container-build-rust.sh build
cd ".local/artifacts/$(git rev-parse HEAD)/rust"
sha256sum -c SHA256SUMS
```

构建使用指定提交的 `git archive`，依赖缓存存放于 `.local/rust-builder`。已有输出目录会阻止覆盖，可用 `OUT` 指定新的空输出位置。目标系统上的原生编译与运行测试仍需对应平台的工具链和机器。

### 固定前版 Web 的私有验收

离线构建 `package` 时可用 `RUST_WEB_REF` 传入完整工作流引用，`RUST_WEB_EVENT` 指定 `push` 或 `workflow_dispatch`。传入 `refs/tags/v0.0.5` 或 `refs/tags/v0.0.5-rc.2` 都将前版 Web 固定为 `91a7096a5f8d24a3277621ad53b84c1f2bfaa533`（0.0.5-rc.1）。即使传入另一 `CODEX_RC_PREVIOUS_COMMIT` 也使用该固定值。七个历史标签保留各自的映射。其他标签推送必须显式提供 `CODEX_RC_PREVIOUS_COMMIT`。仅手动工作流或无引用的本地选择允许使用历史默认值。本地可设置 `PORTABLE_BASELINE` 指定前版源码。普通新装构建无需这些变量。

使用 [Web 前版选择](../scripts/rust_previous_commit.py)和[受检导出](../scripts/rust_web_baseline.sh)核对来源、祖先关系、归档、锁文件及逐文件内容，再在断网环境独立构建原版资源。0.0.5-rc.1 的 `git archive` 前端子树 SHA-256 为 `5e712c90e397bd0a00dac3aec88c0390a35d6cdf641d07b2c78e8d69e2c027df`。优先复用 `codex-rc-rust-builder:1.101.0-rc1`，本机首次验证镜像为 `sha256:86ef7e46f7ede4d7a86c6ce33e30519acf3cd050de65d41ca82d881d4adfa2a7`。若缺少该镜像，向 `bash scripts/rust_baseline_image.sh "$RC1_FRONTEND" "$TARBALLS"` 提供前版前端目录和仅含 Vite 7.3.7、Terser 5.44.1 的公开 npm 压缩包目录。仅在 SHA-512 与锁文件一致时加入两份缓存，复核 Linux 依赖和断网安装。

```bash
image=$(docker image inspect --format '{{.Id}}' codex-rc-rust-builder:1.101.0-rc1)
RUST_BUILDER_IMAGE="$image" RUST_WEB_EVENT=push RUST_WEB_REF=refs/tags/v0.0.5 \
  OUT="$NEW_PACKAGE" bash scripts/container-build-rust.sh package
(cd "$NEW_PACKAGE" && sha256sum -c SHA256SUMS && sha256sum -c codex-rc-rust-candidate.tar.gz.sha256)
```

`NEW_PACKAGE` 指向未占用的私有目录。用另一目录和第二个引用复验。检查 `build-evidence.json` 中的 `webBaseline`、组件与许可报告和程序实际内嵌文件。两个引用仅作为输入，不创建标签。Web 前版不授予安装权限。实际 `update` 仍须独立提供可信的 Rust 前版程序、包信息和构建回执，不能混入 Web 前版参数。

### 共用离线构建镜像

小批开发可用 `bash scripts/verify-rust-container.sh --dist "$DIST" cargo fmt clippy preference build` 复用 `rust/target`。其中 `DIST` 是按当前基线构建的原版 `frontend/dist`。Linux x64 配齐 `.venv` 的 Python 3.13 依赖后，再用 `bash scripts/verify-rust-container.sh --dist "$DIST" preferences order terminal_transport` 在断网容器批量比较两个后端。`push` 子命令独立创建一次性本地 TLS 服务。指定 `--binary` 可改用已构建的候选，默认使用当前调试构建。测试只挂载源码、工具依赖和合成夹具所需文件，容器内无 Docker 套接字。

同一台 Linux x64 主机的开发者可以共用 Docker 镜像 `codex-rc-rust-builder:1.101.0`。拿到镜像后直接运行下列命令，跳过基础镜像构建和 `prepare`。宿主机需要 Bash、Git、Docker 和常用文件工具。使用具有 Docker 权限的普通用户。

在本开发机用 `export TMPDIR=/builder/RAN TMP=/builder/RAN TEMP=/builder/RAN`。脚本用 `mktemp -d` 建独立目录，结束清理。另一个可写父目录可用 `RUST_TMPDIR` 指定。保留开发缓存和明确指定的验收输出。原生 Unix 入口仅在断网容器内把 CLI 的固定 Socket 目录映射到此次专用目录。`bash scripts/test-rust-native-clients.sh "$RC" --loopback` 使用同一官方代理和回环 WebSocket 监听。

```bash
bash scripts/container-build-rust.sh dev
rust/target/debug/codex-rc --package-info
```

常规 `test`、`dev`、`build`、`package` 和 `update` 只读取当前提交。已暂存或未暂存的受控文件有变更时会停止，未追踪文件不进归档。编辑中的 Rust 源码可以先用上面的专项入口检查。只有 `dev` 挂载本工作副本的 `rust/target` 编译缓存。候选输出须使用新的空位置，独立选择 `OUT` 时指定尚不存在的目录。更新演练要求 `PREVIOUS_EXE` 指向与当前提交不同的已验前版，程序旁须保留原包信息和构建证据。先对照可信摘要再运行，所有候选检查均在断网环境完成。下方简写只适用于前版资源来自干净 Web 的情形。带构建标记或保留资源的前版（如 `9dd9113e`）须按[连续更新与首页核对](#连续更新与首页核对)提供可信历史摘要和配套清单。

```bash
bash scripts/container-build-rust.sh test
bash scripts/container-build-rust.sh build
bash scripts/container-build-rust.sh package
PREVIOUS_EXE="$PREVIOUS" bash scripts/container-build-rust.sh update
```

`test` 从当前提交独立导出契约、Web 和 Python，重跑格式、类型、授权、浏览器、预算及 Rust 检查。独立检查与 Devtool 使用同一个[Python 全量运行器](../scripts/build/python_tests.py)。独立检查开两路进程，按模块运行，核对完整发现的用例 ID 和出现次数。保留报告时，`python-tests.json` 记录各模块的执行、跳过数量及相应 ID 摘要。跳过的子用例单独计数。即使进程成功退出，[模块回执](../scripts/rust_quality.py#L177-L215)缺失或计数不一致也会使检查失败。

依赖审计回执由 `RUST_QUALITY_AUDIT` 和独立可信的 `RUST_QUALITY_AUDIT_SHA256` 指定，格式见[断网质量检查](../scripts/rust_quality.py)。回执报告依赖检查失败时停止。缺少可信回执且其他检查通过时返回 2。可将 `RUST_QUALITY_OUT` 设为源码外尚不存在的私有报告目录，保留分组结果。

`package` 和 `update` 生成内部验收包并重新解包验证，不执行部署。候选目录的 `component-inventory.json` 和 `notice-review.json` 记录 ELF 依赖、锁定版本、编译产物、内嵌文件和许可文本。使用标准文本替代的项目还须人工核对。版本、安装路径和回退数据仍需按实际候选单独验收。

#### 连续更新与首页核对

独立 `update` 私有演练按前版来源选用下列一组命令。新旧提交须不同，且旧提交须为新提交的祖先。前版程序旁保留原始 `package-info.json` 和 `build-evidence.json`，每次将 `NEW_CANDIDATE` 指向尚不存在的私有输出目录。

**干净 Devtool C 前版**　先用旧提交和原批回执完成 [A/C 同源配对](#原版-web-与两种后端)。旧版的 `frontend/` 与 `rust/` 须来自同一提交，配置为 `config-rust-backend-origin-frontend`，`buildProfile` 为 `build`。`OLD_C_TARGET` 指向留存的 C 端 `target`。

```bash
(
  unset RUST_WEB_REF RUST_WEB_EVENT PORTABLE_BASELINE PREVIOUS_EVIDENCE_SHA256
  PREVIOUS_EXE="$OLD_C_TARGET/backend/codex-rc" OUT="$NEW_CANDIDATE" \
    bash scripts/container-build-rust.sh update
)
```

[构建器](../scripts/rust_build_source.py)核对前版程序和包信息摘要，断网复查 `--package-info` 并重建旧 Web。[签名工具](../scripts/rust_release_sign.py)不读取 Devtool 集成回执。C 的 `build` 仅可作无 `--tag` 的私有前版，不能作标签前版或充当新包回执。新包须来自已验收的独立 `update`，允许换提交保留版本，禁止降级。

普通 C 前版的构建记录没有历史包要求的两份报告摘要。应另存原批配对结果、原始回执及其独立校验值。该路径验证前版程序和包信息，未把普通 C 的完整构建回执纳入签署的历史链。

**带标记的独立前版**　[BASE-05 升级回退演练](progress/backend-baseline.md#隔离演练)使用 `9dd9113e` 和一次性测试密钥。复现时清除上述 Web 来源变量，令 `PREVIOUS` 指向带构建标记的旧程序。同目录另须保留 `component-inventory.json` 和 `notice-review.json`。从独立可信记录取得旧 `build-evidence.json` 的 SHA-256，赋给 `TRUSTED_SHA256`。构建、签名和切换均在隔离环境中进行。

```bash
PREVIOUS_EXE="$PREVIOUS" PREVIOUS_EVIDENCE_SHA256="$TRUSTED_SHA256" \
  OUT="$NEW_CANDIDATE" bash scripts/container-build-rust.sh update
```

该摘要不能从待验证目录自行推定。构建器在断网只读容器中导出旧程序的公开资源，与旧提交干净重建的 Web 比对。最多保留三代历史资源，纯后端更新不额外占用一代。原始字节、压缩副本、来源和许可文本须可追溯，缺少许可文本或摘要不符时停止。

[私有发布工具](../scripts/rust_publish_build.py)的 `build` 要求经授权的 `main`，带标记前版用 `--previous-evidence-sha256`。本轮开发分支只用上面的独立构建入口。该工具的 `sign --tested-sha256` 须由可信构建作业另行提供 `testedSha256`，不能用配对结果或归档摘要代替。

[前版首页专项](../scripts/verify-rust-previous-index.sh)要求真实构建标记和绑定的前版证据摘要，不能直接用于上面的干净 C 前版。使用同批签名目录和测试公钥，`OLD_DIST`、`NEXT_DIST` 分别指前后两版的干净 Web 构建目录。可选的最后一项还核对更新程序日后作为前版的行为。

```bash
bash scripts/verify-rust-previous-index.sh "$PREVIOUS" "$OLD_DIST" \
  "$NEW_CANDIDATE" "$SIGNED" "$TEST_PUBLIC_KEY" "$NEW_COMMIT" "$NEXT_DIST"
```

升级和回退均对独立 HTTPS 服务读取两次首页，校验证书、程序、原始包信息及前版提交。旧包信息缺少首页摘要时，使用包内完整资源树摘要核对同一程序导出的清单。只有位置、数量和内容都符合的构建标记才可在内存中去除，再比对打包前摘要。读取不一致、标记异常、候选过期或多余字节都会停止演练。验证不改动发行文件，不使用共享服务或实际设备。

#### 共用镜像的离线移交

本轮已导出 `codex-rc-rust-builder-1.101.0-p5.tar.gz`，镜像 ID 为 `sha256:9972c2f76f80ba852e2500af519e2095a92c3c384acb5606a237b852cc31fff4`。归档与同名 `.sha256` 文件由开发者线下移交，原构建机存放在忽略目录 `.local/containers/`。P5-02 改动了 Cargo 依赖声明，旧版归档与当前锁文件不匹配。接收方可在归档目录执行以下命令。

```bash
set -eu
echo '99819354312147963a53610556b0b65b90542a6c4a3e9be8cb59cb4040e6f470  codex-rc-rust-builder-1.101.0-p5.tar.gz' | sha256sum -c -
docker load -i codex-rc-rust-builder-1.101.0-p5.tar.gz
docker image inspect --format '{{.Id}}' codex-rc-rust-builder:1.101.0
```

首次制作镜像时，先准备基础镜像 `codex-rc-builder:local`，再在分支根目录执行以下命令。已有完整缓存可跳过第一行。

```bash
bash scripts/container-build-rust.sh prepare
bash scripts/container-build-rust.sh image
docker run --rm --pull never --network none --read-only codex-rc-rust-builder:1.101.0
```

只有 `prepare` 需要联网。[制作脚本](../scripts/rust-builder-image.sh)将 Linux x64 工具链、Cargo 锁定的依赖源码和按 SHA-512 筛选的 npm 包写入临时构建目录。构建上下文不复制项目源码、个人 HOME、注册表配置或登录材料。镜像带 Rust 1.101.0、rustfmt、Clippy、Node.js 和基础镜像的 Python，范围为 Rust 和内嵌 Web 构建。双后端测试仍需单独准备 Python 测试依赖和浏览器。要保留多组依赖，在制作和使用时均设置独立的 `RUST_BUILDER_IMAGE` 标签。

跨机器移交可使用以下命令。发送方使用新的输出目录，保留镜像归档及校验文件。归档只供开发构建，不提交到 Git。

```bash
set -eo pipefail
mkdir -p .local
cd .local
docker save codex-rc-rust-builder:1.101.0 | gzip -1 > codex-rc-rust-builder-1.101.0.tar.gz
sha256sum codex-rc-rust-builder-1.101.0.tar.gz > codex-rc-rust-builder-1.101.0.tar.gz.sha256
```

接收方在收到的文件目录内核对可信摘要并导入，随后回到分支根目录运行 `dev`。

```bash
sha256sum -c codex-rc-rust-builder-1.101.0.tar.gz.sha256
docker load -i codex-rc-rust-builder-1.101.0.tar.gz
```

## 验证与边界

验证脚本使用一次性状态目录、测试 SSH 服务器和合成账号。需要 Linux 普通用户、仓库 Python 3.13 开发虚拟环境、已安装的 Playwright Chromium、Linux x64 Codex CLI 和上面的构建镜像。以下示例针对已编译的 Linux CLI，运行时按需修改 `RC` 路径。

```bash
RC=rust/target/release/codex-rc
PYTHONPATH=backend .venv/bin/python -B scripts/export-rust-schema.py --check
PYTHONPATH=backend:tests .venv/bin/python -B scripts/test-rust-server.py "$RC" --browser --native --proxies
bash scripts/test-rust-native.sh "$RC"
```

**已记录的冒烟差异**　[P6 同候选验收](progress/backend-p6.md#参考端和原始失败)保留了原探针期望 403 实得 409、旧原生探针紧接 202 读取时实得 409 `TARGET_OFFLINE` 的结果。等原操作的代次在线后，双客户端验证见 `bash scripts/test-rust-native-clients.sh "$RC"`。两份旧探针仍照原断言记录失败。早期空票据验证见 [P0 报告](progress/backend-p0.md)。旧基线在排序接口中止的记录见[历史验证](feature-inventory/crosscheck.md#验证批次)。

- `--browser` 从真实 HTTPS 页面登录，打开会话、人工处理请求并发送消息。`--native` 使用独立的 Codex 配置和前台 App Server 验证创建与断开。`--proxies` 在 Docker 内部网络验证双地址 HTTPS、主机指纹确认、两种代理命令、缺失探测、多账号隔离及目录选择。Windows 和 macOS 目标由 Linux 测试程序模拟。
- `test-rust-native.sh` 在禁用外部网络的容器内运行官方 Linux CLI、两个客户端和本地合成模型，检查运行中会话接入、问答和审批重放、原终端联动、追加消息与手动恢复。需要时用 `CODEX_BIN` 指定 Linux x64 原生可执行文件。测试不挂载个人 Codex 目录，不使用真实模型账号。
- Rust 的中央库沿用 schema 25。`rust/src/schema.sql` 从 Python 空库迁移生成，`export-rust-schema.py --check` 校验一致性。正常运行和显式离线导入分开。合成副本按[导入流程](#显式导入-python-合成副本)独立验证，不共用状态目录，也不自动回写旧版数据库。
- [接口检查](../scripts/rust_stubs.py)按主线 OpenAPI 枚举 HTTP 方法与路径，在隔离服务核对路由、占位标记、设备与对象权限及写操作未派发。真实成功样本和占位样本分别校验计数。Rust 独有的 `enroll-macos-ssh` 和 `macos` 枚举扩展仅在 [Rust 验证脚本](../scripts/rust_contract.py) 中声明。浏览器测试位于 [scripts/rust-browser.mjs](../scripts/rust-browser.mjs)。

### 原生设备验收清单

1. 在普通权限 Windows x64、Apple Silicon Mac 上分别运行 `--package-info`，用空目录首次启动并修改初始密码。重启后核验旧口令失效、目录权限和证书指纹不变。
2. Windows 本机经 SSH 连接启动账号，核验错误所有者、其他本机账号和变更的主机公钥均被拒绝。分别检查 npm 和独立 CLI 的非交互 PATH。
3. Mac 本机使用两个普通测试账号，再用第二个 Web 账号单独认证其中之一，检查共享会话、请求解决同步及 RC 进程账号的专属限制。
4. 在每个服务平台连接三类目标。使用合成会话检查待交互重放、消息追加、历史手动恢复、SFTP 目录、新建与断线恢复。核对关闭 RC 后原终端仍可继续。只在专用环境检查后台缺失时的启动。
5. 用可信局域网手机浏览器验证 HTTPS 和 WSS。单独记录系统版本、Codex 版本、实际运行时长和失败项。交叉编译和容器模拟不能替代这些结果。
