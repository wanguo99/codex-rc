"""Select H100 in a disposable copy of the 001 or 007 synthetic fixtures."""

from hashlib import sha256

from current_contract import RETURN_INPUTS, select_return
from current_goals import COMMON

FILES = {
    **{
        k: COMMON[k]
        for k in (
            "registry_fixture.mjs",
            "single_target.py",
            "runtime_pair.py",
            "task_fixture_pair.py",
            "task_fixture_pair.mjs",
        )
    },
    "runtime_pair_targets.py": "bf5bdd8874e75ddc9a7bd53fbdcf721e6615cebb873802c084697ff33a36a8dc",
    "plan_settings_pair.py": "05d31be9a822a48c6be752902e1e76f7411e3e55a96c59bc1837ae88a3897e4f",
    "plan_return_pair.py": "4734ad54610b1b73ee9d5d65847bacbd481539e274aca62de3c8291133f033c6",
    "plan_return_pair.mjs": RETURN_INPUTS["plan_return_pair.mjs"],
    "plan_release_pair.py": "28ceb98eb2d1350c7b171bdd1f58021d94b5c624bb579415a27159d4de937263",
    "plan_release_pair.mjs": "e0f3c635babf129ca780d2532142c23b149c4ed2bd986a447f41c3fd23806ab3",
    "plan_review_pair.py": "9dea2ff53f7c293412fa999e8fa93b469a69d8edc5411e1110696571b2a075fe",
    "plan_review_pair.mjs": "a51f0ec9e858e2ff960ab2783ff61cd1b1e017451529b08f649ca4b5ef05cba5",
}
# At b302558d the two Python launchers already contain 001's active_catalog
# changes. Pin the whole input set for each batch, even for a release-only run.
INPUTS = {"001": FILES, "007": FILES | RETURN_INPUTS}
TARGET = "b712db370ffb543cf4f0fc6b2787d0c22e2eaedb41d081b7612d3648a1872e73"

WRITES = (
    "config/value/write",
    "thread/settings/update",
    "thread/goal/set",
    "thread/goal/clear",
    "turn/start",
    "turn/steer",
)
ORDER = ("thread/resume", "thread/goal/get", "thread/unsubscribe")
METHODS = (*ORDER, "config/read", "thread/queue/list", "thread/list", "thread/read", *WRITES)

# Match the optional active-catalog readiness switch used by current_contract.select_return.
# single_target.run already supports it at 001. The complete derived files must match RETURN_INPUTS.
CALL = """        asyncio.run(
            run(
                Path(home),
                binary,
                args.narrow,
                lambda root: factory(root, args.case),
                script,
                active_catalog=active_catalog,
            )
        )"""

TASK_WRITES = """function taskWrite(url, method) {
  if (mode === 'rust' && ['plan_release_pair.mjs', 'plan_review_pair.mjs'].some(
    (name) => process.argv[1] === import.meta.dirname + '/' + name))
    return method === 'POST' && url === scope.path + '/plan-release'"""

CONFIG = """  const setting = await __response.json()
  check('INT.apply.H071',
    __response.ok() && __response.headers()['x-rc-stub'] !== 'true' &&
    __response.request().method() === 'GET' && setting.targetId === target &&
    setting.epoch === epoch && setting.writable && setting.enabled === false && !ids.length,
    '合成账号已保存开关，代次及目标吻合，尚未申请卸载')
"""

CAPTURE = f"""                import json

                methods = {METHODS!r}
                ordered = {ORDER!r}
                counts = {{k: len(host.calls(k)) for k in methods}}
                trace = [f.get("method") for f in host.frames if f.get("method") in ordered]
                summary = {{"counts": counts, "trace": trace}}
                if hasattr(host, "searches"):
                    summary.update(searches=host.searches, front=host.front)
                if hasattr(host, "saved_checks"):
                    summary.update(savedChecks=host.saved_checks)
                with Path("/r/native.json").open("x") as output:
                    json.dump(summary, output)
"""


