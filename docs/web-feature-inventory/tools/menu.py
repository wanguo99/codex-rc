"""Index the repeated controls by action, input method and menu region."""

import re

from contracts import TOOLS, lines, require
from pages import text
from revision import jump
from snapshot import BASE, git

COLUMNS = ("桌面点击", "Enter", "Space", "手机轻点")
ACTIVATION = (("点击",), ("Enter",), ("Space", "空格"), ("点按", "触摸", "轻点"))
TITLES = {
    "pin": "置顶会话",
    "rename": "重命名",
    "mute": "会话勿扰",
    "copyId": "复制会话 ID",
    "search": "查找消息",
    "details": "会话详情",
    "plan": "工作计划",
    "goal": "任务目标",
    "children": "子智能体",
    "copyResume": "复制终端恢复命令",
    "unarchive": "恢复归档",
    "delete": "永久删除",
}


def button_table(index, rows, expected):
    result = ["| 操作 | " + " | ".join(COLUMNS * 2) + " |", "|---|" + "---|" * 8]
    seen = set()
    for name, cells in rows:
        require(len(cells) == 8, ("Menu row missing cells", name))
        content = []
        for i, keys in enumerate(cells):
            for key in keys:
                require(key in index and key not in seen, ("Invalid or repeated menu entry", name, key))
                trigger = index[key]["trigger"]
                require(any(s in trigger for s in ACTIVATION[i % 4]), ("Wrong activation", name, key))
                seen.add(key)
            require(keys, ("Empty menu cell", name))
            content.append("、".join(map(jump, keys)))
        result.append("| " + name + " | " + " | ".join(content) + " |")
    require(seen == expected, ("Unmatched menu entries", sorted(seen ^ expected)))
    return result


def w7(*numbers):
    return [[f"W07-{n:03d}"] for n in numbers]


