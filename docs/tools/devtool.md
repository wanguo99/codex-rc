# 内置 Devtool 构建工具

仓库所有者选择将 Linux x86_64 独立工具直接随本工程 Git 源码分发，限于工程开发和构建用途。它在根目录以 `100755` 保存，随 Git 源码归档交付，服务单文件与六成员发行包均不包含它。工具源码项目未单列许可证，本记录不为工具指定新许可证。随附[构建镜像中对应的第三方声明](devtool-notices.txt)。

| 核对项 | 固定值 |
| --- | --- |
| 版本 | 0.35.14 |
| 来源 | [wanguo99/devtool 的固定提交](https://github.com/wanguo99/devtool/tree/aa35e25b9ca6aecbe2afc0be329bb572837ceea3) |
| 构建镜像 ID | `sha256:5d1cd914af1df4f92c067f94b1ab3a1a7f447a7ad8c26b957522a19811adf2ef` |
| 工具 SHA-256 | `ae5d17509367544061f9fee72266a2ba66e41a46b4a45afe963d9c92f6027595` |
| 打包 | Debian Bullseye，CPython 3.11.13，PyInstaller 6.22.2 |
| 检查 | 独立导出来源，使用本机固定镜像断网打包，在含空格路径的合成工程运行上游 test-binary.sh |

在可信的 Devtool 独立检出中运行下列命令。若没有受信的本地构建镜像，由上游打包流程从其固定基础镜像和打包清单准备。

```bash
./devtool build binary -b devtool
./scripts/test-binary.sh
(cd dist/linux-x86_64 && sha256sum -c devtool.sha256 && ./devtool --version)
```

只将该输出目录内的二进制和摘要一起带入 RC。禁止复制源码启动脚本、使用 Git LFS 指针或提交工具的独立源码。升级时独立审查来源、构建镜像、实际嵌入组件、声明和新的摘要，再同步更新构建快照中的 `DEVTOOL_VERSION`、命令行版本测试，以及 CI 和 Linux 发行工作流各自固定的版本与摘要。首次执行前从已核对的版本记录比对 SHA-256。与二进制放在一起的校验文件只能帮助发现传输损坏。

当前二进制含 CPython 运行时、PyInstaller 启动组件及 libbz2、libcrypto、liblzma、zlib，对应声明来自上述构建镜像。宿主机仍需项目使用的 Bash、Git、Docker 和 Python 3.11+。不在业务容器或部署目标安装 Devtool。