def change(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Review changed H100 fixture anchor")
    return text.replace(old, new)


def positive(script, name):
    """Require genuine settings; never let the old Rust unavailable branch count as confirmation."""
    if name == "return":
        head = "  const [ready] = await Promise.all([page.waitForResponse(preview), activate(apply)])"
        script = change(script, head, CONFIG.replace("__response", "initial") + head)
    else:
        start = "  if (!python" + (" && !inspectOnly" if name == "release" else "") + ") {"
        end = "  await trigger.waitFor()"
        if script.count(start) != 1 or end not in script:
            raise ValueError("Review old Rust placeholder")
        prefix, rest = script.split(start)
        script = prefix + CONFIG.replace("__response", "first") + end + rest.split(end, 1)[1]
    if name == "review":
        # Only read the same receipt. Never call the separate client's manual marking endpoint.
        marker = "  const peer = await page.context().request.post("
        if script.count(marker) != 1:
            raise ValueError("Review peer boundary")
        script = script.split(marker)[0] + "})\n"
        script = change(script, "FE8.review.peer", "INT.apply.sameUnknown")
        script = change(script, "只对本次隔离操作的同号未知回执执行人工核对", "只读取同一操作的未知回执")
    elif name == "release":
        script = change(
            script,
            "  const confirmed = await apply(current, narrow)",
            "  const lost = process.env.RC_APPLY_CASE === 'lost'\n"
            "  const confirmed = await apply(current, lost)",
        )
        script = change(script, "  if (narrow) {", "  if (lost) {")
        script = change(
            script,
            "    return response.json()",
            "    if (!response.ok() || response.headers()['x-rc-stub'] === 'true') "
            "throw Error('Unverified release reply')\n    return response.json()",
        )
    return script


def add_catalog_switch(folder):
    """Bring the two 001 launchers to the exact inputs required by select_return."""
    task = folder / "task_fixture_pair.py"
    runner = folder / "plan_return_pair.py"
    body = change(task.read_text(), "description, cases):", "description, cases, *, active_catalog=False):")
    task.write_text(
        change(
            body,
            "        asyncio.run(run(Path(home), binary, args.narrow, lambda root: factory(root, args.case), script))",
            CALL,
        )
    )
    runner.write_text(
        change(runner.read_text(), '("immediate", "retry"))', '("immediate", "retry"), active_catalog=True)')
    )


def install(src, group, batch="001"):
    """Never patch a checkout, use only the synthetic fixture tree in paired.prepare's private copy."""
    if (src / ".git").exists() or group not in ("A", "B", "C", "D") or batch not in INPUTS:
        raise ValueError("Expected a temporary copy and one reviewed batch and group")
    folder = src / "scripts/frontend_acceptance"
    if sha256((src / "scripts/rust_fixture.py").read_bytes()).hexdigest() != TARGET:
        raise ValueError("Review synthetic target")
    files = INPUTS[batch]
    for name, digest in files.items():
        if sha256((folder / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Review {batch} release inputs: {name}")
    if batch == "001":
        add_catalog_switch(folder)
    select_return(folder, group, inspect_goal=True)
    if group in "CD":
        # Keep the strict two-read condition on Return and Pending. The release case itself
        # already specifies twelve goal reads for two attempts and its negative controls.
        task = folder / "task_fixture_pair.py"
        task.write_text(
            change(
                task.read_text(),
                'assert self.calls("thread/goal/get") == [THREAD, THREAD]',
                'assert self.calls("thread/goal/get") == [THREAD] * self.expected_goal_reads',
            )
        )
        web = folder / "task_fixture_pair.mjs"
        web.write_text(change(web.read_text(), "function taskWrite(url, method) {", TASK_WRITES))
        for name, kind, count in (
            ("release", "Release", 12),
            ("review", "Pending", 2),
            ("return", "Return", 2),
        ):
            py = folder / f"plan_{name}_pair.py"
            head = f"class {kind}(Config):"
            addition = "\n    require_config = True" if name != "return" else ""
            data = change(py.read_text(), head, head + f"\n    expected_goal_reads = {count}" + addition)
            if name == "release":
                data = change(
                    data,
                    'if backend == "python":',
                    'assert backend == "rust"\n        if self.require_config:',
                )
            py.write_text(data)
    for case in ("return", "release", "review"):
        script = folder / f"plan_{case}_pair.mjs"
        script.write_text(positive(script.read_text(), case))
    single = folder / "single_target.py"
    verify = '                host.verify("rust" if binary else "python")'
    single.write_text(change(single.read_text(), verify, CAPTURE + verify))
    updated = {name: sha256((folder / name).read_bytes()).hexdigest() for name in files}
    return {name: value for name, value in updated.items() if files[name] != value}