def page(entries):
    index = {row["id"]: row for row in entries}
    rules = {
        row.split()[0]: set(row.split()[2:])
        for row in lines(TOOLS / "bindings.txt")
        if row.split()[1] == "@click"
    }
    source = git("show", BASE + ":frontend/src/appearance.ts").decode()
    actions = re.findall(r"'(\w+)'", source.split("const SESSION_ACTIONS = [", 1)[1].split("]", 1)[0])
    require(actions == list(TITLES), "Review SESSION_ACTIONS")
    choices = []
    keys = []
    for row in lines(TOOLS / "menu.txt"):
        code, label, *buttons = row.split()
        keys.append(code)
        label = re.sub("(Windows|Linux)", r" \1 ", label).replace("ID", " ID")
        choices.append((label, [cell.split(",") for cell in buttons]))
    require(list(dict.fromkeys(keys)) == actions and len(choices) == 20, "Incomplete menu variants")
    actions_expected = rules["SessionManagement:248"] - {"W19-016"}
    require("W19-016" in rules["SessionManagement:248"], "Missing history variant")
    additions = rules["SessionMenuEditor:164"] - {"W07-221"}
    removals = rules["SessionMenuEditor:217"]
    require("W07-221" in rules["SessionMenuEditor:164"], "Missing repeated button")
    favorites = []
    for i, title in enumerate(TITLES.values()):
        click = 173 + i * 2
        enter = 324 + i * 4
        add = w7(click, enter, enter + 1, click + 24)
        remove = w7(click + 1, enter + 2, enter + 3, click + 25)
        for cells, expected in [(add, additions), (remove, removals)]:
            require(
                all(k in expected and title in index[k]["name"] for (k,) in cells), ("Wrong shortcut", title)
            )
        favorites.append((title, add + remove))
    edit = [("进入编辑", w7(167, 296, 297, 168, 169, 298, 299, 170))]
    for i, (title, click) in enumerate(
        zip(
            ("行内上移", "行内下移", "恢复默认", "底部取消", "标题栏关闭", "保存草稿"),
            (225, 227, 232, 233, 235, 237),
            strict=True,
        )
    ):
        enter = 300 + i * 2
        edit.append(
            (title, w7(click, enter, enter + 1, 372 + i, click + 13, enter + 12, enter + 13, 379 + i))
        )
    editable = (
        rules["SessionManagement:231"]
        | rules["SessionMenuEditor:205"]
        | rules["SessionMenuEditor:229"]
        | rules["SessionMenuEditor:230"]
    )
    editable.update(
        [
            f"W07-{v:03d}"
            for v in (235, 248, 308, 309, 320, 321, 376, 383, 237, 250, 310, 311, 322, 323, 377, 384)
        ]
    )
    columns = "前四列是**全部操作**，后四列是**常用操作**。"
    return text(
        [
            "# 会话菜单入口对照",
            "",
            "[完整清单](README.md) · [主线变化](changes.md) · [交互证据](verification.md)",
            "",
            f"对照 `appearance.ts` 的 {len(actions)} 个动作和 `SessionManagement.vue` 的显示条件。"
            f"下方分开列出 {len(actions_expected)} 个动作入口、{len(additions | removals)} 个增删入口和 {len(editable)} 个编辑按钮入口。"
            "编号链接包含适用条件、对应接口和验证位置。键盘列指桌面焦点已在该按钮上。",
            "",
            "## 选择动作",
            "",
            columns + "同格有两个编号时，依次为普通和归档会话。查找和详情要求当前选择与菜单所属会话相符。"
            "两个区各按自身顺序过滤隐藏项，同一动作可以出现在两区。暂时禁用的按钮仍占用桌面全部区的显示位置。"
            "置顶仅在提供会话偏好操作时显示。归档会话隐藏勿扰、复制终端恢复命令、工作计划、任务目标和子智能体。"
            f"非归档且管理范围有效时，未接入的历史会话也可查看工作计划（{jump('W19-016')}）。任务目标和子智能体还要求已接入。",
            "",
            *button_table(index, choices, actions_expected),
            "",
            "改名、恢复归档和永久删除在此只进入相应表单或确认步骤。"
            f"复制终端恢复命令先核对目标端点和身份，无法自动复制且范围仍有效时提示手动复制（{jump('W10-064')}）。"
            "此操作不会执行命令。菜单里的终端摘要独立于这 12 项，"
            "仅在常用区有状态时显示。桌面点击、回车、空格、手机轻点和左滑后核对分别见 "
            + "、".join(jump(k) for k in ("W23-027", "W23-365", "W23-366", "W23-028", "W23-364"))
            + "。",
            "",
            "## 添加和移除常用项",
            "",
            "前四列是**添加**，后四列是**移除**。只改草稿，保存时才写个人设置。"
            f"已选项再次激活不重复添加（{jump('W07-221')}）。允许清空常用项。默认项为工作计划、任务目标、子智能体和复制终端恢复命令。",
            "",
            *button_table(index, favorites, additions | removals),
            "",
            "## 排序与保存",
            "",
            columns + "恢复默认只影响正在编辑的区域。",
            "",
            *button_table(index, edit, editable),
            "",
            "| 其他入口 | 全部操作 | 常用操作 |",
            "|---|---|---|",
            *(
                f"| {label} | {jump(f'W07-{a:03d}')} | {jump(f'W07-{b:03d}')} |"
                for label, a, b in [
                    ("鼠标拖动手柄", 231, 244),
                    ("手机拖动手柄", 378, 385),
                    ("手柄上移键", 226, 239),
                    ("手柄下移键", 228, 241),
                    ("编辑器正文 Esc", 234, 247),
                    ("标题栏按钮 Esc", 386, 387),
                    ("点击外部遮罩", 236, 249),
                    ("远端恢复初始顺序", 394, 397),
                    ("未确认后修改再重试", 398, 399),
                ]
            ),
            "",
            "可用动作由会话状态和权限决定。桌面全部区超过四项才提供展开与收起，手机直接列出适用项。"
            f"展开依次见 {jump('W10-053')}、{jump('W10-054')}、{jump('W10-055')}，"
            f"收起见 {jump('W07-116')}、{jump('W07-117')}、{jump('W07-118')}。"
            f"有变动时通过 [H016](api-mapping.md#h016) 保存。已确认的相同草稿不重复写入，未确认时先复核一次（{jump('W07-291')}）。"
            "后端在菜单或勿扰设置变化时发布 [E08](api-mapping.md#e08)。"
            f"页面等待在途写入结束，若收到的修订仍领先，才通过 [H015](api-mapping.md#h015) 读取（{jump('W24-142')}）。",
        ]
    )
