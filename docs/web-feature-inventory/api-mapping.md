# Web 到 Python 的接口对照

[分域清单](README.md) · [入口与反查索引](api-index.jsonl) · [测试位置](checks.md) · [v2 接口契约](../api-v2.json) · [事件契约](../events-v2.json)

上面两项契约链接指向本分支相邻文件。原始行号和顺序以 `$lab/original/docs/` 的固定提交副本为准。沿用初版按路径和方法分配的编号。本次新增的 `PATCH /api/v2/session-order` 使用 H114，旧编号不移动。每个 H 号对应一个 HTTP 操作，E 和 T 分别属于工作台与终端通道。P 号补充页面和静态入口。生成类型只用来交叉核对，不作为页面发起过请求的依据。

“处理”收录读取、发送或处理结果的入口，包含有条件的后续回读。“上游”表示进入前已取得的信息，同一编号再次请求时可同时出现。二者的全部原始编号和测试编号保存在机器索引里。

“观测”记录合成浏览器发出的 HTTP 请求或建立通道的迹象。Y 号只证明对应 Python 处理函数被调用，同一函数挂载多个路径或处理多种消息时记录共享。消息的具体分派、约束与结果须结合逐项用例和实现行号核对。

浏览器路径从 `frontend/` 起算。Python 路径从 `backend/codex_rc/` 起算，`scripts/` 从仓库根目录起算。箭头 ↑ 表示浏览器上行，↓ 表示服务端下行。

## HTTP 操作

