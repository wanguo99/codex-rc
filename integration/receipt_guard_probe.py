"""Add bounded observations to temporary, verified FE fixture copies. Keep all original assertions."""

from textwrap import indent

from batch import require


def once(source, old, new):
    require(source.count(old) == 1, "Unexpected FE13 probe anchor")
    return source.replace(old, new)


def record(group, name, predicate):
    return f"record({group}, '{name}', {predicate})"


def annotate(body, section, group):
    """Wrap existing predicates. Their short-circuit order and awaits stay unchanged."""
    for name, predicate in section.items():
        body = once(body, predicate, record(group, name, predicate))
    return body


DENIED = {
    "pending": "(await pending(page, a))",
    "refresh": "(await refresh(page).isEnabled())",
    "review": "(await review(page).isVisible())",
    "disabled": "(await page.locator('button.send').isDisabled())",
    "draft": "(await editor(page).inputValue()) === a.text + ' draft'",
    "unknown": """(await message(page, a).locator('.message-delivery[data-state="unknown"]').isVisible())""",
}
REJECTED = {
    "noPending": "!(await pending(page, a))",
    "noReview": "!(await review(page).count())",
    "noRefresh": "!(await refresh(page).count())",
    "draft": "(await editor(page).inputValue()) === a.text + ' draft'",
}
SWITCHED = {
    "noAlert": "!(await alert.count())",
    "noOldMessage": "!(await message(page, a).count())",
    "empty": "(await editor(page).inputValue()) === ''",
}

START = """  const diagnostic = audit.guard = { denied: {}, rejected: {}, switched: {} }
  const record = (scope, field, value) => {
    if (scope) scope[field] = value
    return value
  }
  let duringDenial
"""
# These are supplemental observations. The original joint expression is fully
# evaluated before they run, even if a previous false result skipped later reads.
AFTER = """  diagnostic.cleared = cleared
  diagnostic.refused = refused
  diagnostic.original = original
  const text = await editor(page).inputValue()
  const old = message(page, a)
  const transcript = page.locator('.chat .transcript')
  diagnostic.after = {
    distinct: a.target !== b.target && a.thread === b.thread,
    betaVisible: await transcript.getByText('beta paired message', { exact: true }).isVisible(),
    alphaVisible: await transcript.getByText('alpha paired message', { exact: true }).isVisible(),
    oldMessageInDOM: (await old.count()) > 0,
    oldMessageVisible: await old.first().isVisible(),
    anyComposerError: (await alert.count()) > 0,
    deniedVisible: await alert.filter({ hasText: '合成控制读取失败' }).first().isVisible(),
    rejectionVisible: await alert.filter({ hasText: '操作未执行。' }).first().isVisible(),
    empty: text === '',
    oldDraft: text === a.text + ' draft',
    oldText: text === a.text,
    roundsVerified: await page.evaluate(() => {
      const { rows, round } = window.receiptGuard
      return round === 8 && rows.length === 8 && rows.every((row, i) =>
        [0, 1, 2].every(j => row.reads[j]) && (i === 6 ? row.failure : row.after))
    }),
  }
  check(
    'W21-007',
    original,
"""


def guard(source):
    before, _, tail = source.partition("  const unchanged = async () =>\n")
    require(tail and "async function guard(" in before, "Missing denial guard")
    section, _, rest = tail.partition("  const probes = [")
    tail = annotate(section, DENIED, "duringDenial") + "  const probes = [" + rest
    tail = once(
        tail,
        "  const cleared = (await unchanged()) && !(await marked())",
        "  duringDenial = diagnostic.denied\n"
        "  const cleared = (await unchanged()) && record(duringDenial, 'unmarked', !(await marked()))",
    )
    prefix, _, last = tail.partition("  const refused =\n")
    conditions, _, last = last.partition("  check(\n    'W21-007',\n")
    refused = annotate(conditions, REJECTED, "diagnostic.rejected")
    switched, _, ending = last.partition(",\n    '真实控制读取后")
    require(ending and "cleared &&" in switched and "refused &&" in switched, "Missing W21-007")
    switched = annotate(switched, SWITCHED, "diagnostic.switched")
    return (
        "import { report as audit } from './registry_fixture.mjs'\n"
        + before
        + START
        + "  const unchanged = async () =>\n"
        + prefix
        + "  const refused =\n"
        + refused
        + "  const original =\n"
        + switched
        + "\n"
        + AFTER
        + "    '真实控制读取后"
        + ending
    )


