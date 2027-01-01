"""Supplement a shared assertion with its exact loop input and observable output."""

from functools import cache
from importlib import import_module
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


HERE = Path(__file__).parent


@cache
def groups():
    # The empty key preserves original FE2 file names, line numbers and logs.
    result = {"": (SITES, CASES)}
    assigned = set(CASES)
    folder = HERE / "case_groups"
    names = {p.stem for p in folder.glob("*.py")} - {"__init__"}
    require(names == {p.stem for p in folder.glob("*.mjs")} - {"check"}, "Unpaired case group")
    for name in sorted(names):
        require(re.fullmatch("[a-z][a-z0-9_]*", name), f"Invalid case group {name}")
        module = import_module(f"case_groups.{name}")
        require(module.SITES and module.CASES, f"Empty case group {name}")
        require(not assigned.intersection(module.CASES), f"Duplicate cases in {name}")
        assigned.update(module.CASES)
        result[name] = module.SITES, module.CASES
    return result


def filename(group):
    return Path("case_groups", group + ".mjs") if group else Path("case-probes.mjs")


def namespace(group):
    return f"detail_{group}" if group else "detail"


def _addition(group, site):
    # Synchronous node:test callbacks cannot use await. Opt in only for a
    # synchronous, void helper so an accidentally ignored promise fails the run.
    _, call, *mode = site
    require(mode in ([], ["sync"]), "Invalid case call mode")
    expression = f"{namespace(group)}.{call}"
    if mode:
        return f"; if ({expression} !== undefined) throw Error('Expected synchronous case')"
    return f"; await {expression}"


def strip_case(path, number, line):
    if not path.startswith(HISTORY) or "detail" not in line:
        return line
    name = path.removeprefix(HISTORY).removesuffix(".test.mjs")
    for group, (sites, _) in reversed(groups().items()):
        site = sites.get(name, {}).get(number)
        if site and site[0] in line:
            line = line.removesuffix(_addition(group, site))
    return line


def _schedule_callback(lines):
    # W22-124 waits for the preceding timer before observing the next poll.
    # A uses a synchronous fixture. Only this callback needs to await the probe.
    title = "test('目录刷新采用每目标间隔并合并较晚的任务，十秒轮询仅在有效前台运行', "
    require(
        len(lines) > 321 and lines[320:322] == ["  ])", "})"],
        "Review W22-124 final assertion",
    )
    if lines[273] == title + "() => {" and lines[274].endswith(" = fixture()"):
        lines[273] = title + "async () => {"
        return
    require(
        lines[273] == title + "async (t) => {" and lines[274].endswith(" = await fixture(t)"),
        "Review W22-124 fixture callback",
    )


def _pending_read(lines):
    # The original workspace receives refreshScope itself in compileFunction.
    # Bind an abortable read to that same object. Keep the recorder, and let
    # resetSelection decide whether and when to cancel it.
    require(len(lines) > 168, "Review W22-090 test")
    if lines[168] == "  const { event, holdRead, context: c, flush } = await fixture(t)":
        return
    require(
        lines[72] == "    refreshScope: { abort: callback('abort') },"
        and lines[168] == "  const { event, context: c, flush } = fixture()",
        "Review W22-090 fixture binding",
    )
    lines[168] += (
        "; const holdRead = () => { const task = new AbortController();"
        " const record = c.refreshScope.abort;"
        " task.signal.addEventListener('abort', () => record(), { once: true });"
        " c.refreshScope.abort = () => { if (task.signal.aborted) throw Error('Repeated abort'); task.abort() } }"
    )


def add_cases(tests, *, archived=None):
    require(archived in (None, "sync", "missing-read"), "Unknown case generator")
    lab = tests.parent
    tools = lab / "tools"
    require(tests.name == "tests" and (tools / "observe.mjs").is_file(), "Missing private lab")
    changes = {}
    if len(groups()) > 1:
        shared = Path("case_groups", "check.mjs")
        (tools / shared).parent.mkdir(exist_ok=True)
        shutil.copyfile(HERE / shared, tools / shared)
    for group, (files, _) in groups().items():
        helper = tools / filename(group)
        alias = namespace(group)
        for name, sites in files.items():
            require(re.fullmatch(r"[\w/-]+", name) and not name.startswith("/"), "Invalid case path")
            path = tests / f"{name}.test.mjs"
            lines = path.read_text().splitlines()
            if group == "early_dispatch" and name == "proof-late-sync" and not archived:
                _pending_read(lines)
            if group == "early_proof" and name == "proof-late-sync" and archived != "sync":
                _schedule_callback(lines)
            for number, site in sites.items():
                guard = site[0]
                require(type(number) is int and 0 < number <= len(lines), f"Invalid site {name}:{number}")
                line = lines[number - 1]
                require(guard and guard in line, f"Review {name}:{number}")
                require(f"{alias}." not in line, "Duplicate probe")
                lines[number - 1] += _addition(group, site)
            lines.append(f"import * as {alias} from '{os.path.relpath(helper, path.parent)}'")
            path.write_text("\n".join(lines) + "\n")
            changes.setdefault(str(path.relative_to(lab)), set()).update(sites)
        shutil.copyfile(HERE / filename(group), helper)
    return {path: sorted(numbers) for path, numbers in changes.items()}


def allowed_lines(tools, group):
    path = filename(group)
    helper = tools / path
    require(helper.is_file() and helper.read_bytes() == (HERE / path).read_bytes(), "Probe changed")
    return case_lines(helper.read_text().splitlines(), group)


def case_lines(lines, group):
    # Do not accept a real ID paired with a different export or helper.
    allowed = {}
    keys = set()
    for number, text in enumerate(lines, 1):
        if text.startswith("export "):
            keys = set()
        keys.update(re.findall(r"W[0-9]{2}-[0-9]{3}", text))
        if text.strip().startswith("check("):
            allowed[number] = keys
    require(
        set().union(*allowed.values()) == groups()[group][1], f"Review registered cases in {filename(group)}"
    )
    return allowed


def read_cases(lab, meta, found):
    log = lab / "cases.jsonl"
    if not log.exists():
        return
    require(meta.get("cases") and meta["suite"] == "history", "Unexpected case log")
    tools = lab / "tools"
    locations = {"": allowed_lines(tools, "")}
    for line in log.read_text().splitlines():
        case = json.loads(line)
        key, n = case["id"], case["line"]
        group = case.get("group", "")
        require(isinstance(group, str) and group in groups(), "Unknown case group")
        if group not in locations:
            shared = Path("case_groups", "check.mjs")
            source = tools / shared
            require(source.is_file() and source.read_bytes() == (HERE / shared).read_bytes(), "Check changed")
            locations[group] = allowed_lines(tools, group)
        require(type(n) is int and key in locations[group].get(n, ()), "Invalid case")
        location = f"scripts/frontend_acceptance/{filename(group)}:{n}"
        found.setdefault(key, set()).add((lab.name, location))
