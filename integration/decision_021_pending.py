"""INT-069/081. Probe B with the 021 assets and the same H091 controls plus question and popup surfaces."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, read_pins, require
from browser_shutdown import stage
from candidate_controls import bound
import decision_069 as previous
from evidence import checked_group, context
from goal_flows import replace_once
from message_states import unique
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from verify_matrix import checked
from web_lab import run_browser

PINS = ROOT / "integration/batches/021.json"
PIN_SHA = "36fcd157fefad5bbe4c01a0d948606fa5bf453886d2d03e98241abfd5e96dc67"
BATCH = "3f271fe1055a4476a0ba22fd4f73f9f6"
PREVIOUS = "eb6ad187cf9ee05962ce700911caafaeb5667087577a8ff7647302505df41d16"
CASES = {"approval": ("503", "404"), "question": ("503", "404"), "popup": ("503",)}
FIXTURES = ("interaction-denial.mjs", "fixture.mjs", "fixture-assets.mjs", "login.mjs")


def question(body):
    # A choice in this two-option blocking question is a direct answer. Do not select one while enabled.
    for before, after in (
        ("await loginWorkspace(ctx)", "controls.questionMode = true\n        await loginWorkspace(ctx)"),
        ("name:'拒绝',exact:true", "name:/^结束测试/"),
        ("const summary = card.locator('details > summary')", ""),
        ("card.getByText('echo fixture', {exact:true})", "card.getByText('请选择合成选项', {exact:true})"),
        ("card.getByText('模拟交互', {exact:true})", "card.getByRole('button',{name:/^继续测试/})"),
        ("if (!(await card.locator('details[open]').count())) await activate(summary)", ""),
        ("'合成审批'", "'合成问答'"),
    ):
        body = replace_once(body, before, after)
    return body


def popup(body):
    # An automatic popup may open on login. Publish only after targeting the correct chat and editing
    # its ordinary draft. A focused composer would otherwise collapse the popup under observation.
    for before, after in (
        ("autoInteractionPopup:false", "autoInteractionPopup:true"),
        (".reader-inline-interaction", ".interaction-window-stack"),
        (
            "await loginWorkspace(ctx)",
            "ctx.updateAttention(false,undefined,false)\n        await loginWorkspace(ctx)",
        ),
        ("        await input.fill(western)", ""),
        (
            "        const first = page.waitForResponse(r => h091(r.request()))\n        await select(west,'west')",
            """        await select(west,'west')
        await text.waitFor()
        await input.fill(western)
        const first = page.waitForResponse(r => h091(r.request()))
        ctx.updateAttention(true)""",
        ),
        (
            "        const original = await checked(await first)",
            """
        async function expand() {
          const button = panel.getByRole('button',{name:/展开待处理交互/})
          await button.or(ready).first().waitFor()
          if (await button.isVisible()) await (mobile ? button.tap() : button.click())
        }
        const original = await checked(await first)
        await expand()""",
        ),
        ("存在待核对操作，请先核对原操作结果。", "请求或操作结果待核对。"),
        ("          await ctx.showSessionList()\n        }", "        }"),
        ("west.getByRole('button',{name:'快捷处理 项目 B'", "page.getByRole('button',{name:'查看待处理交互'"),
        (
            "        assert.equal(await checked(renewed),original)",
            "        assert.equal(await checked(renewed),original)\n        await expand()",
        ),
        (
            "        info.step='east'",
            """
        await activate(panel.getByRole('button',{name:'关闭待处理交互',exact:true}))
        await panel.waitFor({state:'detached'})
        info.step='east'""",
        ),
        (
            "        await ready.waitFor()\n        info.westDraft",
            "        await input.waitFor()\n        info.westDraft",
        ),
    ):
        body = replace_once(body, before, after)
    return body


def scripts():
    require(digest(PINS) == PIN_SHA and digest(Path(previous.__file__)) == PREVIOUS, "Review changed inputs")
    current = read_pins(PINS)[FE]
    for file in FIXTURES:
        path = "rust-frontend/tests/workspace/" + file
        require(
            git(ROOT, "show", current + ":" + path)
            == git(ROOT, "show", read_pins(previous.web.PINS)[FE] + ":" + path),
            "Changed 021 fixture",
        )
    approval = previous.scripts()["control"]
    return {
        "approval": approval,
        "question": question(approval.decode()).encode(),
        "popup": popup(approval.decode()).encode(),
    }


def inputs(kinds):
    require(
        kinds and len(set(kinds)) == len(kinds) and set(kinds) <= CASES.keys(), "Unknown or duplicate input"
    )
    return [("B", kind + "-" + status, "chromium", "mixed") for kind in kinds for status in CASES[kind]]


def receipt(folder, name, script, code):
    kind, status = name.split("-")
    path = folder / (name + ".log")
    require(path.resolve() == path and type(code) is int and code in (0, 1), "Unexpected run")
    text = path.read_text()
    data = previous.parse(status, text, code)
    for row in data["observations"]:
        detail = row["detail"]
        if kind == "question":
            for source, target in (("command", "prompt"), ("reason", "firstChoice")):
                if source in detail:
                    detail[target] = detail.pop(source)
    if code:
        data.update(lines=[int(s) for s in re.findall(r"pending-\w+\.mjs:(\d+):\d+\)", text)])
    return dict(data, exit=code, log=digest(path), script=sha256(script).hexdigest())


def source(matrix):
    pins = read_pins(PINS)
    frame = context(matrix, pins)
    require(frame[0]["batch"] == BATCH, "Unexpected matrix")
    target, proof = checked_group(matrix, frame, "B")
    return target, dict(
        pins=pins,
        batch=BATCH,
        groups={"B": {k: proof[k] for k in ("run", "frontendSha256", "binarySha256")}},
        runner=digest(Path(__file__)),
        fixtureBase=PREVIOUS,
        serviceStarted=False,
    )


def execute(matrix, folder, browsers, journal):
    probes = scripts()
    target, info = source(matrix)
    journal.data.update(info)
    journal.phase = "prepare"
    journal.save("running")
    web = info["groups"]["B"]["frontendSha256"]
    with TemporaryDirectory(dir=folder) as tmp:
        src = stage(Path(tmp), target, matrix, info["pins"])
        dist = src / "rust-frontend/dist"
        tests = src / "rust-frontend/tests/workspace"
        for file in FIXTURES:
            require(
                (tests / file).read_bytes()
                == git(ROOT, "show", info["pins"][FE] + ":rust-frontend/tests/workspace/" + file),
                "Changed staged tests",
            )
        for kind, probe in probes.items():
            with (tests / f"pending-{kind}.mjs").open("xb") as f:
                f.write(probe)
        for key in journal.keys:
            _, name, engine, _ = key
            kind, status = name.split("-")
            journal.phase = "probe"
            journal.emit(key, "started")
            script = tests / f"pending-{kind}.mjs"
            require(
                manifest(dist)["sha256"] == web and script.read_bytes() == probes[kind],
                "Changed browser input",
            )
            pattern = "^(?:" + "|".join(previous.SUITES[status]) + ")$"
            cmd = [
                "node",
                "--test",
                "--test-concurrency=1",
                "--test-reporter=tap",
                "--test-name-pattern=" + pattern,
                str(script),
            ]
            proc = run_browser(src, browsers, folder, engine, name, cmd)
            try:
                fields = receipt(folder, name, probes[kind], proc.returncode)
            except (ValueError, KeyError, TypeError):
                fields = dict(
                    state="invalid-report", exit=proc.returncode, log=digest(folder / (name + ".log"))
                )
            journal.emit(key, **fields)
            print(name, fields["state"], flush=True)
        require(manifest(dist)["sha256"] == web, "Changed Web")


def export(matrix, folder, kinds):
    probes = scripts()
    _, meta = source(matrix)
    run = checked(folder / "run.json")
    attempt = run["attempt"]
    keys = inputs(kinds)
    require(
        re.fullmatch("[0-9a-f]{32}", attempt)
        and run["phase"] == "complete"
        and all(run[k] == v for k, v in meta.items())
        and run["inputs"] == list(map(list, keys)),
        "Wrong attempt",
    )
    ledger = folder / "attempts.jsonl"
    records = iter(json.loads(line, object_pairs_hook=unique) for line in ledger.read_bytes().splitlines())
    rows = []
    for group, name, engine, view in keys:
        label = dict(group=group, case=name, engine=engine, view=view)
        fields = dict(label, attempt=attempt, phase="probe")
        require(next(records, None) == dict(fields, state="started"), "Missing start")
        raw = next(records, {})
        verified = receipt(folder, name, probes[name.split("-")[0]], raw["exit"])
        require(raw == dict(fields, **verified), "Changed result")
        rows.append(dict(label, **verified))
    state = "finished" if all(r["state"] == "passed" for r in rows) else "failed"
    require(next(records, None) is None and run["state"] == state, "Changed run")
    return dict(
        meta,
        attempt=attempt,
        source=digest(folder / "run.json"),
        journal=digest(ledger),
        state=state,
        rows=rows,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--kinds", nargs="+", choices=CASES, default=list(CASES))
    args = parser.parse_args()
    root = args.matrix.resolve(strict=True)
    out = args.output.absolute()
    run = bound(previous.web.run, inputs=lambda _: inputs(args.kinds), execute=execute)
    status = run(root, out, (Path.home() / ".cache/ms-playwright").resolve(strict=True), ["chromium"])
    data = export(root, out, args.kinds)
    with (out / "pending.json").open("x") as f:
        print(json.dumps(data, sort_keys=True, indent=2), file=f)
    raise SystemExit(status)
