"""Exercise native account retirement, UI reconnect, dismissal and sign-out with a Goal draft."""

import re

from batch import require
from goal_flows import replace_once
import replay
from scripts.build.common import digest
import supplement_018_goal as dual

CASE = "scope-identity"
SOURCE = "9c6a03c741834fd670835f7681c8e4dd257a4fba7dbdacb77bb424bb45d13631"


def section(text, first, after, replacement):
    start = text.index(first)
    end = text.index(after, start)
    return replace_once(text, text[start:end], replacement)


def service(text):
    # Reuse the fixed FE13 retirement, transcript refusal and stale-resume attempts.
    # Retain Limits.verify_reads on both hosts even after the account has changed.
    text = section(
        text,
        "class Revoked(",
        "    beta = Limits(",
        """from fe13_account_change_pair import AccountSwitch

class Changed(Limits):
    async def advance(self, step):
        await AccountSwitch.step(self, step)
        if step == "retire":
            self.text = "reopened paired message"
            self.turns[TURN] = [{**PROPOSAL, "text": "换号后的合成方案"}]

async def run(home, narrow, binary, checks):
    alpha = Changed(home / "alpha", "permission")
    alpha.sequence = AccountSwitch.expected
""",
    )
    text = section(
        text,
        "            registered.append(",
        '        await probe("rust",',
        """            registered.append(state["targetId"])
            if host is alpha:
                alpha.api_client = client
                alpha.api_path = "targets/" + quote(state["targetId"], safe="")
                alpha.epoch = state["connectionEpoch"]
        assert len(set(registered)) == 2
""",
    )
    text = replace_once(text, "1 if revoke else 2", "4")
    start = text.index('        await probe("rust",')
    verify = text.index("        for host, count", start)
    observed = text.index("        for host in hosts:", verify)
    end = text.index("        if revoke:", observed)
    # Preserve counters on a browser failure too. Only the final marker means
    # both read whitelists and the terminal assertions were actually reached.
    from textwrap import indent

    text = (
        text[:start]
        + "        try:\n"
        + indent(text[start:verify], "    ")
        + "        finally:\n"
        + indent(text[observed:end], "    ")
        + text[verify:observed]
        + text[end:]
    )
    text = replace_once(
        text,
        'len(host.calls("thread/resume")) == 1',
        'len(host.calls("thread/resume")) == (2 if host is alpha else 1)',
    )
    text = section(
        text,
        "        if revoke:\n            checks.append",
        "    if not __debug__:",
        """        assert len(alpha.auth) == 2 and len(beta.auth) == 1
        assert all(p == {"refreshToken": False} for host in hosts for p in host.calls("account/read"))
        checks.append({"id": "INT.goal.stale.409"})

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--rust-binary", type=Path, required=True)
    args = parser.parse_args()
""",
    )
    text = section(
        text,
        "            patch.dict(os.environ,",
        "    finally:\n        if output.getvalue():",
        """            redirect_stdout(output),
        ):
            asyncio.run(run(Path(home), args.narrow, args.rust_binary.resolve(strict=True), checks))
        checks.append({"id": "INT.goal.account.native"})
""",
    )
    text = replace_once(
        text, "if not checks:", 'if not checks or checks[-1]["id"] != "INT.goal.account.native":'
    )
    return replace_once(
        text,
        "dict(result, case=args.case, summary=args.summary, serviceChecks=checks)",
        'dict(result, case="identity", serviceChecks=checks)',
    )


