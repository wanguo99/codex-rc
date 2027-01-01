# 会话菜单入口对照

[完整清单](README.md) · [主线变化](changes.md) · [交互证据](verification.md)

对照 `appearance.ts` 的 12 个动作和 `SessionManagement.vue` 的显示条件。下方分开列出 164 个动作入口、96 个增删入口和 56 个编辑按钮入口。编号链接包含适用条件、对应接口和验证位置。键盘列指桌面焦点已在该按钮上。

## 选择动作

前四列是**全部操作**，后四列是**常用操作**。同格有两个编号时，依次为普通和归档会话。查找和详情要求当前选择与菜单所属会话相符。两个区各按自身顺序过滤隐藏项，同一动作可以出现在两区。暂时禁用的按钮仍占用桌面全部区的显示位置。置顶仅在提供会话偏好操作时显示。归档会话隐藏勿扰、复制终端恢复命令、工作计划、任务目标和子智能体。非归档且管理范围有效时，未接入的历史会话也可查看工作计划（[W19-016](domains/W19.md#w19-016)）。任务目标和子智能体还要求已接入。

| 操作 | 桌面点击 | Enter | Space | 手机轻点 | 桌面点击 | Enter | Space | 手机轻点 |
|---|---|---|---|---|---|---|---|---|
| 普通置顶 | [W09-077](domains/W09.md#w09-077) | [W09-163](domains/W09.md#w09-163) | [W09-164](domains/W09.md#w09-164) | [W09-079](domains/W09.md#w09-079) | [W09-165](domains/W09.md#w09-165) | [W09-166](domains/W09.md#w09-166) | [W09-167](domains/W09.md#w09-167) | [W09-173](domains/W09.md#w09-173) |
| 普通取消置顶 | [W09-078](domains/W09.md#w09-078) | [W09-168](domains/W09.md#w09-168) | [W09-169](domains/W09.md#w09-169) | [W09-080](domains/W09.md#w09-080) | [W09-170](domains/W09.md#w09-170) | [W09-171](domains/W09.md#w09-171) | [W09-172](domains/W09.md#w09-172) | [W09-174](domains/W09.md#w09-174) |
| 归档置顶 | [W09-081](domains/W09.md#w09-081) | [W09-175](domains/W09.md#w09-175) | [W09-176](domains/W09.md#w09-176) | [W09-132](domains/W09.md#w09-132) | [W09-177](domains/W09.md#w09-177) | [W09-178](domains/W09.md#w09-178) | [W09-179](domains/W09.md#w09-179) | [W09-185](domains/W09.md#w09-185) |
| 归档取消置顶 | [W09-082](domains/W09.md#w09-082) | [W09-180](domains/W09.md#w09-180) | [W09-181](domains/W09.md#w09-181) | [W09-133](domains/W09.md#w09-133) | [W09-182](domains/W09.md#w09-182) | [W09-183](domains/W09.md#w09-183) | [W09-184](domains/W09.md#w09-184) | [W09-186](domains/W09.md#w09-186) |
| 普通会话改名 | [W10-071](domains/W10.md#w10-071) | [W10-298](domains/W10.md#w10-298) | [W10-299](domains/W10.md#w10-299) | [W10-204](domains/W10.md#w10-204) | [W07-137](domains/W07.md#w07-137) | [W10-316](domains/W10.md#w10-316) | [W10-317](domains/W10.md#w10-317) | [W07-154](domains/W07.md#w07-154) |
| 归档会话改名 | [W10-290](domains/W10.md#w10-290) | [W10-304](domains/W10.md#w10-304) | [W10-305](domains/W10.md#w10-305) | [W10-237](domains/W10.md#w10-237) | [W07-142](domains/W07.md#w07-142) | [W10-322](domains/W10.md#w10-322) | [W10-323](domains/W10.md#w10-323) | [W07-159](domains/W07.md#w07-159) |
| 开启勿扰 | [W09-088](domains/W09.md#w09-088) | [W09-187](domains/W09.md#w09-187) | [W09-188](domains/W09.md#w09-188) | [W09-090](domains/W09.md#w09-090) | [W09-189](domains/W09.md#w09-189) | [W09-190](domains/W09.md#w09-190) | [W09-191](domains/W09.md#w09-191) | [W09-197](domains/W09.md#w09-197) |
| 关闭勿扰 | [W09-089](domains/W09.md#w09-089) | [W09-192](domains/W09.md#w09-192) | [W09-193](domains/W09.md#w09-193) | [W09-091](domains/W09.md#w09-091) | [W09-194](domains/W09.md#w09-194) | [W09-195](domains/W09.md#w09-195) | [W09-196](domains/W09.md#w09-196) | [W09-198](domains/W09.md#w09-198) |
| 普通会话复制 ID | [W10-062](domains/W10.md#w10-062) | [W10-292](domains/W10.md#w10-292) | [W10-293](domains/W10.md#w10-293) | [W10-201](domains/W10.md#w10-201) | [W07-136](domains/W07.md#w07-136) | [W10-310](domains/W10.md#w10-310) | [W10-311](domains/W10.md#w10-311) | [W07-153](domains/W07.md#w07-153) |
| 归档会话复制 ID | [W10-063](domains/W10.md#w10-063) | [W10-302](domains/W10.md#w10-302) | [W10-303](domains/W10.md#w10-303) | [W10-202](domains/W10.md#w10-202) | [W07-141](domains/W07.md#w07-141) | [W10-320](domains/W10.md#w10-320) | [W10-321](domains/W10.md#w10-321) | [W07-158](domains/W07.md#w07-158) |
| 查找消息 | [W12-001](domains/W12.md#w12-001) | [W12-256](domains/W12.md#w12-256) | [W12-257](domains/W12.md#w12-257) | [W12-278](domains/W12.md#w12-278) | [W07-139](domains/W07.md#w07-139)、[W07-145](domains/W07.md#w07-145) | [W07-149](domains/W07.md#w07-149) | [W07-151](domains/W07.md#w07-151) | [W07-156](domains/W07.md#w07-156)、[W07-162](domains/W07.md#w07-162) |
| 查看详情 | [W12-040](domains/W12.md#w12-040) | [W12-041](domains/W12.md#w12-041) | [W12-258](domains/W12.md#w12-258) | [W12-279](domains/W12.md#w12-279) | [W07-140](domains/W07.md#w07-140)、[W07-146](domains/W07.md#w07-146) | [W07-150](domains/W07.md#w07-150) | [W07-152](domains/W07.md#w07-152) | [W07-157](domains/W07.md#w07-157)、[W07-163](domains/W07.md#w07-163) |
| 工作计划 | [W19-511](domains/W19.md#w19-511) | [W19-679](domains/W19.md#w19-679) | [W19-682](domains/W19.md#w19-682) | [W19-514](domains/W19.md#w19-514) | [W19-010](domains/W19.md#w19-010) | [W19-685](domains/W19.md#w19-685) | [W19-688](domains/W19.md#w19-688) | [W19-013](domains/W19.md#w19-013) |
| 任务目标 | [W19-512](domains/W19.md#w19-512) | [W19-680](domains/W19.md#w19-680) | [W19-683](domains/W19.md#w19-683) | [W19-515](domains/W19.md#w19-515) | [W19-011](domains/W19.md#w19-011) | [W19-686](domains/W19.md#w19-686) | [W19-689](domains/W19.md#w19-689) | [W19-014](domains/W19.md#w19-014) |
| 子智能体 | [W19-513](domains/W19.md#w19-513) | [W19-681](domains/W19.md#w19-681) | [W19-684](domains/W19.md#w19-684) | [W19-516](domains/W19.md#w19-516) | [W19-012](domains/W19.md#w19-012) | [W19-687](domains/W19.md#w19-687) | [W19-690](domains/W19.md#w19-690) | [W19-015](domains/W19.md#w19-015) |
| 复制 Linux 恢复命令 | [W10-064](domains/W10.md#w10-064) | [W10-294](domains/W10.md#w10-294) | [W10-295](domains/W10.md#w10-295) | [W10-203](domains/W10.md#w10-203) | [W07-147](domains/W07.md#w07-147) | [W10-312](domains/W10.md#w10-312) | [W10-313](domains/W10.md#w10-313) | [W07-164](domains/W07.md#w07-164) |
| 复制 Windows 恢复命令 | [W10-065](domains/W10.md#w10-065) | [W10-296](domains/W10.md#w10-296) | [W10-297](domains/W10.md#w10-297) | [W10-291](domains/W10.md#w10-291) | [W07-148](domains/W07.md#w07-148) | [W10-314](domains/W10.md#w10-314) | [W10-315](domains/W10.md#w10-315) | [W07-165](domains/W07.md#w07-165) |
| 恢复归档确认 | [W10-072](domains/W10.md#w10-072) | [W10-306](domains/W10.md#w10-306) | [W10-307](domains/W10.md#w10-307) | [W10-205](domains/W10.md#w10-205) | [W07-144](domains/W07.md#w07-144) | [W10-324](domains/W10.md#w10-324) | [W10-325](domains/W10.md#w10-325) | [W07-161](domains/W07.md#w07-161) |
| 普通会话删除确认 | [W10-073](domains/W10.md#w10-073) | [W10-300](domains/W10.md#w10-300) | [W10-301](domains/W10.md#w10-301) | [W10-206](domains/W10.md#w10-206) | [W07-138](domains/W07.md#w07-138) | [W10-318](domains/W10.md#w10-318) | [W10-319](domains/W10.md#w10-319) | [W07-155](domains/W07.md#w07-155) |
| 归档会话删除确认 | [W10-074](domains/W10.md#w10-074) | [W10-308](domains/W10.md#w10-308) | [W10-309](domains/W10.md#w10-309) | [W10-207](domains/W10.md#w10-207) | [W07-143](domains/W07.md#w07-143) | [W10-326](domains/W10.md#w10-326) | [W10-327](domains/W10.md#w10-327) | [W07-160](domains/W07.md#w07-160) |

改名、恢复归档和永久删除在此只进入相应表单或确认步骤。复制终端恢复命令先核对目标端点和身份，无法自动复制且范围仍有效时提示手动复制（[W10-064](domains/W10.md#w10-064)）。此操作不会执行命令。菜单里的终端摘要独立于这 12 项，仅在常用区有状态时显示。桌面点击、回车、空格、手机轻点和左滑后核对分别见 [W23-027](domains/W23.md#w23-027)、[W23-365](domains/W23.md#w23-365)、[W23-366](domains/W23.md#w23-366)、[W23-028](domains/W23.md#w23-028)、[W23-364](domains/W23.md#w23-364)。

## 添加和移除常用项

前四列是**添加**，后四列是**移除**。只改草稿，保存时才写个人设置。已选项再次激活不重复添加（[W07-221](domains/W07.md#w07-221)）。允许清空常用项。默认项为工作计划、任务目标、子智能体和复制终端恢复命令。

| 操作 | 桌面点击 | Enter | Space | 手机轻点 | 桌面点击 | Enter | Space | 手机轻点 |
|---|---|---|---|---|---|---|---|---|
| 置顶会话 | [W07-173](domains/W07.md#w07-173) | [W07-324](domains/W07.md#w07-324) | [W07-325](domains/W07.md#w07-325) | [W07-197](domains/W07.md#w07-197) | [W07-174](domains/W07.md#w07-174) | [W07-326](domains/W07.md#w07-326) | [W07-327](domains/W07.md#w07-327) | [W07-198](domains/W07.md#w07-198) |
| 重命名 | [W07-175](domains/W07.md#w07-175) | [W07-328](domains/W07.md#w07-328) | [W07-329](domains/W07.md#w07-329) | [W07-199](domains/W07.md#w07-199) | [W07-176](domains/W07.md#w07-176) | [W07-330](domains/W07.md#w07-330) | [W07-331](domains/W07.md#w07-331) | [W07-200](domains/W07.md#w07-200) |
| 会话勿扰 | [W07-177](domains/W07.md#w07-177) | [W07-332](domains/W07.md#w07-332) | [W07-333](domains/W07.md#w07-333) | [W07-201](domains/W07.md#w07-201) | [W07-178](domains/W07.md#w07-178) | [W07-334](domains/W07.md#w07-334) | [W07-335](domains/W07.md#w07-335) | [W07-202](domains/W07.md#w07-202) |
| 复制会话 ID | [W07-179](domains/W07.md#w07-179) | [W07-336](domains/W07.md#w07-336) | [W07-337](domains/W07.md#w07-337) | [W07-203](domains/W07.md#w07-203) | [W07-180](domains/W07.md#w07-180) | [W07-338](domains/W07.md#w07-338) | [W07-339](domains/W07.md#w07-339) | [W07-204](domains/W07.md#w07-204) |
| 查找消息 | [W07-181](domains/W07.md#w07-181) | [W07-340](domains/W07.md#w07-340) | [W07-341](domains/W07.md#w07-341) | [W07-205](domains/W07.md#w07-205) | [W07-182](domains/W07.md#w07-182) | [W07-342](domains/W07.md#w07-342) | [W07-343](domains/W07.md#w07-343) | [W07-206](domains/W07.md#w07-206) |
| 会话详情 | [W07-183](domains/W07.md#w07-183) | [W07-344](domains/W07.md#w07-344) | [W07-345](domains/W07.md#w07-345) | [W07-207](domains/W07.md#w07-207) | [W07-184](domains/W07.md#w07-184) | [W07-346](domains/W07.md#w07-346) | [W07-347](domains/W07.md#w07-347) | [W07-208](domains/W07.md#w07-208) |
| 工作计划 | [W07-185](domains/W07.md#w07-185) | [W07-348](domains/W07.md#w07-348) | [W07-349](domains/W07.md#w07-349) | [W07-209](domains/W07.md#w07-209) | [W07-186](domains/W07.md#w07-186) | [W07-350](domains/W07.md#w07-350) | [W07-351](domains/W07.md#w07-351) | [W07-210](domains/W07.md#w07-210) |
| 任务目标 | [W07-187](domains/W07.md#w07-187) | [W07-352](domains/W07.md#w07-352) | [W07-353](domains/W07.md#w07-353) | [W07-211](domains/W07.md#w07-211) | [W07-188](domains/W07.md#w07-188) | [W07-354](domains/W07.md#w07-354) | [W07-355](domains/W07.md#w07-355) | [W07-212](domains/W07.md#w07-212) |
| 子智能体 | [W07-189](domains/W07.md#w07-189) | [W07-356](domains/W07.md#w07-356) | [W07-357](domains/W07.md#w07-357) | [W07-213](domains/W07.md#w07-213) | [W07-190](domains/W07.md#w07-190) | [W07-358](domains/W07.md#w07-358) | [W07-359](domains/W07.md#w07-359) | [W07-214](domains/W07.md#w07-214) |
| 复制终端恢复命令 | [W07-191](domains/W07.md#w07-191) | [W07-360](domains/W07.md#w07-360) | [W07-361](domains/W07.md#w07-361) | [W07-215](domains/W07.md#w07-215) | [W07-192](domains/W07.md#w07-192) | [W07-362](domains/W07.md#w07-362) | [W07-363](domains/W07.md#w07-363) | [W07-216](domains/W07.md#w07-216) |
| 恢复归档 | [W07-193](domains/W07.md#w07-193) | [W07-364](domains/W07.md#w07-364) | [W07-365](domains/W07.md#w07-365) | [W07-217](domains/W07.md#w07-217) | [W07-194](domains/W07.md#w07-194) | [W07-366](domains/W07.md#w07-366) | [W07-367](domains/W07.md#w07-367) | [W07-218](domains/W07.md#w07-218) |
| 永久删除 | [W07-195](domains/W07.md#w07-195) | [W07-368](domains/W07.md#w07-368) | [W07-369](domains/W07.md#w07-369) | [W07-219](domains/W07.md#w07-219) | [W07-196](domains/W07.md#w07-196) | [W07-370](domains/W07.md#w07-370) | [W07-371](domains/W07.md#w07-371) | [W07-220](domains/W07.md#w07-220) |

## 排序与保存

前四列是**全部操作**，后四列是**常用操作**。恢复默认只影响正在编辑的区域。

| 操作 | 桌面点击 | Enter | Space | 手机轻点 | 桌面点击 | Enter | Space | 手机轻点 |
|---|---|---|---|---|---|---|---|---|
| 进入编辑 | [W07-167](domains/W07.md#w07-167) | [W07-296](domains/W07.md#w07-296) | [W07-297](domains/W07.md#w07-297) | [W07-168](domains/W07.md#w07-168) | [W07-169](domains/W07.md#w07-169) | [W07-298](domains/W07.md#w07-298) | [W07-299](domains/W07.md#w07-299) | [W07-170](domains/W07.md#w07-170) |
| 行内上移 | [W07-225](domains/W07.md#w07-225) | [W07-300](domains/W07.md#w07-300) | [W07-301](domains/W07.md#w07-301) | [W07-372](domains/W07.md#w07-372) | [W07-238](domains/W07.md#w07-238) | [W07-312](domains/W07.md#w07-312) | [W07-313](domains/W07.md#w07-313) | [W07-379](domains/W07.md#w07-379) |
| 行内下移 | [W07-227](domains/W07.md#w07-227) | [W07-302](domains/W07.md#w07-302) | [W07-303](domains/W07.md#w07-303) | [W07-373](domains/W07.md#w07-373) | [W07-240](domains/W07.md#w07-240) | [W07-314](domains/W07.md#w07-314) | [W07-315](domains/W07.md#w07-315) | [W07-380](domains/W07.md#w07-380) |
| 恢复默认 | [W07-232](domains/W07.md#w07-232) | [W07-304](domains/W07.md#w07-304) | [W07-305](domains/W07.md#w07-305) | [W07-374](domains/W07.md#w07-374) | [W07-245](domains/W07.md#w07-245) | [W07-316](domains/W07.md#w07-316) | [W07-317](domains/W07.md#w07-317) | [W07-381](domains/W07.md#w07-381) |
| 底部取消 | [W07-233](domains/W07.md#w07-233) | [W07-306](domains/W07.md#w07-306) | [W07-307](domains/W07.md#w07-307) | [W07-375](domains/W07.md#w07-375) | [W07-246](domains/W07.md#w07-246) | [W07-318](domains/W07.md#w07-318) | [W07-319](domains/W07.md#w07-319) | [W07-382](domains/W07.md#w07-382) |
| 标题栏关闭 | [W07-235](domains/W07.md#w07-235) | [W07-308](domains/W07.md#w07-308) | [W07-309](domains/W07.md#w07-309) | [W07-376](domains/W07.md#w07-376) | [W07-248](domains/W07.md#w07-248) | [W07-320](domains/W07.md#w07-320) | [W07-321](domains/W07.md#w07-321) | [W07-383](domains/W07.md#w07-383) |
| 保存草稿 | [W07-237](domains/W07.md#w07-237) | [W07-310](domains/W07.md#w07-310) | [W07-311](domains/W07.md#w07-311) | [W07-377](domains/W07.md#w07-377) | [W07-250](domains/W07.md#w07-250) | [W07-322](domains/W07.md#w07-322) | [W07-323](domains/W07.md#w07-323) | [W07-384](domains/W07.md#w07-384) |

| 其他入口 | 全部操作 | 常用操作 |
|---|---|---|
| 鼠标拖动手柄 | [W07-231](domains/W07.md#w07-231) | [W07-244](domains/W07.md#w07-244) |
| 手机拖动手柄 | [W07-378](domains/W07.md#w07-378) | [W07-385](domains/W07.md#w07-385) |
| 手柄上移键 | [W07-226](domains/W07.md#w07-226) | [W07-239](domains/W07.md#w07-239) |
| 手柄下移键 | [W07-228](domains/W07.md#w07-228) | [W07-241](domains/W07.md#w07-241) |
| 编辑器正文 Esc | [W07-234](domains/W07.md#w07-234) | [W07-247](domains/W07.md#w07-247) |
| 标题栏按钮 Esc | [W07-386](domains/W07.md#w07-386) | [W07-387](domains/W07.md#w07-387) |
| 点击外部遮罩 | [W07-236](domains/W07.md#w07-236) | [W07-249](domains/W07.md#w07-249) |
| 远端恢复初始顺序 | [W07-394](domains/W07.md#w07-394) | [W07-397](domains/W07.md#w07-397) |
| 未确认后修改再重试 | [W07-398](domains/W07.md#w07-398) | [W07-399](domains/W07.md#w07-399) |

可用动作由会话状态和权限决定。桌面全部区超过四项才提供展开与收起，手机直接列出适用项。展开依次见 [W10-053](domains/W10.md#w10-053)、[W10-054](domains/W10.md#w10-054)、[W10-055](domains/W10.md#w10-055)，收起见 [W07-116](domains/W07.md#w07-116)、[W07-117](domains/W07.md#w07-117)、[W07-118](domains/W07.md#w07-118)。有变动时通过 [H016](api-mapping.md#h016) 保存。已确认的相同草稿不重复写入，未确认时先复核一次（[W07-291](domains/W07.md#w07-291)）。后端在菜单或勿扰设置变化时发布 [E08](api-mapping.md#e08)。页面等待在途写入结束，若收到的修订仍领先，才通过 [H015](api-mapping.md#h015) 读取（[W24-142](domains/W24.md#w24-142)）。
