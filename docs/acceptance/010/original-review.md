# 010 · 原版独立构建及工程证据

[本批矩阵](matrix.json) · [独立包](original-package.json) · [六个成员逐一对照](original-members.json) · [来源与审计复核](original-review.json) · [001 首次独立包](../001/original-package.md)

**原版 Web 和 Python 可以独立构建及回退。** 这次重新检出干净主线 `315a1e8b`，单独执行 Devtool 0.35.14，选择 `config-origin-backend-origin-frontend`，沿用已提交的前版 `91a7096a`。两个私有候选共用相同主线输入，运行号不同。未创建标签或发布，未替换任何实例。

## 独立打包

- 检查 F24-094、096～101。程序只用正式入口，工程、契约、前端、后端和集成各有本次运行的回执。A 的服务摘要与打包前一致，A、C 的页面摘要与原版 221 个构建文件一致。含版本标记与前一版 46 个保留文件的暂存页面分别验证。发布程序的摘要与试验程序分别核对。
- 主线来源、旧版和本版程序、升级回退记录、组件清单与授权清单的摘要与 001 相同。已检查原版资源来源、原件和压缩件、351 项公开文件验证、离线源码包、前版保留、首次运行、重启和隔离升级回退。未从公开地址下载源码。
- 001 压缩包 50,158,923 字节，本轮 50,158,935 字节。逐项复算包内校验和，解包后程序、说明、服务文件和配置示例完全相同。只有 `evidence.json` 内的 `coldRunSeconds` 从 5.883 变为 4.863，以及随之改变的 `SHA256SUMS` 不同。归档成员时间戳均有变化。这里仅记录一次观测，不据此断言性能提升。
- 122 项组件仍需人工核验。自动汇总缺少 `python/http_ece==1.2.1` 正文，仓库有单独副本，不能仅据此确认来源与所用模块完全一致。尚未覆盖发布平台工作流、公开源码下载、签名和标签，`releaseApproved` 为假。

## 四组独立工程首轮

下表均在新的目录完成。每组再次构建的程序和页面摘要与对应的试验组相同。运行号分别来自矩阵、工程、独立包。Python 测试为主线参照，Rust 的独立行为见服务与原生证据。

| 工作区 | 网页检查 | 工程结果 |
| --- | --- | --- |
| [A](engineering-A.json) | 工作台 406 项 | 五项任务完成，Python 1,011 项中跳过 10 项 |
| [B](engineering-B.json) | FE13 第 319 项 GET 数量未达，374/375 | 此轮后端未运行。单独 Python 1,011 项中跳过 10 项 |
| [C](engineering-C.json) | 工作台 406 项 | 后端任务缺 Python 和 npm 可信审计，退出 2 |
| [D](engineering-D.json) | FE13 375 项、工作台 693 项 | 后端任务同样缺可信审计，退出 2 |

B 的[第二轮](engineering-B-repeat.json)在 FE13 通过后因终端退出阶段异常中止。另见 [INT-056](../../issues/INT-056.md) 和 [INT-057](../../issues/INT-057.md)。

[前端预算和静态检查](quality.json)保留两版各 38 和 46 个限制、9 项收紧。新版工作台及含控制器大小分别为 185,760 和 197,504 字节，按现有检查口径。B 的静态检查早于中断，不能据此宣布工程通过。

[原生测试](native.json)两份 Cargo 各 499 通过、4 项默认忽略，核对了 499 个名称的完整摘要。D 的输出捕获在一项用例名称与相邻 `ok` 之间插入了合成慢读提示。首次解析仅识别 498 项，已要求精确提示、下一行明确成功、无重复、两份名称摘要和原始计数同时相符，原日志未改。另有独立个人数据导入和 5、16、8 项隔离检查。独立检查不改变默认忽略数和 INT-018 的受信任审计结果。

## 复算

使用[原版独立构建](../../../integration/README.md#主线原版独立构建)命令，替换为本批清单和新的私有目录。归档以本次运行号和原始回执为准。下列命令用于核实已留存的 001 和 010 构建。首次可用 `--emit` 输出到新文件。

```bash
python3 -EsB integration/candidate_package.py
python3 -EsB integration/candidate_package.py --archives "$archive001" "$archive010"
python3 -EsB -m unittest discover -s integration -p test_candidate_package.py
python3 -EsB -m unittest discover -s integration -p test_native_results.py
```