MILESTONES = (
    ("opened", "  const first = await attach(ctx)"),
    ("idle", "  await until(() => first.status[0]?.state === 'idle')"),
    ("hidden", "  await panel.waitFor({ state: 'hidden' })"),
    ("directory", "  await actual"),
    ("summary", "  await report.filter({ hasText: '终端 ×1 · 前台空闲' }).waitFor()"),
    ("projected", "  assert.ok(await project(account))"),
    ("closed", "  await until(() => first.closed && changed > 0 && omitted > 0, 29000)"),
    (
        "retired",
        "  await until(async () => !(await page.locator('.ssh-terminal').count()) && !(await report.count()))",
    ),
    ("dismissed", "  await activate(button(dialog, '关闭会话管理'))"),
    ("fresh", "  await signal('fresh')"),
    ("reopened", "  const next = await attach(ctx)"),
    ("status", "  await until(() => next.status.length)"),
)


def binding(source):
    """Only fixed milestone names are added on the successful path."""
    result = "import { report as audit } from './registry_fixture.mjs'\n" + source
    result = once(
        result,
        "  const first = await attach(ctx)",
        "  const trace = audit.binding = { config: !account, steps: [] }\n  const first = await attach(ctx)",
    )
    for name, anchor in MILESTONES:
        line = anchor
        if name == "dismissed":
            # Read the menu only after the original click failed. Do not rescue or retry it.
            line = (
                "  try {\n  " + anchor + "\n"
                "  } catch (error) {\n"
                "    trace.menuVisible = await dialog.isVisible()\n"
                "    trace.closeVisible = await button(dialog, '关闭会话管理').isVisible()\n"
                "    throw error\n"
                "  }"
            )
        result = once(result, anchor, line + f"\n  trace.steps.push('{name}')")
    return result


def controlled_calls(source, case):
    """Read fixture counters on exit. Do not suppress a failed browser or service assertion."""
    message = case == "guard"
    nested = " " * (12 if message else 16)
    offset = nested + "    "
    end = (
        "\n        records.verify()"
        if message
        else '\n                host.verify("rust" if binary else "python")'
    )
    start = nested + "await probe("
    head, _, rest = source.partition(start)
    block, _, foot = rest.partition(end)
    require(block and foot and "narrow=narrow," in block, "Unexpected fixture footer")
    counters = (
        """[len(h.calls("turn/start")) for h in hosts]"""
        if message
        else "[len(host.links), len(host.sinks), sum(s.total for s in host.sinks), len(host.steps)]"
    )
    hosts = "records.verify()" if message else 'host.verify("rust" if binary else "python")'
    # Run the original verification in the same scope as before (outside patch.dict
    # for guard). On a browser failure the counts are still useful, even if the
    # original terminal fixture did not reach its required second simulated slot.
    if message:
        marker = '        with patch.dict(os.environ, {"RC_TEST_INTERACTION_PIPE":'
        head, _, prefix = head.partition(marker)
        require(prefix, "Missing fixture context")
        block = marker + prefix + start + block
        nested = " " * 8
        offset = nested + "    "
    else:
        block = start + block
    return (
        "import json as _audit_json\n"
        + head
        + nested
        + "try:\n"
        + indent(block, "    ")
        + "\n"
        + nested
        + "finally:\n"
        + offset
        + 'print(_audit_json.dumps({"nativeCounts": '
        + counters
        + "}), flush=True)\n"
        + offset
        + "verified = False\n"
        + offset
        + "try:\n"
        + offset
        + "    "
        + hosts
        + "\n"
        + offset
        + "    verified = True\n"
        + offset
        + "finally:\n"
        + offset
        + '    print(_audit_json.dumps({"serviceVerified": verified}), flush=True)'
        + foot
    )


def instrument(original):
    def text(name):
        return original[name].decode()

    copies = {
        "registry_fixture.mjs": text("registry_fixture.mjs") + "\nexport { report }\n",
        "receipt_publication_pair.mjs": guard(text("receipt_publication_pair.mjs")),
        "terminal_binding_pair.mjs": binding(text("terminal_binding_pair.mjs")),
        "receipt_targets_pair.py": controlled_calls(text("receipt_targets_pair.py"), "guard"),
        "single_target.py": controlled_calls(text("single_target.py"), "binding"),
        "runtime_pair.py": once(
            text("runtime_pair.py"),
            "    if not output:\n",
            '    if not output:\n        print(json.dumps({"emptyExit": process.returncode}), flush=True)\n',
        ),
    }
    for name, body in copies.items():
        if name.endswith(".py"):
            compile(body, name, "exec")
    return {k: v.encode() for k, v in copies.items()}
