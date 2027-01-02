# IT440.04.L · 018 B 依赖树离线复核

[工程尝试](../018/engineering.json) · [离线复算](npm-tree.json) · [工具](../../../integration/npm_tree_review.py)

先核对两次原始日志摘要、不同运行号和退出顺序。首次联网在 npm quick 返回400 Invalid package tree，退出1，后端未执行。原锁在新副本重跑时退出0。两个快照、构建配置、基础镜像、构建镜像、前端和程序摘要均相同。

本次以 018 前端 964504b3 的 package.json 和 package-lock.json 校验两份工程快照，锁摘要均为 b3a3a66c6fb7。分别复制当次缓存到临时目录，使用 Node 22.23.5、npm 10.9.9，离线执行 npm ls --package-lock-only --all --json、禁用脚本及网络审计的 npm ci 和 npm ls --all --json。两个锁树摘要相同，两个安装树摘要也相同。锁树包含平台可选依赖，其摘要与实际安装树分开比较。四次 ls 皆成功，锁未变。未触发在线查询。

现有材料不能证明锁文件损坏。原请求的服务端解析细节未保留，指向隔离容器的详细日志未见于 B 工程留存目录。IT440.04.L 保留待定位。若再次出现，保留相同来源、npm 版本、请求结果及去敏调试信息。旧成功不充抵新候选审计。重读命令为 `python3 -EsB integration/npm_tree_review.py "$R18"`，需提供含 registry-B、registry-B2 和相应日志的私有根目录。

复核器在打印结果后按两次树的比较结果退出。只有 `matched` 明确为真时为 0。此退出码针对离线比较，原工程的退出码随各次运行保留。
