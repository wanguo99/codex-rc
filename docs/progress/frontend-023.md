# 新版 Web · 023 后整改与配对

2027-01-01 · [分支进度](frontend.md) · [上一候选](frontend-017-delivery.md) · [019 决定](https://github.com/wanguo99/codex-rc/blob/13c9bd2d52bb442e0b2830f7b58d2ea52715f874/docs/issues/019-decisions.md) · [023 决定](https://github.com/wanguo99/codex-rc/blob/13c9bd2d52bb442e0b2830f7b58d2ea52715f874/docs/issues/023-decisions.md) · [联调交接](https://github.com/wanguo99/codex-rc/blob/13c9bd2d52bb442e0b2830f7b58d2ea52715f874/docs/issues/023-handoff.md)

## 公共基线与历史回放

前端上轮产品 `78e1ad2e`、配对脚本 `f37e0895`、交接 `7f6666a2`。合并 `aa359e9aab31bc1a2581fa6a457dbd16083e318d` 单向纳入主线 `100b6b2e1348b8da89b2a4f709374295dc417a88`，保留两端文档入口和前端合成历史通道。新版页面树未改变，原版、Python、公共接口和清单逐项与该主线相同。

相对 `8e1e7347`，主线新增 H079 的导入缺证提示、34 条验证和四条提交记录。F、W、归属及 HTTP/WSS 结构未改。新版已按专码显示引导。FE13 原先拒绝未审阅的清单。新增精确的主线树、清单及输入表摘要，用 H079 原字段和历史记录还原规则基线。旧版摘要与回放判据保留。核对 490 条变更引用、185 段移动、4 段改写。在原版与 Python 八个文件中新增 76 条已变化摘录，共 151 条保留为历史定位。

合并点用 `fe13_mapping.py --check --candidate aa359e9aab31bc1a2581fa6a457dbd16083e318d` 定位 21,890 处，原位 12,386、按块 9,029、人工复核 475。FE13 Python 测试 160/160，含混合来源、缺失输入及篡改拒绝，三份脚本 Ruff 通过。定位只用于追溯，保留历史验收状态。