RECONNECT = """  await activate(button(goal, '关闭任务目标'))
  await gone(goal)
  if (narrow) await activate(button(page, '返回会话列表'))
  await showConnections()
  const card = manager.getByRole('article', { name: 'alpha', exact: true })
  await signal('offline')
  const reconnect = a.base + '/reconnect'
  allow = reconnect
  const [res] = await Promise.all([
    page.waitForResponse(reconnect), activate(button(card, '连接')),
  ])
  check('INT.goal.reconnect', res.ok() && !allow && (await res.request().headerValue('x-rc-device')) === session.deviceId &&
    writes.filter(url => url === reconnect).length === 1, '手动重接只发一次本人设备的重接请求')
  await closeConnections()
  const next = { ...a, row: row('reopened'), label: 'reopened', epoch: null }
  await next.row.waitFor()
  await signal('restored')
  const selected = await page.evaluate(() => history.state?.codexRcOpenSession?.target)
  check('INT.goal.newRow', (await next.row.getAttribute('data-thread-id')) === id &&
    !(await a.row.count()) && !(await goal.count()) && (narrow ? !selected : selected === b.target) &&
    (await clean(initial.text)) && goals(a, b), '同号新行出现，不自动重开旧会话')
  await open(next)
  const current = await savedScope()
  const fresh = await proposal()
  check('INT.goal.newAccount', next.epoch !== a.epoch && current.epoch === next.epoch &&
    current.account !== old.account && current.threadId === id && old.threadId === id &&
    fresh.text === '换号后的合成方案' && fresh.revision !== initial.revision &&
    !(await exact(goal, saved).count()) && (await clean(initial.text)) && goals(a, b, next),
    '相同目标和原生线程改变账号及代次，仅显示新方案，聊天和目标均无旧稿')
  const manual = '换号后手动关闭的合成编辑'
  await input.fill(manual)
  assert.equal(await input.inputValue(), manual)
  await activate(button(goal, '关闭任务目标'))
  await gone(goal)
  const reopened = await proposal()
  check('INT.goal.manual', reopened.text === fresh.text && reopened.revision === fresh.revision &&
    !(await exact(goal, saved).count()) && (await clean(initial.text, manual)) && goals(a, b, next, next),
    '用户主动关窗再重开，读回换号后的现行方案，未保留本次编辑')
  await activate(button(goal, '关闭任务目标'))
  await gone(goal)
  const unsent = '注销前的新消息草稿'
  await editor.fill(unsent)
  assert.equal(await editor.inputValue(), unsent)
  if (narrow) {
    await activate(button(page, '返回会话列表'))
    await activate(button(page, '展开导航侧栏'))
  }
  await activate(menu(page))
  const [loggedOut] = await Promise.all([
    page.waitForResponse(api + 'auth/logout'),
    activate(page.getByRole('menuitem', { name: '退出登录', exact: true })),
  ])
  await button(page, '登录').waitFor()
  check('INT.goal.off', loggedOut.ok() && (await loggedOut.json()).authenticated === false &&
    !(await page.locator('.workspace').count()) && await clean(manual, unsent), '主动退出，服务确认匿名，工作台撤下')
  const again = await login(page, 'admin', password, activate)
  assert.ok(again.deviceId && again.deviceId !== session.deviceId && again.user.id === session.user.id)
  await open(next)
  const latest = await proposal()
  check('INT.goal.again', latest.text === fresh.text && latest.revision === fresh.revision &&
    !(await exact(goal, saved).count()) && await clean(manual, unsent, initial.text) &&
    goals(a, b, next, next, next), '同一 Web 用户新设备重登，无旧草稿或重复目标写入')
  const n = path => writes.filter(url => url === api + path).length
  const pref = writes.filter(url => targets.some(t => url === t.base + '/preferences')).length
  const pos = writes.filter(url => targets.some(t => url.startsWith(t.path + '/reading?'))).length
  const extra = writes.length - 4 - pref - pos
  check('INT.goal.http.' + [pref, pos, extra].join('.'), extra === 0 && n('auth/login') === 2 &&
    n('auth/logout') === 1 && writes.filter(url => url === reconnect).length === 1,
    '两次登录、一次退出、一次显式重接外，仅允许合法已读及位置更新')
}

await pair(() => fixture(narrow, run, req => {
  if (readers.some(r => r.permit(req))) return true
  if (!allow || req.method() !== 'POST' || req.url() !== allow) return false
  const body = req.postDataJSON()
  if (!body.operationId || Object.keys(body).join() !== 'operationId') return false
  allow = null
  return true
}))
"""


