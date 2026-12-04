# 隔离工作台性能测量

## 观察点

浏览器夹具启动本地临时 HTTPS 服务，加载生产前端，在独立浏览器上下文中使用合成账号。目录从导航开始计时，到首个健康目标的可见会话行进入视口结束。审批从模拟 App Server 写入 JSON-RPC 请求时计时，到浏览器渲染可见的交互横幅结束。每次观测使用单独的浏览器上下文。结果文件记录浏览器引擎、样本数和每次耗时。

ASGI 负载另行测量服务端 HTTP、WebSocket 事件和读取预算。Local 使用磁盘上的临时 SQLite，Central 使用临时所有权清单核准每个模拟 Socket。每 250 ms 记录一次事件循环唤醒延迟、SQLite 空事务取得写入锁所用时间、进程 RSS 和未知操作数量。锁等待含 SQLite 获取保留锁的开销。CPU 和 RSS 仅统计 Python 服务及同进程负载。HTTP 429 的分母为对应负载观测的 HTTP 响应。Local 的重连时间包含夹具设定的离线时段，Central 记录重新连接到新代次就绪所用时间。

分位数使用最近秩法，单位为毫秒。浏览器保留每次耗时，ASGI 对每个指标保留有界窗口、全程样本数和最后 32 个原始值。故障记录保留距起点的秒数。实验使用已有项目虚拟环境及安装好的 Playwright 浏览器。所有输出写入调用方指定的实验目录。

```sh
mkdir -p .local/measure
npm --prefix frontend run build
export PYTHONPATH=backend
.venv/bin/python scripts/measure-browser.py --mode local --samples 12 --output .local/measure/browser-local.json
.venv/bin/python scripts/measure-browser.py --mode central --samples 12 --output .local/measure/browser-central.json
.venv/bin/python scripts/soak.py --seconds 36 --output .local/measure/asgi-local.json
.venv/bin/python scripts/soak-central.py --seconds 40 --fault-interval 30 --result .local/measure/asgi-central.json
```

## 6.1 首次实测

测试基线为 47f741d 的应用代码，采用 x86_64、96 个可用逻辑 CPU、128581 MiB 主机内存和 Python 3.13.5。Chromium 分别访问同机实际运行的 Local 和 Central，各 12 次。每个目标有 10 条合成元数据，两个模式各用 1 个活动浏览器。

| 模式 | 观察点 | 样本数 | P50 ms | P95 ms | P99 ms |
| --- | --- | ---: | ---: | ---: | ---: |
| Local | 导航到目录首行可见 | 12 | 831.5 | 887.3 | 887.3 |
| Local | 原生审批事件到横幅可见 | 12 | 48.4 | 67.5 | 67.5 |
| Central | 导航到目录首行可见 | 12 | 872.4 | 902.4 | 902.4 |
| Central | 原生审批事件到横幅可见 | 12 | 557.6 | 575.0 | 575.0 |

浏览器原始样本按运行顺序排列，单位为毫秒。

- Local 目录　887.3, 765.7, 837.4, 856.1, 845.7, 809.1, 870.7, 840.3, 831.5, 797.1, 818.2, 817.2。
- Local 审批　67.5, 28.7, 60.2, 53.3, 46.1, 38.9, 51.9, 52.1, 49.9, 36.6, 48.4, 48.0。
- Central 目录　902.4, 866.4, 872.4, 890.7, 882.8, 816.2, 878.7, 843.5, 866.4, 890.4, 860.9, 885.5。
- Central 审批　353.2, 575.0, 557.6, 569.2, 557.3, 398.7, 566.7, 297.0, 570.5, 560.9, 552.5, 568.7。

ASGI 实验单独运行。Local 有 30 个会话和 5 个逻辑客户端，Central 有 5 个用户、10 个目标、1,000 条元数据和 10 个逻辑客户端，每个用户使用两台模拟设备。下列 SQLite 和事件循环时间均以毫秒计。

- Local 实际 36.39 秒，HTTP 429 为 0/849，最终未知操作 0，CPU 5.058 秒，峰值 RSS 84.25 MiB。SQLite 写锁取得 P95 为 0.083，事件循环延迟 P95 为 8.265，两者各 143 次。第 30.346 秒注入一次断线，恢复 301.185 ms。
- Central 实际 41.92 秒，HTTP 429 为 0/445，最终未知操作 0，CPU 14.334 秒，峰值 RSS 94.5 MiB。SQLite 写锁取得 P95 为 0.054，事件循环延迟 P95 为 22.359，两者各 156 次。第 30.005 秒注入一次断线，恢复 53.097 ms。
