"""Supplement a shared assertion with its exact loop input and observable output."""

import json
import os
import re
from pathlib import Path
import shutil

from matrix import HISTORY, require


# An exact source line in the private replay. Original CHECKs stay unchanged.
SITES = {
    "refresh-menu-editor": {
        70: (
            "ids(editor)",
            "item(ctx, mobile ? 'tap' : 'click', id, label, true, await ids(editor), selected)",
        ),
        83: (
            "neighbor",
            "item(ctx, mobile ? 'tap' : 'click', id, label, false, await ids(editor), selected)",
        ),
    },
    "review/review-editor-keys": {
        90: ("start(), opened", "edit(ctx, common, method, 'open', personal, writes)"),
        92: ("move('下移')", "edit(ctx, common, method, 'down', personal, writes)"),
        94: ("move('上移')", "edit(ctx, common, method, 'up', personal, writes)"),
        98: ("的默认顺序", "edit(ctx, common, method, 'defaults', personal, writes)"),
        100: ("discard(button", "edit(ctx, common, method, 'cancel', personal, writes)"),
        104: ("discard(button", "edit(ctx, common, method, 'close', personal, writes)"),
        116: ("ctx.commandWrites", "edit(ctx, common, method, 'save', personal, writes)"),
        153: ("selected.length", "item(ctx, key, id, label, true, await ids(editor), selected)"),
        166: ("focused(next", "item(ctx, key, id, label, false, await ids(editor), selected)"),
    },
    "system-appearance": {
        234: ("position + delta", "field(label, delta < 0 ? 'up' : 'down', await order(), position, delta)"),
        244: (")", "field(label, 'hide', await order())"),
        250: (".at(-1)", "field(label, 'show', await order())"),
    },
    "system-notify-preferences": {
        55: ("follow.isChecked", "preference(personal, key, 'follow', next, await follow.isChecked())"),
        59: (
            "category.isChecked",
            "preference(personal, key, types[categories.indexOf(category)], !next, await category.isChecked())",
        ),
    },
    "review/review-workspace-click": {
        70: ("[0, true], mode)", "propagation(ctx, mode, result)"),
        97: ("[true, 0], selector)", "outer(ctx, selector)"),
        147: (")", "selection(ctx, where, before)"),
        196: (")", "control(ctx, sample, reached)"),
    },
    "system-guide": {
        156: (")", "tutorial(p, name, label, trigger, card, traffic)"),
    },
    "system-pwa-cache": {
        90: ("[...stored.keys()]", "install(path, calls, stored)"),
        152: ("[...stored.keys()]", "navigate(path, suffix, calls, stored)"),
    },
    "system-pwa-notices": {
        209: ("])", "reuse(path, calls, sample)"),
        222: ("])", "launch(origin, fresh.calls, ticket, sample)"),
    },
}

CASES = {
    *(f"W07-{n}" for n in [*range(173, 221), *range(296, 378), *range(379, 385)]),
    *(
        f"W24-{n:03}"
        for n in [
            *range(61, 97),
            *range(294, 334),
            *range(494, 508),
            *range(516, 529),
            *range(537, 549),
            *range(556, 563),
        ]
    ),
    *(f"W07-{n}" for n in [*range(400, 405), 407, 409, *range(410, 426)]),
    *(f"W24-{n}" for n in [351, 370, 371, 427, 428, 436]),
}


def strip_case(path, number, line):
    if not path.startswith(HISTORY):
        return line
    name = path.removeprefix(HISTORY).removesuffix(".test.mjs")
    site = SITES.get(name, {}).get(number)
    if not site or site[0] not in line:
        return line
    return line.removesuffix(f"; await detail.{site[1]}")


def add_cases(tests):
    lab = tests.parent
    tools = lab / "tools"
    require(tests.name == "tests" and (tools / "observe.mjs").is_file(), "Missing private lab")
    helper = tools / "case-probes.mjs"
    changes = {}
    for name, sites in SITES.items():
        path = tests / f"{name}.test.mjs"
        lines = path.read_text().splitlines()
        for number, (guard, call) in sites.items():
            line = lines[number - 1]
            require(guard in line, f"Review {name}:{number}")
            require("await detail." not in line, "Duplicate probe")
            lines[number - 1] += f"; await detail.{call}"
        lines.append(f"import * as detail from '{os.path.relpath(helper, path.parent)}'")
        path.write_text("\n".join(lines) + "\n")
        changes[str(path.relative_to(lab))] = sorted(sites)
    shutil.copyfile(Path(__file__).with_name(helper.name), helper)
    return changes


def read_cases(lab, meta, found):
    log = lab / "cases.jsonl"
    if not log.exists():
        return
    helper = lab / "tools/case-probes.mjs"
    require(meta.get("cases") and meta["suite"] == "history", "Unexpected case log")
    require(helper.read_bytes() == Path(__file__).with_name(helper.name).read_bytes(), "Probe changed")
    lines = helper.read_text().splitlines()
    # Reject a valid ID paired with a different branch's check line.
    allowed = {}
    group = set()
    for number, text in enumerate(lines, 1):
        if text.startswith("export "):
            group = set()
        group.update(re.findall(r"W[0-9]{2}-[0-9]{3}", text))
        if text.strip().startswith("check("):
            allowed[number] = group
    require(set().union(*allowed.values()) == CASES, "Review registered cases")
    for line in log.read_text().splitlines():
        case = json.loads(line)
        key, n = case["id"], case["line"]
        require(type(n) is int and key in allowed.get(n, ()), "Invalid case")
        location = f"scripts/frontend_acceptance/{helper.name}:{n}"
        found.setdefault(key, set()).add((lab.name, location))
