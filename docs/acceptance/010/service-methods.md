# 010 · Rust 服务与通道复算

[四组矩阵](matrix.json) · [服务结果](services.md) · [原始入口](../../../integration/service_lab.py) · [服务汇总](../../../integration/service_results.py) · [通道核对](../../../integration/channel_results.py)

## 范围和隔离

使用 [010 固定提交](../../../integration/batches/010.json)。C 取 A 的原版 Web，D 取 B 的新版 Web，分别核对资源摘要。在有参照的脚本中，Python 来自主线源码，Rust 使用该组单文件。A、B 的运行编号仅用于核对 Web 来源。每个专项按自己的脚本建立服务，不能据此给 A、B 的单文件补记结果。

每组 `first` 4 项、`socket` 1 项、`containers` 8 项、`remaining` 221 项。按原始 `scripts/rust_regression.py` 确认 235 项后明确排除 `soak`。普通脚本在独立回环网络内运行，套接字和容器脚本使用各自的隔离入口。各次执行都新建副本，使用临时状态、合成目标和本地依赖。平台、通知、更新和安装仅限隔离夹具。没有连接真实 SSH 或业务服务。

三内核覆盖限于 `workspace_presence`、`terminal_browser` 两项。Chromium 随首轮运行，Firefox、WebKit 另开副本，沿用原断言和时限。两份 Web 对应的 Playwright 均为 1.65.0，使用本地 Chromium Headless Shell 1254、Firefox 1572、WebKit 2388。终端脚本使用 375×812 模拟触摸，另以 1280×800 桌面窗口核对独立偏好。终端对端只回显合成输入，未使用真实 Shell。

## 首轮与复验

在联调仓库根目录按[隔离准备](../../../integration/README.md#服务对照)使用非特权 Linux 账号和锁定的 Python 3.13 虚拟环境。以下 Bash 中 `matrix` 是已通过同批核验的工作目录，`space` 是仓库及 `/tmp` 之外的新私有目录，`python` 指该虚拟环境。每组各执行一次，D 组将 `group=C` 改为 `group=D`。

```bash
umask 077
pins=integration/batches/010.json
group=C
base="$space/010${group}"
run_service_check() {
  local out="$base-$1"
  shift
  python -EsB integration/service_lab.py "$pins" "$matrix" "$out" --pair "$group" --jobs 1 "$@"
}
for part in first socket containers remaining
do
  run_service_check "ref-$part" --group "$part" || echo "核对 $part 首轮失败"
done
```

保留各目录的 `result.log`、`captures` 和 `lab`。首轮记录不完整时先核实环境，缺项不能进入下述汇总。对首轮失败逐个原样重放，并核对脚本和报错位置。只有两项来源断言仍失败时，才用 `--adapt` 在另一份测试副本要求完整包字段等于本组已核实的双来源记录。绝不修改单文件、Web 或原始副本。

```bash
for name in "${failures[@]}"
do
  run_service_check "repeat-$name" --suite "$name" || echo "保留 $name 复验失败"
done
for name in "${adapted[@]}"
do
  run_service_check "adapted-$name" --suite "$name" --adapt || echo "保留 $name 适配失败"
done
for engine in firefox webkit
do
  run_service_check "extra-$engine" --engine "$engine" --suite terminal_browser \
    --suite workspace_presence || echo "核对 $engine 两项结果"
done
```

`failures` 和 `adapted` 为本组实际首败和适配项的 Bash 数组，见[结果](services.md)。终端的额外内核只有首轮失败才单独原样重放。Firefox 停在合成粘贴时，可补足事件输入后复查。原脚本和补充脚本都使用构造的 `ClipboardEvent`，没有读取系统剪贴板。WebKit 替换时旧连接报错，可另取两份副本，在同一次等待中分别记录有无错误与是否最终关闭。

```bash
if grep -q ' terminal_browser exit=1 ' "$base-extra-firefox/result.log"
then
  run_service_check extra-firefox-repeat --engine firefox --suite terminal_browser || echo '保留 Firefox 复验失败'
  if grep -q 'terminal browser failed at system paste' "$base-extra-firefox/captures/terminal_browser.log"
  then
    run_service_check extra-paste --engine firefox --suite terminal_browser --synthetic-paste
  fi
fi
if grep -q ' terminal_browser exit=1 ' "$base-extra-webkit/result.log"
then
  run_service_check extra-webkit-repeat --engine webkit --suite terminal_browser || echo '保留 WebKit 复验失败'
  if grep -q 'Rust replacement' "$base-extra-webkit/captures/terminal_browser.log"
  then
    for i in 1 2
    do
      run_service_check "extra-close$i" --engine webkit --suite terminal_browser --observe-close
    done
  fi
fi
```

## 从原件生成报告

以下 Bash 按实际执行的目录组装参数。已存在的报告不能覆盖。附加内核的原生 Firefox 复验单列在 `extraRepeats.firefox`，合成输入列在 `extra.firefox-synthetic-paste`。WebKit 保留原有 `extra.webkit-repeat` 和 `extra.webkit-close-*`。

```bash
service=()
channels=(--group "$group" --logs)
for part in first socket containers remaining
do
  d="$base-ref-$part"
  service+=(--initial "$d/captures" "$d/result.log")
  channels+=("$d/captures")
done
for mode in repeat adapted
do
  paths=()
  for d in "$base-$mode-"*/
  do
    [[ -d "$d" ]] || continue
    service+=("--$mode" "${d}captures" "${d}result.log")
    paths+=("${d}captures")
  done
  if (( ${#paths[@]} ))
  then
    channels+=("--$mode-logs" "${paths[@]}")
  fi
done
for key in firefox webkit firefox-repeat paste webkit-repeat close1 close2
do
  d="$base-extra-$key"
  [[ -d "$d" ]] || continue
  flag="$key"
  [[ "$key" != close* ]] || flag=webkit-close
  channels+=("--$flag" "$d")
done
python -EsB integration/service_results.py "$pins" "$matrix" "$space/service-$group.json" \
  --pair "$group" "${service[@]}"
python -EsB integration/channel_results.py "$pins" "$matrix" "$space/service-$group.json" \
  "$space/channels-$group.json" "${channels[@]}"
```

007 和 010 的 C 单文件摘要相同。010 通道核验会比对四组完整构建、每个副本的 Web、清单和脚本，按首次、复验和适配的次序重建全部 234 项服务记录。程序还拒绝早于本批本地冻结时间、重复或经符号链接传入的采集原件。时间检查只能帮助识别误用旧目录，不能证明发布来源。重新运行会生成新的时间和日志摘要。使用原件复算时才预期逐字节相等。