def browser(text):
    text = section(
        text, "const entry = ", "const index = ", "import { menu } from './registry_fixture.mjs'\nlet allow\n"
    )
    text = section(text, "// Overlay H045", "async function run(", "")
    text = section(text, "  assert.ok(['preview'", "  const editor =", "")
    text = replace_once(text, "const [response] =", "const [response, session] =")
    text = section(
        text,
        "  if (entry === 'revoke')",
        "  await gone(goal)",
        """  const savedScope = async () => {
    await page.waitForFunction(() => !!history.state?.codexRcOpenSession?.account)
    return page.evaluate(() => history.state.codexRcOpenSession)
  }
  const old = await savedScope()
  assert.equal(old.epoch, a.epoch)
  await signal('retire')
""",
    )
    # An offline but still authorized target may retain a locator until
    # reverification. It may never retain visible draft text.
    text = section(
        text,
        "  // WSS can withdraw",
        "  await originalEditor.dispose()",
        """  const locator = await page.evaluate(() => history.state?.codexRcOpenSession)
  check('INT.goal.retired.' + Number(!!locator), (await clean(initial.text)) &&
    !(await originalEditor.evaluate(el => el.isConnected)) && !(await plan.count()) &&
    !(await input.count()) && goals(a) &&
    (!locator || (locator.target === a.target && locator.epoch === a.epoch &&
      !JSON.stringify(locator).includes(edit) && !JSON.stringify(locator).includes(chatDraft))),
    '换号后旧目标行、正文、输入和窗口均撤下，定位信息不能包含草稿')
""",
    )
    text = section(text, "  if (summary) {", "  await open(b)", "")
    return text[: text.index("  const readOnly =")] + RECONNECT


def prepare(src, scenarios, group):
    require(set(scenarios) == {CASE, "clients"}, "Use a separate run for account change")
    folder = src / "scripts/frontend_acceptance"
    require(digest(folder / "fe13_account_change_pair.py") == SOURCE, "Review native identity fixture")
    dual.prepare(src, ["clients", "scope-revoke"], group)
    for suffix, convert in ((".py", service), (".mjs", browser)):
        path = folder / (dual.DRIVER + suffix)
        path.write_text(convert(path.read_text()))


def assess(row, report):
    if row["case"] == "clients":
        return True
    ids = row["checks"]
    required = {
        "FE13.goalScope.targets",
        "FE13.goalScope.edit",
        "FE13.goalScope.peer",
        "FE3.account.scope",
        *(
            "INT.goal." + k
            for k in (
                "reconnect",
                "newRow",
                "newAccount",
                "manual",
                "off",
                "again",
                "alpha-alternate.4.2.0",
                "beta.1.1.0",
                "stale.409",
                "account.native",
            )
        ),
    }
    return (
        row["case"] == CASE
        and row["group"] in ("C", "D")
        and report.get("backend") == "rust"
        and report.get("case") == "identity"
        and len({"INT.goal.retired.0", "INT.goal.retired.1"} & set(ids)) == 1
        and all(ids.count(k) == 1 for k in required)
        and ids.count("FE8.H088.goal") == ids.count("FE8.H088.plan") == 5
        and sum(bool(re.fullmatch(r"INT\.goal\.http\.\d+\.\d+\.0", k)) for k in ids) == 1
        and not any(k.startswith("FE8.Rust") for k in ids)
    )


def main():
    cli = replay.parser(__doc__)
    cli.add_argument("--groups", choices=list("CD"), nargs="+", default=list("CD"))
    cli.add_argument("--engines", choices=replay.paired.ENGINES, nargs="+", default=["chromium"])
    cli.add_argument("--views", choices=("desktop", "touch"), nargs="+", default=["desktop", "touch"])
    args = cli.parse_args()
    args.cases = [CASE]
    dual.fixed(args.pins)
    return replay.run(args, cases={CASE: dual.DRIVER}, prepare_extra=prepare, assess=assess)


if __name__ == "__main__":
    raise SystemExit(main())
