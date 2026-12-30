# 015 · 上传专项的复算与独立重放

[结论和边界](upload.md) · [工作台](upload-controls.json) · [服务及文件](upload-destination.json)

## 离线核对

在联调仓库根目录执行。使用与本批同版的联调工具、固定 Git 对象和普通用户隔离虚拟环境中的 `PYTHON`。以下命令不启动浏览器或服务。

```sh
umask 077
"$PYTHON" -EsB -W error -m unittest discover -s integration -p test_upload_focus.py
"$PYTHON" -EsB -W error integration/upload_focus_results.py upload-controls
"$PYTHON" -EsB -W error integration/upload_focus_results.py upload-destination
```

[校验器](../../../integration/upload_focus_results.py)核对四个固定提交、同批 Web 和服务摘要、夹具及临时副本摘要、实际选中顺序、次数、超时位置和复验范围。只核公开件时读不到每次独立运行的原始材料。有获准留存的本次私有原件时，令 `MATRIX` 指向冻结装配，`SPACE` 指向本轮证据根，按下列命令从独立记录、日志和摘要重新计算并逐项比较。不要上传私有目录。

```sh
"$PYTHON" -EsB -W error integration/upload_focus_results.py upload-controls --matrix "$MATRIX" --root "$SPACE"
"$PYTHON" -EsB -W error integration/upload_focus_results.py upload-destination --matrix "$MATRIX" --root "$SPACE"
```

这两条命令要求原件连同时间、摘要和分项结果完全相同。新跑的数据另存，按各项行为比较，不能覆盖原记录。

## 新建独立试验

只用同批 [015](../../../integration/batches/015.json) 的 B 和 D、已经核验的 [装配](increment.json) 和本地备好的三核浏览器。沿用[原隔离方法](../../../integration/scope_012.py)，每次在断网命名空间内启动独立合成目标。确保 `SPACE` 换成仓库、虚拟环境、浏览器与装配目录之外的私有空目录，属主为该普通用户，权限 0700。禁止连接共享服务或复用实际登录。每行单独执行并检查退出码及回执。

```sh
"$PYTHON" -EsB -W error integration/upload_focus.py mock "$MATRIX" "$SPACE/mock"
"$PYTHON" -EsB -W error integration/upload_focus_inline.py inline "$MATRIX" "$SPACE/inline"
"$PYTHON" -EsB -W error integration/upload_focus_paste.py paste "$MATRIX" "$SPACE/paste"
"$PYTHON" -EsB -W error integration/upload_focus.py directory "$MATRIX" "$SPACE/directory"
"$PYTHON" -EsB -W error integration/upload_focus_delay.py delay "$MATRIX" "$SPACE/delay"
"$PYTHON" -EsB -W error integration/upload_focus_reads.py reads "$MATRIX" "$SPACE/reads"
```

原 `dialog` 首轮误把超过上限的附件预期为普通件。公开件仍校验全部 60 次无效试跑，已修正的独立试验从 `inline` 读取。仅需核实首轮无效条件时，另在 `inline` 之前执行 `"$PYTHON" -EsB -W error integration/upload_focus_dialog.py dialog "$MATRIX" "$SPACE/dialog"`，应保留非零退出并检查停在选件数量。不要把这组纳入产品通过率。

`directory` 沿用既有选择器。附加的 `delay` 和 `reads` 分别控制同一合成会话的目录变化时点和观察读取次序。等待结束后继续原请求，上传字节、回执及磁盘文件均取自这次运行。脚本片段只随核过摘要的完整夹具使用。观察程序退出零仍可能记录错写，必须逐项查看 `result`、HTTP 状态和原目录及新目录的回查。超时保留部分计数，缺少服务核验时不作通过判断。

## 单独复验

先按各自首轮计算需要重新运行的标签。以下列出本批有复验的部分。

```sh
"$PYTHON" -EsB -W error integration/upload_focus_results.py upload-controls --matrix "$MATRIX" --root "$SPACE" --retry inline
"$PYTHON" -EsB -W error integration/upload_focus_results.py upload-destination --matrix "$MATRIX" --root "$SPACE" --retry directory
"$PYTHON" -EsB -W error integration/upload_focus_results.py upload-destination --matrix "$MATRIX" --root "$SPACE" --retry delay
"$PYTHON" -EsB -W error integration/upload_focus_results.py upload-destination --matrix "$MATRIX" --root "$SPACE" --retry reads
```

将对应首轮命令的输出目录改为同名加 `-retry`，末尾加 `--retry` 和当次返回的全部标签，保持原顺序。返回为空就不重跑。每次重建隔离副本，原计时和断言不变。本批 `inline` 复验 6 个进程，每个进程含原 10 项。另三组各复验 3、4、4 项。以下仅展示本批目录复验的具体输入。

```sh
"$PYTHON" -EsB -W error integration/upload_focus.py directory "$MATRIX" "$SPACE/directory-retry" \
  --retry B-chromium-desktop-late D-chromium-desktop-stable D-chromium-desktop-late
```