| 编号 | 路由或消息 | 归属 | 处理 | 上游 | 示例 |
|---|---|---|---:|---:|---:|
| [H001](#h001) | `GET /api/v2/admin/account-tickets` | 已接入 | 30 | 8 | 0 |
| [H002](#h002) | `POST /api/v2/admin/account-tickets` | 已接入 | 3 | 23 | 0 |
| [H003](#h003) | `DELETE /api/v2/admin/account-tickets/{ticket_id}` | 已接入 | 3 | 0 | 0 |
| [H004](#h004) | `GET /api/v2/admin/open-invitations` | 已接入 | 30 | 4 | 0 |
| [H005](#h005) | `POST /api/v2/admin/open-invitations` | 已接入 | 2 | 15 | 0 |
| [H006](#h006) | `GET /api/v2/admin/updates` | 已接入 | 22 | 100 | 0 |
| [H007](#h007) | `POST /api/v2/admin/updates` | 已接入 | 27 | 61 | 0 |
| [H008](#h008) | `GET /api/v2/admin/users` | 已接入 | 30 | 40 | 0 |
| [H009](#h009) | `POST /api/v2/admin/users` | 已接入 | 5 | 1 | 0 |
| [H010](#h010) | `POST /api/v2/admin/users/generated` | 已接入 | 3 | 4 | 0 |
| [H011](#h011) | `PATCH /api/v2/admin/users/{user_id}` | 已接入 | 3 | 0 | 0 |
| [H012](#h012) | `POST /api/v2/admin/users/{user_id}/offboard` | 已接入 | 2 | 0 | 0 |
| [H013](#h013) | `PATCH /api/v2/admin/users/{user_id}/role` | 已接入 | 4 | 0 | 0 |
| [H014](#h014) | `POST /api/v2/admin/users/{user_id}/temporary-password` | 已接入 | 2 | 0 | 0 |
| [H015](#h015) | `GET /api/v2/appearance` | 已接入 | 42 | 693 | 0 |
| [H016](#h016) | `PUT /api/v2/appearance` | 已接入 | 59 | 97 | 0 |
| [H017](#h017) | `GET /api/v2/approved-bindings` | 已接入 | 35 | 4 | 0 |
| [H018](#h018) | `POST /api/v2/auth/account-tickets/consume` | 已接入 | 12 | 0 | 0 |
| [H019](#h019) | `POST /api/v2/auth/confirm` | 无页面调用 | 0 | 0 | 0 |
| [H020](#h020) | `POST /api/v2/auth/login` | 已接入 | 8 | 9 | 0 |
| [H021](#h021) | `POST /api/v2/auth/logout` | 已接入 | 7 | 10 | 0 |
| [H022](#h022) | `POST /api/v2/auth/password` | 已接入 | 17 | 2 | 0 |
| [H023](#h023) | `POST /api/v2/auth/recover` | 已接入 | 11 | 0 | 0 |
| [H024](#h024) | `GET /api/v2/auth/recovery-settings` | 已接入 | 4 | 15 | 0 |
| [H025](#h025) | `POST /api/v2/auth/recovery-settings` | 已接入 | 8 | 3 | 0 |
| [H026](#h026) | `POST /api/v2/auth/register` | 已接入 | 4 | 5 | 0 |
| [H027](#h027) | `GET /api/v2/auth/session` | 已接入 | 139 | 998 | 0 |
| [H028](#h028) | `GET /api/v2/deployment` | 已接入 | 11 | 111 | 0 |
| [H029](#h029) | `GET /api/v2/diagnostics` | 无页面调用 | 0 | 0 | 0 |
| [H030](#h030) | `POST /api/v2/enroll-ssh` | 已接入 | 8 | 8 | 0 |
| [H031](#h031) | `POST /api/v2/enroll-windows-ssh` | 已接入 | 7 | 8 | 0 |
| [H032](#h032) | `GET /api/v2/enrollment-policy` | 已接入 | 37 | 37 | 0 |
| [H033](#h033) | `GET /api/v2/environment-requests` | 已接入 | 34 | 8 | 0 |
| [H034](#h034) | `POST /api/v2/environment-requests` | 已接入 | 4 | 1 | 0 |
| [H035](#h035) | `DELETE /api/v2/environment-requests/{request_id}` | 已接入 | 2 | 0 | 0 |
| [H036](#h036) | `GET /api/v2/health/live` | 无页面调用 | 0 | 0 | 0 |
| [H037](#h037) | `GET /api/v2/health/ready` | 教程文本 | 0 | 0 | 3 |
| [H038](#h038) | `GET /api/v2/notifications` | 已接入 | 24 | 55 | 0 |
| [H039](#h039) | `PUT /api/v2/notifications` | 已接入 | 26 | 23 | 0 |
| [H040](#h040) | `GET /api/v2/notifications/open/{ticket}` | 已接入 | 13 | 33 | 0 |
| [H041](#h041) | `POST /api/v2/notifications/test` | 已接入 | 10 | 9 | 0 |
| [H042](#h042) | `GET /api/v2/prompts` | 已接入 | 18 | 43 | 0 |
| [H043](#h043) | `PUT /api/v2/prompts` | 已接入 | 26 | 6 | 0 |
| [H044](#h044) | `POST /api/v2/ssh-host-check` | 已接入 | 10 | 18 | 0 |
| [H045](#h045) | `GET /api/v2/targets` | 已接入 | 717 | 1004 | 0 |
| [H046](#h046) | `POST /api/v2/targets` | 已接入 | 5 | 0 | 0 |
| [H047](#h047) | `DELETE /api/v2/targets/{target_id}` | 已接入 | 1 | 0 | 0 |
| [H048](#h048) | `GET /api/v2/targets/{target_id}` | 无页面调用 | 0 | 0 | 0 |
| [H049](#h049) | `PATCH /api/v2/targets/{target_id}` | 已接入 | 3 | 0 | 0 |
| [H050](#h050) | `GET /api/v2/targets/{target_id}/account` | 无页面调用 | 0 | 0 | 0 |
| [H051](#h051) | `GET /api/v2/targets/{target_id}/account/usage` | 无页面调用 | 0 | 0 | 0 |
| [H052](#h052) | `GET /api/v2/targets/{target_id}/active-threads` | 已接入 | 66 | 732 | 0 |
| [H053](#h053) | `POST /api/v2/targets/{target_id}/batch` | 已接入 | 13 | 33 | 0 |
| [H054](#h054) | `GET /api/v2/targets/{target_id}/batches/{batch_id}` | 已接入 | 30 | 18 | 0 |
| [H055](#h055) | `POST /api/v2/targets/{target_id}/connect` | 已接入 | 10 | 29 | 0 |
| [H056](#h056) | `GET /api/v2/targets/{target_id}/credentials` | 已接入 | 28 | 33 | 0 |
| [H057](#h057) | `POST /api/v2/targets/{target_id}/credentials` | 已接入 | 2 | 2 | 0 |
| [H058](#h058) | `DELETE /api/v2/targets/{target_id}/credentials/candidates/{candidate_id}` | 已接入 | 1 | 0 | 0 |
| [H059](#h059) | `POST /api/v2/targets/{target_id}/credentials/rotate` | 已接入 | 1 | 3 | 0 |
| [H060](#h060) | `GET /api/v2/targets/{target_id}/directories` | 已接入 | 20 | 31 | 0 |
| [H061](#h061) | `POST /api/v2/targets/{target_id}/directories` | 已接入 | 8 | 45 | 0 |
| [H062](#h062) | `POST /api/v2/targets/{target_id}/directory-tree` | 已接入 | 32 | 52 | 0 |
| [H063](#h063) | `POST /api/v2/targets/{target_id}/disconnect` | 已接入 | 4 | 1 | 0 |
| [H064](#h064) | `GET /api/v2/targets/{target_id}/limits` | 已接入 | 14 | 56 | 0 |
| [H065](#h065) | `GET /api/v2/targets/{target_id}/models` | 已接入 | 15 | 8 | 0 |
| [H066](#h066) | `GET /api/v2/targets/{target_id}/operation-history` | 已接入 | 42 | 42 | 0 |
| [H067](#h067) | `GET /api/v2/targets/{target_id}/operations` | 已接入 | 619 | 194 | 0 |
| [H068](#h068) | `GET /api/v2/targets/{target_id}/operations/{operation_id}` | 已接入 | 102 | 107 | 0 |
| [H069](#h069) | `POST /api/v2/targets/{target_id}/operations/{operation_id}/review` | 已接入 | 18 | 6 | 0 |
| [H070](#h070) | `GET /api/v2/targets/{target_id}/pending` | 已接入 | 315 | 557 | 0 |
| [H071](#h071) | `GET /api/v2/targets/{target_id}/plan-tool` | 已接入 | 28 | 68 | 0 |
| [H072](#h072) | `PATCH /api/v2/targets/{target_id}/plan-tool` | 已接入 | 12 | 3 | 0 |
| [H073](#h073) | `GET /api/v2/targets/{target_id}/preferences` | 已接入 | 67 | 233 | 0 |
| [H074](#h074) | `PATCH /api/v2/targets/{target_id}/preferences` | 已接入 | 55 | 8 | 0 |
| [H075](#h075) | `POST /api/v2/targets/{target_id}/reconnect` | 已接入 | 5 | 27 | 0 |
| [H076](#h076) | `POST /api/v2/targets/{target_id}/recovery` | 已接入 | 4 | 0 | 0 |
| [H077](#h077) | `DELETE /api/v2/targets/{target_id}/saved-password` | 已接入 | 1 | 0 | 0 |
| [H078](#h078) | `POST /api/v2/targets/{target_id}/scan` | 已接入 | 12 | 0 | 0 |
| [H079](#h079) | `GET /api/v2/targets/{target_id}/status` | 已接入 | 50 | 107 | 0 |
| [H080](#h080) | `GET /api/v2/targets/{target_id}/threads` | 已接入 | 115 | 785 | 0 |
| [H081](#h081) | `POST /api/v2/targets/{target_id}/threads` | 已接入 | 9 | 18 | 0 |
| [H082](#h082) | `DELETE /api/v2/targets/{target_id}/threads/{thread_id}` | 已接入 | 9 | 3 | 0 |
| [H083](#h083) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/archive` | 保留适配器 | 0 | 0 | 1 |
| [H084](#h084) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/children/{child_id}/transcript` | 已接入 | 16 | 6 | 0 |
| [H085](#h085) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/collaboration` | 已接入 | 25 | 2 | 0 |
| [H086](#h086) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/control` | 已接入 | 580 | 652 | 0 |
| [H087](#h087) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/delete-diagnostics` | 已接入 | 6 | 27 | 0 |
| [H088](#h088) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/details` | 已接入 | 132 | 414 | 0 |
| [H089](#h089) | `PATCH /api/v2/targets/{target_id}/threads/{thread_id}/goal` | 已接入 | 32 | 16 | 0 |
| [H090](#h090) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/history-search` | 已接入 | 17 | 32 | 0 |
| [H091](#h091) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/interactions` | 已接入 | 405 | 671 | 0 |
| [H092](#h092) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/interactions/{request_key}/responses` | 已接入 | 320 | 15 | 0 |
| [H093](#h093) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/interrupt` | 已接入 | 6 | 1 | 0 |
| [H094](#h094) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/items/{item_id}` | 已接入 | 44 | 139 | 0 |
| [H095](#h095) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/message-time` | 已接入 | 9 | 14 | 0 |
| [H096](#h096) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/messages` | 已接入 | 51 | 55 | 0 |
| [H097](#h097) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/models` | 已接入 | 19 | 58 | 0 |
| [H098](#h098) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/permission-profiles` | 已接入 | 19 | 26 | 0 |
| [H099](#h099) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/plan-release` | 已接入 | 11 | 12 | 0 |
| [H100](#h100) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/plan-release` | 已接入 | 4 | 2 | 0 |
| [H101](#h101) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/project-files` | 已接入 | 26 | 23 | 0 |
| [H102](#h102) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/reading` | 已接入 | 39 | 8 | 0 |
| [H103](#h103) | `PATCH /api/v2/targets/{target_id}/threads/{thread_id}/reading` | 已接入 | 25 | 1 | 0 |
| [H104](#h104) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/rename` | 已接入 | 8 | 0 | 0 |
| [H105](#h105) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/resume` | 已接入 | 7 | 1 | 0 |
| [H106](#h106) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/settings` | 无页面调用 | 0 | 0 | 0 |
| [H107](#h107) | `PATCH /api/v2/targets/{target_id}/threads/{thread_id}/settings` | 已接入 | 49 | 8 | 0 |
| [H108](#h108) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/transcript` | 已接入 | 99 | 284 | 0 |
| [H109](#h109) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/turns/{turn_id}/activity` | 已接入 | 35 | 99 | 0 |
| [H110](#h110) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/unarchive` | 已接入 | 4 | 0 | 0 |
| [H111](#h111) | `GET /api/v2/threads` | 无页面调用 | 0 | 0 | 0 |
| [H112](#h112) | `GET /api/v2/workspaces` | 无页面调用 | 0 | 0 | 0 |
| [H113](#h113) | `GET /api/v2/workspaces/{workspace_id}/members` | 无页面调用 | 0 | 0 | 0 |
| [H114](#h114) | `PATCH /api/v2/session-order` | 已接入 | 38 | 8 | 0 |

## 工作台 WebSocket

| 编号 | 路由或消息 | 归属 | 处理 | 上游 | 示例 |
|---|---|---|---:|---:|---:|
| [E00](#e00) | `工作台握手` | 已接入 | 15 | 85 | 0 |
| [E01](#e01) | `↑transcript.subscribe` | 已接入 | 38 | 71 | 0 |
| [E02](#e02) | `↑workbench.ping` | 已接入 | 8 | 9 | 0 |
| [E03](#e03) | `↑workbench.visibility` | 已接入 | 6 | 2 | 0 |
| [E04](#e04) | `↓targets.changed` | 已接入 | 48 | 279 | 0 |
| [E05](#e05) | `↓transcript.live` | 已接入 | 88 | 275 | 0 |
| [E06](#e06) | `↓workbench.pong` | 已接入 | 6 | 3 | 0 |
| [E07](#e07) | `↓service.updating` | 已接入 | 5 | 18 | 0 |
| [E08](#e08) | `↓mutes.changed` | 已接入 | 9 | 17 | 0 |
| [E09](#e09) | `关闭` | 已接入 | 19 | 24 | 0 |

## 终端 WebSocket

| 编号 | 路由或消息 | 归属 | 处理 | 上游 | 示例 |
|---|---|---|---:|---:|---:|
| [T00](#t00) | `终端握手` | 已接入 | 36 | 45 | 0 |
| [T01](#t01) | `↑open` | 已接入 | 21 | 35 | 0 |
| [T02](#t02) | `↑resize` | 已接入 | 1 | 0 | 0 |
| [T03](#t03) | `↑close` | 已接入 | 37 | 1 | 0 |
| [T04](#t04) | `↑end` | 已接入 | 2 | 2 | 0 |
| [T05](#t05) | `↑inspect` | 已接入 | 12 | 22 | 0 |
| [T06](#t06) | `↓ready` | 已接入 | 19 | 467 | 0 |
| [T07](#t07) | `↓error` | 已接入 | 20 | 7 | 0 |
| [T08](#t08) | `↓idle` | 已接入 | 1 | 0 | 0 |
| [T09](#t09) | `↓inventory` | 已接入 | 17 | 42 | 0 |
| [T10](#t10) | `↓status` | 已接入 | 6 | 24 | 0 |
| [T11](#t11) | `↓ended` | 已接入 | 2 | 0 | 0 |
| [T12](#t12) | `↑binary` | 已接入 | 297 | 0 | 0 |
| [T13](#t13) | `↓binary` | 已接入 | 3 | 24 | 0 |

## 页面与公共资源

| 编号 | 路由或消息 | 归属 | 处理 | 上游 | 示例 |
|---|---|---|---:|---:|---:|
| [P01](#p01) | `页面壳` | 已接入 | 64 | 48 | 0 |
| [P02](#p02) | `公共资源` | 已接入 | 83 | 64 | 0 |

## 从调用表达式反查

静态索引核对 115 处请求表达式及 2 处 WebSocket 构造。包括缓存预取、资源请求和底层封装。下面列出 7 处按操作或状态分流的调用，以及 5 处通用封装。每个表达式的原始行范围见 `source-ledger.jsonl` 的 `requests`。

| 调用位置 | 分流结果或职责 |
|---|---|
| `public/sw.js:141-146` | [H038](#h038) [H040](#h040) |
| `src/EnvironmentEnrollment.vue:234-246` | [H030](#h030) [H031](#h031) |
| `src/adapters/apiV2.ts:513-519` | [H081](#h081) [H082](#h082) [H083](#h083) [H104](#h104) [H105](#h105) [H110](#h110) |
| `src/adapters/apiV2.ts:722-722` | [H093](#h093) [H096](#h096) [H107](#h107) |
| `src/adapters/deployment.ts:12-12` | [H027](#h027) [H028](#h028) |
| `src/useLogout.ts:30-38` | [H021](#h021) [H027](#h027) |
| `src/workspace/serviceUpdates.ts:104-110` | [H006](#h006) [H007](#h007) |
| `apiV2:45` | GET 参数和路径前缀的共用适配器 |
| `apiV2:47` | 带繁忙等待的工作台读取适配器 |
| `apiV2:91` | 提交操作号、代次和方法的公共写入路径 |
| `api:115` | 资源繁忙时重试读取的内部 GET |
| `api:224` | 普通 HTTP 请求最终使用的 fetch。路径、方法由上层传入 |

<a id="dispatch"></a>

## 共用写入检查

下列 14 个 HTTP 操作由 `server/controls.py` 进入操作执行器。H053 先预留整个批次，再逐项派发。H107 根据表单切换设置或权限。具体写入和原生约束见各操作的条目。

[H053](#h053)、[H072](#h072)、[H081](#h081)、[H082](#h082)、[H083](#h083)、[H089](#h089)、[H092](#h092)、[H093](#h093)、[H096](#h096)、[H100](#h100)、[H104](#h104)、[H105](#h105)、[H107](#h107)、[H110](#h110)

**原生身份与代次**　核对工作区、用户、目标与代次。Python 直接用 account/read，必要时用 accountSession/list 复核活动身份，不经过浏览器的 H050。明确无账号或 API Key 时限定本代记录，身份不可核实时禁止新写入。

`server/operation_execution.py:111-166` `usage.py:385-437` `usage.py:444-461` `server/operation_execution.py:340-369`

**操作记录与并发**　按作用域、原操作号和请求指纹处理重复，检查未决冲突。每个目标同时至多四条 submitting。central_operations 留存发起设备、原代次与执行器，结束时按执行器回填。H096 的 followCurrent 等待上限另按会话计算。

`server/operation_journal.py:222-267` `server/operation_journal.py:268-333`

**派发与结果归类**　进入执行器和真正发送分开核对。带 before_send 的原生写先做异步检查，再在发送锁里同步确认。失败要区分明确拒绝、从未派发与已发后结果不明。交互可能还要等待原生确认，异步题本地关闭不派发通用按键。

`server/operation_execution.py:390-419` `server/operation_execution.py:441-512` `rpc.py:105-115` `rpc.py:209-223`

## 各操作与消息的实现

`api-index.jsonl` 中 `calls` 定位请求表达式，`browser` 也包括前置判断和响应处理。`symbols` 按实现区间列出相交的类或函数全名，含模块级声明的区间可能没有函数名。共享检查记录在 `sharedPython`。

<a id="h001"></a>

### H001　`GET /api/v2/admin/account-tickets`

**已接入**　平台管理员只查本人签发且未过期的定向邀请和恢复码，按到期排序返回编号、用户名、用途及到期时间，不回显码值

- 契约　`docs/api-v2.json:7414`　`tickets_api_v2_admin_account_tickets_get`　生成映射 `src/generated-api-v2.ts:15-15` `src/generated-api-v2.ts:4180-4292`
- 浏览器　`src/app/ManagementPanel.vue:120`
- 调用表达式　`src/app/ManagementPanel.vue:120-120`
- 路由函数　`tickets` `server/accounts.py:317-326`
- Python 实现　`server/web.py:246-258` `server/accounts.py:317-326` `server/repository.py:253-257`
- 对应定义　`create_app.require` `install_account_routes.tickets`
- 处理　W04-001、W04-003、W04-010–W04-012、W04-022–W04-023、W04-031–W04-032、W04-038、W04-040、W04-048、W04-071–W04-072、W04-075–W04-078、W04-080–W04-083、W04-100–W04-102、W04-113、W04-116–W04-119
- 上游　W04-013–W04-014、W04-098–W04-100、W04-102、W04-104–W04-105
- 观测　`browser` `extra` `paths`
- Python 处理函数　2 个用例，[首个 Y020](checks.md#y020)。Y020、Y024

<a id="h002"></a>

### H002　`POST /api/v2/admin/account-tickets`

**已接入**　管理员签发前在写事务复核权限，定向邀请要求用户名不存在且默认有效一天，恢复码限启用普通账号且固定十五分钟。清理过期记录并检查重复与容量，将摘要写入 account_tickets，原值仅在签发时返回

- 契约　`docs/api-v2.json:7547`　`issue_api_v2_admin_account_tickets_post`　生成映射 `src/generated-api-v2.ts:18-18` `src/generated-api-v2.ts:4293-4411`
- 浏览器　`src/app/ManagementPanel.vue:209`
- 调用表达式　`src/app/ManagementPanel.vue:209-213`
- 路由函数　`issue` `server/accounts.py:365-372`
- Python 实现　`server/accounts.py:365-372` `server/accounts.py:151-160` `server/accounts.py:328-363` `server/repository.py:531-533` `server/web_identity.py:22-33` `server/repository.py:253-257`
- 对应定义　`install_account_routes.issue` `install_account_routes` `install_account_routes.canonical` `install_account_routes.digest` `install_account_routes.issue_ticket` `StateRepository.require_admin` `authorized_session`
- 处理　W04-040、W04-080、W04-082
- 上游　W03-006、W03-042–W03-043、W03-045、W03-047、W03-049、W03-051、W03-053、W03-055、W03-057、W03-181–W03-183、W04-084、W04-086–W04-087、W04-089–W04-090、W04-092–W04-094、W04-096–W04-097
- 观测　`browser` `extra` `paths`
- Python 处理函数　8 个用例，[首个 Y020](checks.md#y020)。Y020–Y022、Y024–Y025、Y028–Y029、Y775

<a id="h003"></a>

### H003　`DELETE /api/v2/admin/account-tickets/{ticket_id}`

**已接入**　管理员按编号及签发人删除自己的定向邀请、开放邀请或恢复码，未匹配返回 404，成功记录审计并刷新前端列表

- 契约　`docs/api-v2.json:7701`　`revoke_api_v2_admin_account_tickets__ticket_id__delete`　生成映射 `src/generated-api-v2.ts:36-36` `src/generated-api-v2.ts:4412-4528`
- 浏览器　`src/app/ManagementPanel.vue:186`
- 调用表达式　`src/app/ManagementPanel.vue:186-186`
- 路由函数　`revoke` `server/accounts.py:390-402`
- Python 实现　`server/accounts.py:390-402` `server/repository.py:531-533` `server/web_identity.py:22-33` `server/repository.py:253-257`
- 对应定义　`install_account_routes.revoke` `StateRepository.require_admin` `authorized_session`
- 处理　W04-100–W04-102
- 观测　`browser` `extra`
- Python 处理函数　2 个用例，[首个 Y021](checks.md#y021)。Y021、Y024

<a id="h004"></a>

### H004　`GET /api/v2/admin/open-invitations`

**已接入**　按管理员本人和未到期条件读取无用户名绑定的开放邀请，仅返回编号和过期时间，页面与定向凭据合并排序

- 契约　`docs/api-v2.json:7854`　`open_invitations_api_v2_admin_open_invitations_get`　生成映射 `src/generated-api-v2.ts:50-50` `src/generated-api-v2.ts:4529-4641`
- 浏览器　`src/app/ManagementPanel.vue:123`
- 调用表达式　`src/app/ManagementPanel.vue:123-123`
- 路由函数　`open_invitations` `server/accounts.py:374-383`
- Python 实现　`server/web.py:246-258` `server/accounts.py:374-383` `server/repository.py:253-257`
- 对应定义　`create_app.require` `install_account_routes.open_invitations`
- 处理　W04-001、W04-003、W04-010–W04-012、W04-022–W04-023、W04-031–W04-032、W04-038、W04-040、W04-048、W04-071–W04-072、W04-075–W04-078、W04-080–W04-083、W04-100–W04-102、W04-113、W04-116–W04-119
- 上游　W04-014、W04-098、W04-101、W04-104
- 观测　`browser` `extra` `paths`
- Python 处理函数　1 个用例，[首个 Y024](checks.md#y024)。Y024

<a id="h005"></a>

### H005　`POST /api/v2/admin/open-invitations`

**已接入**　管理员签发默认有效一天的开放邀请，每次使用唯一内部占位名，允许多个并存。存储摘要并一次返回原值，页面用地址片段生成链接

- 契约　`docs/api-v2.json:7987`　`issue_open_invitation_api_v2_admin_open_invitations_post`　生成映射 `src/generated-api-v2.ts:53-53` `src/generated-api-v2.ts:4642-4760`
- 浏览器　`src/app/ManagementPanel.vue:203`
- 调用表达式　`src/app/ManagementPanel.vue:203-205`
- 路由函数　`issue_open_invitation` `server/accounts.py:385-388`
- Python 实现　`server/accounts.py:37-47` `server/accounts.py:385-388` `server/accounts.py:328-363` `server/repository.py:531-533` `server/repository.py:253-257` `server/web_identity.py:22-33`
- 对应定义　`OpenInvitationBody` `OpenInvitationView` `IssuedOpenInvitation` `install_account_routes.issue_open_invitation` `install_account_routes.issue_ticket` `StateRepository.require_admin` `authorized_session`
- 处理　W04-081、W04-083
- 上游　W03-007、W03-046、W03-048、W03-050、W03-052、W03-054、W03-056、W03-058、W04-084、W04-087、W04-090、W04-093、W04-095–W04-097
- 观测　`browser` `extra`
- Python 处理函数　2 个用例，[首个 Y024](checks.md#y024)。Y024、Y766

<a id="h006"></a>

### H006　`GET /api/v2/admin/updates`

**已接入**　托管模式限获更新授权的平台管理员读取策略、候选缓存与任务阶段，排除已换通道或失去发布方的候选。独立通知模式允许平台管理员读取内存检查结果，禁止安装

- 契约　`docs/api-v2.json:8141`　`status_api_v2_admin_updates_get`　生成映射 `src/generated-api-v2.ts:68-68` `src/generated-api-v2.ts:4761-4873`
- 浏览器　`src/workspace/serviceUpdates.ts:104`
- 调用表达式　`src/workspace/serviceUpdates.ts:104-110`
- 路由函数　`status` `server/updates.py:89-96`
- Python 实现　`server/web.py:421-423` `server/updates.py:64-67` `server/updates.py:89-96` `server/updates.py:31-61` `server/update_state.py:124-155` `server/update_state.py:199-223` `server/update_state.py:260-265` `server/release_notices.py:38-55`
- 对应定义　`create_app.session` `enabled` `install_update_routes.status` `UpdateStatus` `view` `preferences` `public_settings` `ReleaseNotices` `ReleaseNotices.available` `ReleaseNotices.view`
- 处理　W24-618、W24-653–W24-654、W24-658–W24-659、W24-670–W24-671、W24-675、W24-679–W24-686、W24-688–W24-693
- 上游　W22-152、W22-187–W22-188、W22-190、W24-026、W24-032、W24-603–W24-614、W24-616–W24-617、W24-619–W24-651、W24-660–W24-661、W24-663–W24-669、W24-672–W24-673、W24-676–W24-679、W24-681–W24-686、W24-690–W24-709、W24-713–W24-715、W24-720、W24-780–W24-781
- 观测　`workspace` `browser` `extra` `paths`
- Python 处理函数　3 个用例，[首个 Y768](checks.md#y768)。Y768、Y773–Y774

<a id="h007"></a>

### H007　`POST /api/v2/admin/updates`

**已接入**　管理员提交后事务内复核身份。保存策略核验修订、周期和自动授权，独立通知模式仅配置和检查。托管模式按操作号去重并校验候选，任务入队后唤起更新组件。手动检查只刷新候选，安装核验授权、来源和签名后备份切换，按就绪或回滚结果回填状态

- 契约　`docs/api-v2.json:8274`　`submit_api_v2_admin_updates_post`　生成映射 `src/generated-api-v2.ts:71-71` `src/generated-api-v2.ts:4874-4992`
- 浏览器　`src/workspace/serviceUpdates.ts:104`
- 调用表达式　`src/workspace/serviceUpdates.ts:104-110`
- 路由函数　`submit` `server/updates.py:98-137`
- Python 实现　`server/updates.py:16-28` `server/updates.py:64-67` `server/updates.py:98-145` `server/web_identity.py:22-33` `server/update_state.py:226-257` `server/release_notices.py:30-36` `server/release_notices.py:57-146` `server/update_state.py:158-193` `server/updates.py:70-85` `scripts/github-update.py:279-323` `scripts/github-update.py:326-365` `scripts/github-update.py:368-444` `scripts/github-update.py:445-490` `scripts/github-update.py:492-564` `scripts/binary-release.py:190-225` `scripts/publish-central.py:335-412`
- 对应定义　`UpdatePreferences` `UpdateRequest` `enabled` `install_update_routes` `install_update_routes.submit` `install_update_routes.enqueue` `authorized_session` `save_preferences` `ReleaseNotices.reload` `ReleaseNotices` `ReleaseNotices.fetch` `ReleaseNotices.fetch.read` `ReleaseNotices.check` `enqueue` `wake_updater` `discover_all` `authorize` `check_delegation` `tick` `tick.mark` `tick.progress` `tick.gate` `prepare` `publish_binary`
- 处理　W22-152、W22-187–W22-188、W22-190、W24-605、W24-611–W24-613、W24-618–W24-619、W24-626–W24-627、W24-648–W24-650、W24-661、W24-663–W24-665、W24-667–W24-669、W24-672、W24-676–W24-678、W24-781
- 上游　W24-603–W24-604、W24-606–W24-610、W24-614、W24-616–W24-617、W24-620–W24-625、W24-628–W24-632、W24-651、W24-660、W24-666、W24-670–W24-671、W24-679、W24-681–W24-686、W24-688–W24-709、W24-713–W24-715、W24-720、W24-780–W24-781
- 观测　`workspace` `extra` `paths`
- Python 处理函数　3 个用例，[首个 Y768](checks.md#y768)。Y768、Y773–Y774

<a id="h008"></a>

### H008　`GET /api/v2/admin/users`

**已接入**　平台管理员按用户名排序读取至多一千名用户，含角色、启用、离场和首次改密状态，仅返回账号视图

- 契约　`docs/api-v2.json:8428`　`users_api_v2_admin_users_get`　生成映射 `src/generated-api-v2.ts:86-86` `src/generated-api-v2.ts:4993-5105`
- 浏览器　`src/app/ManagementPanel.vue:118`
- 调用表达式　`src/app/ManagementPanel.vue:118-118`
- 路由函数　`users` `server/web.py:507-510`
- Python 实现　`server/web.py:246-258` `server/repository.py:583-588` `server/repository.py:488-499`
- 对应定义　`create_app.require` `StateRepository.list_users` `StateRepository.user_view`
- 处理　W04-001、W04-003、W04-010–W04-012、W04-022–W04-023、W04-031–W04-032、W04-038、W04-040、W04-048、W04-071–W04-072、W04-075–W04-078、W04-080–W04-083、W04-100–W04-102、W04-113、W04-116–W04-119
- 上游　W04-013、W04-019–W04-052、W04-105、W04-108–W04-111
- 观测　`browser` `extra` `paths`
- Python 处理函数　5 个用例，[首个 Y025](checks.md#y025)。Y025、Y755、Y761、Y766、Y775

<a id="h009"></a>

### H009　`POST /api/v2/admin/users`

**已接入**　平台管理员指定用户名、初始密码及平台角色。随机密码策略下拒绝手工指定，创建时复核管理权及容量，写入用户、个人工作区和所有者关系，清除同名定向邀请并要求首次改密

- 契约　`docs/api-v2.json:8561`　`create_user_api_v2_admin_users_post`　生成映射 `src/generated-api-v2.ts:89-89` `src/generated-api-v2.ts:5106-5224`
- 浏览器　`src/app/ManagementPanel.vue:280`
- 调用表达式　`src/app/ManagementPanel.vue:280-280`
- 路由函数　`create_user` `server/web.py:512-527`
- Python 实现　`server/web.py:512-527` `server/auth.py:243-247` `server/repository.py:531-557` `server/repository.py:502-512` `server/repository.py:264-266`
- 对应定义　`create_app.create_user` `WebAuth.new_user` `StateRepository` `StateRepository.require_admin` `StateRepository.create_user` `StateRepository.insert_user`
- 处理　W04-071、W04-075、W04-077、W04-113、W04-115
- 上游　W04-114
- 观测　`browser` `extra`
- Python 处理函数　7 个用例，[首个 Y021](checks.md#y021)。Y021、Y023、Y029、Y755–Y756、Y766、Y775

<a id="h010"></a>

### H010　`POST /api/v2/admin/users/generated`

**已接入**　管理员发起随机初始密码建号，复核角色和容量，保存密码散列，建立工作区，清除同名定向邀请并要求首次改密。响应包含初始密码，浏览器复核原身份后才展示

- 契约　`docs/api-v2.json:8715`　`generated_api_v2_admin_users_generated_post`　生成映射 `src/generated-api-v2.ts:106-106` `src/generated-api-v2.ts:5225-5343`
- 浏览器　`src/app/ManagementPanel.vue:275`
- 调用表达式　`src/app/ManagementPanel.vue:275-278`
- 路由函数　`generated` `server/accounts.py:439-449`
- Python 实现　`server/accounts.py:439-449` `server/auth.py:243-247` `server/repository.py:531-557` `server/repository.py:502-512` `server/repository.py:264-266`
- 对应定义　`install_account_routes.generated` `WebAuth.new_user` `StateRepository` `StateRepository.require_admin` `StateRepository.create_user` `StateRepository.insert_user`
- 处理　W04-072、W04-076、W04-078
- 上游　W04-084–W04-085、W04-088、W04-091
- 观测　`extra` `paths`
- Python 处理函数　1 个用例，[首个 Y023](checks.md#y023)。Y023

<a id="h011"></a>

### H011　`PATCH /api/v2/admin/users/{user_id}`

**已接入**　管理员启停账号，离场账号禁止重新启用，禁用管理员须另有已改密的启用管理员。禁用时撤销登录、设备、推送订阅与相关票据，清除找回设置，停止该用户的运行连接、登记及恢复任务

- 契约　`docs/api-v2.json:8869`　`set_user_api_v2_admin_users__user_id__patch`　生成映射 `src/generated-api-v2.ts:127-127` `src/generated-api-v2.ts:5344-5464`
- 浏览器　`src/app/ManagementPanel.vue:376`
- 调用表达式　`src/app/ManagementPanel.vue:376-376`
- 路由函数　`set_user` `server/web.py:529-540`
- Python 实现　`server/web.py:529-540` `server/repository.py:591-616` `server/repository.py:402-405` `server/runtime.py:984-1007` `server/repository.py:531-533` `server/web_identity.py:22-33` `server/repository.py:189-191` `server/repository.py:260-263` `server/repository.py:269-291` `server/repository.py:315-316`
- 对应定义　`create_app.set_user` `StateRepository` `StateRepository.require_other_ready_admin` `StateRepository.set_enabled` `revoke_user_devices` `TargetConnections` `TargetConnections._stop_connections` `TargetConnections.stop_user` `StateRepository.require_admin` `authorized_session`
- 处理　W04-031–W04-032、W04-050
- 观测　`browser` `extra` `paths`
- Python 处理函数　3 个用例，[首个 Y564](checks.md#y564)。Y564、Y756、Y766

<a id="h012"></a>

### H012　`POST /api/v2/admin/users/{user_id}/offboard`

**已接入**　输入用户名确认后永久关闭账号，包含满足管理员保留条件的本人离场。撤销登录、推送订阅、票据和目标授权，清理找回设置、待审申请与保存凭据，在途操作转为未知并停止连接，保留 Codex 会话历史

- 契约　`docs/api-v2.json:9032`　`offboard_user_api_v2_admin_users__user_id__offboard_post`　生成映射 `src/generated-api-v2.ts:140-140` `src/generated-api-v2.ts:5465-5581`
- 浏览器　`src/app/ManagementPanel.vue:315`
- 调用表达式　`src/app/ManagementPanel.vue:315-315`
- 路由函数　`offboard_user` `server/web.py:560-572`
- Python 实现　`server/web.py:560-572` `server/offboarding.py:11-43` `server/repository.py:591-597` `server/repository.py:402-405` `server/runtime.py:984-1007` `server/repository.py:531-533` `server/web_identity.py:22-33` `server/repository.py:189-191` `server/repository.py:260-263` `server/repository.py:269-291` `server/repository.py:315-316` `server/repository.py:89-97`
- 对应定义　`create_app.offboard_user` `depart` `StateRepository.require_other_ready_admin` `revoke_user_devices` `TargetConnections` `TargetConnections._stop_connections` `TargetConnections.stop_user` `StateRepository.require_admin` `authorized_session`
- 处理　W04-038、W04-051
- 观测　`browser` `extra`
- Python 处理函数　2 个用例，[首个 Y564](checks.md#y564)。Y564、Y766

<a id="h013"></a>

### H013　`PATCH /api/v2/admin/users/{user_id}/role`

**已接入**　只修改启用且未离场用户的平台角色，提升须先完成初始改密，降级须保留另一名就绪管理员。实际变更角色时撤销登录、推送订阅、票据和找回设置并停止连接，原环境归属保留

- 契约　`docs/api-v2.json:9185`　`change_role_api_v2_admin_users__user_id__role_patch`　生成映射 `src/generated-api-v2.ts:161-161` `src/generated-api-v2.ts:5582-5702`
- 浏览器　`src/app/ManagementPanel.vue:366`
- 调用表达式　`src/app/ManagementPanel.vue:366-366`
- 路由函数　`change_role` `server/web.py:542-558`
- Python 实现　`server/web.py:542-558` `server/offboarding.py:46-70` `server/repository.py:591-597` `server/repository.py:402-405` `server/runtime.py:984-1007` `server/repository.py:531-533` `server/web_identity.py:22-33` `server/repository.py:189-191` `server/repository.py:269-291`
- 对应定义　`create_app.change_role` `set_platform_role` `StateRepository.require_other_ready_admin` `revoke_user_devices` `TargetConnections` `TargetConnections._stop_connections` `TargetConnections.stop_user` `StateRepository.require_admin` `authorized_session`
- 处理　W04-022–W04-023、W04-026、W04-049
- 观测　`browser` `extra`
- Python 处理函数　2 个用例，[首个 Y766](checks.md#y766)。Y766、Y775

<a id="h014"></a>

### H014　`POST /api/v2/admin/users/{user_id}/temporary-password`

**已接入**　管理员只可为启用且未离场用户重设临时密码。写入前复核账号和管理权，重设管理员还须保留另一名就绪管理员并撤销其签发凭据。清除自助找回设置及发给该用户的找回码，撤销登录和推送订阅，停止连接并要求下次改密

- 契约　`docs/api-v2.json:9348`　`temporary_password_api_v2_admin_users__user_id__temporary_password_post`　生成映射 `src/generated-api-v2.ts:174-174` `src/generated-api-v2.ts:5703-5823`
- 浏览器　`src/app/ManagementPanel.vue:242`
- 调用表达式　`src/app/ManagementPanel.vue:242-244`
- 路由函数　`temporary_password` `server/accounts.py:290-315`
- Python 实现　`server/accounts.py:290-315` `server/accounts.py:132-147` `server/repository.py:591-597` `server/repository.py:402-405` `server/runtime.py:984-1007` `server/repository.py:531-533` `server/web_identity.py:22-33` `server/repository.py:189-191` `server/repository.py:260-263`
- 对应定义　`install_account_routes.temporary_password` `encode_password` `replace_password` `StateRepository.require_other_ready_admin` `revoke_user_devices` `TargetConnections` `TargetConnections._stop_connections` `TargetConnections.stop_user` `StateRepository.require_admin` `authorized_session`
- 处理　W04-048、W04-052
- 观测　`browser` `extra`
- Python 处理函数　2 个用例，[首个 Y029](checks.md#y029)。Y029、Y766

<a id="h015"></a>

### H015　`GET /api/v2/appearance`

**已接入**　按工作区和用户读取个人库中外观与修订，联查 session_menus 的常用操作及全部操作顺序，有外观记录但缺菜单字段时使用默认值。事务内复核登录，无记录时尝试导入同作用域旧设置并转换旧状态栏、宽度和勿扰字段，无设置返回 revision=0、settings=null。超并发上限或读取失败报错

- 契约　`docs/api-v2.json:9511`　`get_appearance_api_v2_appearance_get`　生成映射 `src/generated-api-v2.ts:189-189` `src/generated-api-v2.ts:5824-5936`
- 浏览器　`src/workspace/appearanceStore.ts:109`
- 调用表达式　`src/workspace/appearanceStore.ts:109-109`
- 路由函数　`get_appearance` `server/web.py:368-370`
- Python 实现　`server/web.py:344-361` `server/appearance.py:121-134` `server/registry.py:65-67` `server/personal.py:21-48` `server/personal.py:77-79` `server/appearance.py:212-280` `server/appearance.py:17-36` `server/appearance.py:63-81` `server/personal.py:48-69`
- 对应定义　`create_app` `create_app.appearance` `appearance_with_changes` `TargetRegistry.require_active` `_ensure_private` `personal_db` `_store` `read_appearance` `default_session_menu_actions` `PersonalSettings`
- 处理　W07-237、W07-250、W07-283–W07-284、W07-290–W07-295、W07-310–W07-311、W07-322–W07-323、W07-377、W07-384、W07-394、W07-397–W07-399、W09-093、W22-100、W22-115、W22-122、W24-001–W24-002、W24-013、W24-134–W24-141、W24-143–W24-145、W24-206、W24-292、W24-733、W24-736
- 上游　W03-087、W07-034–W07-040、W07-067、W07-074–W07-077、W07-097、W07-116–W07-130、W07-136–W07-255、W07-278–W07-282、W07-285–W07-290、W07-296–W07-387、W07-392–W07-399、W08-071–W08-074、W08-077–W08-090、W08-094、W09-007、W09-010、W09-053、W09-055、W09-059、W09-061–W09-062、W09-065–W09-066、W09-084–W09-092、W09-094–W09-095、W09-106–W09-109、W09-112、W09-116–W09-117、W09-134、W09-165–W09-167、W09-170–W09-174、W09-177–W09-179、W09-182–W09-198、W09-206、W09-256–W09-257、W09-264–W09-267、W10-042、W10-053–W10-055、W10-062–W10-065、W10-071–W10-074、W10-197–W10-198、W10-201–W10-207、W10-233–W10-237、W10-288–W10-327、W12-001、W12-040–W12-041、W12-153–W12-155、W12-209–W12-219、W12-223–W12-224、W12-226–W12-235、W12-256–W12-258、W12-278–W12-279、W15-002–W15-004、W17-010–W17-012、W18-506–W18-508、W18-540–W18-542、W18-659、W18-663、W18-668–W18-686、W18-722、W18-724、W18-950–W18-951、W19-001、W19-010–W19-016、W19-070、W19-511–W19-516、W19-621–W19-623、W19-632–W19-633、W19-636–W19-637、W19-679–W19-690、W20-002–W20-003、W20-071–W20-079、W20-242、W23-200–W23-201、W23-207、W23-216–W23-217、W23-219–W23-221、W23-223、W23-359、W23-361–W23-362、W23-370、W23-594、W23-620、W23-658、W23-675–W23-676、W24-004–W24-009、W24-021–W24-025、W24-027–W24-031、W24-033–W24-034、W24-038–W24-096、W24-098、W24-101、W24-104–W24-105、W24-132–W24-133、W24-142–W24-143、W24-146–W24-148、W24-215、W24-294–W24-335、W24-337–W24-340、W24-722–W24-724、W24-731–W24-732、W24-739、W24-769–W24-775、W24-782–W24-783
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `timeline` `extra` `paths` `review`
- Python 处理函数　14 个用例，[首个 Y136](checks.md#y136)。Y136、Y145、Y406–Y412、Y414–Y415、Y574、Y762、Y767

<a id="h016"></a>

### H016　`PUT /api/v2/appearance`

**已接入**　校验菜单名称、长度、唯一性。常用项允许空，全部操作须为 12 个动作各一次。复核身份与修订。旧客户端漏传勿扰、常用或全量顺序时分别保留。外观与 session_menus 同事务写，维护有账号依据的勿扰关联，拒绝对已删会话新增关联。任一菜单列表或勿扰变化发 E08。只有勿扰变化才作废相关通知及跳转票据

- 契约　`docs/api-v2.json:9644`　`put_appearance_api_v2_appearance_put`　生成映射 `src/generated-api-v2.ts:191-191` `src/generated-api-v2.ts:5937-6055`
- 浏览器　`src/workspace/appearanceStore.ts:195`
- 调用表达式　`src/workspace/appearanceStore.ts:195-195`
- 路由函数　`put_appearance` `server/web.py:372-374`
- Python 实现　`server/web.py:344-366` `server/appearance.py:43-108` `server/thread_preferences.py:177-191` `server/personal.py:34-48` `server/personal.py:68-89` `server/appearance.py:121-175` `server/appearance.py:212-227` `server/notifications.py:322-333` `server/events.py:161-166` `server/registry.py:65-67` `server/web_identity.py:22-33` `server/appearance.py:17-36` `server/personal.py:49-67`
- 对应定义　`create_app` `create_app.appearance` `create_app.appearance_changed` `PersonalSettings` `PersonalSettings.is_muted` `PersonalSettings.allows_notification` `PersonalSettings.unique_fields` `AppearanceChange` `ThreadPreferenceCleanup.mute_owners` `personal_db` `thread_deleted` `appearance_with_changes` `_store` `Notifications.mutes_changed` `install_catalog_events.appearance_changed` `TargetRegistry.require_active` `authorized_session` `default_session_menu_actions`
- 处理　W07-237、W07-250、W07-279、W07-281–W07-282、W07-286、W07-288、W07-293、W07-310–W07-311、W07-322–W07-323、W07-377、W07-384、W07-398–W07-399、W09-084–W09-091、W09-094–W09-095、W09-187–W09-198、W09-264–W09-267、W23-223、W24-004–W24-009、W24-098、W24-101、W24-104–W24-105、W24-146、W24-337–W24-340、W24-406
- 上游　W07-278、W07-280、W07-289、W07-291–W07-292、W07-294–W07-295、W07-398–W07-399、W09-092、W12-153–W12-155、W12-209–W12-219、W12-223–W12-224、W12-226–W12-235、W15-002–W15-004、W17-010–W17-012、W18-506–W18-508、W18-659、W18-663、W18-722、W18-724、W18-950–W18-951、W20-002–W20-003、W20-071–W20-079、W23-200–W23-201、W23-207、W23-216–W23-217、W23-219–W23-221、W23-359、W23-361–W23-362、W23-370、W23-594、W23-620、W23-658、W23-675–W23-676、W24-100、W24-102–W24-103、W24-142、W24-393–W24-398、W24-403–W24-405、W24-722–W24-724、W24-767–W24-768
- 观测　`workspace` `browser` `operations` `accessibility` `receipts` `webkit` `firefox` `extra` `paths` `review`
- Python 处理函数　18 个用例，[首个 Y136](checks.md#y136)。Y136、Y145、Y398、Y401、Y404、Y406–Y415、Y574、Y762、Y767

<a id="h017"></a>

### H017　`GET /api/v2/approved-bindings`

**已接入**　读取本人工作区内启用且满足 Socket 归属策略的预置绑定，返回地址、平台、指纹及关联目标号。网页在 directOnly 为真时隐藏认领区，否则仅展示尚未认领的记录

- 契约　`docs/api-v2.json:9798`　`approvals_api_v2_approved_bindings_get`　生成映射 `src/generated-api-v2.ts:207-207` `src/generated-api-v2.ts:6056-6168`
- 浏览器　`src/EnvironmentEnrollment.vue:136`
- 调用表达式　`src/EnvironmentEnrollment.vue:136-136`
- 路由函数　`approvals` `server/environments.py:188-190`
- Python 实现　`server/environments.py:188-190` `server/registry.py:440-452` `server/registry.py:231-236` `server/registry.py:75-88` `server/repository.py:70-85`
- 对应定义　`install_environment_routes.approvals` `TargetRegistry.available` `TargetRegistry.verified_claim` `TargetRegistry.view`
- 处理　W05-001、W05-003–W05-005、W05-008–W05-009、W05-038–W05-041、W05-043–W05-047、W05-060–W05-064、W05-074、W05-077、W05-092–W05-094、W05-101–W05-102、W06-001、W06-003–W06-004、W06-010、W06-127、W06-159、W06-173、W07-085
- 上游　W05-002、W05-009–W05-010、W05-087
- 观测　`workspace` `browser` `accessibility` `extra` `paths` `review`
- Python 处理函数　1 个用例，[首个 Y769](checks.md#y769)。Y769

<a id="h018"></a>

### H018　`POST /api/v2/auth/account-tickets/consume`

**已接入**　对用户名与来源限流，预读和消费事务内分别核验票据用途、有效期、签发管理员与目标状态。邀请校验容量及用户名冲突后建立普通用户和个人工作区。凭据找回只替换启用普通账号的密码，清除找回设置并撤销登录、推送订阅和连接。事务内消费一次，成功后仍需登录

- 契约　`docs/api-v2.json:9933`　`consume_api_v2_auth_account_tickets_consume_post`　生成映射 `src/generated-api-v2.ts:226-226` `src/generated-api-v2.ts:6169-6285`
- 浏览器　`src/app/AccountTicketForm.vue:67`
- 调用表达式　`src/app/AccountTicketForm.vue:66-75`
- 路由函数　`consume` `server/accounts.py:404-437`
- Python 实现　`server/accounts.py:404-437` `server/auth.py:58-72` `server/accounts.py:151-174` `server/accounts.py:132-147` `server/repository.py:502-512` `server/repository.py:402-405` `server/runtime.py:984-1007` `server/repository.py:189-191` `server/repository.py:260-266`
- 对应定义　`install_account_routes.consume` `WebAuth.limit_login` `install_account_routes` `install_account_routes.canonical` `install_account_routes.digest` `install_account_routes.lookup` `encode_password` `replace_password` `StateRepository.insert_user` `revoke_user_devices` `TargetConnections` `TargetConnections._stop_connections` `TargetConnections.stop_user`
- 处理　W03-011、W03-042–W03-043、W03-053–W03-056、W03-059、W03-152–W03-155
- 观测　`browser` `extra`
- Python 处理函数　6 个用例，[首个 Y020](checks.md#y020)。Y020–Y022、Y024、Y028–Y029

<a id="h019"></a>

### H019　`POST /api/v2/auth/confirm`

**无页面调用**　后端保留独立身份确认，主线 Web 使用会话协调器核验，无此接口的页面请求

- 契约　`docs/api-v2.json:10074`　`confirm_identity_api_v2_auth_confirm_post`　生成映射 `src/generated-api-v2.ts:243-243` `src/generated-api-v2.ts:6286-6404`
- 浏览器　—
- 路由函数　`confirm_identity` `server/web.py:483-489`
- Python 实现　`server/auth.py:174`
- 对应定义　`WebAuth.confirm`
- 观测　本轮没有观察到浏览器请求
- Python 处理函数　6 个用例，[首个 Y049](checks.md#y049)。Y049、Y069、Y567–Y568、Y755、Y758

<a id="h020"></a>

### H020　`POST /api/v2/auth/login`

**已接入**　验证账号、来源限制及浏览器登录版本。默认管理员以初始密码登录时另限可信入口。创建专属设备和 Web 会话，按记住选项设置有效期及登录响应。无需首次改密时在既有授权、凭据修订、恢复策略和手动断开约束内安排已验证目标恢复，恢复失败不改变登录结果

- 契约　`docs/api-v2.json:10228`　`login_api_v2_auth_login_post`　生成映射 `src/generated-api-v2.ts:260-260` `src/generated-api-v2.ts:6405-6522`
- 浏览器　`src/adapters/apiV2.ts:202`
- 调用表达式　`src/adapters/apiV2.ts:202-202`
- 路由函数　`login` `server/web.py:446-461`
- Python 实现　`server/web.py:435-461` `server/auth.py:114-160` `server/repository.py:559-562` `server/repository.py:618-651` `server/browser_login.py:31-68` `server/runtime.py:205-288` `server/runtime.py:631-658` `server/registry.py:506-547` `server/auth.py:58-72` `passwords.py:57-67`
- 对应定义　`create_app` `create_app.restore_saved_environments` `create_app.login` `WebAuth.login` `StateRepository.login_record` `StateRepository.issue` `browser_version` `claim_browser` `login_response` `TargetConnections` `TargetConnections.restore_after_login` `TargetConnections.saved_restore_revisions` `TargetConnections.restore_target` `TargetConnections.start_saved` `TargetConnections.schedule_extended` `TargetRegistry.require_saved_restore` `WebAuth.limit_login` `trusted_bootstrap_listener`
- 处理　W02-009、W02-017–W02-018、W02-020、W02-047、W06-174、W22-141、W24-745
- 上游　W02-014–W02-016、W02-048、W03-089–W03-093
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `timeline` `extra` `paths` `review`
- Python 处理函数　38 个用例，[首个 Y020](checks.md#y020)。Y020–Y029、Y398–Y401、Y404、Y560、Y565、Y755–Y775

<a id="h021"></a>

### H021　`POST /api/v2/auth/logout`

**已接入**　核对请求设备与当前登录，仅撤销该设备并删除对应 Web 会话与推送订阅。已退出时仍返回未登录状态，不覆盖后续新登录，其他浏览器独立。回执丢失时页面改用会话读取核对

- 契约　`docs/api-v2.json:10378`　`logout_api_v2_auth_logout_post`　生成映射 `src/generated-api-v2.ts:277-277` `src/generated-api-v2.ts:6523-6636`
- 浏览器　`src/useLogout.ts:29-38`
- 调用表达式　`src/useLogout.ts:30-38`
- 路由函数　`logout` `server/web.py:491-502`
- Python 实现　`server/web.py:491-502` `server/auth.py:162-172` `server/repository.py:700-712` `server/repository.py:189-191`
- 对应定义　`create_app.logout` `WebAuth` `WebAuth.identity` `WebAuth.logout` `StateRepository` `StateRepository.revoke` `StateRepository._revoke_device`
- 处理　W02-037–W02-038、W02-040、W02-043、W02-050、W02-052、W03-077
- 上游　W02-039、W02-041–W02-043、W02-051、W02-053–W02-055、W15-134、W24-228
- 观测　`workspace` `browser` `login` `extra` `paths`
- Python 处理函数　6 个用例，[首个 Y023](checks.md#y023)。Y023、Y399、Y755、Y757、Y763–Y764

<a id="h022"></a>

### H022　`POST /api/v2/auth/password`

**已接入**　首次和主动改密均核验旧密码与当前设备，默认管理员首次改密另限可信入口。更新账号、清除强制改密标志及发给该用户的找回码，撤销旧设备和推送订阅，保留自助找回设置，重新签发登录后才执行可用连接恢复。密码已更新但重建登录失败时提示重新登录

- 契约　`docs/api-v2.json:10523`　`change_password_api_v2_auth_password_post`　生成映射 `src/generated-api-v2.ts:294-294` `src/generated-api-v2.ts:6637-6755`
- 浏览器　`src/PasswordChangeForm.vue:30` `src/adapters/apiV2.ts:117`
- 调用表达式　`src/PasswordChangeForm.vue:30-30`
- 路由函数　`change_password` `server/web.py:463-481`
- Python 实现　`server/web.py:463-481` `server/auth.py:207-241` `passwords.py:51-54` `server/repository.py:569-581` `server/repository.py:402-405` `server/repository.py:618-651` `server/browser_login.py:31-68` `server/web.py:435-444` `server/runtime.py:205-288` `server/runtime.py:631-658` `server/registry.py:506-547` `server/repository.py:189-191` `server/repository.py:260-263` `server/auth.py:58-72` `passwords.py:57-67`
- 对应定义　`create_app.change_password` `WebAuth.change_password` `replacement_password_hash` `StateRepository.change_password` `revoke_user_devices` `StateRepository.issue` `browser_version` `claim_browser` `login_response` `create_app.restore_saved_environments` `TargetConnections` `TargetConnections.restore_after_login` `TargetConnections.saved_restore_revisions` `TargetConnections.restore_target` `TargetConnections.start_saved` `TargetConnections.schedule_extended` `TargetRegistry.require_saved_restore` `WebAuth.limit_login` `trusted_bootstrap_listener`
- 处理　W03-092–W03-093、W03-097–W03-098、W03-100、W03-169–W03-171、W03-174–W03-180、W06-175–W06-176
- 上游　W03-172–W03-173
- 观测　`workspace` `browser` `operations` `accessibility` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `timeline` `extra` `paths` `review`
- Python 处理函数　5 个用例，[首个 Y026](checks.md#y026)。Y026、Y029、Y565、Y755、Y766

<a id="h023"></a>

### H023　`POST /api/v2/auth/recover`

**已接入**　自助找回受来源及账号限制，严格匹配个人配置的恢复码、辅助问题或两者组合，管理员必须含恢复码。复查账号后更新口令并清除自助找回设置及发给该用户的找回码，撤销原登录、推送订阅和运行连接，返回接受状态

- 契约　`docs/api-v2.json:10677`　`recover_api_v2_auth_recover_post`　生成映射 `src/generated-api-v2.ts:311-311` `src/generated-api-v2.ts:6756-6872`
- 浏览器　`src/app/AccountTicketForm.vue:56`
- 调用表达式　`src/app/AccountTicketForm.vue:55-64`
- 路由函数　`recover` `server/accounts.py:248-288`
- Python 实现　`server/accounts.py:248-288` `server/auth.py:79-97` `server/accounts.py:132-147` `server/repository.py:402-405` `server/runtime.py:984-1007` `server/repository.py:189-191` `server/repository.py:260-263` `server/repository.py:310-314` `server/accounts.py:157-160`
- 对应定义　`install_account_routes.recover` `WebAuth` `WebAuth.limit_recovery` `WebAuth._limit_account_action` `encode_password` `replace_password` `revoke_user_devices` `TargetConnections` `TargetConnections._stop_connections` `TargetConnections.stop_user` `install_account_routes.digest`
- 处理　W03-011、W03-033–W03-036、W03-059、W03-138–W03-139、W03-149–W03-151
- 观测　`browser` `extra`
- Python 处理函数　3 个用例，[首个 Y025](checks.md#y025)。Y025、Y028–Y029

<a id="h024"></a>

### H024　`GET /api/v2/auth/recovery-settings`

**已接入**　读取当前 Web 用户的 account_recovery 记录，仅返回已配置方式与问题标识，缺省为空，不回传答案和恢复码

- 契约　`docs/api-v2.json:10818`　`read_recovery_api_v2_auth_recovery_settings_get`　生成映射 `src/generated-api-v2.ts:326-326` `src/generated-api-v2.ts:6873-6985`
- 浏览器　`src/app/RecoverySettings.vue:25`
- 调用表达式　`src/app/RecoverySettings.vue:25-30`
- 路由函数　`read_recovery` `server/accounts.py:202-207`
- Python 实现　`server/web.py:246-258` `server/accounts.py:202-207` `server/accounts.py:111-121` `server/repository.py:310-314`
- 对应定义　`create_app.require` `install_account_routes.read_recovery` `recovery_settings`
- 处理　W03-085、W03-107、W03-143、W03-156
- 上游　W03-108–W03-120、W03-144–W03-145
- 观测　`browser` `extra` `paths`
- Python 处理函数　2 个用例，[首个 Y025](checks.md#y025)。Y025、Y028

<a id="h025"></a>

### H025　`POST /api/v2/auth/recovery-settings`

**已接入**　核对找回方式与问题答案组合，管理员不可仅选问题。答案需为 20–256 字符且与当前密码不同。写前复核登录和账号是否变化，以摘要或答案散列替换本人旧配置，选用恢复码的响应一次性返回新码

- 契约　`docs/api-v2.json:10951`　`configure_recovery_api_v2_auth_recovery_settings_post`　生成映射 `src/generated-api-v2.ts:329-329` `src/generated-api-v2.ts:6986-7104`
- 浏览器　`src/app/RecoverySettings.vue:46`
- 调用表达式　`src/app/RecoverySettings.vue:46-54`
- 路由函数　`configure_recovery` `server/accounts.py:209-246`
- Python 实现　`server/accounts.py:209-246` `server/repository.py:559-562` `server/registry.py:65-67` `server/web_identity.py:22-33` `server/repository.py:310-314` `server/accounts.py:157-160`
- 对应定义　`install_account_routes.configure_recovery` `StateRepository.login_record` `TargetRegistry.require_active` `authorized_session` `install_account_routes.digest`
- 处理　W03-116–W03-120、W03-144–W03-145、W03-157
- 上游　W03-121–W03-122、W03-147
- 观测　`browser` `extra`
- Python 处理函数　2 个用例，[首个 Y028](checks.md#y028)。Y028–Y029

<a id="h026"></a>

### H026　`POST /api/v2/auth/register`

**已接入**　仅开放注册时允许匿名提交，按来源限制并检查容量、用户名与有效定向邀请冲突。建立普通用户及个人工作区，保存找回码摘要，一次返回新码，不自动登录

- 契约　`docs/api-v2.json:11105`　`register_api_v2_auth_register_post`　生成映射 `src/generated-api-v2.ts:346-346` `src/generated-api-v2.ts:7105-7221`
- 浏览器　`src/app/AccountTicketForm.vue:47`
- 调用表达式　`src/app/AccountTicketForm.vue:46-51`
- 路由函数　`register` `server/accounts.py:176-200`
- Python 实现　`server/accounts.py:176-200` `server/auth.py:74-77` `server/accounts.py:132-138` `server/repository.py:502-512` `server/repository.py:310-314` `server/accounts.py:151-160` `server/auth.py:86-97`
- 对应定义　`install_account_routes.register` `WebAuth.limit_registration` `encode_password` `StateRepository.insert_user` `install_account_routes` `install_account_routes.canonical` `install_account_routes.digest` `WebAuth._limit_account_action`
- 处理　W03-015–W03-016、W03-059、W03-148
- 上游　W03-011、W03-018–W03-020、W03-146
- 观测　`workspace` `browser` `extra`
- Python 处理函数　1 个用例，[首个 Y025](checks.md#y025)。Y025

<a id="h027"></a>

### H027　`GET /api/v2/auth/session`

**已接入**　无凭据能力查询仅返回共享登录支持。普通读取按浏览器上下文和有效 Web 会话分流，匿名返回登录版本，已登录时核对可选设备头并返回工作区、角色、设备和可用能力，本次 GET 不建立 SSH

- 契约　`docs/api-v2.json:11246`　`session_api_v2_auth_session_get`　生成映射 `src/generated-api-v2.ts:361-361` `src/generated-api-v2.ts:7222-7331`
- 浏览器　`src/adapters/apiV2.ts:156` `src/adapters/deployment.ts:12` `src/adapters/deployment.ts:41` `src/useLogout.ts:29-38`
- 调用表达式　`src/adapters/apiV2.ts:156-156` `src/adapters/deployment.ts:12-12` `src/useLogout.ts:30-38`
- 路由函数　`session` `server/web.py:390-433`
- Python 实现　`server/web.py:390-433` `server/browser_login.py:12-33` `server/auth.py:162-165` `server/repository.py:653-684` `server/repository.py:714-723` `server/updates.py:64-67`
- 对应定义　`create_app.session` `session_token` `browser_key` `BrowserConflict` `browser_version` `WebAuth.identity` `StateRepository.identity` `StateRepository.workspace` `enabled`
- 处理　W01-016、W01-018、W01-020–W01-022、W01-030、W02-001、W02-004–W02-006、W02-009、W02-017–W02-018、W02-021–W02-022、W02-025–W02-026、W02-028、W02-030–W02-035、W02-037–W02-044、W02-047–W02-050、W02-052–W02-055、W03-002、W03-006–W03-007、W03-077、W03-092–W03-093、W03-097–W03-098、W03-100、W03-159–W03-160、W03-162–W03-163、W03-165–W03-166、W03-169、W03-172–W03-173、W03-181–W03-186、W03-188、W04-011、W04-040、W04-049–W04-052、W04-072、W04-076、W04-078、W04-080–W04-084、W04-116、W05-010、W05-076、W06-049、W07-136、W07-141、W07-147–W07-148、W07-153、W07-158、W07-164–W07-165、W08-001、W08-111–W08-113、W09-039、W10-062–W10-066、W10-201–W10-203、W10-291–W10-297、W10-302–W10-303、W10-310–W10-315、W10-320–W10-321、W12-093、W16-214、W18-651、W18-712、W18-816、W22-141、W22-148、W22-157、W22-181–W22-183、W22-206、W23-193–W23-194、W23-357、W23-672、W24-438–W24-439
- 上游　W01-002–W01-004、W01-023–W01-026、W02-002–W02-003、W02-009、W02-014–W02-018、W02-020、W02-023–W02-034、W02-036–W02-038、W02-044、W02-047、W02-050、W02-052、W03-001、W03-003–W03-005、W03-008–W03-010、W03-012–W03-017、W03-021–W03-058、W03-060–W03-062、W03-064、W03-075–W03-078、W03-084–W03-085、W03-087、W03-089–W03-098、W03-100、W03-107–W03-120、W03-131–W03-139、W03-143–W03-145、W03-148–W03-157、W03-159–W03-171、W03-174–W03-188、W04-001、W04-003–W04-004、W04-010–W04-012、W04-014、W04-020–W04-026、W04-029–W04-083、W04-085–W04-098、W04-100–W04-102、W04-104、W04-108–W04-111、W04-113、W04-115–W04-119、W05-001、W05-003–W05-005、W05-038–W05-047、W05-052、W05-074–W05-077、W05-091、W05-101–W05-105、W06-001、W06-003、W06-010、W06-127、W06-158–W06-165、W06-173–W06-178、W07-007–W07-008、W07-013、W07-017–W07-020、W07-035–W07-036、W07-039–W07-040、W07-068–W07-071、W07-073–W07-077、W07-079–W07-083、W07-085、W07-091、W07-098–W07-100、W07-137–W07-138、W07-142–W07-144、W07-154–W07-155、W07-159–W07-161、W07-284、W08-001–W08-002、W08-008、W08-030、W08-037、W08-039–W08-046、W08-049–W08-050、W08-056、W08-058–W08-061、W08-071–W08-074、W08-101–W08-109、W08-111–W08-113、W08-117–W08-118、W08-120、W08-124–W08-127、W08-129、W09-001、W09-013–W09-014、W09-018–W09-026、W09-034–W09-037、W09-039–W09-041、W09-061–W09-062、W09-065–W09-066、W09-093、W09-096、W09-098–W09-103、W09-134、W09-140–W09-145、W09-148、W09-256–W09-257、W10-001–W10-003、W10-009–W10-011、W10-013–W10-014、W10-027、W10-030、W10-038、W10-042–W10-044、W10-047–W10-048、W10-067–W10-069、W10-071–W10-075、W10-077–W10-080、W10-082–W10-083、W10-086、W10-088、W10-102、W10-104–W10-107、W10-120、W10-127、W10-131–W10-134、W10-138–W10-141、W10-143–W10-144、W10-150–W10-153、W10-163–W10-166、W10-171–W10-183、W10-186、W10-191–W10-196、W10-204–W10-207、W10-217–W10-219、W10-223–W10-225、W10-230、W10-236–W10-243、W10-245、W10-250、W10-252–W10-256、W10-263–W10-271、W10-276、W10-282–W10-287、W10-290、W10-298–W10-301、W10-304–W10-309、W10-316–W10-319、W10-322–W10-327、W11-001–W11-003、W11-016–W11-017、W11-019–W11-023、W12-204、W12-246、W15-109–W15-111、W15-115、W15-121–W15-123、W15-125–W15-128、W15-130–W15-134、W15-137–W15-141、W15-165、W15-168–W15-171、W15-180–W15-181、W15-196–W15-202、W15-219–W15-226、W16-091–W16-092、W16-154–W16-156、W16-160–W16-163、W16-178、W16-180、W16-184、W16-186–W16-190、W16-192、W16-195、W16-198–W16-199、W16-201–W16-215、W16-237–W16-238、W17-002、W17-021–W17-032、W17-040–W17-045、W17-052–W17-054、W17-063–W17-067、W17-070–W17-073、W17-075–W17-078、W17-122、W17-127、W17-138–W17-144、W17-157–W17-159、W17-163–W17-165、W17-206–W17-212、W17-218–W17-220、W18-521、W18-725–W18-731、W18-796–W18-810、W18-831、W21-100、W21-107–W21-112、W21-119–W21-122、W22-001–W22-002、W22-015–W22-016、W22-030、W22-088、W22-113、W22-124、W22-140–W22-141、W22-145–W22-147、W22-153、W22-157、W22-166、W22-170–W22-172、W22-181–W22-186、W22-189、W22-207、W23-003–W23-004、W23-007、W23-009–W23-011、W23-027–W23-028、W23-032、W23-048–W23-051、W23-062–W23-063、W23-093、W23-117–W23-121、W23-329、W23-343–W23-346、W23-364–W23-366、W23-368–W23-369、W24-001–W24-002、W24-013、W24-025–W24-026、W24-031–W24-032、W24-125–W24-131、W24-134–W24-139、W24-206、W24-215、W24-217–W24-221、W24-223、W24-235–W24-238、W24-241、W24-248、W24-254–W24-263、W24-269–W24-277、W24-280–W24-287、W24-292、W24-437、W24-440、W24-442–W24-444、W24-446–W24-449、W24-452–W24-453、W24-458–W24-459、W24-465–W24-467、W24-469、W24-590–W24-592、W24-602–W24-605、W24-607–W24-613、W24-615–W24-619、W24-621–W24-627、W24-629–W24-650、W24-653–W24-656、W24-658–W24-659、W24-661–W24-665、W24-667–W24-673、W24-675–W24-686、W24-688–W24-693、W24-733、W24-735–W24-738、W24-746–W24-748、W24-777、W24-780–W24-781
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `latency` `timeline` `extra` `paths` `review`
- Python 处理函数　41 个用例，[首个 Y018](checks.md#y018)。Y018、Y020–Y029、Y053、Y398–Y401、Y404、Y560、Y565、Y666、Y755–Y775

<a id="h028"></a>

### H028　`GET /api/v2/deployment`

**已接入**　启动时公开读取 v2 标记、独立终端开关及部署的消息、图片和文件限额。页面拒绝旧模式或不兼容标记，使用服务器允许的限制初始化输入

- 契约　`docs/api-v2.json:11371`　`deployment_api_v2_deployment_get`　生成映射 `src/generated-api-v2.ts:378-378` `src/generated-api-v2.ts:7332-7441`
- 浏览器　`src/adapters/deployment.ts:12` `src/adapters/deployment.ts:26`
- 调用表达式　`src/adapters/deployment.ts:12-12`
- 路由函数　`deployment` `server/web.py:260-266`
- Python 实现　`server/web.py:260-266` `server/schemas.py:113-116` `server/config.py:219` `server/config.py:232` `message_limits.py:12-27`
- 对应定义　`create_app.deployment` `DeploymentView` `ServerConfig.from_env` `MessageLimits` `MessageLimits.from_env`
- 处理　W01-016–W01-017、W01-019–W01-022、W01-030、W03-172–W03-173、W15-013、W16-001
- 上游　W15-014–W15-016、W15-045、W16-004–W16-005、W16-010–W16-011、W16-041–W16-042、W16-045–W16-055、W16-059–W16-060、W16-076–W16-077、W16-081、W16-091–W16-092、W16-162–W16-163、W16-167–W16-171、W16-178–W16-179、W16-192、W16-222–W16-223、W16-227、W16-237–W16-238、W17-016–W17-032、W17-039–W17-045、W17-218–W17-220、W23-001–W23-004、W23-007、W23-009–W23-011、W23-016、W23-027–W23-028、W23-032、W23-052、W23-062–W23-063、W23-329、W23-338、W23-362–W23-369、W23-377、W24-023、W24-029、W24-033–W24-034、W24-037、W24-057–W24-060、W24-725–W24-730
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `timeline` `extra` `paths` `review`
- Python 处理函数　2 个用例，[首个 Y058](checks.md#y058)。Y058、Y761

<a id="h029"></a>

### H029　`GET /api/v2/diagnostics`

**无页面调用**　后端提供服务诊断，主线工作台不直接请求该路由，连接详情使用目标状态

- 契约　`docs/api-v2.json:11491`　`diagnostics_api_v2_diagnostics_get`　生成映射 `src/generated-api-v2.ts:395-395` `src/generated-api-v2.ts:7442-7554`
- 浏览器　—
- 路由函数　`diagnostics` `server/web.py:280-342`
- Python 实现　`server/web.py:280-342`
- 对应定义　`create_app.diagnostics` `create_app.diagnostics.identify`
- 观测　本轮没有观察到浏览器请求
- Python 处理函数　7 个用例，[首个 Y088](checks.md#y088)。Y088、Y164、Y194–Y196、Y546、Y761

<a id="h030"></a>

### H030　`POST /api/v2/enroll-ssh`

**已接入**　Linux 登记核验预置或首次确认的主机、设备、归属和限流，接受密码或一次性私钥。通过认证 SSH 的 StreamLocal 打开固定 Socket，标准后台缺失且复核通过时才允许一次启动尝试。原生 initialize 与 thread/list 验证后事务写入绑定、目标授权与验证记录，可选加密记住密码，返回连接状态与目录空标记，无法判定时留空

- 契约　`docs/api-v2.json:11626`　`enroll_api_v2_enroll_ssh_post`　生成映射 `src/generated-api-v2.ts:414-414` `src/generated-api-v2.ts:7555-7673`
- 浏览器　`src/EnvironmentEnrollment.vue:235`
- 调用表达式　`src/EnvironmentEnrollment.vue:234-246`
- 路由函数　`enroll` `server/environments.py:84-106`
- Python 实现　`server/environments.py:84-106` `server/first_use_ssh.py:165-208` `server/environments.py:128-186` `server/runtime.py:125-141` `server/ssh_credentials.py:53-67` `server/registry.py:169-219` `server/registry.py:341-378` `server/runtime.py:508-617` `server/runtime.py:290-298` `server/runtime.py:314-365` `server/ssh_connector.py:201-225` `server/ssh_connector.py:357-372` `server/ssh_connector.py:431-465` `rpc.py:117-146` `server/registry.py:380-438` `server/registry.py:460-489` `server/vault.py:165-206` `server/registry.py:65-67` `server/registry.py:231-236`
- 对应定义　`install_environment_routes.enroll` `FirstUseSSH.confirm` `install_environment_routes.verify_enrollment` `install_environment_routes.verify_enrollment.remember` `TargetConnections.supplied_credential` `temporary_credential` `TargetRegistry` `TargetRegistry.transport_binding` `TargetRegistry.policy_socket` `TargetRegistry.existing_binding` `TargetRegistry.check_enrollment` `TargetRegistry.enroll_verified` `TargetConnections` `TargetConnections.enroll` `TargetConnections.verify_catalog` `TargetConnections._new_session` `TargetConnections._publish_connection` `TargetConnections._publish_connection.resolved` `TargetConnections._publish_connection.disconnected` `TargetConnections._publish_connection.deleted` `TargetConnections._publish_connection.plan` `open_pinned_ssh` `SSHAppServerTransport.connect` `SSHAppServerTransport` `SSHAppServerTransport._open_linux_socket` `SSHAppServerTransport._check_start_authorization` `AppServer.connect` `TargetRegistry._approve` `TargetRegistry._claim` `CredentialVault` `CredentialVault.prepare_password` `CredentialVault.commit_password` `TargetRegistry.require_active` `TargetRegistry.verified_claim`
- 处理　W05-043–W05-044、W05-046、W05-049–W05-051、W05-060、W05-094
- 上游　W05-030–W05-031、W05-048、W05-052–W05-053、W05-103–W05-105
- 观测　`workspace` `browser` `extra` `paths`
- Python 处理函数　35 个用例，[首个 Y554](checks.md#y554)。Y554–Y586、Y663、Y671

<a id="h031"></a>

### H031　`POST /api/v2/enroll-windows-ssh`

**已接入**　Windows 登记核验已固定或用户确认的主机及本地账号，接受密码或一次性私钥，独立 Socket 归属策略下拒绝。以 SSH 固定代理访问账号默认控制端点，仅确认标准后台缺失且复核授权后可尝试一次启动。经 initialize 和 thread/list 验证后认领并发布连接，按选择保存密码，返回连接及目录是否为空

- 契约　`docs/api-v2.json:11780`　`enroll_windows_api_v2_enroll_windows_ssh_post`　生成映射 `src/generated-api-v2.ts:431-431` `src/generated-api-v2.ts:7674-7792`
- 浏览器　`src/EnvironmentEnrollment.vue:235`
- 调用表达式　`src/EnvironmentEnrollment.vue:234-246`
- 路由函数　`enroll_windows` `server/environments.py:108-126`
- Python 实现　`server/environments.py:108-126` `server/first_use_ssh.py:165-208` `server/environments.py:128-186` `server/runtime.py:125-141` `server/ssh_credentials.py:53-67` `server/registry.py:178-191` `server/registry.py:341-378` `server/runtime.py:508-617` `server/runtime.py:290-298` `server/runtime.py:314-365` `server/ssh_connector.py:182-188` `server/ssh_connector.py:201-225` `server/ssh_connector.py:265-273` `server/ssh_connector.py:357-368` `server/ssh_connector.py:401-423` `rpc.py:117-146` `server/registry.py:380-438` `server/registry.py:460-489` `server/vault.py:165-206` `server/registry.py:65-67` `server/registry.py:231-236`
- 对应定义　`install_environment_routes.enroll_windows` `FirstUseSSH.confirm` `install_environment_routes.verify_enrollment` `install_environment_routes.verify_enrollment.remember` `TargetConnections.supplied_credential` `temporary_credential` `TargetRegistry.policy_socket` `TargetRegistry` `TargetRegistry.existing_binding` `TargetRegistry.check_enrollment` `TargetRegistry.enroll_verified` `TargetConnections` `TargetConnections.enroll` `TargetConnections.verify_catalog` `TargetConnections._new_session` `TargetConnections._publish_connection` `TargetConnections._publish_connection.resolved` `TargetConnections._publish_connection.disconnected` `TargetConnections._publish_connection.deleted` `TargetConnections._publish_connection.plan` `ApprovedSSHBinding.windows_default` `open_pinned_ssh` `_AppServerBridge` `_AppServerBridge._windows_stream` `_AppServerBridge._windows_proxy` `SSHAppServerTransport.connect` `SSHAppServerTransport._connect_windows` `AppServer.connect` `TargetRegistry._approve` `TargetRegistry._claim` `CredentialVault` `CredentialVault.prepare_password` `CredentialVault.commit_password` `TargetRegistry.require_active` `TargetRegistry.verified_claim`
- 处理　W05-043、W05-045、W05-047、W05-049–W05-051、W05-061
- 上游　W05-030–W05-031、W05-048、W05-052–W05-053、W05-103–W05-105
- 观测　`workspace` `browser` `extra` `paths`
- Python 处理函数　7 个用例，[首个 Y572](checks.md#y572)。Y572、Y577、Y585–Y588、Y671

<a id="h032"></a>

### H032　`GET /api/v2/enrollment-policy`

**已接入**　登录后按可信主机、首次确认网络、独立 Socket 归属策略和凭据库能力返回自助登记、直接登记限制、Windows、首次确认和记住密码开关。独立归属策略关闭 Windows 与首次确认

- 契约　`docs/api-v2.json:11934`　`policy_api_v2_enrollment_policy_get`　生成映射 `src/generated-api-v2.ts:446-446` `src/generated-api-v2.ts:7793-7905`
- 浏览器　`src/EnvironmentEnrollment.vue:138`
- 调用表达式　`src/EnvironmentEnrollment.vue:138-138`
- 路由函数　`policy` `server/environments.py:39-51`
- Python 实现　`server/environments.py:39-51` `server/ownership.py:165-169` `server/vault.py:33-41`
- 对应定义　`install_environment_routes.policy` `has_policy` `vault_available`
- 处理　W05-001、W05-003–W05-005、W05-008–W05-009、W05-038–W05-041、W05-043–W05-047、W05-060–W05-064、W05-074–W05-077、W05-092–W05-094、W05-101–W05-102、W06-001、W06-003–W06-004、W06-010、W06-127、W06-159、W06-173、W07-085
- 上游　W05-002、W05-006–W05-007、W05-009、W05-019–W05-022、W05-026–W05-033、W05-038–W05-047、W05-049–W05-051、W05-054–W05-056、W05-078、W05-080–W05-081、W05-087、W05-091
- 观测　`workspace` `browser` `accessibility` `extra` `paths` `review`
- Python 处理函数　7 个用例，[首个 Y563](checks.md#y563)。Y563、Y569、Y585、Y587、Y661、Y663、Y666

<a id="h033"></a>

### H033　`GET /api/v2/environment-requests`

**已接入**　复核活跃身份，仅查询本人工作区的待处理环境申请，按创建时间和编号排序返回登记信息

- 契约　`docs/api-v2.json:12069`　`proposals_api_v2_environment_requests_get`　生成映射 `src/generated-api-v2.ts:463-463` `src/generated-api-v2.ts:7906-8018`
- 浏览器　`src/EnvironmentEnrollment.vue:137`
- 调用表达式　`src/EnvironmentEnrollment.vue:137-137`
- 路由函数　`proposals` `server/environments.py:202-204`
- Python 实现　`server/environments.py:202-204` `server/registry.py:65-67` `server/registry.py:289-299`
- 对应定义　`install_environment_routes.proposals` `TargetRegistry.require_active` `TargetRegistry.requests`
- 处理　W05-001、W05-003、W05-005、W05-008–W05-009、W05-038–W05-041、W05-043–W05-047、W05-060–W05-064、W05-074、W05-077、W05-092–W05-094、W05-101–W05-102、W06-001、W06-003–W06-004、W06-010、W06-127、W06-159、W06-173、W07-085
- 上游　W05-002、W05-006–W05-008、W05-010、W05-080–W05-081、W05-087
- 观测　`workspace` `browser` `accessibility` `extra` `paths` `review`
- Python 处理函数　2 个用例，[首个 Y566](checks.md#y566)。Y566、Y769

<a id="h034"></a>

### H034　`POST /api/v2/environment-requests`

**已接入**　非直接登记路径验证端点和标签，复核身份及归属冲突，存在核准绑定时返回核准号供页面继续认领。相同申请复用原编号，否则检查每人一百条上限并存入 environment_requests，不建立 SSH 或启动会话

- 契约　`docs/api-v2.json:12202`　`propose_api_v2_environment_requests_post`　生成映射 `src/generated-api-v2.ts:466-466` `src/generated-api-v2.ts:8019-8137`
- 浏览器　`src/EnvironmentEnrollment.vue:253`
- 调用表达式　`src/EnvironmentEnrollment.vue:253-253`
- 路由函数　`propose` `server/environments.py:206-223`
- Python 实现　`server/environments.py:206-223` `server/ssh_connector.py:123-160` `server/registry.py:239-287` `server/ownership.py:115-129` `server/repository.py:100-106`
- 对应定义　`install_environment_routes.propose` `SSHEndpoint` `SSHEndpoint.__post_init__` `SSHEndpoint._validate_identity` `TargetRegistry` `TargetRegistry.label` `TargetRegistry.request` `SocketInventory.assess`
- 处理　W05-038–W05-041
- 上游　W05-048
- 观测　`extra`
- Python 处理函数　2 个用例，[首个 Y566](checks.md#y566)。Y566、Y769

<a id="h035"></a>

### H035　`DELETE /api/v2/environment-requests/{request_id}`

**已接入**　按本人、工作区和申请编号撤销待处理登记，删除成功写审计并刷新列表，记录不可用时返回 404，不撤销已核准绑定

- 契约　`docs/api-v2.json:12356`　`cancel_api_v2_environment_requests__request_id__delete`　生成映射 `src/generated-api-v2.ts:484-484` `src/generated-api-v2.ts:8138-8254`
- 浏览器　`src/EnvironmentEnrollment.vue:501`
- 调用表达式　`src/EnvironmentEnrollment.vue:501-501`
- 路由函数　`cancel` `server/environments.py:225-230`
- Python 实现　`server/environments.py:225-230` `server/registry.py:301-308` `server/web.py:238-240`
- 对应定义　`install_environment_routes.cancel` `TargetRegistry.cancel_request` `create_app.missing_object`
- 处理　W05-008、W05-010
- 观测　`extra`
- Python 处理函数　1 个用例，[首个 Y769](checks.md#y769)。Y769

<a id="h036"></a>

### H036　`GET /api/v2/health/live`

**无页面调用**　服务存活检查，无主线工作台调用

- 契约　`docs/api-v2.json:12509`　`live_api_v2_health_live_get`　生成映射 `src/generated-api-v2.ts:498-498` `src/generated-api-v2.ts:8255-8364`
- 浏览器　—
- 路由函数　`live` `server/web.py:268-270`
- Python 实现　`server/web.py:268-270`
- 对应定义　`create_app.live`
- 观测　本轮没有观察到浏览器请求
- Python 处理函数　2 个用例，[首个 Y196](checks.md#y196)。Y196、Y761

<a id="h037"></a>

### H037　`GET /api/v2/health/ready`

**教程文本**　三处教程示例仅复制就绪地址文本，网页不执行探测。独立请求该地址时服务按是否存在启用管理员返回就绪或不可用

- 契约　`docs/api-v2.json:12629`　`ready_api_v2_health_ready_get`　生成映射 `src/generated-api-v2.ts:515-515` `src/generated-api-v2.ts:8365-8474`
- 浏览器　`src/app/RemoteAccessTutorial.vue:133` `src/app/RemoteAccessTutorial.vue:208` `src/app/RemoteAccessTutorial.vue:233`
- 路由函数　`ready` `server/web.py:272-278`
- Python 实现　`server/web.py:272-278` `server/repository.py:524-528`
- 对应定义　`create_app.ready` `StateRepository.has_admin`
- 示例或独立适配器　W24-548、W24-559、W24-562
- 观测　本轮没有观察到浏览器请求
- Python 处理函数　2 个用例，[首个 Y196](checks.md#y196)。Y196、Y761

<a id="h038"></a>

### H038　`GET /api/v2/notifications`

**已接入**　挂载通知设置、测试后刷新及无票据测试推送展示前读取。复核本人设备，按需初始化受保护的推送密钥，仅返回公开应用密钥与 Web Push、Bark 启用标记

- 契约　`docs/api-v2.json:12749`　`notification_status_api_v2_notifications_get`　生成映射 `src/generated-api-v2.ts:532-532` `src/generated-api-v2.ts:8475-8587`
- 浏览器　`src/NotificationPanel.vue:30` `src/NotificationPanel.vue:100` `public/sw.js:136-146`
- 调用表达式　`public/sw.js:141-146` `src/NotificationPanel.vue:30-30` `src/NotificationPanel.vue:100-100`
- 路由函数　`notification_status` `server/notifications.py:422-424`
- Python 实现　`server/notifications.py:422-424` `server/notifications.py:190-220` `server/notifications.py:247-264` `server/registry.py:65-67` `server/repository.py:174-184`
- 对应定义　`install_notifications.notification_status` `Notifications` `Notifications.key` `Notifications.load` `Notifications.settings` `TargetRegistry.require_active`
- 处理　W24-025、W24-031、W24-033–W24-034、W24-215、W24-217–W24-221、W24-223、W24-280–W24-287、W24-291、W24-334、W24-415–W24-417
- 上游　W24-216、W24-224–W24-227、W24-235–W24-238、W24-241、W24-244–W24-263、W24-269–W24-287、W24-289–W24-290、W24-335、W24-419、W24-776–W24-777
- 观测　`workspace` `browser` `extra` `paths`
- Python 处理函数　1 个用例，[首个 Y399](checks.md#y399)。Y399

<a id="h039"></a>

### H039　`PUT /api/v2/notifications`

**已接入**　按已授权来源和当前设备校验单通道变更。每次仅修改或清除 Web Push 订阅、Bark 配置中的一项，与另一通道合并加密保存，空配置删除。其他活跃设备占用端点时拒绝，撤销设备同步清除订阅

- 契约　`docs/api-v2.json:12882`　`change_notification_api_v2_notifications_put`　生成映射 `src/generated-api-v2.ts:534-534` `src/generated-api-v2.ts:8588-8706`
- 浏览器　`src/NotificationPanel.vue:40`
- 调用表达式　`src/NotificationPanel.vue:40-40`
- 路由函数　`change_notification` `server/notifications.py:426-428`
- Python 实现　`server/notifications.py:426-428` `server/notifications.py:51-92` `server/notifications.py:213-264` `server/repository.py:174-191` `server/registry.py:65-67`
- 对应定义　`install_notifications.change_notification` `PushKeys` `PushKeys.validate_keys` `PushSubscription` `PushSubscription.validate_url` `NotificationChange` `NotificationChange.one_change` `Notifications` `Notifications.load` `Notifications.save` `Notifications.settings` `TargetRegistry.require_active`
- 处理　W24-235–W24-238、W24-241、W24-248、W24-254–W24-263、W24-269–W24-277、W24-777
- 上游　W24-224–W24-228、W24-278–W24-279、W24-393–W24-401、W24-407–W24-408、W24-414、W24-416–W24-417、W24-438–W24-439
- 观测　`workspace` `extra` `paths`
- Python 处理函数　7 个用例，[首个 Y398](checks.md#y398)。Y398–Y401、Y404、Y574、Y734

<a id="h040"></a>

### H040　`GET /api/v2/notifications/open/{ticket}`

**已接入**　原生审批、问题、完成或失败进入去重投递队列，发送前核对会话、前台、偏好及原生账号。跳转票据绑定用户、工作区、设备和连接代次。展示前另验前台状态、类别与交互仍待处理，点击已显示的通知时已解决交互仍可定位，已勿扰或授权过期不返回目标

- 契约　`docs/api-v2.json:13036`　`open_notification_api_v2_notifications_open__ticket__get`　生成映射 `src/generated-api-v2.ts:550-550` `src/generated-api-v2.ts:8707-8821`
- 浏览器　`src/app/RcApp.vue:255` `public/sw.js:136-146`
- 调用表达式　`public/sw.js:141-146` `src/app/RcApp.vue:255-255`
- 路由函数　`open_notification` `server/notifications.py:437-475`
- Python 实现　`sessions.py:468-481` `child_approvals.py:105-111` `server/runtime.py:343` `server/web.py:74-75` `server/appearance.py:90-96` `server/notifications.py:158-163` `server/notifications.py:179-188` `server/notifications.py:311-417` `usage.py:385-437` `usage.py:444-461` `server/notifications.py:271-309` `server/notifications.py:437-475` `server/appearance.py:116-134` `server/registry.py:65-67`
- 对应定义　`SessionManager.event` `ChildApprovals.event` `TargetConnections._publish_connection` `create_app` `PersonalSettings` `PersonalSettings.is_muted` `PersonalSettings.allows_notification` `interaction_current` `Notifications` `Notifications.visibility` `Notifications.foreground` `Notifications.enqueue` `Notifications.mutes_changed` `Notifications.live` `Notifications.deliver` `Notifications.deliver.allowed` `Notifications.deliver.valid` `Notifications.deliver.deliverable` `Notifications.run` `Usage` `Usage.read_identity` `Usage.account_identity` `Usage.account_identity.fetch` `Usage.active_managed_identity` `Notifications.send` `Notifications.send.ready` `install_notifications.open_notification` `account_appearance` `appearance_with_changes` `TargetRegistry.require_active`
- 处理　W24-414、W24-416–W24-417、W24-437–W24-440、W24-446–W24-448、W24-763、W24-765–W24-766
- 上游　W19-490、W22-209、W23-354–W23-355、W24-393–W24-408、W24-418、W24-450–W24-451、W24-455–W24-464
- 观测　`workspace` `extra` `paths`
- Python 处理函数　5 个用例，[首个 Y398](checks.md#y398)。Y398、Y401、Y404、Y574、Y734

<a id="h041"></a>

### H041　`POST /api/v2/notifications/test`

**已接入**　本设备手动测试优先尝试 Web Push，失效端点按状态清除，未成功时可回退 Bark。发送前复核订阅与设备，返回实际接收渠道或失败，测试消息不含会话跳转票据

- 契约　`docs/api-v2.json:13180`　`test_notification_api_v2_notifications_test_post`　生成映射 `src/generated-api-v2.ts:569-569` `src/generated-api-v2.ts:8822-8936`
- 浏览器　`src/NotificationPanel.vue:93`
- 调用表达式　`src/NotificationPanel.vue:93-93`
- 路由函数　`test_notification` `server/notifications.py:430-435`
- Python 实现　`server/notifications.py:430-435` `server/notifications.py:213-220` `server/notifications.py:266-309` `server/notifications.py:118-155` `server/repository.py:686-698`
- 对应定义　`install_notifications.test_notification` `Notifications.load` `Notifications` `Notifications.current` `Notifications.send` `Notifications.send.ready` `web_request` `post` `StateRepository.active_device`
- 处理　W24-280–W24-287、W24-289–W24-290
- 上游　W24-224–W24-227、W24-288、W24-291、W24-415–W24-417
- 观测　`workspace` `extra`
- Python 处理函数　1 个用例，[首个 Y399](checks.md#y399)。Y399

<a id="h042"></a>

### H042　`GET /api/v2/prompts`

**已接入**　复核 Web 登录状态，按工作区与用户读取账号库中的提示词列表和修订号。无记录返回空列表和修订零，无需接入 SSH 目标

- 契约　`docs/api-v2.json:13324`　`get_prompts_api_v2_prompts_get`　生成映射 `src/generated-api-v2.ts:584-584` `src/generated-api-v2.ts:8937-9049`
- 浏览器　`src/promptLibrary.ts:33`
- 调用表达式　`src/promptLibrary.ts:33-38`
- 路由函数　`get_prompts` `server/web.py:376-381`
- Python 实现　`server/web.py:376-381` `server/registry.py:65-67` `server/web_identity.py:22-33` `prompt_library.py:34-43`
- 对应定义　`create_app.get_prompts` `TargetRegistry.require_active` `authorized_session` `read_prompts`
- 处理　W15-121–W15-123、W15-125–W15-127、W15-130–W15-133、W15-137–W15-141、W15-200–W15-202
- 上游　W15-124、W15-128、W15-142–W15-144、W15-149–W15-152、W15-154、W15-157、W15-165、W15-167–W15-171、W15-180–W15-182、W15-196–W15-199、W15-203–W15-207、W15-213–W15-226
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `timeline` `extra` `paths` `review`
- Python 处理函数　1 个用例，[首个 Y770](checks.md#y770)。Y770

<a id="h043"></a>

### H043　`PUT /api/v2/prompts`

**已接入**　对提示词去除首尾空白，检查数量、长度和重复项。在账号库的写事务中复核身份和修订号，按给定顺序持久化，内容未变沿用修订，并发冲突返回 409

- 契约　`docs/api-v2.json:13457`　`put_prompts_api_v2_prompts_put`　生成映射 `src/generated-api-v2.ts:586-586` `src/generated-api-v2.ts:9050-9168`
- 浏览器　`src/promptLibrary.ts:57`
- 调用表达式　`src/promptLibrary.ts:57-57`
- 路由函数　`put_prompts` `server/web.py:383-388`
- Python 实现　`server/web.py:383-388` `server/registry.py:65-67` `prompt_library.py:18-30` `prompt_library.py:46-59` `server/web.py:214-216` `server/web_identity.py:22-33`
- 对应定义　`create_app.put_prompts` `TargetRegistry.require_active` `PromptLibraryView` `PromptLibraryView.validate_items` `write_prompts` `create_app.state_conflict` `authorized_session`
- 处理　W15-128、W15-130–W15-132、W15-165、W15-168–W15-171、W15-180–W15-181、W15-196–W15-202、W15-219–W15-226
- 上游　W15-129、W15-142–W15-143、W15-157、W15-167、W15-182
- 观测　`workspace` `browser` `operations` `webkit` `firefox` `extra` `paths`
- Python 处理函数　1 个用例，[首个 Y770](checks.md#y770)。Y770

<a id="h044"></a>

### H044　`POST /api/v2/ssh-host-check`

**已接入**　预置信任命中时直接返回平台，否则须满足允许首次确认的私网、授权、速率和归属策略。仅读取主机指纹及平台提示，返回绑定身份、设备、端点和用户名的短期确认号。此步不发送密码，确认与保存由后续登记完成

- 契约　`docs/api-v2.json:13770`　`check_host_api_v2_ssh_host_check_post`　生成映射 `src/generated-api-v2.ts:624-624` `src/generated-api-v2.ts:9288-9406`
- 浏览器　`src/EnvironmentEnrollment.vue:188`
- 调用表达式　`src/EnvironmentEnrollment.vue:187-196`
- 路由函数　`check_host` `server/environments.py:59-79`
- Python 实现　`server/environments.py:53-79` `server/registry.py:56-62` `server/first_use_ssh.py:20` `server/first_use_ssh.py:42-56` `server/first_use_ssh.py:77-104` `server/first_use_ssh.py:114-163` `server/ownership.py:165-169`
- 对应定义　`install_environment_routes` `install_environment_routes.require_first_use` `install_environment_routes.check_host` `TargetRegistry.windows_key` `HostProbe` `HostProbe.connection_made` `HostProbe.platform` `FirstUseSSH` `FirstUseSSH.permits` `FirstUseSSH.automatic` `FirstUseSSH.owner_scope` `FirstUseSSH.discover` `has_policy`
- 处理　W05-042–W05-047、W05-054–W05-056、W05-091
- 上游　W05-048、W05-057–W05-064、W05-092–W05-094、W05-098–W05-100、W05-103–W05-105
- 观测　`workspace` `browser` `extra` `paths` `review`
- Python 处理函数　3 个用例，[首个 Y663](checks.md#y663)。Y663、Y670–Y671

<a id="h045"></a>

### H045　`GET /api/v2/targets`

**已接入**　按工作区成员与目标授权共同筛选 SSH 环境，平台管理角色不额外授予访问权。返回配置修订、可管理性和连接状态，在线时补终端限制，无管理权的条目按离线展示且隐藏最后验证时间

- 契约　`docs/api-v2.json:13924`　`targets_api_v2_targets_get`　生成映射 `src/generated-api-v2.ts:639-639` `src/generated-api-v2.ts:9407-9519`
- 浏览器　`src/adapters/apiV2.ts:207` `src/app/ManagementPanel.vue:113`
- 调用表达式　`src/adapters/apiV2.ts:207-207` `src/app/ManagementPanel.vue:113-113`
- 路由函数　`targets` `server/web.py:586-588`
- Python 实现　`server/web.py:586-588` `server/repository.py:725-755` `server/runtime.py:180-200` `server/connection_policy.py:53-92`
- 对应定义　`create_app.targets` `StateRepository.targets` `TargetConnections` `TargetConnections.connection_phase` `TargetConnections.target_views` `ConnectionPhase` `ConnectionPhase.public_state` `connection_phase`
- 处理　W03-087、W05-001、W05-008–W05-009、W05-038–W05-041、W05-043–W05-047、W05-052–W05-053、W05-060–W05-064、W05-075、W05-077、W05-092–W05-094、W05-102、W06-001、W06-003–W06-004、W06-010、W06-022、W06-044、W06-049、W06-122–W06-123、W06-126–W06-127、W06-133、W06-158–W06-165、W06-173、W07-074、W07-077、W07-079–W07-081、W07-083、W07-085、W08-001–W08-002、W08-008、W08-029–W08-030、W08-032、W08-037、W08-039–W08-046、W08-049–W08-050、W08-056、W08-111、W08-117–W08-118、W09-013–W09-014、W09-018–W09-026、W09-144–W09-145、W09-148、W10-027、W10-032、W10-035、W10-043–W10-044、W10-048–W10-049、W10-077、W10-082–W10-083、W10-086、W10-088、W10-102、W10-120、W10-127、W10-150–W10-153、W10-191、W10-193、W10-217–W10-219、W10-223–W10-225、W10-234–W10-235、W10-240–W10-241、W10-245、W10-252、W10-256、W10-271、W10-276、W10-288–W10-289、W11-050、W11-082、W15-101–W15-102、W15-109–W15-111、W15-149–W15-152、W15-154、W15-207、W15-216、W15-218、W16-091–W16-092、W17-002、W17-021–W17-032、W17-040–W17-045、W17-052–W17-055、W17-060–W17-061、W17-063–W17-067、W17-070–W17-073、W17-079、W17-121–W17-122、W17-138–W17-140、W17-142–W17-144、W17-157–W17-159、W17-163–W17-165、W17-206–W17-212、W17-218–W17-220、W18-071–W18-271、W18-356–W18-383、W18-403–W18-406、W18-420–W18-423、W18-436–W18-439、W18-453–W18-456、W18-470–W18-473、W18-483–W18-484、W18-492–W18-494、W18-512、W18-515–W18-516、W18-540–W18-542、W18-565–W18-567、W18-626–W18-627、W18-632–W18-639、W18-642–W18-645、W18-650–W18-654、W18-656、W18-668–W18-681、W18-698–W18-700、W18-702–W18-707、W18-711–W18-713、W18-716–W18-720、W18-746–W18-749、W18-752–W18-753、W18-755–W18-756、W18-759–W18-766、W18-777、W18-779–W18-791、W18-878–W18-881、W18-886–W18-893、W18-902–W18-913、W18-918–W18-925、W18-934–W18-941、W19-026、W19-251–W19-263、W19-265–W19-267、W19-276–W19-278、W19-280–W19-282、W19-303、W19-318–W19-325、W19-331、W19-334–W19-340、W19-342–W19-345、W19-349–W19-354、W19-465、W19-522–W19-531、W19-534–W19-535、W19-575–W19-580、W19-677–W19-678、W19-697–W19-698、W20-124–W20-125、W20-189–W20-198、W20-204、W20-209、W20-231、W20-245、W20-247、W21-005–W21-007、W21-060、W21-098、W21-131–W21-136、W21-156、W21-163、W21-166、W21-168–W21-169、W22-001、W22-106、W22-111、W22-124–W22-125、W22-166、W22-173–W22-175、W22-181–W22-186、W22-189、W22-207–W22-208、W24-458–W24-459、W24-464、W24-469、W24-765–W24-766
- 上游　W03-064、W05-001、W05-102、W06-004、W06-011–W06-028、W06-035–W06-036、W06-043–W06-046、W06-049–W06-050、W06-087、W06-120–W06-126、W06-129–W06-133、W06-136、W06-140–W06-141、W06-156、W06-164–W06-173、W07-009、W07-028、W07-068–W07-071、W07-075–W07-076、W07-082、W07-086、W07-098–W07-100、W07-126、W07-136–W07-138、W07-141–W07-144、W07-147–W07-148、W07-153–W07-155、W07-158–W07-161、W07-164–W07-165、W08-003–W08-005、W08-009–W08-015、W08-021–W08-028、W08-031、W08-033–W08-036、W08-039–W08-043、W08-049、W08-056–W08-057、W08-071–W08-074、W08-076、W08-092–W08-093、W08-117、W08-124–W08-127、W08-129、W09-001–W09-006、W09-029、W09-032–W09-033、W09-053、W09-055、W09-059、W09-097、W09-104、W09-149–W09-150、W10-001–W10-003、W10-009–W10-016、W10-019–W10-022、W10-029–W10-030、W10-038、W10-040、W10-042、W10-045、W10-047–W10-048、W10-052、W10-061–W10-066、W10-070–W10-075、W10-077–W10-080、W10-087、W10-103–W10-107、W10-131–W10-132、W10-134、W10-138–W10-141、W10-143、W10-163–W10-166、W10-171–W10-183、W10-186、W10-192、W10-194–W10-196、W10-201–W10-207、W10-226、W10-230、W10-234–W10-239、W10-242–W10-243、W10-246–W10-250、W10-252–W10-256、W10-263–W10-270、W10-282–W10-327、W11-001–W11-003、W11-016–W11-024、W11-035–W11-036、W11-045–W11-047、W11-051–W11-052、W11-068、W11-075、W11-078、W11-094–W11-095、W11-097、W11-101、W12-185–W12-187、W12-192–W12-197、W12-199、W12-209–W12-219、W12-223–W12-224、W12-226–W12-235、W14-039、W15-002–W15-004、W15-096–W15-097、W15-099–W15-100、W15-103–W15-108、W15-112、W15-144、W15-207、W15-215–W15-218、W16-002–W16-003、W16-008–W16-009、W16-015–W16-016、W16-021–W16-023、W16-026–W16-027、W16-035–W16-037、W16-078–W16-081、W16-087–W16-089、W16-115–W16-118、W16-154–W16-156、W16-160–W16-163、W16-169–W16-171、W16-178–W16-180、W16-184、W16-186–W16-190、W16-192、W16-195、W16-201–W16-212、W16-214–W16-215、W16-218–W16-219、W16-223–W16-224、W16-227、W16-230–W16-232、W16-237–W16-238、W17-003–W17-009、W17-039、W17-050、W17-068–W17-069、W17-074–W17-078、W17-083–W17-086、W17-117、W17-120–W17-121、W17-123、W17-125、W17-156、W17-160、W17-162、W17-167–W17-174、W17-177、W17-205、W17-213、W17-221–W17-222、W18-001–W18-002、W18-021–W18-022、W18-272–W18-273、W18-485–W18-489、W18-495–W18-498、W18-512–W18-514、W18-521–W18-523、W18-540–W18-542、W18-546–W18-554、W18-565–W18-567、W18-619–W18-625、W18-637–W18-639、W18-655–W18-658、W18-660–W18-662、W18-668–W18-681、W18-689–W18-700、W18-702–W18-705、W18-708–W18-710、W18-721、W18-723、W18-725–W18-731、W18-742–W18-743、W18-746–W18-749、W18-754、W18-757–W18-758、W18-778–W18-779、W18-781–W18-786、W18-792–W18-828、W18-845–W18-850、W19-001–W19-004、W19-007–W19-008、W19-010–W19-016、W19-026、W19-043–W19-048、W19-269–W19-274、W19-291、W19-317–W19-325、W19-332、W19-346–W19-348、W19-356–W19-357、W19-360–W19-364、W19-369–W19-370、W19-386、W19-394–W19-398、W19-403–W19-404、W19-420、W19-428、W19-465、W19-467–W19-469、W19-488–W19-489、W19-511–W19-533、W19-536–W19-540、W19-677–W19-690、W20-009–W20-010、W20-014、W20-030–W20-041、W20-046、W20-048、W20-052–W20-055、W20-059–W20-065、W20-067–W20-068、W20-130–W20-136、W20-185–W20-188、W20-199–W20-200、W20-205–W20-208、W21-005–W21-006、W21-010–W21-012、W21-014–W21-028、W21-053–W21-054、W21-056、W21-060、W21-062–W21-072、W21-074–W21-075、W21-098、W21-100、W21-102–W21-104、W21-106–W21-112、W21-114–W21-130、W21-138–W21-150、W21-157–W21-159、W21-162–W21-169、W21-172–W21-173、W22-089–W22-090、W22-092–W22-099、W22-107–W22-110、W22-143、W22-149、W22-151、W22-154–W22-156、W22-158–W22-162、W22-164、W22-167–W22-170、W22-191–W22-206、W22-208、W23-003–W23-005、W23-007、W23-013–W23-015、W23-027–W23-028、W23-031–W23-032、W23-036、W23-048–W23-052、W23-062–W23-063、W23-093、W23-117–W23-121、W23-193–W23-194、W23-197–W23-199、W23-329、W23-338、W23-343–W23-346、W23-357、W23-364–W23-366、W23-369、W23-660–W23-664、W23-671–W23-672、W24-452–W24-453、W24-456–W24-457、W24-460–W24-463、W24-763、W24-765–W24-766
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `latency` `timeline` `extra` `paths` `review`
- Python 处理函数　20 个用例，[首个 Y020](checks.md#y020)。Y020、Y024–Y026、Y029、Y560–Y561、Y564–Y565、Y661、Y666、Y735、Y755–Y757、Y761、Y764、Y766、Y772、Y775

<a id="h046"></a>

### H046　`POST /api/v2/targets`

**已接入**　以核准号认领当前用户工作区内启用、符合归属策略的固定绑定。已有目标时核对所有权并复用，否则检查容量并新建目标与所有者授权，返回环境视图，认领本身不建立 SSH

- 契约　`docs/api-v2.json:14057`　`claim_api_v2_targets_post`　生成映射 `src/generated-api-v2.ts:642-642` `src/generated-api-v2.ts:9520-9638`
- 浏览器　`src/EnvironmentEnrollment.vue:175`
- 调用表达式　`src/EnvironmentEnrollment.vue:175-175`
- 路由函数　`claim` `server/environments.py:192-200`
- Python 实现　`server/environments.py:192-200` `server/registry.py:454-489` `server/registry.py:491-504` `server/registry.py:231-236` `server/runtime.py:185-200` `server/repository.py:725-755` `server/repository.py:70-85`
- 对应定义　`install_environment_routes.claim` `TargetRegistry` `TargetRegistry.claim` `TargetRegistry._claim` `TargetRegistry.owned` `TargetRegistry.owned_ssh` `TargetRegistry.verified_claim` `TargetConnections.target_views` `StateRepository.targets`
- 处理　W05-009–W05-010、W05-038–W05-040
- 观测　`extra`
- Python 处理函数　1 个用例，[首个 Y769](checks.md#y769)。Y769

<a id="h047"></a>

### H047　`DELETE /api/v2/targets/{target_id}`

**已接入**　所有者确认后复核身份与绑定，禁用绑定及目标，移除授权与专用密钥或公钥登记，数据库联动清理候选密钥、保存密码、目标偏好与 Socket 占用，停掉对应运行连接和恢复任务，保留原生历史

- 契约　`docs/api-v2.json:14211`　`remove_api_v2_targets__target_id__delete`　生成映射 `src/generated-api-v2.ts:661-661` `src/generated-api-v2.ts:9754-9870`
- 浏览器　`src/EnvironmentConnection.vue:433`
- 调用表达式　`src/EnvironmentConnection.vue:433-433`
- 路由函数　`remove` `server/connections.py:235-247`
- Python 实现　`server/connections.py:235-247` `server/registry.py:491-504` `server/repository.py:129-133` `server/repository.py:185-188` `server/repository.py:194-202` `server/repository.py:209-213` `server/runtime.py:979-996` `server/repository.py:272-284` `server/repository.py:89-97` `server/repository.py:70-85`
- 对应定义　`install_connection_routes.remove` `TargetRegistry` `TargetRegistry.owned` `TargetRegistry.owned_ssh` `TargetConnections` `TargetConnections.stop` `TargetConnections._stop_connections`
- 处理　W06-126
- 观测　`extra`
- Python 处理函数　4 个用例，[首个 Y054](checks.md#y054)。Y054、Y558、Y735、Y769

<a id="h048"></a>

### H048　`GET /api/v2/targets/{target_id}`

**无页面调用**　单目标详情由服务端提供，主线工作台使用目标列表与状态接口

- 契约　`docs/api-v2.json:14362`　`target_api_v2_targets__target_id__get`　生成映射 `src/generated-api-v2.ts:657-657` `src/generated-api-v2.ts:9639-9753`
- 浏览器　—
- 路由函数　`target` `server/web.py:590-596`
- Python 实现　`server/web.py:590-596`
- 对应定义　`create_app.target`
- 观测　本轮没有观察到浏览器请求
- Python 处理函数　4 个用例，[首个 Y583](checks.md#y583)。Y583、Y666、Y725、Y761

<a id="h049"></a>

### H049　`PATCH /api/v2/targets/{target_id}`

**已接入**　所有者提交合法名称和预期配置修订。写入时核验身份与目标授权，条件更新标签并递增修订，冲突返回 409。现有连接重新计算会话绑定范围，变化时重置已忽略项，返回当前环境视图

- 契约　`docs/api-v2.json:14504`　`rename_api_v2_targets__target_id__patch`　生成映射 `src/generated-api-v2.ts:665-665` `src/generated-api-v2.ts:9871-9991`
- 浏览器　`src/EnvironmentConnection.vue:422`
- 调用表达式　`src/EnvironmentConnection.vue:422-422`
- 路由函数　`rename` `server/connections.py:213-233`
- Python 实现　`server/connections.py:213-233` `server/registry.py:239-243` `server/registry.py:491-504` `server/thread_store.py:120-142` `server/runtime.py:185-200` `server/repository.py:725-755`
- 对应定义　`install_connection_routes.rename` `TargetRegistry.label` `TargetRegistry` `TargetRegistry.owned` `TargetRegistry.owned_ssh` `ThreadStore.scope` `TargetConnections.target_views` `StateRepository.targets`
- 处理　W06-050、W06-122–W06-123
- 观测　`workspace` `extra`
- Python 处理函数　3 个用例，[首个 Y422](checks.md#y422)。Y422、Y725、Y769

<a id="h050"></a>

### H050　`GET /api/v2/targets/{target_id}/account`

**无页面调用**　仅后端提供单独账号视图，主线工作台没有该直接请求

- 契约　`docs/api-v2.json:14667`　`account_api_v2_targets__target_id__account_get`　生成映射 `src/generated-api-v2.ts:676-676` `src/generated-api-v2.ts:9992-10106`
- 浏览器　—
- 路由函数　`account` `server/catalog.py:945-948`
- Python 实现　`usage.py:484`
- 对应定义　`Usage.account`
- 观测　本轮没有观察到浏览器请求
- Python 处理函数　1 个用例，[首个 Y092](checks.md#y092)。Y092

<a id="h051"></a>

### H051　`GET /api/v2/targets/{target_id}/account/usage`

**无页面调用**　仅后端提供 account/usage/read 活动摘要与最近 90 个日桶，工作台账户额度使用 H064

- 契约　`docs/api-v2.json:14811`　`account_usage_api_v2_targets__target_id__account_usage_get`　生成映射 `src/generated-api-v2.ts:693-693` `src/generated-api-v2.ts:10107-10221`
- 浏览器　—
- 路由函数　`account_usage` `server/catalog.py:950-953`
- Python 实现　`server/catalog.py:950-953` `usage.py:549-565`
- 对应定义　`install_catalog_routes.account_usage` `Usage.activity` `Usage.activity.fetch`
- 观测　本轮没有观察到浏览器请求
- Python 处理函数　1 个用例，[首个 Y092](checks.md#y092)。Y092

<a id="h052"></a>

### H052　`GET /api/v2/targets/{target_id}/active-threads`

**已接入**　按当前登录和目标所有权取已同步快照，只返回通过原生核验的非临时会话，保留原 threadId，扫描过期则标记加载集合不完整，不唤醒历史

- 契约　`docs/api-v2.json:14956`　`active_threads_api_v2_targets__target_id__active_threads_get`　生成映射 `src/generated-api-v2.ts:713-713` `src/generated-api-v2.ts:10222-10336`
- 浏览器　`src/adapters/apiV2.ts:241`
- 调用表达式　`src/adapters/apiV2.ts:241-241`
- 路由函数　`active_threads` `server/catalog.py:477-499`
- Python 实现　`server/catalog.py:232-259` `server/catalog.py:478-499` `server/runtime.py:1021-1039` `server/terminal_status.py:20-52` `sessions.py:205-228` `session_scan.py:42-58`
- 对应定义　`install_catalog_routes.read` `install_catalog_routes.active_threads` `TargetConnections.reader` `project_terminals` `SessionManager` `SessionManager.eligible` `SessionManager.state` `ScanHealth` `ScanHealth.stale` `ScanHealth.failed` `ScanHealth.succeeded`
- 处理　W03-087、W05-052–W05-053、W06-022、W06-133、W07-074、W07-077、W08-002、W08-005、W08-008–W08-011、W08-015、W08-020、W08-028、W08-033、W08-037、W08-039–W08-043、W08-049、W08-056、W08-112、W08-117、W08-125–W08-126、W09-018–W09-026、W09-148、W15-101–W15-102、W17-122–W17-123、W18-793–W18-794、W22-124、W22-191–W22-205、W22-208、W24-458–W24-459、W24-765–W24-766
- 上游　W07-009、W07-028、W07-035–W07-036、W07-039–W07-040、W07-068–W07-071、W07-078、W07-086、W07-091、W07-119–W07-130、W07-136–W07-140、W07-147–W07-157、W07-164–W07-166、W08-003、W08-006–W08-007、W08-016–W08-019、W08-029、W08-031–W08-032、W08-036、W08-038–W08-043、W08-049、W08-054–W08-057、W08-071–W08-091、W08-094–W08-109、W08-116–W08-117、W08-130–W08-133、W09-002–W09-012、W09-046–W09-062、W09-065–W09-066、W09-075–W09-080、W09-084–W09-091、W09-096、W09-098–W09-100、W09-105–W09-109、W09-112、W09-116–W09-117、W09-127、W09-130–W09-131、W09-134、W09-163–W09-174、W09-187–W09-248、W09-254–W09-257、W09-260–W09-268、W10-001–W10-003、W10-009–W10-011、W10-013–W10-014、W10-019–W10-022、W10-041、W10-043、W10-047–W10-049、W10-052、W10-061–W10-062、W10-064–W10-066、W10-070–W10-071、W10-073、W10-075、W10-077–W10-078、W10-080–W10-083、W10-087–W10-088、W10-102、W10-104–W10-107、W10-120、W10-127、W10-131–W10-132、W10-134、W10-138–W10-141、W10-143、W10-145–W10-147、W10-150、W10-152–W10-153、W10-163–W10-164、W10-166–W10-183、W10-186、W10-194、W10-196、W10-201、W10-203–W10-204、W10-206、W10-217、W10-219–W10-223、W10-225、W10-245、W10-250、W10-252–W10-256、W10-282–W10-283、W10-286–W10-287、W10-291–W10-301、W10-310–W10-319、W11-001–W11-003、W11-016–W11-017、W11-019–W11-024、W11-035–W11-036、W11-045–W11-047、W11-051–W11-052、W11-068、W11-075、W11-078、W11-094–W11-095、W11-097、W11-101、W12-001、W12-015–W12-016、W12-021、W12-028、W12-040–W12-044、W12-046、W12-048–W12-052、W12-058、W12-065、W12-067–W12-070、W12-085、W12-087、W12-093–W12-098、W12-106、W12-109、W12-147–W12-148、W12-185–W12-187、W12-192–W12-196、W12-256–W12-258、W12-275、W12-278–W12-279、W14-001–W14-006、W14-018、W14-034、W14-037、W14-039、W14-054、W14-141–W14-144、W15-001、W15-104–W15-107、W15-112、W15-141、W16-165–W16-166、W16-181、W17-001–W17-002、W17-010–W17-012、W17-021–W17-032、W17-040–W17-045、W17-052、W17-083–W17-086、W17-125、W17-160、W17-166、W17-202、W17-218–W17-222、W18-664–W18-667、W19-001–W19-004、W19-007–W19-008、W19-010–W19-016、W19-043–W19-048、W19-050、W19-053–W19-055、W19-077–W19-079、W19-105–W19-108、W19-113–W19-114、W19-171–W19-174、W19-219–W19-224、W19-313–W19-316、W19-358、W19-459–W19-464、W19-467–W19-469、W19-472–W19-482、W19-485–W19-490、W19-511–W19-516、W19-571、W19-598–W19-601、W19-605、W19-614、W19-624–W19-628、W19-679–W19-690、W20-001、W20-004–W20-010、W20-012–W20-013、W20-052–W20-055、W20-059–W20-065、W20-067–W20-068、W20-124、W20-129、W21-007、W21-098、W21-131–W21-136、W21-156、W22-097–W22-098、W22-110、W22-117–W22-118、W22-127、W22-144、W22-150、W22-163、W22-173–W22-180、W22-209、W23-002–W23-004、W23-016–W23-028、W23-031、W23-034–W23-035、W23-041–W23-043、W23-048–W23-051、W23-192–W23-194、W23-247、W23-343–W23-346、W23-354–W23-355、W23-357、W23-362–W23-369、W23-375–W23-377、W23-672、W24-452–W24-453、W24-456–W24-457、W24-460–W24-463、W24-763、W24-765–W24-766
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `timeline` `extra` `paths` `review`
- Python 处理函数　6 个用例，[首个 Y085](checks.md#y085)。Y085、Y127、Y130、Y513、Y545、Y745

<a id="h053"></a>

### H053　`POST /api/v2/targets/{target_id}/batch`

**已接入**　同一目标和代次明确确认 1 至 20 项，拒绝重复项，在 central_batches 和 central_batch_members 锁定顺序与操作 ID，逐项执行 thread/archive、thread/unarchive 或 thread/delete。重复批次核对指纹，达到 45 秒批次时限、冲突繁忙或结果不明时停止后续派发。永久删除确认或 thread/deleted 通知引发按目标和账号清理，移除匹配的旧顺序、排名、已读及置顶并发布偏好修订。归档不做此清理

- 契约　`docs/api-v2.json:15100`　`batch_api_v2_targets__target_id__batch_post`　生成映射 `src/generated-api-v2.ts:732-732` `src/generated-api-v2.ts:10337-10457`
- 浏览器　`src/adapters/apiV2.ts:533` `src/adapters/operationReceipts.ts:58-89`
- 调用表达式　`src/adapters/apiV2.ts:532-537`
- 路由函数　`batch` `server/controls.py:836-853`
- [共用写入检查](#dispatch)　`server/controls.py:852-899`　`archive` `unarchive` `delete`
- Python 实现　`server/controls.py:384-412` `server/controls.py:836-899` `server/operation_batches.py:61-145` `server/operation_execution.py:574-582` `lifecycle.py:487-544` `server/thread_preferences.py:101-154` `server/thread_preferences.py:210-260` `sessions.py:161-183` `sessions.py:423-426` `server/runtime.py:119-123` `server/runtime.py:333-344`
- 对应定义　`BatchItem` `BatchBody` `BatchBody.explicit_confirmation` `BatchBody.operation` `install_control_routes` `install_control_routes.batch` `install_control_routes.run_batch` `BatchLedger` `BatchLedger.reserve` `BatchLedger.close` `OperationExecutor._dispatch` `Lifecycle.change` `Lifecycle.change.claim` `remove_thread_preferences` `ThreadPreferenceCleanup` `ThreadPreferenceCleanup.enqueue` `ThreadPreferenceCleanup.run` `SessionManager.remove_thread` `SessionManager.event` `TargetConnections.on_thread_deleted` `TargetConnections._publish_connection` `TargetConnections._publish_connection.deleted`
- 处理　W10-150–W10-152、W10-165、W10-167–W10-170、W10-223–W10-225、W10-240–W10-241
- 上游　W10-154–W10-164、W10-250、W10-278–W10-281、W12-200–W12-201、W15-113、W17-124、W21-138–W21-145、W21-150–W21-154
- 观测　`browser` `operations` `extra` `paths` `review`
- Python 处理函数　16 个用例，[首个 Y076](checks.md#y076)。Y076–Y077、Y180–Y191、Y193、Y237

<a id="h054"></a>

### H054　`GET /api/v2/targets/{target_id}/batches/{batch_id}`

**已接入**　按当前工作区、用户、目标和原生账号查原批次，联查 central_operations 及成员，核验原代次、顺序和结果，数量不符或状态不一致时拒绝采信

- 契约　`docs/api-v2.json:15263`　`batch_record_api_v2_targets__target_id__batches__batch_id__get`　生成映射 `src/generated-api-v2.ts:747-747` `src/generated-api-v2.ts:10458-10573`
- 浏览器　`src/adapters/apiV2.ts:541-542` `src/adapters/operationReceipts.ts:58-89`
- 调用表达式　`src/adapters/apiV2.ts:542-542`
- 路由函数　`batch_record` `server/controls.py:901-904`
- Python 实现　`server/controls.py:901-904` `server/operation_execution.py:111-155` `server/operation_batches.py:147-194`
- 对应定义　`install_control_routes.batch_record` `OperationExecutor.scope` `BatchLedger.record`
- 处理　W10-048、W10-077、W10-163–W10-166、W10-250、W10-252、W10-256、W21-100、W21-104、W21-106–W21-111、W21-138–W21-145、W21-150–W21-154
- 上游　W10-046、W10-076、W10-154–W10-162、W10-251、W10-277–W10-281、W21-105
- 观测　`browser` `operations` `extra`
- Python 处理函数　9 个用例，[首个 Y077](checks.md#y077)。Y077、Y180–Y182、Y185、Y188–Y191

<a id="h055"></a>

### H055　`POST /api/v2/targets/{target_id}/connect`

**已接入**　所有者以密码、已保存密码、单次私钥、专用密钥或候选密钥连接。校验绑定、版本和尝试限流，固定主机身份经 SSH 接入 Linux Socket 或 Windows 代理。授权探测确认标准后台缺失后可尝试启动一次，初始化和 thread/list 成功才保存所选密码或启用候选。202 仅表示已受理

- 契约　`docs/api-v2.json:15417`　`connect_api_v2_targets__target_id__connect_post`　生成映射 `src/generated-api-v2.ts:766-766` `src/generated-api-v2.ts:10574-10699`
- 浏览器　`src/EnvironmentConnection.vue:327` `src/EnvironmentConnection.vue:399`
- 调用表达式　`src/EnvironmentConnection.vue:327-327` `src/EnvironmentConnection.vue:399-404`
- 路由函数　`connect` `server/connections.py:131-184`
- Python 实现　`server/connections.py:131-184` `server/runtime.py:367-506` `server/runtime.py:576-617` `server/runtime.py:730-802` `server/ssh_connector.py:201-225` `server/ssh_connector.py:357-423` `server/ssh_connector.py:431-457` `server/vault.py:165-231` `server/vault.py:363-440`
- 对应定义　`install_connection_routes.connect` `TargetConnections.start` `TargetConnections.start.authorize_start` `TargetConnections.verify_catalog` `TargetConnections._verify` `open_pinned_ssh` `SSHAppServerTransport` `SSHAppServerTransport.connect` `SSHAppServerTransport._connect_windows` `SSHAppServerTransport._open_linux_socket` `CredentialVault` `CredentialVault.prepare_password` `CredentialVault.commit_password` `CredentialVault.load_password` `CredentialVault.promote` `CredentialVault.load_for_connection`
- 处理　W06-044、W06-099–W06-106、W06-115
- 上游　W06-051–W06-056、W06-062–W06-082、W06-091–W06-092
- 观测　`extra`
- Python 处理函数　391 个用例，[首个 Y018](checks.md#y018)。Y018–Y019、Y046–Y096、Y124–Y166、Y180–Y253、Y258–Y271、Y279–Y295、Y306–Y328、Y406–Y422、Y442–Y459、Y489–Y517、Y521–Y525、Y532–Y553、Y558、Y560、Y562、Y567、Y569、Y573、Y585–Y586、Y588、Y605–Y622、Y661、Y666、Y674–Y685、Y705–Y722、Y725–Y728、Y733–Y737、Y739、Y742–Y745、Y747–Y748、Y769

<a id="h056"></a>

### H056　`GET /api/v2/targets/{target_id}/credentials`

**已接入**　验证登录及 SSH 目标所有权，读取当前和候选公钥、指纹、版本、已存密码元数据及可记住状态，不向 Web 返回私钥或已存密码

- 契约　`docs/api-v2.json:15607`　`credential_api_v2_targets__target_id__credentials_get`　生成映射 `src/generated-api-v2.ts:781-781` `src/generated-api-v2.ts:10700-10814`
- 浏览器　`src/EnvironmentConnection.vue:199`
- 调用表达式　`src/EnvironmentConnection.vue:199-204`
- 路由函数　`credential` `server/connections.py:37-51`
- Python 实现　`server/connections.py:37-51` `server/vault.py:33-41` `server/vault.py:155-159` `server/vault.py:234-242` `server/vault.py:326-332`
- 对应定义　`install_connection_routes.credential` `vault_available` `CredentialVault.password_info` `CredentialVault.view` `CredentialVault.pending_info`
- 处理　W06-027、W06-036、W06-043、W06-047、W06-049、W06-087、W06-099–W06-107、W06-110、W06-113、W06-115–W06-116、W06-119、W06-141、W06-156–W06-157、W06-165、W06-168–W06-170、W06-172
- 上游　W06-037–W06-039、W06-048、W06-088、W06-091–W06-093、W06-098–W06-099、W06-101–W06-103、W06-105–W06-119、W06-145–W06-146、W06-152–W06-154
- 观测　`workspace` `browser` `extra` `paths`
- Python 处理函数　8 个用例，[首个 Y558](checks.md#y558)。Y558、Y560、Y569、Y577、Y581、Y736、Y744、Y769

<a id="h057"></a>

### H057　`POST /api/v2/targets/{target_id}/credentials`

**已接入**　所有者生成专用 Ed25519 密钥或仅登记单个公钥，预期初始版本为零，私钥加密存入 target_credentials。已有凭据返回冲突，凭据库不可用时拒绝操作

- 契约　`docs/api-v2.json:15749`　`generate_key_api_v2_targets__target_id__credentials_post`　生成映射 `src/generated-api-v2.ts:784-784` `src/generated-api-v2.ts:10815-10935`
- 浏览器　`src/EnvironmentConnection.vue:377`
- 调用表达式　`src/EnvironmentConnection.vue:377-380`
- 路由函数　`generate_key` `server/connections.py:66-94`
- Python 实现　`server/connections.py:66-94` `server/vault.py:245-263` `server/vault.py:272-323`
- 对应定义　`install_connection_routes.generate_key` `CredentialVault.canonical_public` `CredentialVault` `CredentialVault.generate` `CredentialVault.import_public` `CredentialVault._replace`
- 处理　W06-107、W06-110
- 上游　W06-111–W06-112
- 观测　`extra`
- Python 处理函数　5 个用例，[首个 Y560](checks.md#y560)。Y560、Y725、Y735、Y744、Y769

<a id="h058"></a>

### H058　`DELETE /api/v2/targets/{target_id}/credentials/candidates/{candidate_id}`

**已接入**　按目标和候选 ID 删除 candidate_credentials 中的匹配项并审计。已变化时返回冲突，若该候选仍在连接验证则停止对应尝试，保留原生效密钥

- 契约　`docs/api-v2.json:15919`　`cancel_rotation_api_v2_targets__target_id__credentials_candidates__candidate_id__delete`　生成映射 `src/generated-api-v2.ts:802-802` `src/generated-api-v2.ts:10936-11053`
- 浏览器　`src/EnvironmentConnection.vue:414`
- 调用表达式　`src/EnvironmentConnection.vue:414-414`
- 路由函数　`cancel_rotation` `server/connections.py:109-125`
- Python 实现　`server/connections.py:112-125` `server/runtime.py:979-996`
- 对应定义　`install_connection_routes.cancel_rotation` `TargetConnections` `TargetConnections.stop` `TargetConnections._stop_connections`
- 处理　W06-116
- 观测　`extra`
- Python 处理函数　1 个用例，[首个 Y744](checks.md#y744)。Y744

<a id="h059"></a>

### H059　`POST /api/v2/targets/{target_id}/credentials/rotate`

**已接入**　核对当前凭据版本，已有候选则复用，否则在 candidate_credentials 准备下一版本公钥与加密私钥，尚未替换原凭据。版本变化或凭据库不可用时拒绝

- 契约　`docs/api-v2.json:16081`　`prepare_rotation_api_v2_targets__target_id__credentials_rotate_post`　生成映射 `src/generated-api-v2.ts:818-818` `src/generated-api-v2.ts:11054-11174`
- 浏览器　`src/EnvironmentConnection.vue:390`
- 调用表达式　`src/EnvironmentConnection.vue:390-392`
- 路由函数　`prepare_rotation` `server/connections.py:96-107`
- Python 实现　`server/connections.py:96-107` `server/vault.py:334-360`
- 对应定义　`install_connection_routes.prepare_rotation` `CredentialVault.prepare_rotation`
- 处理　W06-113
- 上游　W06-114–W06-116
- 观测　`extra`
- Python 处理函数　2 个用例，[首个 Y744](checks.md#y744)。Y744、Y769

<a id="h060"></a>

### H060　`GET /api/v2/targets/{target_id}/directories`

**已接入**　从当前原生账号非归档 thread/list 按每页 100 条历史提取绝对工作目录，首屏补本连接创建项，去重排序，游标绑定工作区、用户、目标和代次

- 契约　`docs/api-v2.json:16244`　`directories_api_v2_targets__target_id__directories_get`　生成映射 `src/generated-api-v2.ts:833-833` `src/generated-api-v2.ts:11175-11291`
- 浏览器　`src/adapters/apiV2.ts:395`
- 调用表达式　`src/adapters/apiV2.ts:394-397`
- 路由函数　`directories` `server/catalog.py:777-806`
- Python 实现　`server/catalog.py:777-806` `session_history.py:394-412` `session_history.py:414-449`
- 对应定义　`install_catalog_routes.directories` `install_catalog_routes.directories.workspace_path` `SessionHistory.saved_params` `SessionHistory.saved_threads`
- 处理　W11-002–W11-003、W11-016、W11-019–W11-021、W11-024、W11-035–W11-040、W11-042–W11-047、W11-078
- 上游　W10-015–W10-016、W10-027、W10-191、W11-014、W11-025–W11-034、W11-037–W11-044、W11-048–W11-050、W11-107、W22-135、W22-154–W22-156
- 观测　`workspace` `browser` `operations` `receipts` `extra` `paths`
- Python 处理函数　4 个用例，[首个 Y094](checks.md#y094)。Y094–Y095、Y572、Y742

<a id="h061"></a>

### H061　`POST /api/v2/targets/{target_id}/directories`

**已接入**　核对代次和签名非根父目录，经获授权 SSH 的 SFTP 仅新建单层目录，拒绝覆盖并审计。创建后重读失败提示回上级核对，不自动重建

- 契约　`docs/api-v2.json:16403`　`create_directory_api_v2_targets__target_id__directories_post`　生成映射 `src/generated-api-v2.ts:836-836` `src/generated-api-v2.ts:11292-11412`
- 浏览器　`src/adapters/apiV2.ts:413`
- 调用表达式　`src/adapters/apiV2.ts:412-417`
- 路由函数　`create_directory` `server/catalog.py:759-775`
- Python 实现　`server/catalog.py:759-775` `server/directory_tree.py:58-101` `server/directory_tree.py:119-132` `server/directory_tree.py:192-220` `server/ssh_connector.py:425-429`
- 对应定义　`install_catalog_routes.create_directory` `install_catalog_routes.create_directory.check` `DirectoryTree` `DirectoryTree.__init__` `DirectoryTree._safe_name` `DirectoryTree._validate` `DirectoryTree._native` `DirectoryTree._node` `DirectoryTree._client` `DirectoryTree.create` `SSHAppServerTransport.open_project_sftp`
- 处理　W11-023、W11-089–W11-090、W11-092–W11-096
- 上游　W10-027、W10-191、W11-012、W11-053–W11-059、W11-061–W11-067、W11-070–W11-074、W11-076–W11-077、W11-079、W11-081–W11-093、W11-096、W11-098–W11-100、W11-102–W11-104
- 观测　`workspace` `extra`
- Python 处理函数　1 个用例，[首个 Y733](checks.md#y733)。Y733

<a id="h062"></a>

### H062　`POST /api/v2/targets/{target_id}/directory-tree`

**已接入**　按当前连接 SFTP 浏览主目录、面包屑和子目录，限 8192 个条目，每页 80 个目录。仅允许指定会话的环境禁用，目录变化时游标作废，根目录不签发选择令牌

- 契约　`docs/api-v2.json:16566`　`directory_tree_api_v2_targets__target_id__directory_tree_post`　生成映射 `src/generated-api-v2.ts:853-853` `src/generated-api-v2.ts:11413-11533`
- 浏览器　`src/adapters/apiV2.ts:425`
- 调用表达式　`src/adapters/apiV2.ts:424-429`
- 路由函数　`directory_tree` `server/catalog.py:751-757`
- Python 实现　`server/catalog.py:751-757` `server/directory_tree.py:22-31` `server/directory_tree.py:58-116` `server/directory_tree.py:118-189` `server/ssh_connector.py:425-429`
- 对应定义　`install_catalog_routes.directory_tree` `DirectoryTreeBody` `DirectoryTree` `DirectoryTree.__init__` `DirectoryTree._safe_name` `DirectoryTree._validate` `DirectoryTree._native` `DirectoryTree._node` `DirectoryTree._breadcrumbs` `DirectoryTree._client` `DirectoryTree._children` `DirectoryTree.browse` `SSHAppServerTransport.open_project_sftp`
- 处理　W11-017、W11-022、W11-051–W11-059、W11-068、W11-070–W11-077、W11-079、W11-088、W11-094–W11-095、W11-097–W11-102、W11-104、W22-143
- 上游　W10-015–W10-016、W10-027、W10-191、W11-014、W11-053–W11-067、W11-069–W11-074、W11-076–W11-077、W11-079–W11-090、W11-092–W11-093、W11-096、W11-098–W11-100、W11-102–W11-103、W22-143、W22-154–W22-156
- 观测　`workspace` `receipts` `extra`
- Python 处理函数　8 个用例，[首个 Y222](checks.md#y222)。Y222、Y231、Y269–Y271、Y733、Y742–Y743

<a id="h063"></a>

### H063　`POST /api/v2/targets/{target_id}/disconnect`

**已接入**　所有者主动断开，核对连接代次，清除恢复安排并在 connection_attempts 留下手动断开标记，停止本服务的连接和恢复任务，不中断原生轮次。代次变化须刷新

- 契约　`docs/api-v2.json:16729`　`disconnect_api_v2_targets__target_id__disconnect_post`　生成映射 `src/generated-api-v2.ts:870-870` `src/generated-api-v2.ts:11534-11654`
- 浏览器　`src/EnvironmentConnection.vue:353`
- 调用表达式　`src/EnvironmentConnection.vue:353-355`
- 路由函数　`disconnect` `server/connections.py:207-211`
- Python 实现　`server/connections.py:207-211` `server/runtime.py:959-996` `server/device_recovery.py:99-103`
- 对应定义　`install_connection_routes.disconnect` `TargetConnections` `TargetConnections.disconnect` `TargetConnections.stop` `TargetConnections._stop_connections` `update`
- 处理　W06-034–W06-035、W06-044、W06-139
- 上游　W06-060
- 观测　`workspace` `browser` `extra`
- Python 处理函数　23 个用例，[首个 Y070](checks.md#y070)。Y070、Y074、Y162、Y186、Y223、Y490、Y493、Y502、Y504、Y558、Y560、Y567、Y569、Y571、Y577、Y583、Y585、Y726、Y735、Y743–Y744、Y747、Y769

<a id="h064"></a>

### H064　`GET /api/v2/targets/{target_id}/limits`

**已接入**　当前授权目标只读 account/rateLimits/read，保留各组主次窗口，普通查询缓存 30 秒，原生 RPC 拒绝或无可用组时标记不可用，Web 另经 H070 复核代次。失败轮恢复判断另见 H086

- 契约　`docs/api-v2.json:16891`　`limits_api_v2_targets__target_id__limits_get`　生成映射 `src/generated-api-v2.ts:885-885` `src/generated-api-v2.ts:11655-11769`
- 浏览器　`src/adapters/apiV2.ts:739`
- 调用表达式　`src/adapters/apiV2.ts:739-739`
- 路由函数　`limits` `server/catalog.py:955-958`
- Python 实现　`server/catalog.py:232-259` `server/catalog.py:955-958` `usage.py:493-533`
- 对应定义　`install_catalog_routes.read` `install_catalog_routes.limits` `Usage.limits` `Usage.limits.fetch`
- 处理　W08-029、W20-052–W20-055、W20-059–W20-065、W20-125、W22-126
- 上游　W20-042–W20-045、W20-047、W20-049、W20-056–W20-058、W20-066、W20-071–W20-096、W20-102–W20-113、W20-238–W20-242、W22-135–W22-137
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `timeline` `extra` `paths` `review`
- Python 处理函数　3 个用例，[首个 Y047](checks.md#y047)。Y047、Y086、Y544

<a id="h065"></a>

### H065　`GET /api/v2/targets/{target_id}/models`

**已接入**　创建前复核目标当前代次，以 provider_models(None) 查询 model/list，不指定提供方。过滤隐藏项，重复游标或可见项已达 500 仍需续页时报错

- 契约　`docs/api-v2.json:17035`　`creation_models_api_v2_targets__target_id__models_get`　生成映射 `src/generated-api-v2.ts:902-902` `src/generated-api-v2.ts:11770-11886`
- 浏览器　`src/adapters/apiV2.ts:385`
- 调用表达式　`src/adapters/apiV2.ts:384-390`
- 路由函数　`creation_models` `server/catalog.py:808-815`
- Python 实现　`server/catalog.py:808-815` `usage.py:51-89`
- 对应定义　`install_catalog_routes.creation_models` `Usage.provider_models` `Usage.provider_models.fetch`
- 处理　W05-052、W10-001–W10-002、W10-009–W10-011、W10-013、W10-015–W10-016、W10-019–W10-022、W10-242–W10-243
- 上游　W10-012、W10-023–W10-026、W10-035–W10-036、W22-135
- 观测　`workspace` `browser` `operations` `receipts` `extra` `paths`
- Python 处理函数　1 个用例，[首个 Y081](checks.md#y081)。Y081

<a id="h066"></a>

### H066　`GET /api/v2/targets/{target_id}/operation-history`

**已接入**　按工作区、用户、目标和原生账号读取 central_operations，支持会话和状态筛选，更新时间及操作 ID 倒序，默认 30 条。游标绑定范围与代次，旧队列动作仅用于展示

- 契约　`docs/api-v2.json:17190`　`operation_history_api_v2_targets__target_id__operation_history_get`　生成映射 `src/generated-api-v2.ts:919-919` `src/generated-api-v2.ts:11887-12006`
- 浏览器　`src/adapters/apiV2.ts:474`
- 调用表达式　`src/adapters/apiV2.ts:474-474`
- 路由函数　`operation_history` `server/controls.py:906-925`
- Python 实现　`server/controls.py:340-373` `server/controls.py:906-925` `server/operation_execution.py:111-155` `server/operation_journal.py:423-469`
- 对应定义　`OperationView` `install_control_routes.operation_history` `OperationExecutor.scope` `OperationJournal.history`
- 处理　W10-040、W10-077、W10-103、W10-247–W10-249、W10-252–W10-253、W10-263–W10-268、W21-006、W21-010–W21-012、W21-014–W21-028、W21-056、W21-074、W21-123–W21-126、W21-149、W21-169、W21-173
- 上游　W21-024–W21-026、W21-029–W21-050、W21-057–W21-060、W21-062–W21-071、W21-073、W21-149、W21-172
- 观测　`browser` `operations` `extra` `paths`
- Python 处理函数　7 个用例，[首个 Y070](checks.md#y070)。Y070、Y074、Y077、Y233、Y490、Y500、Y502

<a id="h067"></a>

### H067　`GET /api/v2/targets/{target_id}/operations`

**已接入**　按当前登录、工作区、目标及原生账号查 central_operations，传 threadId 返回该会话最近 30 项，未传时只查创建操作，不扩大到全部历史

- 契约　`docs/api-v2.json:17404`　`operations_api_v2_targets__target_id__operations_get`　生成映射 `src/generated-api-v2.ts:936-936` `src/generated-api-v2.ts:12007-12123`
- 浏览器　`src/adapters/apiV2.ts:453` `src/adapters/apiV2.ts:664`
- 调用表达式　`src/adapters/apiV2.ts:452-455` `src/adapters/apiV2.ts:663-666`
- 路由函数　`operations` `server/controls.py:945-952`
- Python 实现　`server/controls.py:945-952` `server/operation_execution.py:111-155` `server/operation_journal.py:403-421`
- 对应定义　`install_control_routes.operations` `OperationExecutor.scope` `OperationJournal.recent`
- 处理　W08-029、W10-027、W10-032、W10-035、W10-038–W10-039、W10-043–W10-044、W10-047–W10-049、W10-077、W10-082–W10-083、W10-086、W10-088、W10-102、W10-120、W10-127、W10-191–W10-193、W10-217–W10-219、W10-234–W10-235、W10-245、W10-252、W10-254–W10-256、W10-263–W10-268、W10-271、W10-276、W10-288–W10-289、W11-050、W11-082、W15-149–W15-152、W15-154、W15-207、W15-216、W15-218、W16-091–W16-092、W17-002、W17-021–W17-032、W17-040–W17-045、W17-052–W17-055、W17-060–W17-061、W17-063–W17-067、W17-070–W17-073、W17-079、W17-138–W17-140、W17-142–W17-144、W17-157–W17-159、W17-163–W17-165、W17-206–W17-212、W17-218–W17-220、W18-071–W18-271、W18-356–W18-383、W18-403–W18-406、W18-420–W18-423、W18-436–W18-439、W18-453–W18-456、W18-470–W18-473、W18-483–W18-484、W18-492–W18-494、W18-512、W18-515–W18-516、W18-540–W18-542、W18-565–W18-567、W18-626–W18-627、W18-632–W18-639、W18-642–W18-645、W18-650–W18-654、W18-656、W18-668–W18-681、W18-698–W18-700、W18-702–W18-707、W18-711–W18-713、W18-716–W18-720、W18-746–W18-749、W18-751–W18-753、W18-755–W18-756、W18-759–W18-766、W18-771–W18-775、W18-777、W18-779–W18-791、W18-878–W18-881、W18-886–W18-893、W18-902–W18-913、W18-918–W18-925、W18-934–W18-941、W19-026、W19-251–W19-263、W19-265–W19-267、W19-276–W19-278、W19-280–W19-282、W19-303、W19-318–W19-325、W19-331、W19-334–W19-340、W19-342–W19-345、W19-349–W19-354、W19-465、W19-522–W19-531、W19-534–W19-535、W19-575–W19-580、W19-677–W19-678、W19-697–W19-698、W20-124–W20-125、W20-189–W20-198、W20-204、W20-209、W20-231、W20-245、W20-247、W21-005–W21-007、W21-060、W21-098、W21-114–W21-118、W21-121–W21-126、W21-150、W21-156、W21-163、W21-166、W21-168–W21-169、W22-106、W22-111、W22-125、W22-173–W22-175
- 上游　W10-029、W10-037、W10-046、W10-076、W10-103、W10-251、W10-257–W10-262、W10-277、W12-199、W15-002–W15-004、W15-056、W15-096、W15-099–W15-100、W15-112、W15-144、W16-002–W16-003、W16-008–W16-009、W16-021–W16-023、W16-026–W16-027、W16-035–W16-037、W16-080–W16-081、W16-218–W16-219、W16-223–W16-224、W16-227、W16-232、W17-003–W17-009、W17-039、W17-050、W17-056–W17-059、W17-068–W17-069、W17-088、W17-117–W17-119、W17-125、W17-130–W17-134、W17-145–W17-149、W17-160、W17-167–W17-174、W17-177、W17-205、W17-213、W17-215–W17-217、W17-221–W17-222、W18-485–W18-489、W18-619–W18-625、W18-690–W18-697、W18-708–W18-710、W19-269–W19-274、W19-294–W19-298、W19-317–W19-325、W19-346–W19-348、W19-356–W19-357、W19-517–W19-533、W19-536–W19-540、W19-677–W19-678、W20-185–W20-188、W20-199–W20-200、W20-205–W20-208、W21-001–W21-003、W21-005–W21-006、W21-029、W21-097、W21-099、W21-127–W21-130、W21-157–W21-159、W21-163–W21-169
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `latency` `timeline` `extra` `paths` `review`
- Python 处理函数　5 个用例，[首个 Y047](checks.md#y047)。Y047、Y070、Y082、Y231、Y500

<a id="h068"></a>

### H068　`GET /api/v2/targets/{target_id}/operations/{operation_id}`

**已接入**　按原 ID 核对当前所有者的 central_operations 结果，特定未知回执可受限查询，隐去原会话及删除诊断，计划工具与卸载须匹配作用域。回包丢失不重发

- 契约　`docs/api-v2.json:17566`　`operation_api_v2_targets__target_id__operations__operation_id__get`　生成映射 `src/generated-api-v2.ts:953-953` `src/generated-api-v2.ts:12124-12239`
- 浏览器　`src/adapters/apiV2.ts:63`
- 调用表达式　`src/adapters/apiV2.ts:63-63`
- 路由函数　`operation` `server/controls.py:927-930`
- Python 实现　`server/controls.py:927-930` `server/operation_execution.py:111-155` `server/operation_journal.py:59-79` `server/operation_journal.py:121-133` `server/operation_journal.py:346-360`
- 对应定义　`install_control_routes.operation` `OperationExecutor.scope` `OperationScope` `OperationScope.allow_lookup` `OperationScope.connection_receipt` `OperationJournal.view` `OperationJournal` `OperationJournal.lookup` `OperationJournal.record`
- 处理　W10-038–W10-039、W10-047–W10-049、W10-077、W10-192、W10-254–W10-255、W10-263–W10-268、W17-077–W17-078、W17-138–W17-144、W17-212、W17-216–W17-217、W18-771–W18-775、W19-295–W19-298、W19-312、W19-387、W19-393、W19-421、W19-427、W19-453–W19-456、W19-458、W19-582、W19-612、W21-005–W21-007、W21-023、W21-027、W21-053–W21-054、W21-060、W21-062–W21-071、W21-073–W21-075、W21-099–W21-100、W21-102–W21-103、W21-106–W21-111、W21-115–W21-118、W21-121–W21-130、W21-146–W21-148、W21-158–W21-159、W21-168–W21-169、W22-106、W22-111
- 上游　W10-037、W10-046、W10-076、W10-103、W10-251、W10-257–W10-262、W10-277、W12-239–W12-241、W12-243、W15-056、W17-088、W17-090–W17-101、W17-118–W17-119、W17-130–W17-134、W17-145–W17-149、W17-215、W18-636、W18-720、W19-299–W19-301、W19-388–W19-393、W19-422–W19-427、W21-029–W21-050、W21-055、W21-057–W21-073、W21-101、W21-105、W21-146–W21-148、W21-172–W21-173
- 观测　`workspace` `browser` `operations` `receipts` `extra` `paths`
- Python 处理函数　37 个用例，[首个 Y067](checks.md#y067)。Y067、Y070–Y071、Y074–Y075、Y189、Y202、Y206–Y208、Y210、Y213、Y217、Y220、Y222–Y223、Y228–Y229、Y231–Y233、Y238–Y241、Y243–Y245、Y247、Y258、Y260、Y324、Y459、Y490、Y492、Y502、Y504

<a id="h069"></a>

### H069　`POST /api/v2/targets/{target_id}/operations/{operation_id}/review`

**已接入**　人工核对允许范围内的 unknown 记录，仅首次写入 central_operations.reviewed_at 时审计，原状态不变，非未知状态拒绝并要求刷新

- 契约　`docs/api-v2.json:17720`　`review_api_v2_targets__target_id__operations__operation_id__review_post`　生成映射 `src/generated-api-v2.ts:972-972` `src/generated-api-v2.ts:12240-12357`
- 浏览器　`src/adapters/apiV2.ts:75`
- 调用表达式　`src/adapters/apiV2.ts:75-75`
- 路由函数　`review` `server/controls.py:932-943`
- Python 实现　`server/controls.py:932-943` `server/operation_journal.py:59-79` `server/operation_journal.py:346-360` `server/operation_journal.py:386-401`
- 对应定义　`install_control_routes.review` `OperationScope` `OperationScope.allow_lookup` `OperationScope.connection_receipt` `OperationJournal` `OperationJournal.lookup` `OperationJournal.record` `OperationJournal.review`
- 处理　W18-771、W18-775、W19-393、W19-427、W21-060、W21-062、W21-068–W21-073、W21-075、W21-123–W21-126、W21-172
- 上游　W17-088、W17-133、W18-636、W18-720、W21-061、W21-173
- 观测　`workspace` `browser` `operations` `extra` `paths`
- Python 处理函数　14 个用例，[首个 Y071](checks.md#y071)。Y071、Y074–Y075、Y082、Y196、Y223、Y239、Y241、Y243、Y459、Y490、Y500、Y502、Y504

<a id="h070"></a>

### H070　`GET /api/v2/targets/{target_id}/pending`

**已接入**　登录与目标授权后独立读取同步快照的待交互索引，核验目标与代次。按原生序号返回修订，扫描过期、未接入或待核验时标示不完整，失效待核验项不暴露请求键

- 契约　`docs/api-v2.json:17884`　`pending_index_api_v2_targets__target_id__pending_get`　生成映射 `src/generated-api-v2.ts:990-990` `src/generated-api-v2.ts:12358-12472`
- 浏览器　`src/adapters/apiV2.ts:745`
- 调用表达式　`src/adapters/apiV2.ts:744-748`
- 路由函数　`pending_index` `server/catalog.py:501-567`
- Python 实现　`server/catalog.py:232-259` `server/catalog.py:502-566` `server/runtime.py:1021-1039` `domain.py:869-880`
- 对应定义　`install_catalog_routes.read` `install_catalog_routes.pending_index` `TargetConnections.reader` `ThreadState.summary`
- 处理　W03-087、W05-052–W05-053、W06-022、W06-133、W07-074、W07-077、W07-147–W07-148、W07-164–W07-165、W08-008–W08-010、W08-022–W08-027、W08-029、W08-035、W08-037、W08-039–W08-046、W08-049–W08-050、W08-056、W08-117–W08-118、W08-125、W09-013、W09-018–W09-026、W09-034–W09-037、W09-039–W09-041、W09-140–W09-145、W09-148、W10-027、W10-032、W10-043–W10-044、W10-048–W10-049、W10-064–W10-065、W10-070、W10-077、W10-082–W10-083、W10-086、W10-088、W10-102、W10-120、W10-127、W10-150–W10-153、W10-191、W10-193、W10-203、W10-217–W10-219、W10-223–W10-225、W10-240–W10-241、W10-245、W10-252、W10-256、W10-271、W10-276、W10-291、W10-294–W10-297、W10-312–W10-315、W11-050、W11-082、W12-021、W12-023、W12-028–W12-031、W12-053–W12-056、W12-096、W12-272–W12-273、W12-275、W13-023–W13-026、W13-030–W13-033、W13-035、W14-003–W14-006、W14-018、W14-021–W14-024、W14-029–W14-030、W14-034–W14-037、W14-042–W14-052、W14-054、W14-062–W14-063、W14-065、W14-068、W14-070–W14-071、W14-073、W14-075–W14-077、W14-107–W14-112、W14-160–W14-162、W14-166、W14-168、W16-098–W16-099、W16-102–W16-104、W16-110–W16-111、W17-111–W17-112、W17-122、W18-517、W18-520、W18-631、W18-660–W18-662、W18-689、W18-721、W18-723、W18-742–W18-743、W18-770、W18-772–W18-773、W18-775、W18-778–W18-779、W18-781–W18-786、W18-792–W18-814、W18-816–W18-828、W19-465、W20-030–W20-041、W20-052–W20-055、W20-059–W20-065、W20-125、W20-130–W20-136、W21-131–W21-136、W21-156、W22-096、W22-107、W22-124、W22-126、W22-157、W22-167–W22-169、W22-206、W22-208、W23-193–W23-194、W23-197–W23-199、W23-357、W23-660–W23-664、W23-671–W23-672、W24-458–W24-459、W24-765–W24-766
- 上游　W07-002、W08-006、W08-031、W08-036、W08-094、W09-007、W09-038、W09-042–W09-045、W09-056、W10-029、W10-069、W10-233–W10-235、W10-288–W10-289、W12-111–W12-112、W12-199、W13-028、W13-034、W13-036–W13-037、W14-038、W14-040–W14-041、W14-053、W14-064、W14-066–W14-067、W14-069、W14-072、W14-074、W14-078、W14-163–W14-165、W15-112、W16-096、W16-107、W16-119–W16-122、W17-125、W17-186、W18-001–W18-002、W18-021–W18-022、W18-034、W18-071–W18-273、W18-356–W18-383、W18-403–W18-406、W18-420–W18-423、W18-436–W18-439、W18-453–W18-456、W18-470–W18-473、W18-483–W18-489、W18-492–W18-494、W18-506–W18-508、W18-512–W18-516、W18-518–W18-520、W18-522–W18-523、W18-540–W18-542、W18-546–W18-554、W18-565–W18-570、W18-619–W18-630、W18-632–W18-635、W18-637–W18-658、W18-663–W18-688、W18-690–W18-700、W18-702–W18-706、W18-708–W18-719、W18-722、W18-724–W18-735、W18-746–W18-769、W18-777、W18-780、W18-787–W18-791、W18-815、W18-829–W18-830、W18-845–W18-850、W18-878–W18-881、W18-886–W18-893、W18-902–W18-913、W18-918–W18-925、W18-934–W18-941、W18-946–W18-954、W20-066–W20-068、W20-137、W20-238–W20-241、W21-157、W22-091、W22-097–W22-099、W22-105、W22-110、W23-195–W23-196
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `timeline` `extra` `paths` `review`
- Python 处理函数　17 个用例，[首个 Y047](checks.md#y047)。Y047、Y067、Y096、Y127、Y130、Y146、Y150、Y164、Y198、Y200、Y203、Y215、Y446、Y451、Y545–Y546、Y553

<a id="h071"></a>

### H071　`GET /api/v2/targets/{target_id}/plan-tool`

**已接入**　按目标所有权、连接代次和原生账号复核，以 config/read 读取用户层计划工具值、生效值和修订，同时查 central_operations 中待核对的操作。版本不支持、配置档、覆盖或未核验时只读

- 契约　`docs/api-v2.json:18028`　`plan_tool_api_v2_targets__target_id__plan_tool_get`　生成映射 `src/generated-api-v2.ts:1007-1007` `src/generated-api-v2.ts:12473-12589`
- 浏览器　`src/adapters/planTool.ts:11`
- 调用表达式　`src/adapters/planTool.ts:11-17`
- 路由函数　`plan_tool` `server/controls.py:541-546`
- Python 实现　`server/controls.py:516-546` `server/operation_execution.py:168-216` `server/operation_journal.py:362-384` `plan_tool.py:37-57` `plan_tool.py:74-129`
- 对应定义　`install_control_routes` `install_control_routes.read_plan` `install_control_routes.plan_tool` `OperationExecutor` `OperationExecutor._plan_tool_revision` `OperationExecutor.plan_tool` `OperationExecutor.plan_tool.authorize` `OperationJournal.pending_plan_tool` `_user_file` `_project` `read_plan_tool`
- 处理　W19-361–W19-364、W19-369–W19-370、W19-380–W19-381、W19-383–W19-387、W19-393、W19-395–W19-398、W19-403–W19-404、W19-414–W19-415、W19-417–W19-421、W19-427
- 上游　W19-371–W19-377、W19-380–W19-381、W19-383–W19-385、W19-387–W19-393、W19-405–W19-411、W19-414–W19-415、W19-417–W19-419、W19-421–W19-427、W19-429–W19-444、W19-446–W19-450、W19-452、W19-457、W19-470–W19-471、W19-672–W19-676
- 观测　`workspace` `extra` `paths`
- Python 处理函数　18 个用例，[首个 Y448](checks.md#y448)。Y448、Y457、Y489–Y504

<a id="h072"></a>

### H072　`PATCH /api/v2/targets/{target_id}/plan-tool`

**已接入**　明确确认后按原账号和代次重读用户层，比较修订，同值跳过。以预期版本经 config/value/write 仅替换 tools.update_plan.enabled，回读文件、版本或值不符记结果待核对

- 契约　`docs/api-v2.json:18181`　`set_plan_tool_api_v2_targets__target_id__plan_tool_patch`　生成映射 `src/generated-api-v2.ts:1014-1014` `src/generated-api-v2.ts:12590-12710`
- 浏览器　`src/adapters/planTool.ts:43`
- 调用表达式　`src/adapters/planTool.ts:42-48`
- 路由函数　`set_plan_tool` `server/controls.py:548-554`
- [共用写入检查](#dispatch)　`server/controls.py:507-514`　`plan_tool`
- Python 实现　`server/controls.py:56-69` `server/controls.py:548-554` `server/operation_execution.py:542-558` `plan_tool.py:14-16` `plan_tool.py:132-197`
- 对应定义　`ConfirmedPlanOperation` `ConfirmedPlanOperation.explicit_confirmation` `PlanToolBody` `install_control_routes.set_plan_tool` `OperationExecutor._dispatch` `OperationExecutor._dispatch.matches` `write_plan_tool` `write_plan_tool.claim`
- 处理　W19-380–W19-381、W19-383–W19-386、W19-414–W19-415、W19-417–W19-420
- 上游　W19-387、W19-421、W19-675
- 观测　`workspace` `extra`
- Python 处理函数　17 个用例，[首个 Y448](checks.md#y448)。Y448、Y489–Y504

<a id="h073"></a>

### H073　`GET /api/v2/targets/{target_id}/preferences`

**已接入**　从 account/read 和必要的 accountSession/list 识别原生账号，按工作区、Web 用户和目标读 central_preferences 的置顶、已读、目标内顺序及跨目标 manualRanks。无账号范围返回空偏好，允许列表按四类字段筛选且只读，不改原记录。仅偏好 GET 可等同一所有者已有的自动恢复最多 1.5 秒，不建立连接。常规处理限时 20 秒，排队最多 750 毫秒。限流时返回 429 和 Retry-After 1 秒

- 契约　`docs/api-v2.json:18344`　`read_api_v2_targets__target_id__preferences_get`　生成映射 `src/generated-api-v2.ts:1025-1025` `src/generated-api-v2.ts:12711-12825`
- 浏览器　`src/adapters/apiV2.ts:119-123`
- 调用表达式　`src/adapters/apiV2.ts:121-121`
- 路由函数　`read` `server/preferences.py:442-444`
- Python 实现　`server/preferences.py:336-395` `server/preferences.py:85-104` `server/preferences.py:129-170` `server/preferences.py:403-444` `usage.py:385-437` `usage.py:444-465` `server/preferences.py:40-52` `server/thread_preferences.py:19-42`
- 对应定义　`PreferenceSlots` `PreferenceSlots.__init__` `PreferenceSlots._available` `PreferenceSlots._release` `PreferenceSlots.acquire` `PreferenceSlots.acquire.busy` `PreferenceService` `PreferenceService.scope` `PreferenceService.scope_key` `PreferenceService.check` `PreferenceService.stored` `PreferenceService.view` `PreferenceService.read` `install_preference_routes` `install_preference_routes.run` `install_preference_routes.read` `Usage` `Usage.read_identity` `Usage.account_identity` `Usage.account_identity.fetch` `Usage.active_managed_identity` `Usage.account_scope` `PreferenceView` `TargetPreferences` `TargetPreferences.refs` `StoredPreferences` `StoredPreferences.refs`
- 处理　W03-087、W05-052–W05-053、W06-022、W06-133、W07-074、W07-077、W07-079–W07-080、W08-003、W08-008、W08-010、W08-037、W08-039–W08-046、W08-049–W08-050、W08-056、W08-117–W08-118、W09-096–W09-100、W09-102–W09-103、W09-127、W09-212、W09-226–W09-241、W09-254–W09-255、W10-170、W15-097、W15-104–W15-108、W15-113、W16-015、W17-120、W17-124、W22-127、W22-169–W22-170
- 上游　W03-087、W07-034、W07-037–W07-038、W07-067–W07-071、W07-075–W07-076、W07-082–W07-083、W07-097–W07-100、W07-126、W08-032、W08-071–W08-074、W08-094、W08-130–W08-133、W09-010、W09-053、W09-055–W09-056、W09-059、W09-061–W09-062、W09-065–W09-066、W09-075–W09-083、W09-101、W09-104–W09-109、W09-112、W09-116–W09-117、W09-128、W09-130–W09-134、W09-155–W09-157、W09-163–W09-186、W09-199–W09-211、W09-213–W09-253、W09-256–W09-257、W09-260–W09-263、W09-268、W10-042、W10-131、W10-135–W10-141、W10-143、W10-145–W10-149、W10-171–W10-183、W10-186、W10-220–W10-222、W12-082、W12-185–W12-187、W12-192–W12-197、W12-199、W12-209–W12-219、W12-223–W12-224、W12-226–W12-235、W15-005、W15-095、W15-099–W15-103、W15-109–W15-112、W16-016、W16-196、W17-068–W17-069、W17-125、W17-156
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `timeline` `extra` `paths` `review`
- Python 处理函数　47 个用例，[首个 Y047](checks.md#y047)。Y047–Y048、Y060、Y089、Y138、Y409、Y413、Y521–Y525、Y575、Y605–Y622、Y705–Y706、Y709–Y722

<a id="h074"></a>

### H074　`PATCH /api/v2/targets/{target_id}/preferences`

**已接入**　按代次、账号与修订写置顶、已读和旧顺序。客户端不能写 manualRanks，仅移除跨置顶层行的排名。新增待验引用限 500，普通与归档 thread/list 复核。提交前重新核验账号。排队最多 750 毫秒，限流时返回 429，不附 Retry-After。个人库 SQLITE_BUSY 时释放写锁后按 50、200 毫秒重试未提交的检查，复查连接、身份、删除与版本，不重放目录查询或已提交更新。受限视图或冲突拒绝

- 契约　`docs/api-v2.json:18486`　`write_api_v2_targets__target_id__preferences_patch`　生成映射 `src/generated-api-v2.ts:1032-1032` `src/generated-api-v2.ts:12826-12946`
- 浏览器　`src/adapters/apiV2.ts:124-133`
- 调用表达式　`src/adapters/apiV2.ts:127-131`
- 路由函数　`write` `server/preferences.py:446-448`
- Python 实现　`server/preferences.py:336-395` `server/preferences.py:185-284` `server/preferences.py:403-440` `server/preferences.py:446-448` `server/personal.py:11-19` `server/personal.py:35-79` `server/thread_preferences.py:19-42` `usage.py:385-437` `usage.py:444-482` `session_history.py:394-412` `server/preferences.py:33-37` `server/preferences.py:85-150`
- 对应定义　`PreferenceSlots` `PreferenceSlots.__init__` `PreferenceSlots._available` `PreferenceSlots._release` `PreferenceSlots.acquire` `PreferenceSlots.acquire.busy` `PreferenceService` `PreferenceService.write` `PreferenceService._commit_preferences` `PreferenceService.checked_preferences` `PreferenceService.check_deleted` `PreferenceService.store` `install_preference_routes.run` `install_preference_routes.write` `personal_busy` `personal_db` `TargetPreferences` `TargetPreferences.refs` `StoredPreferences` `StoredPreferences.refs` `Usage` `Usage.read_identity` `Usage.account_identity` `Usage.account_identity.fetch` `Usage.active_managed_identity` `Usage.account_scope` `Usage.observed_account_scope` `SessionHistory.saved_params` `PreferenceWrite` `PreferenceService.scope` `PreferenceService.scope_key` `PreferenceService.check` `PreferenceService.check_removals` `PreferenceService.check_write` `PreferenceService.recheck_write` `PreferenceService.stored` `PreferenceService.view`
- 处理　W09-075–W09-082、W09-101–W09-103、W09-105、W09-130–W09-133、W09-163–W09-186、W09-221、W09-224、W09-249–W09-250、W09-252、W09-260–W09-263、W10-145–W10-147、W10-220–W10-222
- 上游　W09-083、W09-104、W09-215–W09-220
- 观测　`workspace` `browser` `webkit` `firefox` `extra`
- Python 处理函数　29 个用例，[首个 Y060](checks.md#y060)。Y060、Y089、Y138、Y521–Y523、Y575、Y607、Y612、Y614–Y618、Y705、Y709–Y722

<a id="h075"></a>

### H075　`POST /api/v2/targets/{target_id}/reconnect`

**已接入**　所有者主动重连，重复操作或已在线、正在验证时复用状态。仅使用验证过的保存密码或专用密钥走 H055 连接流程，限流返回 429，缺凭据时打开详情，失败不解除手动断开

- 契约　`docs/api-v2.json:18649`　`reconnect_api_v2_targets__target_id__reconnect_post`　生成映射 `src/generated-api-v2.ts:1045-1045` `src/generated-api-v2.ts:12947-13067`
- 浏览器　`src/EnvironmentConnection.vue:280`
- 调用表达式　`src/EnvironmentConnection.vue:280-280`
- 路由函数　`reconnect` `server/connections.py:186-199`
- Python 实现　`server/connections.py:186-199` `server/registry.py:506-547` `server/runtime.py:237-288` `server/vault.py:208-231` `server/vault.py:389-440` `server/runtime.py:367-446` `server/runtime.py:730-802`
- 对应定义　`install_connection_routes.reconnect` `TargetRegistry.require_saved_restore` `TargetConnections` `TargetConnections.saved_restore_revisions` `TargetConnections.restore_target` `TargetConnections.start_saved` `CredentialVault.load_password` `CredentialVault.load_for_connection` `TargetConnections.start` `TargetConnections._verify`
- 处理　W06-025–W06-027、W06-044、W06-140
- 上游　W06-051–W06-056、W06-062–W06-082
- 观测　`workspace` `browser` `extra`
- Python 处理函数　7 个用例，[首个 Y154](checks.md#y154)。Y154、Y156、Y164、Y584、Y586、Y588、Y726

<a id="h076"></a>

### H076　`POST /api/v2/targets/{target_id}/recovery`

**已接入**　所有者按策略修订和连接代次更新 target_recovery。开启扩展恢复还要求当前目标在线、绑定和已验证凭据相符，关闭时取消待恢复或自动验证，不断开健康连接

- 契约　`docs/api-v2.json:18812`　`recovery_policy_api_v2_targets__target_id__recovery_post`　生成映射 `src/generated-api-v2.ts:1062-1062` `src/generated-api-v2.ts:13068-13188`
- 浏览器　`src/EnvironmentConnection.vue:301`
- 调用表达式　`src/EnvironmentConnection.vue:301-301`
- 路由函数　`recovery_policy` `server/connections.py:201-205`
- Python 实现　`server/connections.py:201-205` `server/device_recovery.py:23-66` `server/runtime.py:237-247` `server/runtime.py:631-690`
- 对应定义　`install_connection_routes.recovery_policy` `digest` `configure` `TargetConnections.saved_restore_revisions` `TargetConnections` `TargetConnections.schedule_extended` `TargetConnections.schedule_recovery`
- 处理　W06-044、W06-083–W06-085
- 观测　`workspace` `extra`
- Python 处理函数　9 个用例，[首个 Y154](checks.md#y154)。Y154–Y157、Y159–Y163

<a id="h077"></a>

### H077　`DELETE /api/v2/targets/{target_id}/saved-password`

**已接入**　校验登录和 SSH 目标所有权，按目标及修订删除 target_passwords 中的密码并审计，不断开现有连接。修订不匹配返回 409

- 契约　`docs/api-v2.json:18975`　`forget_password_api_v2_targets__target_id__saved_password_delete`　生成映射 `src/generated-api-v2.ts:1080-1080` `src/generated-api-v2.ts:13189-13307`
- 浏览器　`src/EnvironmentConnection.vue:367`
- 调用表达式　`src/EnvironmentConnection.vue:367-367`
- 路由函数　`forget_password` `server/connections.py:53-64`
- Python 实现　`server/connections.py:53-64`
- 对应定义　`install_connection_routes.forget_password`
- 处理　W06-119
- 观测　`extra`
- Python 处理函数　4 个用例，[首个 Y560](checks.md#y560)。Y560、Y569、Y580–Y581

<a id="h078"></a>

### H078　`POST /api/v2/targets/{target_id}/scan`

**已接入**　当前目标和代次内串行扫描，通过 thread/loaded/list、当前账号 thread/list 和 thread/read 交叉核验。仅对已核验的已加载会话按需以 thread/resume 接入，未加载历史仍须手动恢复。复核子代理审批，报告新增、移除、不可读数，读取失败标记扫描异常。实际重新接入才清空旧目标计数，按到达次序回放 thread/goal/updated 与 thread/goal/cleared

- 契约　`docs/api-v2.json:19138`　`scan_api_v2_targets__target_id__scan_post`　生成映射 `src/generated-api-v2.ts:1096-1096` `src/generated-api-v2.ts:13308-13424`
- 浏览器　`src/adapters/apiV2.ts:218`
- 调用表达式　`src/adapters/apiV2.ts:218-218`
- 路由函数　`scan` `server/catalog.py:739-749`
- Python 实现　`server/catalog.py:740-749` `sessions.py:767-773` `session_scan.py:197-261` `session_scan.py:345-421` `session_scan.py:424-450` `sessions.py:486-551` `sessions.py:633-649` `domain.py:1323-1331` `goal_usage.py:19-38`
- 对应定义　`install_catalog_routes.scan` `install_catalog_routes.scan.verify` `SessionManager` `SessionManager.refresh` `SessionManager.scan` `discover` `refresh` `refresh.current` `refresh.check_replay` `scan` `SessionManager.attach` `SessionManager.attach.current` `SessionManager.attach.authorize` `ThreadState.apply` `GoalUsage` `GoalUsage.read`
- 处理　W08-039–W08-043、W08-049、W08-054–W08-056、W08-117、W08-127、W22-208
- 观测　`workspace` `browser` `accessibility` `extra` `paths`
- Python 处理函数　6 个用例，[首个 Y067](checks.md#y067)。Y067、Y092、Y096、Y130、Y132、Y144

<a id="h079"></a>

### H079　`GET /api/v2/targets/{target_id}/status`

**已接入**　只读当前所有者的 SSH 绑定、固定端点、代次、connection_attempts 最近验证时间及错误，合并恢复策略和进度。手动断开单列，复制终端命令前复查环境

- 契约　`docs/api-v2.json:19291`　`status_api_v2_targets__target_id__status_get`　生成映射 `src/generated-api-v2.ts:1111-1111` `src/generated-api-v2.ts:13425-13539`
- 浏览器　`src/adapters/apiV2.ts:305` `src/EnvironmentConnection.vue:175` `src/EnvironmentConnection.vue:339`
- 调用表达式　`src/EnvironmentConnection.vue:175-180` `src/EnvironmentConnection.vue:339-339` `src/adapters/apiV2.ts:305-305`
- 路由函数　`status` `server/connections.py:127-129`
- Python 实现　`server/connections.py:127-129` `server/runtime.py:143-183` `server/connection_policy.py:70-92`
- 对应定义　`install_connection_routes.status` `TargetConnections` `TargetConnections._disconnect_epoch` `TargetConnections.status` `TargetConnections.connection_phase` `connection_phase`
- 处理　W06-027–W06-028、W06-035–W06-036、W06-043–W06-046、W06-049、W06-136、W06-141、W06-164、W06-166–W06-169、W06-171–W06-172、W07-147–W07-148、W07-164–W07-165、W10-064–W10-065、W10-070、W10-203、W10-291、W10-294–W10-297、W10-312–W10-315、W22-149、W22-166、W23-193–W23-194、W23-197–W23-199、W23-357、W23-660–W23-664、W23-671–W23-672
- 上游　W06-026、W06-029–W06-031、W06-034、W06-037–W06-039、W06-045–W06-048、W06-051–W06-057、W06-059–W06-086、W06-088–W06-090、W06-093–W06-110、W06-113、W06-120–W06-126、W06-137–W06-139、W06-143、W06-145–W06-147、W06-149、W06-151–W06-154、W06-157、W06-166–W06-172、W10-069、W19-394–W19-398、W19-403–W19-404、W19-428、W23-195–W23-196
- 观测　`workspace` `browser` `login` `extra` `paths` `review`
- Python 处理函数　19 个用例，[首个 Y156](checks.md#y156)。Y156–Y157、Y164、Y166、Y562–Y563、Y565、Y569、Y577、Y583–Y585、Y661、Y726、Y735–Y737、Y748、Y769

<a id="h080"></a>

### H080　`GET /api/v2/targets/{target_id}/threads`

**已接入**　按当前账号分页 thread/list，游标绑定工作区、用户、目标、代次、搜索、归档和页长，默认 30 条。非归档首屏补新建项，无搜索时补置顶。用 thread/loaded/list 和 thread/read 核实活跃状态，合并终端标记，核验不全保留不完整标识

- 契约　`docs/api-v2.json:19435`　`threads_api_v2_targets__target_id__threads_get`　生成映射 `src/generated-api-v2.ts:1128-1128` `src/generated-api-v2.ts:13540-13659`
- 浏览器　`src/adapters/apiV2.ts:229`
- 调用表达式　`src/adapters/apiV2.ts:229-229`
- 路由函数　`threads` `server/catalog.py:464-475`
- Python 实现　`server/catalog.py:232-259` `server/catalog.py:284-317` `server/catalog.py:318-352` `server/catalog.py:355-475` `server/preferences.py:172-183` `session_history.py:394-449` `server/terminal_status.py:20-52`
- 对应定义　`install_catalog_routes.read` `install_catalog_routes` `install_catalog_routes.page` `install_catalog_routes.project` `install_catalog_routes.threads` `PreferenceService.catalog_pins` `SessionHistory` `SessionHistory.saved_params` `SessionHistory.saved_threads` `project_terminals`
- 处理　W03-087、W05-052–W05-053、W06-022、W06-133、W07-075–W07-077、W07-082、W07-098–W07-100、W08-002、W08-005、W08-008–W08-009、W08-011–W08-015、W08-020–W08-028、W08-030、W08-034、W08-036–W08-037、W08-039–W08-046、W08-049–W08-050、W08-056、W08-058–W08-069、W08-113、W08-117–W08-121、W09-013、W09-018–W09-026、W09-032–W09-033、W09-144–W09-145、W09-148、W09-253、W15-101–W15-102、W17-122–W17-123、W18-793–W18-794、W19-463–W19-464、W22-124、W22-151、W22-158–W22-162、W22-164、W22-191–W22-205、W22-208、W24-458–W24-459、W24-765–W24-766
- 上游　W07-009、W07-028、W07-035–W07-036、W07-039–W07-040、W07-068–W07-071、W07-078、W07-083、W07-086、W07-091、W07-119–W07-130、W07-136–W07-166、W08-003、W08-006–W08-007、W08-016–W08-020、W08-029、W08-031–W08-032、W08-038–W08-043、W08-049、W08-054–W08-091、W08-094–W08-109、W08-116–W08-117、W08-119–W08-121、W08-130–W08-133、W09-001–W09-012、W09-027–W09-031、W09-034–W09-037、W09-039–W09-041、W09-046–W09-062、W09-065–W09-066、W09-075–W09-082、W09-084–W09-091、W09-096、W09-098–W09-100、W09-105–W09-109、W09-112、W09-116–W09-117、W09-127、W09-130–W09-134、W09-140–W09-143、W09-163–W09-248、W09-254–W09-257、W09-260–W09-268、W10-001–W10-003、W10-009–W10-011、W10-013–W10-014、W10-019–W10-022、W10-041–W10-045、W10-047–W10-049、W10-052、W10-061–W10-066、W10-070–W10-075、W10-077–W10-083、W10-086–W10-088、W10-102、W10-104–W10-107、W10-120、W10-127、W10-131–W10-134、W10-138–W10-141、W10-143–W10-147、W10-150–W10-153、W10-163–W10-164、W10-166–W10-183、W10-186、W10-193–W10-196、W10-201–W10-207、W10-217–W10-225、W10-236–W10-243、W10-245、W10-250、W10-252–W10-271、W10-276、W10-282–W10-287、W10-290–W10-327、W11-001–W11-003、W11-016–W11-017、W11-019–W11-024、W11-035–W11-036、W11-045–W11-047、W11-051–W11-052、W11-068、W11-075、W11-078、W11-094–W11-095、W11-097、W11-101、W12-001、W12-015–W12-016、W12-021、W12-028、W12-040–W12-044、W12-046、W12-048–W12-052、W12-058、W12-065、W12-067–W12-070、W12-085、W12-087、W12-093–W12-098、W12-106、W12-109、W12-147–W12-148、W12-199、W12-256–W12-258、W12-275、W12-278–W12-279、W14-001–W14-006、W14-018、W14-034、W14-037、W14-039、W14-054、W14-141–W14-144、W15-001、W15-104–W15-107、W15-112、W15-139–W15-141、W16-165–W16-166、W16-181、W17-001–W17-002、W17-010–W17-012、W17-021–W17-032、W17-040–W17-045、W17-052、W17-083–W17-086、W17-125、W17-160、W17-166、W17-202、W17-218–W17-222、W18-664–W18-667、W19-001–W19-004、W19-007–W19-008、W19-010–W19-016、W19-043–W19-048、W19-050、W19-053–W19-054、W19-461–W19-465、W19-485–W19-490、W19-511–W19-516、W19-679–W19-690、W20-001、W20-004–W20-010、W20-012–W20-013、W20-052–W20-055、W20-059–W20-065、W20-067–W20-068、W21-098、W21-131–W21-136、W21-156、W22-097–W22-098、W22-110、W22-117–W22-118、W22-127、W22-135–W22-136、W22-139、W22-144、W22-150、W22-163、W22-209、W23-002–W23-004、W23-016–W23-028、W23-031、W23-034–W23-035、W23-041–W23-043、W23-048–W23-051、W23-192、W23-343–W23-346、W23-354–W23-355、W23-362–W23-369、W23-375–W23-377、W24-452–W24-453、W24-456–W24-457、W24-460–W24-463、W24-763、W24-765–W24-766
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `timeline` `extra` `paths` `review`
- Python 处理函数　24 个用例，[首个 Y046](checks.md#y046)。Y046–Y047、Y054–Y055、Y067、Y080–Y082、Y085–Y087、Y089、Y094、Y443、Y513、Y541、Y543–Y546、Y551、Y661、Y666、Y745

<a id="h081"></a>

### H081　`POST /api/v2/targets/{target_id}/threads`

**已接入**　仅允许已同步且未限定会话的目标。用签名和 SFTP 复查选中目录，或以当前账号 thread/list 及本代新建项 thread/read 核验常用目录，fs/getMetadata 排除链接和非目录后仅以 cwd 调 thread/start。原生 ID 或目录不符时结果待核对

- 契约　`docs/api-v2.json:19627`　`create_thread_api_v2_targets__target_id__threads_post`　生成映射 `src/generated-api-v2.ts:1131-1131` `src/generated-api-v2.ts:13660-13780`
- 浏览器　`src/adapters/apiV2.ts:495-504` `src/adapters/apiV2.ts:513-521`
- 调用表达式　`src/adapters/apiV2.ts:513-519`
- 路由函数　`create_thread` `server/controls.py:640-643`
- [共用写入检查](#dispatch)　`server/controls.py:507-514`　`create`
- Python 实现　`server/controls.py:175-179` `server/controls.py:640-643` `server/operation_execution.py:562-573` `server/operation_journal.py:322-332` `server/directory_tree.py:222-232` `workspaces.py:39-72` `workspaces.py:84-121` `workspaces.py:123-162`
- 对应定义　`CreateBody` `install_control_routes.create_thread` `OperationExecutor._dispatch` `OperationJournal.finish` `DirectoryTree.verify` `Workspaces._verify_catalog_path` `Workspaces.start_remote` `Workspaces._start_blank` `Workspaces._start_blank.claim`
- 处理　W10-027、W10-029–W10-030、W10-191、W11-050、W11-082、W22-154–W22-156
- 上游　W10-028、W10-030–W10-040、W10-192、W10-244、W10-246–W10-249
- 观测　`workspace` `browser` `operations` `receipts` `extra`
- Python 处理函数　19 个用例，[首个 Y077](checks.md#y077)。Y077、Y080–Y082、Y084、Y095、Y194–Y196、Y222、Y225、Y231、Y236、Y242、Y244、Y271、Y572、Y742–Y743

<a id="h082"></a>

### H082　`DELETE /api/v2/targets/{target_id}/threads/{thread_id}`

**已接入**　按确认 ID、授权账号和归档范围核验，结合 thread/read、thread/list、thread/loaded/list 去重相关活跃引用，非零或未知则拒绝。仅显式确认的完整集合可包含至多 20 个合规未加载叶侧聊，发送前再核对状态后调用 thread/delete，原生占用或依赖拒绝保留阻止原因，仅合成验证。永久删除确认或 thread/deleted 通知引发按目标和账号清理，移除匹配的旧顺序、排名、已读及置顶并发布偏好修订。归档不做此清理

- 契约　`docs/api-v2.json:19790`　`delete_thread_api_v2_targets__target_id__threads__thread_id__delete`　生成映射 `src/generated-api-v2.ts:1149-1149` `src/generated-api-v2.ts:13781-13902`
- 浏览器　`src/adapters/apiV2.ts:495-521`
- 调用表达式　`src/adapters/apiV2.ts:513-519`
- 路由函数　`delete_thread` `server/controls.py:704-710`
- [共用写入检查](#dispatch)　`server/controls.py:507-514`　`delete`
- Python 实现　`server/controls.py:187-200` `server/controls.py:704-710` `server/operation_execution.py:574-583` `lifecycle.py:94-208` `lifecycle.py:210-272` `lifecycle.py:274-355` `lifecycle.py:358-414` `lifecycle.py:441-544` `server/operation_execution.py:41-72` `server/operation_journal.py:335-338` `server/thread_preferences.py:101-154` `server/thread_preferences.py:210-260` `sessions.py:161-183` `sessions.py:423-426` `server/runtime.py:119-123` `server/runtime.py:333-344`
- 对应定义　`DeleteBody` `DeleteBody.distinct_side_chats` `install_control_routes.delete_thread` `OperationExecutor._dispatch` `Lifecycle` `Lifecycle.find` `Lifecycle.metadata` `Lifecycle.safe_to_remove` `Lifecycle.attached_dependencies` `Lifecycle.check_loaded_descendants` `Lifecycle.check_loaded_descendants.related` `Lifecycle.side_chat_is_leaf` `Lifecycle.check_delete_references` `Lifecycle.change` `Lifecycle.change.claim` `rpc_failure` `OperationJournal.remember_block` `remove_thread_preferences` `ThreadPreferenceCleanup` `ThreadPreferenceCleanup.enqueue` `ThreadPreferenceCleanup.run` `SessionManager.remove_thread` `SessionManager.event` `TargetConnections.on_thread_deleted` `TargetConnections._publish_connection` `TargetConnections._publish_connection.deleted`
- 处理　W10-088、W10-102、W10-120、W10-127、W10-169–W10-170、W10-219、W10-271、W10-276
- 上游　W12-201、W15-113、W17-124
- 观测　`workspace` `browser` `extra`
- Python 处理函数　6 个用例，[首个 Y078](checks.md#y078)。Y078–Y079、Y083、Y192、Y234、Y708

<a id="h083"></a>

### H083　`POST /api/v2/targets/{target_id}/threads/{thread_id}/archive`

**保留适配器**　单条 thread/archive 仅保留适配器，当前界面选一条也走 H053 批次。对非归档会话复核账号、本体和派生会话，执行中、待交互、状态不明或越权时拒绝

- 契约　`docs/api-v2.json:19962`　`archive_api_v2_targets__target_id__threads__thread_id__archive_post`　生成映射 `src/generated-api-v2.ts:1165-1165` `src/generated-api-v2.ts:13903-14024`
- 浏览器　`src/adapters/apiV2.ts:495-504` `src/adapters/apiV2.ts:512-521`
- 调用表达式　`src/adapters/apiV2.ts:513-519`
- 路由函数　`archive` `server/controls.py:650-653`
- [共用写入检查](#dispatch)　`server/controls.py:507-514`　`archive`
- Python 实现　`server/controls.py:650-653` `server/operation_execution.py:574-583` `lifecycle.py:125-208` `lifecycle.py:274-331` `lifecycle.py:462-544`
- 对应定义　`install_control_routes.archive` `OperationExecutor._dispatch` `Lifecycle.safe_to_remove` `Lifecycle.check_loaded_descendants` `Lifecycle.check_loaded_descendants.related` `Lifecycle.change` `Lifecycle.change.claim`
- 示例或独立适配器　W10-230
- 观测　`extra`
- Python 处理函数　3 个用例，[首个 Y083](checks.md#y083)。Y083、Y184、Y186

<a id="h084"></a>

### H084　`GET /api/v2/targets/{target_id}/threads/{thread_id}/children/{child_id}/transcript`

**已接入**　主会话须已接入。按当前账号 thread/list 首批至多 100 条核对子智能体授权和亲缘链，仅允许读取可见子线程。游标绑定工作区、用户、目标、代次和主子 ID，经 thread/turns/list、thread/items/list 分页只读，切换连接须重开

- 契约　`docs/api-v2.json:20134`　`child_transcript_api_v2_targets__target_id__threads__thread_id__children__child_id__transcript_get`　生成映射 `src/generated-api-v2.ts:1180-1180` `src/generated-api-v2.ts:14025-14144`
- 浏览器　`src/adapters/apiV2.ts:333-335`
- 调用表达式　`src/adapters/apiV2.ts:335-335`
- 路由函数　`child_transcript` `server/catalog.py:838-867`
- Python 实现　`server/catalog.py:838-867` `workspaces.py:164-211` `workspaces.py:213-228` `session_history.py:124-154` `session_history.py:171-218` `history_loading.py:39-59`
- 对应定义　`install_catalog_routes.child_transcript` `Workspaces.children` `Workspaces.children.visible` `Workspaces.child_transcript` `SessionHistory` `SessionHistory._next_turn` `SessionHistory.transcript` `SessionHistory.read_transcript` `item_page`
- 处理　W19-049–W19-050、W19-089–W19-102
- 上游　W19-051–W19-052、W19-099–W19-102
- 观测　`workspace` `extra`
- Python 处理函数　1 个用例，[首个 Y674](checks.md#y674)。Y674

<a id="h085"></a>

### H085　`GET /api/v2/targets/{target_id}/threads/{thread_id}/collaboration`

**已接入**　当前代次且已接入会话才查 collaborationMode/list，能力按连接缓存 120 秒。须同时支持 default 和 plan 且会话修订可核验，方法缺失则标不支持

- 契约　`docs/api-v2.json:20324`　`collaboration_api_v2_targets__target_id__threads__thread_id__collaboration_get`　生成映射 `src/generated-api-v2.ts:1197-1197` `src/generated-api-v2.ts:14145-14262`
- 浏览器　`src/adapters/apiV2.ts:351`
- 调用表达式　`src/adapters/apiV2.ts:350-353`
- 路由函数　`collaboration` `server/catalog.py:869-882`
- Python 实现　`server/catalog.py:869-882` `sessions.py:255-302` `usage.py:91-121`
- 对应定义　`install_catalog_routes.collaboration` `SessionManager` `SessionManager.read_scope` `SessionManager.validate_read` `Usage.collaboration` `Usage.collaboration.fetch`
- 处理　W19-276–W19-278、W19-280、W19-318–W19-325、W19-332、W19-522–W19-531、W19-677–W19-678
- 上游　W19-333–W19-334
- 观测　`workspace` `receipts` `webkit` `firefox` `extra`
- Python 处理函数　5 个用例，[首个 Y505](checks.md#y505)。Y505、Y508–Y510、Y514

<a id="h086"></a>

### H086　`GET /api/v2/targets/{target_id}/threads/{thread_id}/control`

**已接入**　按所有权和允许列表读取轮次、写入资格、待处理及上下文。仅已接入活跃会话签发输入版本，历史只读。最近轮次因额度失败且可重试时按 15 秒缓存复查 account/rateLimits/read，按 codex 或唯一额度组区分可恢复、等待或不可用，轮次变化丢弃判断

- 契约　`docs/api-v2.json:20486`　`control_api_v2_targets__target_id__threads__thread_id__control_get`　生成映射 `src/generated-api-v2.ts:1214-1214` `src/generated-api-v2.ts:14263-14378`
- 浏览器　`src/adapters/apiV2.ts:651`
- 调用表达式　`src/adapters/apiV2.ts:651-651`
- 路由函数　`control` `server/controls.py:573-576`
- Python 实现　`server/controls.py:573-611` `server/operation_execution.py:92-109` `sessions.py:255-315` `domain.py:60-73` `domain.py:845-888` `domain.py:1017-1028` `usage.py:30-42` `usage.py:493-547`
- 对应定义　`install_control_routes` `install_control_routes.control` `install_control_routes.read_control` `OperationExecutor.input_version` `SessionManager` `SessionManager.read_scope` `SessionManager.validate_read` `SessionManager.attachment_pending` `context_remaining` `ThreadState.summary` `ThreadState.quota_retry_turn` `Usage.cached` `Usage` `Usage.limits` `Usage.limits.fetch` `Usage.quota_recovery`
- 处理　W08-029、W10-035、W10-043、W10-234–W10-235、W10-245、W10-288–W10-289、W15-110、W15-149–W15-152、W15-154、W15-207、W15-216、W15-218、W16-091–W16-092、W17-002、W17-021–W17-032、W17-040–W17-045、W17-052–W17-055、W17-060–W17-061、W17-063–W17-067、W17-070–W17-073、W17-079、W17-121、W17-138–W17-140、W17-142–W17-144、W17-157–W17-159、W17-163–W17-165、W17-206–W17-212、W17-218–W17-220、W18-071–W18-271、W18-356–W18-383、W18-403–W18-406、W18-420–W18-423、W18-436–W18-439、W18-453–W18-456、W18-470–W18-473、W18-483–W18-484、W18-492–W18-494、W18-512、W18-515–W18-516、W18-540–W18-542、W18-565–W18-567、W18-626–W18-627、W18-632–W18-639、W18-642–W18-645、W18-650–W18-654、W18-656、W18-668–W18-681、W18-698–W18-700、W18-702–W18-707、W18-711–W18-713、W18-716–W18-720、W18-746–W18-749、W18-752–W18-753、W18-755–W18-756、W18-759–W18-766、W18-777、W18-779–W18-791、W18-878–W18-881、W18-886–W18-893、W18-902–W18-913、W18-918–W18-925、W18-934–W18-941、W19-026、W19-251–W19-263、W19-265–W19-267、W19-276–W19-278、W19-280–W19-282、W19-303、W19-318–W19-325、W19-331、W19-334–W19-340、W19-342–W19-345、W19-349–W19-354、W19-522–W19-531、W19-534–W19-535、W19-575–W19-580、W19-677–W19-678、W19-697–W19-698、W20-124–W20-125、W20-189–W20-198、W20-204、W20-209、W20-231、W20-245、W20-247、W21-005–W21-007、W21-060、W21-098、W21-163、W21-166、W21-168–W21-169、W22-106、W22-111、W22-125、W22-173–W22-175、W22-191–W22-205
- 上游　W07-140、W07-150、W07-152、W07-157、W10-036、W10-041、W10-043、W10-245、W12-040–W12-044、W12-046、W12-048–W12-052、W12-058、W12-151、W12-197、W12-199、W12-258、W12-279、W14-001–W14-006、W14-018、W14-034、W14-054、W14-141–W14-147、W15-001–W15-004、W15-096、W15-099–W15-100、W15-112、W15-141、W15-144、W15-215–W15-218、W16-002–W16-003、W16-008–W16-009、W16-016、W16-021–W16-023、W16-026–W16-027、W16-035–W16-038、W16-078–W16-081、W16-087–W16-089、W16-115–W16-118、W16-154–W16-156、W16-160–W16-163、W16-169–W16-171、W16-178–W16-180、W16-184、W16-186–W16-190、W16-192、W16-195、W16-201–W16-212、W16-214–W16-215、W16-218–W16-219、W16-223–W16-224、W16-227–W16-233、W16-237–W16-238、W17-001、W17-003–W17-012、W17-039、W17-050、W17-053–W17-074、W17-083–W17-086、W17-117、W17-125、W17-145–W17-149、W17-156–W17-160、W17-162–W17-174、W17-177、W17-203、W17-205–W17-213、W17-221–W17-222、W19-002–W19-004、W19-007–W19-008、W19-010–W19-016、W19-026、W19-043–W19-048、W19-053–W19-055、W19-077–W19-079、W19-105–W19-114、W19-134–W19-141、W19-171–W19-174、W19-193–W19-229、W19-231、W19-242–W19-244、W19-264、W19-269–W19-278、W19-280–W19-283、W19-285–W19-289、W19-291–W19-293、W19-303、W19-313–W19-325、W19-327、W19-331–W19-334、W19-344–W19-354、W19-356–W19-358、W19-360–W19-364、W19-369–W19-370、W19-429–W19-444、W19-446–W19-448、W19-457、W19-459–W19-462、W19-470、W19-472–W19-482、W19-511–W19-533、W19-536–W19-574、W19-581、W19-594–W19-610、W19-613–W19-618、W19-624–W19-628、W19-668、W19-670–W19-671、W19-677–W19-696、W19-699–W19-700、W19-744、W19-747、W19-763–W19-766、W19-769–W19-771、W20-001、W20-004–W20-008、W20-012–W20-014、W20-030–W20-041、W20-046、W20-048、W20-124–W20-136、W20-142–W20-196、W20-199–W20-200、W20-205–W20-209、W20-227–W20-233、W20-235、W20-243–W20-247、W21-001–W21-003、W21-005–W21-006、W21-097、W21-099、W21-162–W21-169、W22-105、W22-111、W22-125–W22-126、W22-176–W22-180
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `latency` `timeline` `extra` `paths` `review`
- Python 处理函数　21 个用例，[首个 Y047](checks.md#y047)。Y047、Y049、Y055、Y059、Y061–Y062、Y082、Y143、Y249、Y259、Y261–Y268、Y513、Y544、Y547

<a id="h087"></a>

### H087　`GET /api/v2/targets/{target_id}/threads/{thread_id}/delete-diagnostics`

**已接入**　在当前代次和原生账号下只读诊断，以 thread/list、thread/read 和 thread/loaded/list 核对本体、派生、侧聊及分叉，列出可一并确认的侧聊和阻止原因。详情至多 50 项，引用数未知时隐藏明细

- 契约　`docs/api-v2.json:20639`　`delete_diagnostics_api_v2_targets__target_id__threads__thread_id__delete_diagnostics_get`　生成映射 `src/generated-api-v2.ts:1231-1231` `src/generated-api-v2.ts:14379-14497`
- 浏览器　`src/adapters/apiV2.ts:444`
- 调用表达式　`src/adapters/apiV2.ts:443-446`
- 路由函数　`delete_diagnostics` `server/controls.py:660-702`
- Python 实现　`server/controls.py:660-702` `lifecycle.py:94-208` `lifecycle.py:210-272` `lifecycle.py:274-355` `lifecycle.py:358-439`
- 对应定义　`install_control_routes.delete_diagnostics` `Lifecycle` `Lifecycle.find` `Lifecycle.metadata` `Lifecycle.safe_to_remove` `Lifecycle.attached_dependencies` `Lifecycle.check_loaded_descendants` `Lifecycle.check_loaded_descendants.related` `Lifecycle.side_chat_is_leaf` `Lifecycle.check_delete_references` `Lifecycle.delete_diagnostics`
- 处理　W10-104–W10-107、W10-269–W10-270
- 上游　W10-108–W10-128、W10-271–W10-276
- 观测　`workspace` `extra`
- Python 处理函数　1 个用例，[首个 Y078](checks.md#y078)。Y078

<a id="h088"></a>

### H088　`GET /api/v2/targets/{target_id}/threads/{thread_id}/details`

**已接入**　仅 section=goal 或未指定 section 主动核对目标。plan 只取阶段和关联方案。已接入时可经 thread/list、thread/goal/get 取子智能体、目标和采纳方案，目标附件仅凭匹配的已确认回执经 fs/readFile 核验展开，再次核对目标并显示复核时的计数。实时工作计划不足时查同账号缓存及加密 thread_plans，缺失或附件不可用单列。同目标修订、时间不倒退且两项计数均不回退、有一项增加时用同次原生通知的 tokensUsed 和 timeUsedSeconds，不拼接最大值或估算

- 契约　`docs/api-v2.json:20813`　`details_api_v2_targets__target_id__threads__thread_id__details_get`　生成映射 `src/generated-api-v2.ts:1248-1248` `src/generated-api-v2.ts:14498-14616`
- 浏览器　`src/adapters/apiV2.ts:359`
- 调用表达式　`src/adapters/apiV2.ts:358-361`
- 路由函数　`details` `server/catalog.py:884-943`
- Python 实现　`server/catalog.py:884-943` `sessions.py:255-302` `workspaces.py:164-211` `workspaces.py:230-285` `server/plan_history.py:61-74` `server/plan_history.py:134-172` `domain.py:1030-1065` `domain.py:1330-1331` `plan_proposals.py:65-93` `server/goal_attachments.py:36-78` `server/goal_attachments.py:90-137` `schemas.py:184-187` `goal_files.py:114-149` `goal_usage.py:10-50` `domain.py:741` `domain.py:1323-1331` `sessions.py:507-510` `sessions.py:640-651`
- 对应定义　`install_catalog_routes.details` `SessionManager` `SessionManager.read_scope` `SessionManager.validate_read` `Workspaces.children` `Workspaces.children.visible` `Workspaces` `Workspaces.goal` `Workspaces.verify_goal` `_load` `PlanHistory.lookup` `ThreadState` `ThreadState._advance_plan` `ThreadState.observe_steps` `ThreadState.apply` `PlanProposals` `PlanProposals.steps_changed` `PlanProposals._snapshot` `PlanProposals.start` `GoalAttachments._receipt` `GoalAttachments.read` `present_goal` `present_goal.check` `GoalResponse` `_Attachment` `_Attachment.verify` `_Attachment.verify_parents` `_Attachment.read` `goal_revision` `GoalUsage` `GoalUsage.read` `GoalUsage.advances` `SessionManager.attach`
- 处理　W12-042–W12-044、W12-046、W12-096、W19-002–W19-004、W19-007–W19-008、W19-010–W19-016、W19-043–W19-048、W19-050、W19-053–W19-055、W19-077–W19-079、W19-105–W19-107、W19-171–W19-174、W19-219–W19-223、W19-257–W19-263、W19-265–W19-267、W19-275–W19-278、W19-286–W19-290、W19-295、W19-299–W19-303、W19-467–W19-468、W19-472–W19-482、W19-488–W19-490、W19-511–W19-516、W19-577–W19-582、W19-594–W19-599、W19-603–W19-607、W19-609、W19-612–W19-617、W19-624–W19-626、W19-628、W19-679–W19-690、W19-697–W19-698、W19-700
- 上游　W12-045、W12-047、W12-049–W12-050、W12-199、W13-039–W13-042、W13-044–W13-056、W13-061–W13-075、W13-079–W13-090、W13-094–W13-096、W13-102、W13-123–W13-135、W13-155–W13-169、W15-112、W17-125、W19-049、W19-051–W19-052、W19-074–W19-076、W19-080–W19-104、W19-108–W19-165、W19-171–W19-174、W19-176–W19-218、W19-224–W19-229、W19-231、W19-237–W19-244、W19-251–W19-267、W19-269–W19-274、W19-276–W19-283、W19-285、W19-292–W19-293、W19-302–W19-303、W19-349–W19-350、W19-429–W19-430、W19-483–W19-487、W19-517–W19-593、W19-596–W19-599、W19-601–W19-611、W19-613–W19-618、W19-624–W19-626、W19-628–W19-630、W19-638–W19-639、W19-641–W19-648、W19-665–W19-668、W19-691–W19-700、W19-754–W19-755、W19-767–W19-771
- 观测　`workspace` `browser` `accessibility` `receipts` `webkit` `firefox` `extra` `paths` `review`
- Python 处理函数　44 个用例，[首个 Y062](checks.md#y062)。Y062、Y280、Y282–Y284、Y286–Y295、Y306–Y311、Y314、Y416–Y422、Y505–Y506、Y508、Y510、Y512、Y515、Y675–Y678、Y680–Y681、Y683–Y685

<a id="h089"></a>

### H089　`PATCH /api/v2/targets/{target_id}/threads/{thread_id}/goal`

**已接入**　复查接入、模式、方案和目标修订，以 thread/goal/get 核对后调用 thread/goal/set 或 thread/goal/clear。长目标按能力和确认处理附件，使用 fs/getMetadata、fs/createUniqueDirectory、fs/readDirectory、fs/writeFile、fs/readFile。仅 creationMode=start 且本次派发已确认时，未观测自行开工且复查通过可另立内部消息操作号，最多一次 turn/start，分别报告开工和目标回执。浏览器不再发 H096。重新制定只接受 change=edit、布尔 replaceIfIdle=true 及 expectedRevision、expectedUpdatedAt。锁内核实 thread/read、thread/turns/list、thread/queue/list 与活动目标，阻止在途消息、Plan、状态变化或未清队列。只编辑目标，回执不匹配时待核对

- 契约　`docs/api-v2.json:20997`　`goal_api_v2_targets__target_id__threads__thread_id__goal_patch`　生成映射 `src/generated-api-v2.ts:1271-1271` `src/generated-api-v2.ts:14617-14738`
- 浏览器　`src/adapters/apiV2.ts:345-346`
- 调用表达式　`src/adapters/apiV2.ts:346-346`
- 路由函数　`goal` `server/controls.py:712-722`
- [共用写入检查](#dispatch)　`server/controls.py:507-514`　`goal`
- Python 实现　`server/controls.py:222-294` `server/controls.py:712-722` `server/operation_execution.py:390-416` `server/operation_execution.py:417-440` `server/operation_execution.py:456-457` `server/operation_execution.py:587-609` `lifecycle.py:94-123` `workspaces.py:230-285` `workspaces.py:287-387` `workspaces.py:389-459` `server/goal_attachments.py:36-97` `goal_files.py:114-183` `server/goal_start.py:34-74` `server/goal_start.py:76-141` `session_commands.py:87-120` `goal_idle.py:10-83` `goal_usage.py:10-17` `collaboration.py:126-192` `server/operation_execution.py:334-354` `server/operation_journal.py:135-161` `server/goal_start.py:15-20` `server/operation_execution.py:248-254` `server/operation_execution.py:650-683`
- 对应定义　`GoalBody` `GoalBody.explicit_replacement` `GoalBody.validate_change` `install_control_routes.goal` `OperationExecutor._execute` `OperationExecutor._execute.check_dispatch` `OperationExecutor._execute.prepare` `OperationExecutor._execute.before_send` `OperationExecutor._dispatch` `Lifecycle` `Lifecycle.find` `Lifecycle.metadata` `Workspaces` `Workspaces.goal` `Workspaces.verify_goal` `Workspaces.change_goal` `Workspaces.change_goal.check` `Workspaces.change_goal.verify_thread` `Workspaces.change_goal.guard_file` `Workspaces.change_goal.guard` `GoalAttachments` `GoalAttachments._receipt` `GoalAttachments._verify` `GoalAttachments.save` `GoalAttachments.read` `_Attachment` `_Attachment.verify` `_Attachment.verify_parents` `_Attachment.read` `read_goal_file` `write_goal_file` `GoalStart` `GoalStart.arm` `GoalStart.started` `GoalStart.check` `GoalStart.verify` `GoalStart.verify.guard` `GoalStart.finish` `send_message` `completed_tail` `require_empty_queue` `IdleGoalEdit` `IdleGoalEdit.__init__` `IdleGoalEdit._point` `IdleGoalEdit.check` `IdleGoalEdit.verify` `goal_revision` `require_idle` `require_mode` `read_idle_thread` `verify_native_idle` `OperationExecutor._execute.authorize` `OperationJournal.fingerprint` `OperationExecutor.execute` `OperationExecutor._message` `OperationExecutor._message.claim`
- 处理　W19-257–W19-267、W19-276–W19-278、W19-281、W19-283、W19-285–W19-289、W19-292–W19-293、W19-302–W19-303、W19-577–W19-581、W19-697–W19-698
- 上游　W17-015、W19-290、W19-294–W19-301、W19-312、W19-546、W19-582、W19-611–W19-612、W19-669
- 观测　`workspace` `receipts` `webkit` `firefox` `extra`
- Python 处理函数　46 个用例，[首个 Y279](checks.md#y279)。Y279–Y290、Y292–Y293、Y295、Y306–Y309、Y311–Y321、Y323–Y328、Y507–Y508、Y510、Y512、Y515–Y517、Y679–Y681

<a id="h090"></a>

### H090　`POST /api/v2/targets/{target_id}/threads/{thread_id}/history-search`

**已接入**　在单个授权普通或归档会话中按文本或全部关键词查 thread/items/list，每次限 8 秒、两批共至多 20 项，单项仅查前 10 万字符并计部分扫描。续查游标绑定代次、会话和查询，15 分钟有效，最多 100 页，Web 再经 H070 核对代次

- 契约　`docs/api-v2.json:21169`　`history_search_api_v2_targets__target_id__threads__thread_id__history_search_post`　生成映射 `src/generated-api-v2.ts:1284-1284` `src/generated-api-v2.ts:14739-14860`
- 浏览器　`src/adapters/apiV2.ts:324`
- 调用表达式　`src/adapters/apiV2.ts:323-328`
- 路由函数　`history_search` `server/catalog.py:707-714`
- Python 实现　`server/catalog.py:707-714` `sessions.py:255-302` `history_search.py:24-44` `history_search.py:46-127` `sessions.py:333-371` `history_loading.py:23-59`
- 对应定义　`install_catalog_routes.history_search` `SessionManager` `SessionManager.read_scope` `SessionManager.validate_read` `HistorySearch` `HistorySearch.encode` `HistorySearch.decode` `HistorySearch.page` `SessionManager.read_item_page` `HistoryBudget` `HistoryBudget.consume` `item_page`
- 处理　W09-034–W09-037、W09-039–W09-041、W09-140–W09-143、W12-021、W12-023、W12-028、W12-096、W12-275、W22-144
- 上游　W08-077–W08-078、W09-038、W09-042–W09-045、W12-022–W12-027、W12-029–W12-031、W12-033–W12-034、W12-199、W12-266、W12-272–W12-273、W13-007–W13-011、W13-014、W13-017、W13-020、W15-112、W17-125
- 观测　`workspace` `browser` `accessibility` `extra` `paths` `review`
- Python 处理函数　1 个用例，[首个 Y092](checks.md#y092)。Y092

<a id="h091"></a>

### H091　`GET /api/v2/targets/{target_id}/threads/{thread_id}/interactions`

**已接入**　以当前账号 thread/list 核对非归档目标，未接入时按需 thread/read，只为已接入且已核验会话投影实际审批或提问，缺失的审批上下文只用 thread/items/read 补原项目。把设备、代次、轮次、请求与显示内容绑定到回答修订，异步题另签关闭修订，状态存疑时不签发

- 契约　`docs/api-v2.json:21341`　`interactions_api_v2_targets__target_id__threads__thread_id__interactions_get`　生成映射 `src/generated-api-v2.ts:1299-1299` `src/generated-api-v2.ts:14861-14976`
- 浏览器　`src/adapters/apiV2.ts:612`
- 调用表达式　`src/adapters/apiV2.ts:612-612`
- 路由函数　`interactions` `server/controls.py:739-821`
- Python 实现　`server/controls.py:740-821` `lifecycle.py:94-119` `sessions.py:827-927` `server/operation_execution.py:111-155` `server/interaction_claims.py:14-120` `domain.py:347-406` `domain.py:432-574` `domain.py:917-925` `async_questions.py:82-133`
- 对应定义　`install_control_routes.interactions` `Lifecycle.find` `SessionManager` `SessionManager.approval_recovery_candidates` `SessionManager.recover_approval_contexts` `SessionManager.recover_approval_contexts.current` `OperationExecutor.scope` `_answerable` `context_version` `mcp_tool_approval` `Pending.public` `ThreadState.public_pending` `AsyncQuestion` `AsyncQuestion.cards_from_item` `AsyncQuestion.public`
- 处理　W10-234–W10-235、W10-288–W10-289、W18-001–W18-002、W18-071–W18-271、W18-356–W18-383、W18-403–W18-406、W18-420–W18-423、W18-436–W18-439、W18-453–W18-456、W18-470–W18-473、W18-483–W18-484、W18-490、W18-492–W18-494、W18-512、W18-515–W18-516、W18-518–W18-520、W18-540–W18-542、W18-565–W18-567、W18-626–W18-627、W18-631–W18-639、W18-642–W18-654、W18-656、W18-668–W18-681、W18-698–W18-700、W18-702–W18-707、W18-711–W18-713、W18-716–W18-720、W18-732–W18-735、W18-746–W18-750、W18-752–W18-753、W18-755–W18-756、W18-759–W18-766、W18-776–W18-777、W18-779–W18-791、W18-878–W18-881、W18-886–W18-893、W18-902–W18-913、W18-918–W18-925、W18-934–W18-941
- 上游　W07-406–W07-425、W12-111–W12-112、W12-199、W15-112、W17-125、W17-186、W18-003–W18-067、W18-071–W18-275、W18-280–W18-283、W18-298、W18-300–W18-308、W18-331、W18-340–W18-350、W18-356–W18-439、W18-444–W18-456、W18-461–W18-473、W18-478–W18-489、W18-491–W18-508、W18-513–W18-520、W18-526–W18-538、W18-546–W18-554、W18-619–W18-630、W18-632–W18-635、W18-640–W18-641、W18-682–W18-686、W18-690–W18-697、W18-708–W18-710、W18-714、W18-736–W18-741、W18-751、W18-753–W18-770、W18-787–W18-791、W18-837–W18-840、W18-845–W18-954
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `latency` `extra` `paths` `review`
- Python 处理函数　41 个用例，[首个 Y046](checks.md#y046)。Y046–Y047、Y067、Y072、Y096、Y127、Y197–Y221、Y235、Y238–Y239、Y241、Y244–Y247、Y550、Y574

<a id="h092"></a>

### H092　`POST /api/v2/targets/{target_id}/threads/{thread_id}/interactions/{request_key}/responses`

**已接入**　审批、回答或关闭三选一，发送前复查请求键、修订和子代理归属。审批、MCP 与阻塞问题按原请求 rpc.respond 后等确认，文件与网络授权限本轮。异步答案走 turn/start 或 turn/steer，逐题关闭只记 RC 的 thread_dismissals 标记，无稳定账号时限本代内存。已提交或过期不重发，仅 SQLITE_BUSY 且尚未认领时先后延迟 25、50 毫秒复核原题与权限。认领后失败不重放

- 契约　`docs/api-v2.json:21494`　`answer_api_v2_targets__target_id__threads__thread_id__interactions__request_key__responses_post`　生成映射 `src/generated-api-v2.ts:1318-1318` `src/generated-api-v2.ts:14977-15099`
- 浏览器　`src/adapters/apiV2.ts:643`
- 调用表达式　`src/adapters/apiV2.ts:642-647`
- 路由函数　`answer` `server/controls.py:823-834`
- [共用写入检查](#dispatch)　`server/controls.py:507-514`　`interaction`
- Python 实现　`server/controls.py:154-172` `server/controls.py:823-834` `server/operation_execution.py:377-388` `server/operation_execution.py:441-446` `server/operation_execution.py:478-512` `server/operation_execution.py:630-646` `server/interaction_claims.py:123-144` `server/thread_store.py:120-165` `server/question_dismissals.py:102-166` `domain.py:576-623` `session_commands.py:157-261` `session_commands.py:264-337` `child_approvals.py:190-220` `async_questions.py:135-159` `server/operation_recovery.py:75-108` `server/personal.py:14-19`
- 对应定义　`InteractionBody` `install_control_routes.answer` `OperationExecutor._execute.verify` `OperationExecutor._execute.before_send` `OperationExecutor._execute` `OperationExecutor._dispatch` `verify_interaction` `ThreadStore` `ThreadStore.scope` `ThreadStore.observed_scope` `ThreadStore._memory` `ThreadStore.restore_dismissals` `ThreadStore.dismiss` `dismiss` `Pending.response` `_answer_async_question` `_answer_async_question.check` `_answer_async_question.claim` `answer` `answer.claim` `ChildApprovals.verify_dispatch` `AsyncQuestion.reply_text` `OperationRecovery` `OperationRecovery.dispatched` `OperationRecovery.resolved` `OperationRecovery.disconnected` `personal_busy`
- 处理　W18-071–W18-271、W18-356–W18-383、W18-403–W18-406、W18-420–W18-423、W18-436–W18-439、W18-453–W18-456、W18-470–W18-473、W18-483–W18-484、W18-491–W18-494、W18-515–W18-516、W18-626–W18-630、W18-632–W18-634、W18-715–W18-719、W18-753、W18-755–W18-756、W18-764–W18-770、W18-878–W18-881、W18-886–W18-893、W18-902–W18-913、W18-918–W18-925、W18-934–W18-941
- 上游　W18-298、W18-490、W18-535–W18-538、W18-631、W18-771–W18-776、W18-829–W18-830
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `receipts` `webkit` `firefox` `latency` `extra`
- Python 处理函数　34 个用例，[首个 Y067](checks.md#y067)。Y067、Y072、Y096、Y197–Y203、Y205–Y210、Y212–Y221、Y235、Y238–Y239、Y241、Y244–Y247

<a id="h093"></a>

### H093　`POST /api/v2/targets/{target_id}/threads/{thread_id}/interrupt`

**已接入**　按当前账号核验非归档会话，用 thread/read 确认任务仍在运行。在会话锁内和发送前复核授权、代次、接入和原轮次，状态变化或交互待核验时拒绝，否则调用 turn/interrupt

- 契约　`docs/api-v2.json:21676`　`interrupt_api_v2_targets__target_id__threads__thread_id__interrupt_post`　生成映射 `src/generated-api-v2.ts:1335-1335` `src/generated-api-v2.ts:15100-15221`
- 浏览器　`src/adapters/apiV2.ts:713-723`
- 调用表达式　`src/adapters/apiV2.ts:722-722`
- 路由函数　`interrupt` `server/controls.py:635-638`
- [共用写入检查](#dispatch)　`server/controls.py:507-514`　`interrupt`
- Python 实现　`server/controls.py:150-151` `server/controls.py:635-638` `server/operation_execution.py:587-588` `server/operation_execution.py:622-629` `lifecycle.py:94-119` `session_commands.py:123-154`
- 对应定义　`InterruptBody` `install_control_routes.interrupt` `OperationExecutor._dispatch` `Lifecycle.find` `interrupt` `interrupt.check` `interrupt.claim`
- 处理　W17-206–W17-208、W17-210–W17-212
- 上游　W16-234
- 观测　`browser` `extra` `paths`
- Python 处理函数　2 个用例，[首个 Y055](checks.md#y055)。Y055、Y260

<a id="h094"></a>

### H094　`GET /api/v2/targets/{target_id}/threads/{thread_id}/items/{item_id}`

**已接入**　按授权会话、轮次和项目 ID 用 thread/items/read 取正文或输出，每段最多 30000 字符。图片预览仅允许用户消息且偏移为零，实时记录尚未落盘时有限重查，无法解析的图片保留空位。Web 经 H070 复核代次。图片仅交给声明的 PNG、JPEG 或 WebP 解码器，并核验实际格式及尺寸

- 契约　`docs/api-v2.json:21848`　`item_api_v2_targets__target_id__threads__thread_id__items__item_id__get`　生成映射 `src/generated-api-v2.ts:1350-1350` `src/generated-api-v2.ts:15222-15345`
- 浏览器　`src/adapters/apiV2.ts:593-606`
- 调用表达式　`src/adapters/apiV2.ts:601-604`
- 路由函数　`item` `server/catalog.py:681-705`
- Python 实现　`server/catalog.py:681-705` `sessions.py:255-302` `session_history.py:341-392` `attachments.py:18-76` `domain.py:29` `domain.py:76-99` `domain.py:178-213`
- 对应定义　`install_catalog_routes.item` `SessionManager` `SessionManager.read_scope` `SessionManager.validate_read` `SessionHistory` `SessionHistory._stored_item` `SessionHistory.item_content` `image_inputs` `history_images` `item_field` `display_item`
- 处理　W12-029–W12-031、W12-096、W12-272–W12-273、W13-023–W13-026、W13-030–W13-033、W13-035、W14-062–W14-063、W14-065、W14-068、W14-070–W14-071、W14-073、W14-075–W14-077、W14-107–W14-112、W14-166、W14-168、W16-098–W16-104、W16-110–W16-111、W17-111–W17-112
- 上游　W12-002–W12-004、W12-006–W12-012、W12-032–W12-034、W12-174、W12-199、W12-262–W12-263、W12-266–W12-271、W12-274、W13-001–W13-002、W13-004–W13-005、W13-028、W13-032–W13-038、W13-044–W13-056、W13-061–W13-078、W13-094–W13-096、W13-102、W13-107–W13-108、W13-123–W13-135、W13-149–W13-154、W13-185–W13-186、W13-188、W13-192–W13-195、W14-064、W14-066–W14-067、W14-072–W14-078、W14-094–W14-098、W14-113–W14-114、W14-116–W14-117、W14-119–W14-120、W14-122–W14-123、W14-129–W14-130、W14-132–W14-133、W14-169–W14-173、W15-112、W16-096、W16-107、W16-119–W16-122、W17-125
- 观测　`workspace` `browser` `operations` `accessibility` `timeline` `extra` `paths` `review`
- Python 处理函数　4 个用例，[首个 Y056](checks.md#y056)。Y056、Y092、Y727–Y728

<a id="h095"></a>

### H095　`GET /api/v2/targets/{target_id}/threads/{thread_id}/message-time`

**已接入**　当前授权普通或归档会话，优先实时摘要，缺失时倒序查至多三批 thread/items/list 获取最近输入及消息时间。无结果可以为空，不以普通更新时间替代，不接入历史

- 契约　`docs/api-v2.json:22066`　`message_time_api_v2_targets__target_id__threads__thread_id__message_time_get`　生成映射 `src/generated-api-v2.ts:1367-1367` `src/generated-api-v2.ts:15346-15463`
- 浏览器　`src/adapters/apiV2.ts:546-550`
- 调用表达式　`src/adapters/apiV2.ts:547-550`
- 路由函数　`message_time` `server/catalog.py:603-612`
- Python 实现　`server/catalog.py:603-612` `sessions.py:255-302` `session_history.py:61-100` `sessions.py:333-371` `history_loading.py:23-59`
- 对应定义　`install_catalog_routes.message_time` `SessionManager` `SessionManager.read_scope` `SessionManager.validate_read` `SessionHistory.last_message_time` `SessionManager.read_item_page` `HistoryBudget` `HistoryBudget.consume` `item_page`
- 处理　W08-101–W08-109
- 上游　W08-095–W08-100、W08-110、W09-046–W09-049、W09-054、W09-060、W22-137
- 观测　`workspace` `browser` `auth` `timeline` `extra` `paths` `review`
- Python 处理函数　2 个用例，[首个 Y093](checks.md#y093)。Y093、Y544

<a id="h096"></a>

### H096　`POST /api/v2/targets/{target_id}/threads/{thread_id}/messages`

**已接入**　核验消息、输入版本及当前账号的非归档 thread/list，本代新建项可用 thread/read 补验。图片按提供方用缓存或原生 model/list 核实输入能力，派发前再查模型和轮次。followCurrent 开启时同一工作区、用户、目标、代次与会话至多 4 条在途，等锁限 10 秒，只跟随可核实的前序发送。systemError 有前轮时先用 thread/turns/list 核对边界。按 thread/read 和预期轮次，运行中用 turn/steer，允许新轮次时用 turn/start。状态冲突或有未核对操作时拒绝。图片仅交给声明的 PNG、JPEG 或 WebP 解码器，并核验实际格式及尺寸

- 契约　`docs/api-v2.json:22229`　`message_api_v2_targets__target_id__threads__thread_id__messages_post`　生成映射 `src/generated-api-v2.ts:1386-1386` `src/generated-api-v2.ts:15464-15585`
- 浏览器　`src/adapters/apiV2.ts:713-723`
- 调用表达式　`src/adapters/apiV2.ts:722-722`
- 路由函数　`message` `server/controls.py:618-633`
- [共用写入检查](#dispatch)　`server/controls.py:507-514`　`message`
- Python 实现　`server/web.py:150-169` `server/controls.py:79-147` `server/controls.py:618-633` `attachments.py:13-57` `server/operation_execution.py:248-316` `server/operation_execution.py:425-431` `server/operation_execution.py:587-590` `lifecycle.py:94-123` `server/operation_execution.py:650-683` `usage.py:44-89` `session_commands.py:40-120`
- 对应定义　`create_app.protect` `TextAttachmentBody` `TextAttachmentBody.validate_name` `TextAttachmentBody.validate_content` `MessageBody` `MessageBody.require_message` `MessageBody.validate_file_size` `MessageBody.file_size` `install_control_routes.message` `image_inputs` `OperationExecutor` `OperationExecutor.execute` `OperationExecutor._queued_state` `OperationExecutor._execute.before_send` `OperationExecutor._dispatch` `Lifecycle` `Lifecycle.find` `Lifecycle.metadata` `OperationExecutor._message` `OperationExecutor._message.claim` `Usage` `Usage.models` `Usage.provider_models` `Usage.provider_models.fetch` `send_message` `send_message.claim`
- 处理　W15-149–W15-152、W15-154、W15-207、W15-216、W15-218、W16-091–W16-092、W17-021–W17-032、W17-040–W17-045、W17-055、W17-060–W17-062、W17-074–W17-078、W17-157–W17-159、W17-165、W17-218–W17-220、W19-026、W19-345、W19-349–W19-351、W19-356–W19-357
- 上游　W12-239–W12-241、W12-243、W15-056、W16-110–W16-111、W16-230–W16-231、W17-050、W17-079、W17-088、W17-090–W17-108、W17-110、W17-118–W17-119、W17-130–W17-132、W17-134、W17-138–W17-149、W17-215–W17-217、W19-764、W19-766
- 观测　`workspace` `browser` `operations` `auth` `receipts` `webkit-landscape` `firefox-landscape` `timeline` `extra` `review`
- Python 处理函数　27 个用例，[首个 Y047](checks.md#y047)。Y047、Y049–Y050、Y055、Y057–Y059、Y061–Y063、Y075、Y204、Y222–Y223、Y228、Y232、Y258–Y268

<a id="h097"></a>

### H097　`GET /api/v2/targets/{target_id}/threads/{thread_id}/models`

**已接入**　从授权会话元数据取提供方查询 model/list，每页 100 项，过滤隐藏项并返回推理、服务层级和输入能力，分提供方缓存 120 秒。重复游标或已达 500 个可见项仍需续页时报错，Web 经 H070 复核代次

- 契约　`docs/api-v2.json:22401`　`models_api_v2_targets__target_id__threads__thread_id__models_get`　生成映射 `src/generated-api-v2.ts:1401-1401` `src/generated-api-v2.ts:15586-15703`
- 浏览器　`src/adapters/apiV2.ts:726` `src/ModelPermissionsDialog.vue:77`
- 调用表达式　`src/ModelPermissionsDialog.vue:77-77` `src/adapters/apiV2.ts:726-726`
- 路由函数　`models` `server/catalog.py:817-823`
- Python 实现　`server/catalog.py:817-823` `sessions.py:255-302` `usage.py:51-89`
- 对应定义　`install_catalog_routes.models` `SessionManager` `SessionManager.read_scope` `SessionManager.validate_read` `Usage.provider_models` `Usage.provider_models.fetch`
- 处理　W20-030–W20-041、W20-130–W20-131、W20-133–W20-136、W20-140
- 上游　W12-199、W15-112、W17-125、W20-137、W20-142–W20-174、W20-189–W20-192、W20-197–W20-199、W20-204、W20-209、W20-227–W20-229、W20-231、W20-234–W20-235、W20-243–W20-247、W22-137
- 观测　`workspace` `browser` `accessibility` `extra` `paths` `review`
- Python 处理函数　1 个用例，[首个 Y094](checks.md#y094)。Y094

<a id="h098"></a>

### H098　`GET /api/v2/targets/{target_id}/threads/{thread_id}/permission-profiles`

**已接入**　仅已接入会话，用 thread/read 核对工作目录，按该目录分页 permissionProfile/list，保留当前及允许状态。方法不支持、游标重复或超过五页时拒绝，Web 经 H070 复核代次

- 契约　`docs/api-v2.json:22564`　`profiles_api_v2_targets__target_id__threads__thread_id__permission_profiles_get`　生成映射 `src/generated-api-v2.ts:1418-1418` `src/generated-api-v2.ts:15704-15819`
- 浏览器　`src/adapters/apiV2.ts:732` `src/ModelPermissionsDialog.vue:80`
- 调用表达式　`src/ModelPermissionsDialog.vue:80-80` `src/adapters/apiV2.ts:731-734`
- 路由函数　`profiles` `server/catalog.py:825-836`
- Python 实现　`server/catalog.py:825-836` `sessions.py:255-302` `usage.py:241-280`
- 对应定义　`install_catalog_routes.profiles` `SessionManager` `SessionManager.read_scope` `SessionManager.validate_read` `Usage.permission_profiles`
- 处理　W20-030–W20-041、W20-130、W20-132–W20-136、W20-141
- 上游　W12-199、W15-112、W17-125、W20-137、W20-175–W20-184、W20-193–W20-198、W20-200、W20-204、W20-209、W20-230、W20-232–W20-233
- 观测　`workspace` `browser` `accessibility` `extra` `paths` `review`
- Python 处理函数　2 个用例，[首个 Y055](checks.md#y055)。Y055、Y062

<a id="h099"></a>

### H099　`GET /api/v2/targets/{target_id}/threads/{thread_id}/plan-release`

**已接入**　按所有者、账号和代次核验原会话，组合 thread/list、thread/read、thread/goal/get、thread/queue/list、config/read 与未核对操作，区分忙、待交互、目标阻塞、未保存、等待卸载或不可用，仅就绪签发修订

- 契约　`docs/api-v2.json:22717`　`plan_release_api_v2_targets__target_id__threads__thread_id__plan_release_get`　生成映射 `src/generated-api-v2.ts:1435-1435` `src/generated-api-v2.ts:15820-15937`
- 浏览器　`src/adapters/planRelease.ts:10`
- 调用表达式　`src/adapters/planRelease.ts:10-16`
- 路由函数　`plan_release` `server/controls.py:556-563`
- Python 实现　`server/controls.py:516-539` `server/controls.py:556-563` `server/operation_execution.py:218-246` `server/operation_journal.py:362-384` `server/plan_release.py:29-82` `server/plan_release.py:84-154` `plan_tool.py:116-129` `goal_usage.py:10-17`
- 对应定义　`install_control_routes.read_plan` `install_control_routes.plan_release` `OperationExecutor.plan_release` `OperationJournal.pending_plan_tool` `PlanRelease` `PlanRelease._point` `PlanRelease._blocked` `PlanRelease.ensure_current` `PlanRelease.inspect` `PlanRelease._inspect` `read_plan_tool` `goal_revision`
- 处理　W19-435–W19-444、W19-457
- 上游　W19-446–W19-454、W19-456、W19-458、W19-676
- 观测　`workspace` `extra` `paths`
- Python 处理函数　17 个用例，[首个 Y442](checks.md#y442)。Y442–Y443、Y445–Y459

<a id="h100"></a>

### H100　`POST /api/v2/targets/{target_id}/threads/{thread_id}/plan-release`

**已接入**　明确确认后重做 H099 检查并复核修订，用 thread/unsubscribe 只释放 RC 订阅。原生明确不支持则撤回等待标记，卸载后须手动恢复。约 120 秒仍加载或提前发生活动、子代理待审批时扫描恢复监控

- 契约　`docs/api-v2.json:22879`　`release_subscription_api_v2_targets__target_id__threads__thread_id__plan_release_post`　生成映射 `src/generated-api-v2.ts:1438-1438` `src/generated-api-v2.ts:15938-16059`
- 浏览器　`src/adapters/planRelease.ts:32`
- 调用表达式　`src/adapters/planRelease.ts:32-32`
- 路由函数　`release_subscription` `server/controls.py:565-571`
- [共用写入检查](#dispatch)　`server/controls.py:507-514`　`plan_release`
- Python 实现　`server/controls.py:56-73` `server/controls.py:565-571` `server/operation_journal.py:255-284` `server/operation_execution.py:531-541` `server/plan_release.py:73-82` `server/plan_release.py:156-179` `sessions.py:56` `sessions.py:122-159` `session_scan.py:267-342` `server/plan_release.py:84-154` `goal_usage.py:10-17`
- 对应定义　`ConfirmedPlanOperation` `ConfirmedPlanOperation.explicit_confirmation` `PlanToolBody` `PlanReleaseBody` `install_control_routes.release_subscription` `OperationJournal.begin` `OperationExecutor._dispatch` `PlanRelease.inspect` `PlanRelease.release` `PlanRelease.release.claim` `SessionManager` `SessionManager.begin_plan_release` `SessionManager.cancel_plan_release` `SessionManager.plan_release_pending` `merge_snapshot` `PlanRelease._inspect` `goal_revision`
- 处理　W19-452–W19-454、W19-456
- 上游　W19-455、W19-458
- 观测　`workspace` `extra`
- Python 处理函数　17 个用例，[首个 Y442](checks.md#y442)。Y442–Y456、Y458–Y459

<a id="h101"></a>

### H101　`POST /api/v2/targets/{target_id}/threads/{thread_id}/project-files`

**已接入**　按登录设备、目标所有权及代次，核实非归档活跃会话 cwd、文件名与大小。每目标同时一份，全局四份，经当前 SSH 的 SFTP 在工程目录独占写入临时文件，复核后改名不覆盖。核验 201 回执文件名和大小，失败时尽力清理临时文件

- 契约　`docs/api-v2.json:23051`　`upload_project_file_api_v2_targets__target_id__threads__thread_id__project_files_post`　生成映射 `src/generated-api-v2.ts:1455-1455` `src/generated-api-v2.ts:16060-16184`
- 浏览器　`src/adapters/apiV2.ts:680` `src/api.ts:324-356`
- 调用表达式　`src/adapters/apiV2.ts:679-684` `src/api.ts:336-336`
- 路由函数　`upload_project_file` `server/project_files.py:151-231`
- Python 实现　`server/web.py:150-169` `server/project_files.py:37-84` `server/project_files.py:87-145` `server/project_files.py:162-231` `server/ssh_connector.py:425-429` `server/sftp_paths.py:14-27` `lifecycle.py:94-119`
- 对应定义　`create_app.protect` `filename` `project_directory` `check_directory` `ensure_new_file` `transfer` `install_project_file_routes.upload_project_file` `install_project_file_routes.upload_project_file.authorize` `install_project_file_routes.upload_project_file.verify_directory` `SSHAppServerTransport.open_project_sftp` `normalize_sftp_path` `same_directory` `Lifecycle.find`
- 处理　W16-162–W16-163、W16-178、W16-184、W16-186–W16-190、W16-192、W16-201–W16-215、W16-238
- 上游　W16-038、W16-182–W16-183、W16-185、W16-191、W16-193–W16-194、W16-196–W16-197、W16-216、W16-227–W16-236、W17-218–W17-220
- 观测　`browser` `operations` `extra`
- Python 处理函数　1 个用例，[首个 Y739](checks.md#y739)。Y739

<a id="h102"></a>

### H102　`GET /api/v2/targets/{target_id}/threads/{thread_id}/reading`

**已接入**　仅在账号范围、代次和会话授权匹配时读取个人 reading 表的阅读标记和修订，未核验会话用 thread/list 复查，普通与归档分开。关闭同步或会话删除时拒绝，首次无标记为修订零

- 契约　`docs/api-v2.json:23259`　`get_reading_api_v2_targets__target_id__threads__thread_id__reading_get`　生成映射 `src/generated-api-v2.ts:1470-1470` `src/generated-api-v2.ts:16185-16304`
- 浏览器　`src/workspace/readingPositions.ts:100`
- 调用表达式　`src/workspace/readingPositions.ts:100-100`
- 路由函数　`get_reading` `server/preferences.py:460-464`
- Python 实现　`server/preferences.py:55-75` `server/preferences.py:85-104` `server/preferences.py:286-324` `server/preferences.py:403-440` `server/preferences.py:460-464`
- 对应定义　`ReadingMark` `ReadingView` `ReadingChanged` `ReadingDisabled` `PreferenceService` `PreferenceService.scope` `PreferenceService.scope_key` `PreferenceService.check` `PreferenceService.reading` `install_preference_routes.run` `install_preference_routes.get_reading`
- 处理　W03-087、W07-034、W07-037–W07-038、W07-067、W07-074–W07-077、W07-097、W08-071–W08-074、W10-030、W10-039、W10-042、W10-045、W12-209–W12-219、W12-226–W12-235
- 上游　W12-082、W12-207–W12-208、W12-220–W12-221、W12-225、W12-251、W22-142
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `timeline` `extra` `paths` `review`
- Python 处理函数　6 个用例，[首个 Y048](checks.md#y048)。Y048、Y409、Y413、Y521–Y522、Y525

<a id="h103"></a>

### H103　`PATCH /api/v2/targets/{target_id}/threads/{thread_id}/reading`

**已接入**　按 H102 相同权限校验，按版本写入或清除个人 reading 中的阅读进度，普通与归档分离，空标记重复清除不增修订。冲突返回 READING_POSITION_CHANGED，只有更新的滚动操作才可重取版本后继续

- 契约　`docs/api-v2.json:23440`　`save_reading_api_v2_targets__target_id__threads__thread_id__reading_patch`　生成映射 `src/generated-api-v2.ts:1477-1477` `src/generated-api-v2.ts:16305-16430`
- 浏览器　`src/workspace/readingPositions.ts:122` `src/workspace/readingPositions.ts:128-137`
- 调用表达式　`src/workspace/readingPositions.ts:122-126`
- 路由函数　`save_reading` `server/preferences.py:466-476`
- Python 实现　`server/preferences.py:55-75` `server/preferences.py:286-333` `server/preferences.py:403-440` `server/preferences.py:466-476`
- 对应定义　`ReadingMark` `ReadingView` `ReadingChanged` `ReadingDisabled` `PreferenceService.reading` `install_preference_routes.run` `install_preference_routes.save_reading`
- 处理　W03-087、W07-034、W07-037–W07-038、W07-067、W07-097、W12-209–W12-217、W12-226、W12-228–W12-235、W22-142
- 上游　W12-225
- 观测　`workspace` `webkit` `history` `timeline` `extra` `paths`
- Python 处理函数　3 个用例，[首个 Y048](checks.md#y048)。Y048、Y413、Y706

<a id="h104"></a>

### H104　`POST /api/v2/targets/{target_id}/threads/{thread_id}/rename`

**已接入**　按当前账号和归档参数核实会话，名称去首尾空白后限 1 至 120 字符，经 thread/name/set 修改。创建后命名单独核对，连接变化记结果未知，收到更新事件后不以旧结果覆盖

- 契约　`docs/api-v2.json:23642`　`rename_api_v2_targets__target_id__threads__thread_id__rename_post`　生成映射 `src/generated-api-v2.ts:1490-1490` `src/generated-api-v2.ts:16431-16552`
- 浏览器　`src/adapters/apiV2.ts:495-505` `src/adapters/apiV2.ts:512-521` `src/workspace/sessionManagementStore.ts:191` `src/workspace/sessionManagementStore.ts:275`
- 调用表达式　`src/adapters/apiV2.ts:513-519`
- 路由函数　`rename` `server/controls.py:645-648`
- [共用写入检查](#dispatch)　`server/controls.py:507-514`　`rename`
- Python 实现　`server/controls.py:182-184` `server/controls.py:645-648` `server/operation_execution.py:574-583` `lifecycle.py:94-123` `lifecycle.py:462-467` `lifecycle.py:495-552`
- 对应定义　`RenameBody` `install_control_routes.rename` `OperationExecutor._dispatch` `Lifecycle` `Lifecycle.find` `Lifecycle.metadata` `Lifecycle.change` `Lifecycle.change.claim`
- 处理　W10-032–W10-034、W10-082–W10-083、W10-102、W10-217、W21-157
- 观测　`workspace` `browser` `extra`
- Python 处理函数　5 个用例，[首个 Y080](checks.md#y080)。Y080、Y083、Y182、Y186、Y240

<a id="h105"></a>

### H105　`POST /api/v2/targets/{target_id}/threads/{thread_id}/resume`

**已接入**　手动恢复按允许列表和当前账号非归档 thread/list 核实，卸载中或待核验时拒绝。已接入复用，否则经 thread/resume 保留原 threadId 并装载近期记录，不开新轮次或覆盖执行策略，失败清理本次未接入的新状态。重新接入清空旧目标计数，按到达顺序回放接入期间的 thread/goal/updated 与 thread/goal/cleared

- 契约　`docs/api-v2.json:23814`　`resume_api_v2_targets__target_id__threads__thread_id__resume_post`　生成映射 `src/generated-api-v2.ts:1507-1507` `src/generated-api-v2.ts:16553-16674`
- 浏览器　`src/adapters/apiV2.ts:495-505` `src/adapters/apiV2.ts:512-521` `src/workspace/sessionManagementStore.ts:351`
- 调用表达式　`src/adapters/apiV2.ts:513-519`
- 路由函数　`resume` `server/controls.py:613-616`
- [共用写入检查](#dispatch)　`server/controls.py:507-514`　`resume`
- Python 实现　`server/controls.py:613-616` `server/operation_execution.py:559-561` `session_history.py:394-412` `session_scan.py:453-509` `sessions.py:486-551` `sessions.py:561-638` `sessions.py:640-651` `domain.py:1323-1331` `goal_usage.py:19-38`
- 对应定义　`install_control_routes.resume` `OperationExecutor._dispatch` `SessionHistory.saved_params` `resume_saved` `resume_saved.guard` `SessionManager.attach` `SessionManager.attach.current` `SessionManager.attach.authorize` `SessionManager.attach.check_history` `ThreadState.apply` `GoalUsage` `GoalUsage.read`
- 处理　W10-043–W10-045、W10-049、W10-193、W10-245、W19-465
- 上游　W10-045
- 观测　`workspace` `browser` `extra` `paths`
- Python 处理函数　161 个用例，[首个 Y049](checks.md#y049)。Y049–Y050、Y055、Y057–Y059、Y061–Y063、Y067、Y070–Y075、Y197–Y224、Y227–Y230、Y232–Y233、Y235–Y239、Y241、Y243–Y250、Y252、Y258–Y268、Y279–Y295、Y306–Y328、Y416–Y422、Y448、Y452、Y505–Y517、Y532–Y540、Y674–Y685、Y707、Y719

<a id="h106"></a>

### H106　`GET /api/v2/targets/{target_id}/threads/{thread_id}/settings`

**无页面调用**　单独读取授权普通或归档会话设置的接口，工作台通过 H086 控制摘要及模型、额度等投影取值

- 契约　`docs/api-v2.json:23986`　`read_settings_api_v2_targets__target_id__threads__thread_id__settings_get`　生成映射 `src/generated-api-v2.ts:1522-1522` `src/generated-api-v2.ts:16675-16792`
- 浏览器　—
- 路由函数　`read_settings` `server/catalog.py:716-737`
- Python 实现　`server/catalog.py:716-737`
- 对应定义　`install_catalog_routes.read_settings`
- 观测　本轮没有观察到浏览器请求
- Python 处理函数　1 个用例，[首个 Y092](checks.md#y092)。Y092

<a id="h107"></a>

### H107　`PATCH /api/v2/targets/{target_id}/threads/{thread_id}/settings`

**已接入**　按授权会话和当前代次调用 thread/settings/update。模型、推理及 Fast 服务档位对照可用目录，命名权限单独核验允许项和就绪状态，协作模式另查空闲、目标、模式及方案修订并等待通知，未确认时结果待核对

- 契约　`docs/api-v2.json:24147`　`settings_api_v2_targets__target_id__threads__thread_id__settings_patch`　生成映射 `src/generated-api-v2.ts:1529-1529` `src/generated-api-v2.ts:16793-16914`
- 浏览器　`src/adapters/apiV2.ts:713-723`
- 调用表达式　`src/adapters/apiV2.ts:722-722`
- 路由函数　`settings` `server/controls.py:724-737`
- [共用写入检查](#dispatch)　`server/controls.py:507-514`　`settings` `permissions`
- Python 实现　`server/controls.py:297-330` `server/controls.py:724-737` `server/operation_execution.py:587-588` `server/operation_execution.py:610-621` `usage.py:123-239` `collaboration.py:126-192` `usage.py:282-328` `usage.py:330-382`
- 对应定义　`SettingsBody` `SettingsBody.validate_mode` `SettingsBody.intent` `install_control_routes.settings` `OperationExecutor._dispatch` `Usage.switch_mode` `Usage.switch_mode.connected` `Usage.switch_mode.check` `Usage.switch_mode.claim` `require_idle` `require_mode` `read_idle_thread` `verify_native_idle` `Usage.change_profile` `Usage.change_profile.check` `Usage.change_profile.claim` `Usage.change` `Usage.change.claim`
- 处理　W10-035–W10-036、W19-276–W19-278、W19-280、W19-318–W19-325、W19-333–W19-334、W19-522–W19-531、W19-677–W19-678、W20-189–W20-196、W20-199–W20-200、W20-204–W20-209、W20-231、W20-235、W20-245、W20-247、W21-162
- 上游　W17-015、W19-282–W19-283、W19-302–W19-303、W19-327、W19-335–W19-336
- 观测　`workspace` `browser` `receipts` `webkit` `firefox` `extra`
- Python 处理函数　12 个用例，[首个 Y062](checks.md#y062)。Y062、Y081、Y140、Y230、Y292、Y508–Y510、Y513–Y514、Y516–Y517

<a id="h108"></a>

### H108　`GET /api/v2/targets/{target_id}/threads/{thread_id}/transcript`

**已接入**　授权普通或归档会话的游标按用户、工作区、目标、代次和会话隔离。首查最新轮，续页按进度读原轮或至多两轮旧记录，thread/turns/list 与 thread/items/list 受预算限制。计划按回复展示，合并失败提示及原时间，延期取图和大输出，游标停滞拒绝，独立于实时订阅

- 契约　`docs/api-v2.json:24319`　`transcript_api_v2_targets__target_id__threads__thread_id__transcript_get`　生成映射 `src/generated-api-v2.ts:1540-1540` `src/generated-api-v2.ts:16915-17033`
- 浏览器　`src/adapters/apiV2.ts:560-563`
- 调用表达式　`src/adapters/apiV2.ts:562-562` `src/adapters/apiV2.ts:563-563`
- 路由函数　`transcript` `server/catalog.py:614-644`
- Python 实现　`server/catalog.py:614-644` `sessions.py:255-302` `session_history.py:103-154` `session_history.py:171-265` `session_history.py:266-330` `history_loading.py:14-59` `domain.py:21-26` `domain.py:106-108` `domain.py:149-167` `domain.py:178-221` `domain.py:255-281`
- 对应定义　`install_catalog_routes.transcript` `SessionManager` `SessionManager.read_scope` `SessionManager.validate_read` `SessionHistory` `SessionHistory._position` `SessionHistory._next_turn` `SessionHistory.transcript` `SessionHistory.read_transcript` `HistoryBudget` `HistoryBudget.consume` `item_page` `transcript_item` `item_timing` `message_time` `display_item` `failure_message`
- 处理　W07-074–W07-077、W08-029、W08-071–W08-074、W10-030、W10-039、W10-042、W10-045、W12-065、W12-067–W12-082、W12-085–W12-087、W12-089–W12-095、W12-097–W12-098、W12-106–W12-109、W12-147–W12-148、W12-183–W12-184、W12-196、W12-219–W12-221、W12-239–W12-240、W12-243、W12-245、W12-249、W12-251、W12-277、W15-081–W15-082、W15-084、W15-087、W15-112、W17-079、W17-090–W17-108、W17-110、W17-125、W22-084–W22-087、W22-116、W22-123、W22-150、W22-163、W24-460、W24-765–W24-766
- 上游　W06-057、W06-059、W06-143、W06-147、W06-149、W07-054、W07-083、W09-105、W10-167–W10-169、W12-002、W12-004、W12-006–W12-012、W12-033–W12-034、W12-053–W12-059、W12-066、W12-071–W12-081、W12-086、W12-088、W12-090–W12-092、W12-099–W12-105、W12-107–W12-108、W12-110、W12-131–W12-146、W12-149–W12-150、W12-152、W12-161、W12-163、W12-165、W12-171、W12-175、W12-177–W12-179、W12-183–W12-184、W12-197、W12-199、W12-238、W12-241、W12-244、W12-248–W12-250、W12-262–W12-263、W12-266–W12-271、W12-276、W13-001–W13-005、W13-007–W13-013、W13-015–W13-016、W13-018–W13-019、W13-021、W13-023–W13-027、W13-029–W13-031、W13-038、W13-043–W13-056、W13-061–W13-078、W13-094–W13-096、W13-102、W13-107–W13-108、W13-123–W13-135、W13-149–W13-154、W13-185–W13-186、W13-188–W13-189、W13-192–W13-195、W14-001–W14-006、W14-018、W14-020–W14-024、W14-029–W14-030、W14-034–W14-036、W14-042–W14-044、W14-054、W14-148、W14-150–W14-151、W14-153–W14-159、W15-057–W15-061、W15-073–W15-074、W15-077–W15-078、W15-081–W15-094、W15-195、W16-094、W16-097–W16-106、W16-108–W16-111、W17-089、W17-109、W17-111–W17-116、W17-127、W18-539、W22-073–W22-083
- 观测　`workspace` `browser` `operations` `accessibility` `auth` `login` `receipts` `webkit` `webkit-landscape` `firefox` `firefox-landscape` `history` `timeline` `extra` `paths` `review`
- Python 处理函数　13 个用例，[首个 Y046](checks.md#y046)。Y046–Y047、Y051–Y052、Y056、Y059、Y086、Y090–Y091、Y542、Y548–Y549、Y552

<a id="h109"></a>

### H109　`GET /api/v2/targets/{target_id}/threads/{thread_id}/turns/{turn_id}/activity`

**已接入**　按授权会话、归档范围和轮次懒加载 thread/items/list，仅取命令、文件变更及 MCP 调用，携带输出并合并实时缓存。每页默认 30 项，上限 50，游标或轮次不符拒绝，Web 经 H070 复核代次

- 契约　`docs/api-v2.json:24499`　`activity_api_v2_targets__target_id__threads__thread_id__turns__turn_id__activity_get`　生成映射 `src/generated-api-v2.ts:1557-1557` `src/generated-api-v2.ts:17034-17154`
- 浏览器　`src/adapters/apiV2.ts:580`
- 调用表达式　`src/adapters/apiV2.ts:579-582`
- 路由函数　`activity` `server/catalog.py:646-679`
- Python 实现　`server/catalog.py:646-679` `sessions.py:255-302` `session_history.py:141-175` `session_history.py:201-265` `session_history.py:300-322` `session_history.py:332-339` `history_loading.py:39-59` `domain.py:21-26` `domain.py:76-99` `domain.py:189-233`
- 对应定义　`install_catalog_routes.activity` `SessionManager` `SessionManager.read_scope` `SessionManager.validate_read` `SessionHistory` `SessionHistory.transcript` `SessionHistory.read_transcript` `SessionHistory.turn_activity` `item_page` `item_field` `display_item`
- 处理　W12-053–W12-056、W12-096、W14-003–W14-006、W14-018、W14-021–W14-024、W14-029–W14-030、W14-034–W14-037、W14-042–W14-052、W14-054、W14-160–W14-162
- 上游　W12-162、W12-176、W12-199、W14-038、W14-040–W14-041、W14-045–W14-053、W14-056–W14-058、W14-061–W14-063、W14-065、W14-068–W14-071、W14-073、W14-075–W14-077、W14-079–W14-127、W14-129–W14-134、W14-160–W14-165、W14-168–W14-173、W15-112、W17-125
- 观测　`workspace` `browser` `timeline` `extra` `review`
- Python 处理函数　1 个用例，[首个 Y019](checks.md#y019)。Y019

<a id="h110"></a>

### H110　`POST /api/v2/targets/{target_id}/threads/{thread_id}/unarchive`

**已接入**　单条恢复归档用当前账号的归档 thread/list 复核授权，调用 thread/unarchive，不自动恢复订阅或启动轮次。代次变化须核对结果，批量入口走 H053

- 契约　`docs/api-v2.json:24700`　`unarchive_api_v2_targets__target_id__threads__thread_id__unarchive_post`　生成映射 `src/generated-api-v2.ts:1576-1576` `src/generated-api-v2.ts:17155-17276`
- 浏览器　`src/adapters/apiV2.ts:495-505` `src/adapters/apiV2.ts:512-521` `src/workspace/sessionManagementStore.ts:96` `src/workspace/sessionManagementStore.ts:194-196`
- 调用表达式　`src/adapters/apiV2.ts:513-519`
- 路由函数　`unarchive` `server/controls.py:655-658`
- [共用写入检查](#dispatch)　`server/controls.py:507-514`　`unarchive`
- Python 实现　`server/controls.py:655-658` `server/operation_execution.py:574-583` `lifecycle.py:94-119` `lifecycle.py:462-467` `lifecycle.py:495-539`
- 对应定义　`install_control_routes.unarchive` `OperationExecutor._dispatch` `Lifecycle.find` `Lifecycle.change` `Lifecycle.change.claim`
- 处理　W10-086、W10-102、W10-168、W10-218
- 观测　`browser` `extra`
- Python 处理函数　1 个用例，[首个 Y083](checks.md#y083)。Y083

<a id="h111"></a>

### H111　`GET /api/v2/threads`

**无页面调用**　仅后端聚合可管理且在线目标的会话目录，当前工作台按目标并行加载

- 契约　`docs/api-v2.json:24872`　`all_threads_api_v2_threads_get`　生成映射 `src/generated-api-v2.ts:1591-1591` `src/generated-api-v2.ts:17277-17392`
- 浏览器　—
- 路由函数　`all_threads` `server/catalog.py:569-601`
- Python 实现　`server/catalog.py:569-601`
- 对应定义　`install_catalog_routes.all_threads` `install_catalog_routes.all_threads.group`
- 观测　本轮没有观察到浏览器请求
- Python 处理函数　3 个用例，[首个 Y051](checks.md#y051)。Y051、Y086、Y094

<a id="h112"></a>

### H112　`GET /api/v2/workspaces`

**无页面调用**　仅后端列出当前账号自己的工作区，工作台使用登录身份中的工作区

- 契约　`docs/api-v2.json:25028`　`workspaces_api_v2_workspaces_get`　生成映射 `src/generated-api-v2.ts:1608-1608` `src/generated-api-v2.ts:17393-17505`
- 浏览器　—
- 路由函数　`workspaces` `server/web.py:574-577`
- Python 实现　`server/web.py:574-577`
- 对应定义　`create_app.workspaces`
- 观测　本轮没有观察到浏览器请求
- Python 处理函数　1 个用例，[首个 Y018](checks.md#y018)。Y018

<a id="h113"></a>

### H113　`GET /api/v2/workspaces/{workspace_id}/members`

**无页面调用**　仅后端返回当前工作区的本人所有者条目，工作区不匹配返回 404，Web 用户管理走独立管理员接口

- 契约　`docs/api-v2.json:25163`　`members_api_v2_workspaces__workspace_id__members_get`　生成映射 `src/generated-api-v2.ts:1625-1625` `src/generated-api-v2.ts:17506-17620`
- 浏览器　—
- 路由函数　`members` `server/web.py:579-584`
- Python 实现　`server/web.py:579-584`
- 对应定义　`create_app.members`
- 观测　本轮没有观察到浏览器请求
- Python 处理函数　1 个用例，[首个 Y761](checks.md#y761)。Y761

<a id="h114"></a>

### H114　`PATCH /api/v2/session-order`

**已接入**　单次 PATCH 保存同一置顶层的可见次序。1 至 128 个授权目标，合并 2 至 2000 行位置恰为 0 到 N−1。核验每个目标的代次、账号、修订、删除与置顶层，拒绝受限视图。除本代创建且仍核实接入的合规行，按百条用 currentAccountOnly、useStateDbOnly 的非归档 thread/list 重查，未接入历史不恢复。提交前重做 account/read 及必要的 accountSession/list，事务前核实最新身份。本次行分别并入目标内旧顺序与排名集合，两项各限 2000 行。只交换可见排名，新增槽位避开离线和隐藏项，最大 2⁵³−1。兼写各目标旧顺序。单事务全部成功后按请求顺序回传并逐目标通知。个人库 SQLITE_BUSY 仅在未提交时按 50、200 毫秒延后复查，服务限时 20 秒，页面限时 30 秒

- 契约　`docs/api-v2.json:13612`　`reorder_sessions_api_v2_session_order_patch`　生成映射 `src/generated-api-v2.ts:611-611` `src/generated-api-v2.ts:9169-9287`
- 浏览器　`src/adapters/apiV2.ts:134-151`
- 调用表达式　`src/adapters/apiV2.ts:145-150`
- 路由函数　`reorder_sessions` `server/preferences.py:450-458`
- Python 实现　`server/preferences.py:450-458` `server/session_order.py:19-46` `server/session_order.py:49-90` `server/session_order.py:93-111` `server/session_order.py:113-131` `server/session_order.py:134-176` `server/preferences.py:85-150` `server/preferences.py:262-284` `server/preferences.py:336-395` `server/personal.py:11-19` `server/personal.py:35-79` `server/thread_preferences.py:17-42` `usage.py:385-437` `usage.py:444-482` `session_history.py:394-412` `sessions.py:205-213` `sessions.py:230-242` `sessions.py:775-776` `session_scan.py:153-157`
- 对应定义　`install_preference_routes.reorder_sessions` `SessionOrderTarget` `SessionOrderWrite` `SessionOrderWrite.check_positions` `_check_tier` `_assign_slots` `_check_connection` `_validate_rows` `_commit` `write_session_order` `PreferenceService` `PreferenceService.scope` `PreferenceService.scope_key` `PreferenceService.check` `PreferenceService.check_removals` `PreferenceService.check_write` `PreferenceService.recheck_write` `PreferenceService.stored` `PreferenceService.view` `PreferenceService.checked_preferences` `PreferenceService.check_deleted` `PreferenceService.store` `PreferenceSlots` `PreferenceSlots.__init__` `PreferenceSlots._available` `PreferenceSlots._release` `PreferenceSlots.acquire` `PreferenceSlots.acquire.busy` `personal_busy` `personal_db` `TargetPreferences` `TargetPreferences.refs` `StoredPreferences` `StoredPreferences.refs` `Usage` `Usage.read_identity` `Usage.account_identity` `Usage.account_identity.fetch` `Usage.active_managed_identity` `Usage.account_scope` `Usage.observed_account_scope` `SessionHistory.saved_params` `SessionManager.eligible` `SessionManager.current_created` `SessionManager.saved_params` `catalog_page`
- 处理　W09-102–W09-103、W09-106–W09-107、W09-116–W09-117、W09-127、W09-199–W09-201、W09-207–W09-208、W09-211、W09-215、W09-225–W09-248
- 上游　W09-104、W09-216、W09-221–W09-223、W09-252、W09-254–W09-255
- 观测　`workspace` `browser` `receipts` `webkit` `firefox` `extra` `review`
- Python 处理函数　17 个用例，[首个 Y605](checks.md#y605)。Y605–Y612、Y614–Y622

<a id="e00"></a>

### E00　`WEBSOCKET /api/v2/events · 工作台握手`

**已接入**　工作台握手 codex-rc-v2 与设备子协议。核验来源、登录、改密状态和容量，重连重新授权。非更新状态握手成功后，按当前所有者的恢复策略和可用保存凭据尝试恢复已验证设备，手动断开仍有效。普通 GET 不触发 SSH 连接

- 契约　`docs/events-v2.json:860` `docs/events-v2.json:890` `docs/events-v2.json:1005`
- 浏览器　`src/adapters/apiV2.ts:755` `src/adapters/events.ts:134-137`
- 调用表达式　`src/adapters/events.ts:134-137`
- 路由函数　`events` `server/events.py:197-441`
- Python 实现　`server/events.py:197-246` `server/events.py:256-267` `server/runtime.py:205-288` `server/runtime.py:631-658` `server/registry.py:506-547`
- 对应定义　`install_catalog_events.events` `install_catalog_events.events.valid_subscription` `TargetConnections` `TargetConnections.restore_after_login` `TargetConnections.saved_restore_revisions` `TargetConnections.restore_target` `TargetConnections.start_saved` `TargetConnections.schedule_extended` `TargetRegistry.require_saved_restore`
- 处理　W06-177–W06-178、W08-124、W08-129、W22-001–W22-002、W22-015–W22-016、W22-030、W22-033–W22-038
- 上游　W07-283、W07-394、W07-397、W08-125–W08-128、W12-245、W14-007–W14-010、W14-012–W14-014、W14-019、W14-166、W15-117–W15-118、W15-120、W17-128、W19-342–W19-343、W22-003–W22-008、W22-010–W22-014、W22-017–W22-026、W22-031、W22-033–W22-035、W22-039、W22-088、W22-100–W22-102、W22-104、W22-114–W22-120、W22-128–W22-133、W22-209–W22-223、W24-140–W24-141、W24-150
- 观测　通道级别　`login` `receipts`
- Python 处理函数　25 个用例，[首个 Y068](checks.md#y068)。Y068–Y069、Y127、Y131–Y133、Y135–Y151、Y571、Y755

<a id="e01"></a>

### E01　`WEBSOCKET /api/v2/events · ↑transcript.subscribe`

**已接入**　↑transcript.subscribe 只更新单选范围，空值取消，按能力协商重置流和执行项

- 契约　`docs/events-v2.json:758`
- 浏览器　`src/adapters/events.ts:53`
- 路由函数　`events` `server/events.py:197-441`
- Python 实现　`server/events.py:405-419` `server/events.py:315-342`
- 对应定义　`install_catalog_events.events`
- 处理　W08-071–W08-074、W10-042、W14-003–W14-010、W14-012–W14-014、W14-019、W19-342、W22-007–W22-008、W22-010–W22-012、W22-044–W22-045、W22-047–W22-048、W22-058、W22-112、W22-117–W22-120、W22-209、W24-460、W24-763、W24-765–W24-766
- 上游　W07-034、W07-037–W07-038、W07-067、W07-074、W07-097、W12-070、W12-083–W12-085、W12-087、W12-089、W12-164、W14-015–W14-017、W14-055、W14-167、W14-174、W19-337–W19-341、W19-534–W19-535、W22-009、W22-040–W22-043、W22-046、W22-049–W22-057、W22-059–W22-083、W22-090、W22-103、W22-111–W22-112、W22-123
- 观测　通道级别　`login` `receipts`
- Python 处理函数　25 个用例，[首个 Y068](checks.md#y068)。Y068–Y069、Y127、Y131–Y133、Y135–Y151、Y571、Y755

<a id="e02"></a>

### E02　`WEBSOCKET /api/v2/events · ↑workbench.ping`

**已接入**　↑workbench.ping 恢复到前台检测旧连接，保留订阅

- 契约　`docs/events-v2.json:781`
- 浏览器　`src/adapters/events.ts:101`
- 路由函数　`events` `server/events.py:197-441`
- Python 实现　`server/events.py:401-402`
- 对应定义　`install_catalog_events.events`
- 处理　W22-025–W22-026、W22-030–W22-031、W22-033–W22-034、W22-101、W22-104
- 上游　W10-041、W22-024、W22-032、W22-036–W22-038、W22-105–W22-107
- 观测　通道级别　`login` `receipts`
- Python 处理函数　25 个用例，[首个 Y068](checks.md#y068)。Y068–Y069、Y127、Y131–Y133、Y135–Y151、Y571、Y755

<a id="e03"></a>

### E03　`WEBSOCKET /api/v2/events · ↑workbench.visibility`

**已接入**　↑workbench.visibility 前台心跳抑制本设备自动通知，离开时报告隐藏

- 契约　`docs/events-v2.json:824`
- 浏览器　`src/adapters/events.ts:110`
- 路由函数　`events` `server/events.py:197-441`
- Python 实现　`server/events.py:403-404` `server/notifications.py:179-188`
- 对应定义　`install_catalog_events.events` `Notifications` `Notifications.visibility` `Notifications.foreground`
- 处理　W22-021–W22-026
- 上游　W24-402、W24-414
- 观测　通道级别　`login` `receipts`
- Python 处理函数　25 个用例，[首个 Y068](checks.md#y068)。Y068–Y069、Y127、Y131–Y133、Y135–Y151、Y571、Y755

<a id="e04"></a>

### E04　`WEBSOCKET /api/v2/events · ↓targets.changed`

**已接入**　↓targets.changed 用完整版本表替换旧表并识别代次变化。工作台按用户和工作区共享已加载会话扫描。正常等待原生唤醒或至多 5 秒，失败按 1、2、5、10、20 秒退避，超预算降级。最后一个工作台离开时撤下扫描。与手动 H078 共用扫描锁，不定时从页面发起 POST。重新接入清空旧目标计数，按到达顺序回放接入期间的 thread/goal/updated 与 thread/goal/cleared。永久删除确认或 thread/deleted 通知引发按目标和账号清理，移除匹配的旧顺序、排名、已读及置顶并发布偏好修订。归档不做此清理。排序后每个参与目标提高 preferencesRevision，浏览器按需重读 H073。版本表不含排名，也不保证每个目标单独一帧

- 契约　`docs/events-v2.json:658`
- 浏览器　`src/adapters/events.ts:183`
- 路由函数　`events` `server/events.py:197-441`
- Python 实现　`server/events.py:270-289` `server/events.py:298-308` `server/events.py:59-139` `server/runtime.py:57-58` `server/runtime.py:896-957` `sessions.py:767-773` `session_scan.py:345-421` `session_scan.py:424-450` `sessions.py:486-551` `sessions.py:640-651` `domain.py:1323-1331` `goal_usage.py:19-38` `server/thread_preferences.py:101-154` `server/thread_preferences.py:210-260` `sessions.py:161-183` `sessions.py:423-426` `server/runtime.py:119-123` `server/runtime.py:333-344` `server/session_order.py:171-176` `server/preferences.py:247-249`
- 对应定义　`install_catalog_events.events` `OwnerEvents` `OwnerEvents.subscribed` `OwnerEvents.reconcile_scans` `OwnerEvents.run` `TargetConnections` `TargetConnections.scan_loaded` `TargetConnections.scan_loaded.verify` `TargetConnections.supervise_scans` `SessionManager` `SessionManager.refresh` `SessionManager.scan` `refresh` `refresh.current` `refresh.check_replay` `scan` `SessionManager.attach` `SessionManager.attach.current` `SessionManager.attach.authorize` `ThreadState.apply` `GoalUsage` `GoalUsage.read` `remove_thread_preferences` `ThreadPreferenceCleanup` `ThreadPreferenceCleanup.enqueue` `ThreadPreferenceCleanup.run` `SessionManager.remove_thread` `SessionManager.event` `TargetConnections.on_thread_deleted` `TargetConnections._publish_connection` `TargetConnections._publish_connection.deleted` `write_session_order` `PreferenceService.write`
- 处理　W07-083、W08-031–W08-032、W08-124–W08-127、W08-129、W09-254–W09-255、W15-101–W15-102、W17-123、W18-811、W18-826–W18-828、W18-830、W22-002–W22-007、W22-089–W22-098、W22-105–W22-108、W22-110、W22-113–W22-116、W22-133、W23-036、W23-059、W24-141、W24-150
- 上游　W06-024、W07-002、W07-137–W07-138、W07-142–W07-144、W07-154–W07-155、W07-159–W07-161、W08-008–W08-015、W08-028、W08-033–W08-035、W08-037、W08-039–W08-043、W08-049、W08-056、W08-092–W08-094、W08-110、W08-117、W09-013、W09-018–W09-026、W09-097、W09-144–W09-145、W09-148、W10-001–W10-003、W10-009–W10-011、W10-013–W10-016、W10-044、W10-071–W10-074、W10-078–W10-080、W10-104–W10-107、W10-150–W10-153、W10-163–W10-164、W10-166、W10-193–W10-196、W10-204–W10-207、W10-223–W10-225、W10-236–W10-237、W10-240–W10-243、W10-250、W10-269–W10-270、W10-282–W10-287、W10-290、W10-298–W10-301、W10-304–W10-309、W10-316–W10-319、W10-322–W10-327、W11-001–W11-003、W11-016–W11-023、W11-045–W11-047、W12-245、W15-097、W15-103–W15-108、W15-118–W15-120、W16-015、W16-165–W16-166、W16-181、W16-193–W16-194、W17-120、W17-202、W18-521–W18-523、W18-637–W18-639、W18-655–W18-657、W18-703–W18-704、W18-725–W18-731、W18-746–W18-749、W18-778–W18-779、W18-781–W18-786、W18-792、W18-795、W18-812–W18-815、W18-817–W18-824、W19-001、W19-105–W19-107、W19-223、W19-342–W19-343、W19-459–W19-460、W19-571、W19-598–W19-601、W19-605、W19-614、W19-627、W20-009–W20-010、W20-067–W20-068、W21-100、W21-156、W22-008、W22-010–W22-012、W22-044–W22-045、W22-047–W22-058、W22-106–W22-107、W22-117–W22-118、W22-127、W22-173–W22-180、W22-191–W22-205、W22-209、W23-013–W23-015、W24-456–W24-457
- 观测　通道级别　`login` `receipts`
- Python 处理函数　25 个用例，[首个 Y068](checks.md#y068)。Y068–Y069、Y127、Y131–Y133、Y135–Y151、Y571、Y755

<a id="e05"></a>

### E05　`WEBSOCKET /api/v2/events · ↓transcript.live`

**已接入**　↓transcript.live 校验范围、序号、重置原因和增量，处理实时文本、协作模式与执行摘要

- 契约　`docs/events-v2.json:466`
- 浏览器　`src/adapters/events.ts:163`
- 路由函数　`events` `server/events.py:197-441`
- Python 实现　`server/events.py:315-377` `server/live_transcript.py:54-159`
- 对应定义　`install_catalog_events.events` `activity_projection` `live_projection` `live_patch`
- 处理　W12-070、W12-083–W12-085、W12-087、W12-089、W14-015–W14-016、W14-019、W14-055、W14-167、W14-174、W17-090–W17-108、W17-110、W19-337–W19-342、W19-534–W19-535、W22-039–W22-083、W22-103、W22-111–W22-112
- 上游　W06-057、W06-059、W06-143、W06-147、W06-149、W07-054、W12-002、W12-004、W12-006–W12-012、W12-033–W12-034、W12-053–W12-059、W12-066、W12-088、W12-131–W12-146、W12-149–W12-150、W12-152、W12-161、W12-163、W12-165–W12-166、W12-175、W12-177–W12-178、W12-197、W12-238–W12-241、W12-243、W12-262–W12-263、W12-266–W12-271、W13-001–W13-005、W13-007–W13-013、W13-015–W13-016、W13-018–W13-019、W13-021、W13-023–W13-027、W13-029–W13-031、W13-038、W13-043–W13-056、W13-061–W13-078、W13-094–W13-096、W13-102、W13-107–W13-108、W13-123–W13-135、W13-149–W13-154、W13-185–W13-186、W13-188–W13-189、W13-192–W13-195、W14-001–W14-006、W14-018、W14-020–W14-024、W14-029–W14-030、W14-034–W14-036、W14-042–W14-044、W14-054、W14-056–W14-058、W14-061–W14-063、W14-065、W14-068、W14-079–W14-098、W14-107、W14-109、W14-111、W14-113、W14-116、W14-119、W14-122、W14-125、W14-129、W14-132、W14-145–W14-147、W14-149–W14-150、W14-152–W14-159、W14-168、W14-171、W14-173、W14-175、W15-057–W15-061、W15-073–W15-074、W15-077–W15-078、W15-195、W16-095、W16-097–W16-106、W16-108–W16-111、W17-079、W17-089、W17-109、W17-111–W17-116、W17-166、W18-539、W19-343、W22-084–W22-087、W22-123
- 观测　通道级别　`login` `receipts`
- Python 处理函数　25 个用例，[首个 Y068](checks.md#y068)。Y068–Y069、Y127、Y131–Y133、Y135–Y151、Y571、Y755

<a id="e06"></a>

### E06　`WEBSOCKET /api/v2/events · ↓workbench.pong`

**已接入**　↓workbench.pong 只接受当前探测序号

- 契约　`docs/events-v2.json:807`
- 浏览器　`src/adapters/events.ts:156`
- 路由函数　`events` `server/events.py:197-441`
- Python 实现　`server/events.py:292-297`
- 对应定义　`install_catalog_events.events`
- 处理　W18-830、W22-032、W22-102、W22-105–W22-107
- 上游　W15-119、W22-108–W22-109
- 观测　通道级别　`login` `receipts`
- Python 处理函数　25 个用例，[首个 Y068](checks.md#y068)。Y068–Y069、Y127、Y131–Y133、Y135–Y151、Y571、Y755

<a id="e07"></a>

### E07　`WEBSOCKET /api/v2/events · ↓service.updating`

**已接入**　↓service.updating 显示升级状态，1012 单独出现不确认升级

- 契约　`docs/events-v2.json:625`
- 浏览器　`src/adapters/events.ts:149`
- 路由函数　`events` `server/events.py:197-441`
- Python 实现　`server/events.py:33-38` `server/events.py:266-268`
- 对应定义　`_notify_update` `install_catalog_events.events`
- 处理　W08-110、W12-244、W22-014、W22-129、W22-132
- 上游　W12-247、W15-120、W22-210–W22-223、W24-713–W24-714
- 观测　通道级别　`login` `receipts`
- Python 处理函数　25 个用例，[首个 Y068](checks.md#y068)。Y068–Y069、Y127、Y131–Y133、Y135–Y151、Y571、Y755

<a id="e08"></a>

### E08　`WEBSOCKET /api/v2/events · ↓mutes.changed`

**已接入**　↓mutes.changed 同一工作区和用户的勿扰、常用操作或全部操作顺序变化时只发修订。修订尚未应用时浏览器等正在保存的请求结束后按需用 H015 重读，不传设置正文或会话编号，不切换目录与正文订阅

- 契约　`docs/events-v2.json:604`
- 浏览器　`src/adapters/events.ts:151`
- 路由函数　`events` `server/events.py:197-441`
- Python 实现　`server/events.py:309-314` `server/web.py:359-366` `server/web.py:651` `server/appearance.py:140-158` `server/events.py:50` `server/events.py:147` `server/events.py:161-166` `server/events.py:248` `server/events.py:443` `events.py:163`
- 对应定义　`install_catalog_events.events` `create_app` `create_app.appearance` `create_app.appearance_changed` `appearance_with_changes` `OwnerEvents.__init__` `EventServices` `install_catalog_events.appearance_changed` `install_catalog_events` `event_contract`
- 处理　W07-283、W07-394、W07-397、W09-093、W22-013、W22-100、W24-140、W24-142–W24-143
- 上游　W07-280、W07-285–W07-288、W07-290、W07-392–W07-393、W07-395–W07-396、W09-094–W09-095、W22-122、W24-144–W24-145、W24-147–W24-148
- 观测　通道级别　`login` `receipts`
- Python 处理函数　25 个用例，[首个 Y068](checks.md#y068)。Y068–Y069、Y127、Y131–Y133、Y135–Y151、Y571、Y755

<a id="e09"></a>

### E09　`WEBSOCKET /api/v2/events · 关闭`

**已接入**　关闭 1008 表示拒绝，1013 表示容量或限流。升级时先发 service.updating 再用 1012 关闭，仅见该码按重启处理。重新建连不重放写入。客户端离开时从工作台集合移除，仍有同账号页面则保留扫描，最后一页离开才回收

- 契约　`docs/events-v2.json:882`
- 浏览器　`src/adapters/events.ts:197`
- 路由函数　`events` `server/events.py:197-441`
- Python 实现　`server/events.py:33-38` `server/events.py:197-228` `server/events.py:388-400` `server/events.py:418-424` `server/events.py:59-78` `server/events.py:94-111` `server/events.py:136-139`
- 对应定义　`_notify_update` `install_catalog_events.events` `OwnerEvents` `OwnerEvents.subscribed` `OwnerEvents.reconcile_scans` `OwnerEvents.run`
- 处理　W08-128、W18-829、W20-066、W22-002、W22-014–W22-016、W22-020、W22-033–W22-038、W22-099、W22-128、W22-130–W22-132
- 上游　W14-017、W14-166、W15-117–W15-118、W17-128、W22-017–W22-019、W22-210–W22-223、W24-713–W24-714
- 观测　通道级别　`login` `receipts`
- Python 处理函数　25 个用例，[首个 Y068](checks.md#y068)。Y068–Y069、Y127、Y131–Y133、Y135–Y151、Y571、Y755

<a id="t00"></a>

### T00　`WEBSOCKET /api/v2/terminal · 终端握手`

**已接入**　终端握手 codex-rc-terminal-v1 与设备绑定，独立验证、独立连接，默认关闭

- 契约　`docs/events-v2.json:923` `docs/events-v2.json:1000`
- 浏览器　`src/workspace/terminalSocket.ts:6`
- 调用表达式　`src/workspace/terminalSocket.ts:6-9`
- 路由函数　`terminal` `server/terminal.py:273-475`
- Python 实现　`server/terminal.py:273-294` `server/terminal.py:305-365`
- 对应定义　`install_terminal.terminal` `install_terminal.terminal.native_identity` `install_terminal.terminal.revisions` `install_terminal.terminal.check`
- 处理　W23-003–W23-004、W23-007、W23-009–W23-011、W23-027–W23-028、W23-031–W23-032、W23-048–W23-053、W23-062–W23-063、W23-093、W23-117–W23-121、W23-329、W23-338、W23-343–W23-346、W23-364–W23-366、W23-372–W23-374
- 上游　W23-006、W23-008、W23-013–W23-015、W23-026、W23-042–W23-043、W23-055–W23-057、W23-059–W23-060、W23-071、W23-073、W23-079、W23-085–W23-086、W23-092、W23-094、W23-101–W23-116、W23-122–W23-123、W23-330–W23-332、W23-349、W23-358、W23-395、W23-398
- 观测　通道级别　`login`
- Python 处理函数　1 个用例，[首个 Y745](checks.md#y745)。Y745

<a id="t01"></a>

### T01　`WEBSOCKET /api/v2/terminal · ↑open`

**已接入**　↑open 选择目标与槽位，验证实例后新开或接回

- 契约　`docs/events-v2.json:906`
- 浏览器　`src/workspace/TerminalPane.vue:592`
- 路由函数　`terminal` `server/terminal.py:273-475`
- Python 实现　`server/terminal.py:37-53` `server/terminal.py:144-184` `server/terminal.py:304-375` `server/terminal.py:386-417` `server/terminal_mux.py:50-75` `server/terminal_mux.py:84-107`
- 对应定义　`TerminalScope` `Inspect` `Open` `start_pty` `install_terminal.terminal` `install_terminal.terminal.native_identity` `install_terminal.terminal.revisions` `install_terminal.terminal.check` `discover` `Managed` `Managed.select` `Managed.name` `Managed.startup`
- 处理　W23-003–W23-004、W23-042–W23-043、W23-048–W23-052、W23-062–W23-063、W23-117–W23-121、W23-338、W23-343–W23-346
- 上游　W23-053、W23-055–W23-058、W23-064–W23-069、W23-071、W23-075–W23-077、W23-079、W23-102–W23-115、W23-358、W23-394–W23-396、W23-398
- 观测　通道级别　`login`
- Python 处理函数　1 个用例，[首个 Y745](checks.md#y745)。Y745

<a id="t02"></a>

### T02　`WEBSOCKET /api/v2/terminal · ↑resize`

**已接入**　↑resize 按终端行列数调整 PTY

- 契约　`docs/events-v2.json:917`
- 浏览器　`src/workspace/TerminalPane.vue:819`
- 路由函数　`terminal` `server/terminal.py:273-475`
- Python 实现　`server/terminal.py:219-220`
- 对应定义　`bridge.incoming`
- 处理　W23-145
- 观测　通道级别　`login`
- Python 处理函数　1 个用例，[首个 Y745](checks.md#y745)。Y745

<a id="t03"></a>

### T03　`WEBSOCKET /api/v2/terminal · ↑close`

**已接入**　↑close 关闭传输，持久实例脱离

- 契约　`docs/events-v2.json:896`
- 浏览器　`src/workspace/TerminalPane.vue:447`
- 路由函数　`terminal` `server/terminal.py:273-475`
- Python 实现　`server/terminal.py:217-218`
- 对应定义　`bridge.incoming`
- 处理　W23-013–W23-015、W23-058–W23-060、W23-071–W23-072、W23-074、W23-079、W23-085–W23-086、W23-096–W23-097、W23-101–W23-115、W23-123、W23-126–W23-127、W23-129、W23-395、W23-398、W23-402–W23-403
- 上游　W23-122
- 观测　通道级别　`login`
- Python 处理函数　1 个用例，[首个 Y745](checks.md#y745)。Y745

<a id="t04"></a>

### T04　`WEBSOCKET /api/v2/terminal · ↑end`

**已接入**　↑end 精确匹配持久实例才可结束

- 契约　`docs/events-v2.json:897`
- 浏览器　`src/workspace/TerminalPane.vue:462`
- 路由函数　`terminal` `server/terminal.py:273-475`
- Python 实现　`server/terminal.py:215-216` `server/terminal.py:435-446` `server/terminal_mux.py:108-117`
- 对应定义　`bridge.incoming` `install_terminal.terminal` `Managed` `Managed.end`
- 处理　W23-128、W23-404
- 上游　W23-129–W23-130
- 观测　通道级别　`login`
- Python 处理函数　1 个用例，[首个 Y745](checks.md#y745)。Y745

<a id="t05"></a>

### T05　`WEBSOCKET /api/v2/terminal · ↑inspect`

**已接入**　↑inspect 首帧按范围只读，连接中使用原范围

- 契约　`docs/events-v2.json:900`
- 浏览器　`src/workspace/terminalSocket.ts:34` `src/workspace/TerminalPane.vue:564`
- 路由函数　`terminal` `server/terminal.py:273-475`
- Python 实现　`server/terminal.py:211-214` `server/terminal.py:380-385` `server/terminal_status.py:118-165`
- 对应定义　`bridge.incoming` `install_terminal.terminal` `TerminalInventory` `TerminalInventory.scan`
- 处理　W23-027–W23-028、W23-031–W23-032、W23-092–W23-094、W23-329、W23-349、W23-364–W23-366
- 上游　W23-017–W23-018、W23-029–W23-030、W23-033、W23-036–W23-039、W23-095、W23-098–W23-100、W23-116、W23-358、W23-370–W23-376
- 观测　通道级别　`login`
- Python 处理函数　1 个用例，[首个 Y745](checks.md#y745)。Y745

<a id="t06"></a>

### T06　`WEBSOCKET /api/v2/terminal · ↓ready`

**已接入**　↓ready 确认连接、目录、是否持久、槽位和平台后启用输入

- 契约　`docs/events-v2.json:935`
- 浏览器　`src/workspace/TerminalPane.vue:627`
- 路由函数　`terminal` `server/terminal.py:273-475`
- Python 实现　`server/terminal.py:417-429`
- 对应定义　`install_terminal.terminal`
- 处理　W23-042–W23-043、W23-048–W23-051、W23-055、W23-065–W23-069、W23-120–W23-121、W23-343–W23-346、W23-396
- 上游　W23-006、W23-012、W23-026、W23-041、W23-044–W23-047、W23-052–W23-053、W23-058–W23-059、W23-070、W23-072–W23-078、W23-087–W23-093、W23-096–W23-097、W23-117–W23-120、W23-124–W23-128、W23-145、W23-149–W23-153、W23-155–W23-156、W23-158、W23-162–W23-188、W23-192–W23-194、W23-197–W23-201、W23-205、W23-207、W23-216–W23-217、W23-223、W23-244–W23-247、W23-261–W23-285、W23-291–W23-324、W23-327–W23-328、W23-330–W23-333、W23-338–W23-342、W23-347–W23-355、W23-357、W23-360、W23-367、W23-378–W23-393、W23-395、W23-397、W23-400–W23-405、W23-407–W23-676
- 观测　通道级别　`login`
- Python 处理函数　1 个用例，[首个 Y745](checks.md#y745)。Y745

<a id="t07"></a>

### T07　`WEBSOCKET /api/v2/terminal · ↓error`

**已接入**　↓error 依据原因提供重连、切换默认目录或关闭

- 契约　`docs/events-v2.json:928`
- 浏览器　`src/workspace/TerminalPane.vue:659`
- 路由函数　`terminal` `server/terminal.py:273-475`
- Python 实现　`server/terminal.py:450-475`
- 对应定义　`install_terminal.terminal`
- 处理　W23-033、W23-079、W23-102–W23-116、W23-375–W23-376、W23-395
- 上游　W23-026、W23-121–W23-123、W23-377、W23-399、W23-406
- 观测　通道级别　`login`
- Python 处理函数　1 个用例，[首个 Y745](checks.md#y745)。Y745

<a id="t08"></a>

### T08　`WEBSOCKET /api/v2/terminal · ↓idle`

**已接入**　↓idle 空闲断开前提示

- 契约　`docs/events-v2.json:931`
- 浏览器　`src/workspace/TerminalPane.vue:658`
- 路由函数　`terminal` `server/terminal.py:273-475`
- Python 实现　`server/terminal.py:28` `server/terminal.py:227-237`
- 对应定义　`bridge.monitor`
- 处理　W23-078
- 观测　通道级别　`login`
- Python 处理函数　1 个用例，[首个 Y745](checks.md#y745)。Y745

<a id="t09"></a>

### T09　`WEBSOCKET /api/v2/terminal · ↓inventory`

**已接入**　↓inventory 更新槽位，失败不能当作无终端

- 契约　`docs/events-v2.json:932`
- 浏览器　`src/workspace/TerminalPane.vue:644` `src/workspace/terminalSocket.ts:40`
- 路由函数　`terminal` `server/terminal.py:273-475`
- Python 实现　`server/terminal.py:380-385` `server/terminal_status.py:118-165` `server/terminal_status.py:181`
- 对应定义　`install_terminal.terminal` `TerminalInventory` `TerminalInventory.scan` `TerminalInventory.observe`
- 处理　W23-017–W23-018、W23-027–W23-028、W23-032–W23-033、W23-057、W23-092–W23-093、W23-095–W23-097、W23-349、W23-358、W23-364–W23-366
- 上游　W23-012、W23-016、W23-019–W23-026、W23-034–W23-035、W23-041–W23-043、W23-048–W23-052、W23-087–W23-091、W23-117–W23-119、W23-338、W23-343–W23-348、W23-360、W23-362–W23-363、W23-367–W23-368、W23-371、W23-377
- 观测　通道级别　`login`
- Python 处理函数　1 个用例，[首个 Y745](checks.md#y745)。Y745

<a id="t10"></a>

### T10　`WEBSOCKET /api/v2/terminal · ↓status`

**已接入**　↓status 前台活动、空闲或未知，带观测时间

- 契约　`docs/events-v2.json:948`
- 浏览器　`src/workspace/TerminalPane.vue:645`
- 路由函数　`terminal` `server/terminal.py:273-475`
- Python 实现　`server/terminal_status.py:55-61` `server/terminal_status.py:181` `server/terminal_mux.py:118-125`
- 对应定义　`foreground` `TerminalInventory.observe` `Managed.status`
- 处理　W23-017–W23-018、W23-056、W23-075–W23-077
- 上游　W23-012、W23-016、W23-019–W23-025、W23-034–W23-035、W23-087–W23-091、W23-347–W23-348、W23-360、W23-362–W23-363、W23-367–W23-368、W23-377
- 观测　通道级别　`login`
- Python 处理函数　1 个用例，[首个 Y745](checks.md#y745)。Y745

<a id="t11"></a>

### T11　`WEBSOCKET /api/v2/terminal · ↓ended`

**已接入**　↓ended 确认结束再移除对应实例

- 契约　`docs/events-v2.json:925`
- 浏览器　`src/workspace/TerminalPane.vue:643`
- 路由函数　`terminal` `server/terminal.py:273-475`
- Python 实现　`server/terminal.py:435-446`
- 对应定义　`install_terminal.terminal`
- 处理　W23-058、W23-129
- 观测　通道级别　`login`
- Python 处理函数　1 个用例，[首个 Y745](checks.md#y745)。Y745

<a id="t12"></a>

### T12　`WEBSOCKET /api/v2/terminal · ↑binary`

**已接入**　↑binary 只向已就绪终端写入，浏览器分片且断线不重放

- 契约　`docs/events-v2.json:894`
- 浏览器　`src/workspace/TerminalPane.vue:533`
- 路由函数　`terminal` `server/terminal.py:273-475`
- Python 实现　`server/terminal.py:192-206`
- 对应定义　`bridge.incoming`
- 处理　W23-073、W23-149–W23-151、W23-155–W23-156、W23-158、W23-162–W23-184、W23-193–W23-194、W23-200–W23-201、W23-207、W23-216–W23-217、W23-223、W23-261–W23-285、W23-291–W23-324、W23-327–W23-328、W23-357、W23-422–W23-442、W23-449–W23-454、W23-464–W23-630、W23-637、W23-658、W23-672
- 观测　通道级别　`login`
- Python 处理函数　1 个用例，[首个 Y745](checks.md#y745)。Y745

<a id="t13"></a>

### T13　`WEBSOCKET /api/v2/terminal · ↓binary`

**已接入**　↓binary xterm 只显示当前已绑定通道的输出

- 契约　`docs/events-v2.json:894`
- 浏览器　`src/workspace/TerminalPane.vue:607`
- 路由函数　`terminal` `server/terminal.py:273-475`
- Python 实现　`server/terminal.py:222-225`
- 对应定义　`bridge.outgoing`
- 处理　W23-070–W23-072
- 上游　W23-227–W23-243、W23-334–W23-337、W23-356、W23-673–W23-674
- 观测　通道级别　`login`
- Python 处理函数　1 个用例，[首个 Y745](checks.md#y745)。Y745

<a id="p01"></a>

### P01　`GET / · GET /login · GET /central/ · GET /central/login`

**已接入**　页面壳 GET /、/login 和历史书签共用构建后的 index.html，文件缺失返回 503

- 浏览器　`index.html:18` `src/workspace/assetRefresh.ts:35` `public/sw.js:24-30` `public/sw.js:56-75`
- 调用表达式　`public/sw.js:28-28` `public/sw.js:63-63` `src/workspace/assetRefresh.ts:35-41`
- 路由函数　`index` `server/web.py:681-689`
- Python 实现　`server/web.py:681-689`
- 对应定义　`create_app.index`
- 处理　W01-001–W01-005、W01-007、W01-010、W01-013、W01-026–W01-029、W02-036、W03-002、W03-006–W03-007、W03-159–W03-160、W03-162–W03-163、W03-165–W03-166、W03-172–W03-173、W03-183、W03-186、W03-188、W15-117、W17-128、W22-114、W24-150–W24-161、W24-342、W24-350–W24-351、W24-353–W24-356、W24-368–W24-378、W24-434–W24-436、W24-779
- 上游　W01-007–W01-011、W01-028–W01-029、W01-031、W03-131–W03-134、W24-161–W24-186、W24-341、W24-344–W24-347、W24-352、W24-357、W24-360、W24-364、W24-715
- 观测　公共页面与文件另有 ASGI 检查
- Python 处理函数　3 个用例，[首个 Y016](checks.md#y016)。Y016–Y017、Y027

<a id="p02"></a>

### P02　`GET /manifest.webmanifest · GET /icons/{name} · GET /sw.js · GET /central/sw.js`

**已接入**　公共资源 清单、图标白名单及新旧 Service Worker 路径，资源不存在返回 404。另挂载 /assets，带指纹的脚本与样式按客户端编码使用预压缩副本、设置一年不可变缓存和 Vary，其他文件沿用普通静态响应。工作线程不存储账户 API。清单链接相对页面解析，旧路径下不额外假定存在 /central/manifest.webmanifest

- 浏览器　`src/startApp.ts:19` `index.html:7-9` `index.html:21` `public/sw.js:31` `public/sw.js:48` `public/sw.js:92-109`
- 调用表达式　`public/sw.js:31-31` `public/sw.js:99-99`
- 路由函数　`manifest` `server/web.py:655-662`、`icon` `server/web.py:674-679`、`service_worker` `server/web.py:664-672`
- Python 实现　`server/web.py:652-679` `static_assets.py:15` `static_assets.py:28-45` `static_assets.py:48-69`
- 对应定义　`create_app` `create_app.manifest` `create_app.service_worker` `create_app.icon` `accepted_encodings` `PublicAssets` `PublicAssets.get_response`
- 处理　W01-001、W01-006–W01-011、W01-015–W01-016、W01-024–W01-025、W01-028–W01-029、W01-031、W03-172–W03-173、W19-469–W19-471、W20-030–W20-049、W21-006、W21-169、W23-003–W23-004、W23-007–W23-008、W24-001–W24-002、W24-025、W24-031、W24-033–W24-034、W24-206、W24-215、W24-341、W24-344–W24-347、W24-352、W24-357、W24-383–W24-392、W24-465–W24-467、W24-469、W24-590–W24-592、W24-733、W24-735–W24-739
- 上游　W01-013、W01-027、W07-167–W07-170、W07-296–W07-299、W12-017–W12-019、W13-097、W13-101、W13-136、W13-138–W13-139、W16-004–W16-005、W16-010–W16-011、W16-123、W19-467–W19-468、W24-151–W24-160、W24-342–W24-343、W24-350–W24-351、W24-353–W24-356、W24-360、W24-366–W24-382、W24-418–W24-419、W24-734
- 观测　公共页面与文件另有 ASGI 检查
- Python 处理函数　2 个用例，[首个 Y016](checks.md#y016)。Y016–Y017
