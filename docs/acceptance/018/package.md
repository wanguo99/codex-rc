# 018 · Linux x64 包与预检

## A 原版独立来源

[程序、归档和源文件摘要](original-package.json)来自干净的 69cb0b49 单独检出。核对前后端路径、锁文件、镜像及打包工具，未装配新版目录。上一版本固定为 91a7096a5f8d24a3277621ad53b84c1f2bfaa533。原生 Devtool 以下命令在新目录运行，退出 0。仅开通本批 npm 与 Python 依赖查询。

```sh
sha256sum -c devtool.sha256
OFFLINE=1 RC_ONLINE_AUDIT=1 OUT=.local/exports/candidate-01 \
  PORTABLE_BASELINE=91a7096a5f8d24a3277621ad53b84c1f2bfaa533 \
  ./devtool build package -b config-origin-backend-origin-frontend --jobs 3
```

- 原始 221 个页面文件，后端构建摘要 c2cd1d6f3df9 与[矩阵 A](matrix.json)一致。封装时另保留 47 项旧资源，包内程序摘要 d65f8de6af5d。归档 50,174,539 字节，SHA-256 为 `157231ab14850bf31ed4b42211720fafe0e0f60d944a2f8da5f86a3c332b0c93`。独立源码包复核 1,159 个文件。Python 发现 1,014 项，其中 10 项跳过。
- 首启、HTTPS/WSS、修改密码、重启、旧页面资源、断线草稿、新标签页、升级和整套回退通过程序内置的合成验收。没有部署或发布。把导出复制到仓库外的私有目录逐文件比对，再运行[归档复核器](../../../integration/original_release.py)，检查内外摘要、配置模板和服务文件。只提交去敏摘要。
- 许可清单 122 个组件，python/http_ece==1.2.1 仍报一个正文缺项。另在对应检出找到仓库声明文本并核了摘要。须由发布维护者复核文本收录与分发条件。Pillow 例外另列于工程报告。不能据打包成功判定全部许可和独立审计完成。

## 组合 B、C、D

逐一隔离复制对应工程输入，排除旧 output 和 .local。使用相同 PORTABLE_BASELINE 及各自配置执行 `OFFLINE=1 ./devtool build check-package -b "$PROFILE" --jobs 3`。新快照和原工程的 inputs 除 run 外逐项相同。三组因多来源装配产生未纳入单一提交的文件，均在干净源码检查退出 1。有失败回执，没有候选凭据。[预检记录](package-check.json)按组列原始快照、来源、日志和回执摘要。

用 `python -EsB integration/package_check_018.py "$PRIVATE" "$NEW"` 复算，需要保留工程输入及预检副本。正式封装须取得依流程认可的干净完整来源，由相应维护者提供合规候选，重新执行工程、包内外校验和回退。联调没有临时提交产品、拼接源证明或放宽预检。A 的完整包不适用于 B、C 或 D。
