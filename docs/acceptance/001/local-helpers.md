# 001 · 开发入口补测和两项模板核对

[逐次记录](local-helpers.json) · [固定版本](matrix.json) · [初次复核](../../comparison/001/nonweb/review.tsv) · [离线工具](../../../integration/local_helpers.py)

主线 `315a1e8b` 的三个独立入口此前没有运行证据。此次只执行 [F24-131](../../product-inventory/features/F24.md#f24-131) 的开发启动脚本。F24-079 和 F24-130 保留「未实测」。原始复核表未改写。

## F24-131 · 27 项观察符合预期

Linux x86_64 上，从固定提交读取 `scripts/codex-rc`，校验内容摘要和可执行位。每次用 Bubblewrap 隔离网络、进程和环境，挂入只读合成目录。只提供 dash、dirname、readlink、运行库和合成解释器。未挂载真实用户目录、应用源码树、配置或 Python 解释器。两个解释器位置的测试桩只输出零字节分隔的参数记录和指定退出码。

| 条件 | 观察 | 次数 |
| --- | --- | ---: |
| 虚拟环境和后备解释器都可执行 | 选择虚拟环境 | 8 |
| 没有虚拟环境 | 选择 PATH 内的 python3 桩 | 8 |
| 虚拟环境中的文件没有执行位 | 选择 PATH 内的 python3 桩 | 8 |
| 两种桩分别返回 37 | 两次均原样退出 37 | 2 |
| 两种解释器都不存在 | 退出 127，标准输出为空，错误末尾提示找不到 python3 | 1 |

前三行分别从仓库内相对路径、外部绝对路径、含空格的外部相对路径、外部符号链接启动。每种各测空参数和 10 个原样参数，包含空字符串、空格、等号、选项终止符、中文、换行、通配符、美元符号和两种引号。目录中另有能命中通配符的合成文件。核对选择的解释器路径、工作目录、覆盖后的 `PYTHONPATH`、参数数目及每个参数，两个固定参数为 `-m codex_rc.cli`。26 次桩调用均无标准错误。第 27 次属于预期缺失条件，保留非零退出码和错误字节数。

结果只证明脚本选择和转发。没有运行实际 CLI、解释器导入、配置读取或状态写入。单文件版本检查另见[维护记录](maintenance.md)。这项开发入口只属于主线源码树。

## 两项静态记录

- [F24-079](../../product-inventory/features/F24.md#f24-079) 逐行核对 `scripts/install-shared-release.sh` 第 29～66 行中六组声明，分别涉及固定目标、启动参数、策略选项、复制前检查、只新增缺失文件和复核失败后的清理条件。文件按普通文本读取，未交给 shell。没有运行安装器、发布器、策略检查工具或系统管理程序。实际安装是否只变更指定文件、冲突处理、权限范围、失败恢复及服务是否保持原状仍未验证。
- [F24-130](../../product-inventory/features/F24.md#f24-130) 用本地 INI 和 TOML 解析器读取 `examples/usr-local/codex-rc-frpc.service`、`frpc.toml`。核对独立单元及顺序声明、单独配置路径、失败重启、示例目的端、独立令牌文件引用、TLS 和单条回环 TCP 映射。只读文本，未访问配置引用的任何文件，也没有运行客户端、解析主机名、建立转发或启动服务。实际授权、服务联动、异常恢复和连接结果均未验证。

机器记录的 `scope=static` 和 `runtime=not-run` 保留这两项的证据范围。检查项为真只表示固定文本符合检查条件。

## 重放

在联调检出根目录，使用具备对应 Git 对象的普通用户环境。需要 Linux x86_64、Bubblewrap、dash、GNU 路径工具、标准 glibc 路径和 Python 3.11 以上。工具仅使用固定提交和本地临时目录。预期的非零退出码逐条保留，超时及异常结果会使核对失败。

```bash
umask 077
space=$(mktemp -d)
python3 -EsB -m unittest discover -s integration -p test_local_helpers.py
python3 -EsB integration/local_helpers.py integration/batches/001.json "$space/check"
cmp docs/acceptance/001/local-helpers.json "$space/check/local-helpers.json"
```

错误字节数可能随 shell 实现变化。记录只保存调用类型、参数数目、标准输出摘要、错误字节数、退出码和比对状态，未收录终端原文。
