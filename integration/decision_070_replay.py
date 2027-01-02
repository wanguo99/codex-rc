"""019 INT-070. Observe the visible recovery surface and the anonymous-to-authorized transition."""

from candidate_controls import bound
import decision_070 as base
import decision_070_controls as controls
from goal_flows import replace_once

JOBS = (*controls.JOBS, "relogin")
LOGIN = """
  if (row.kind==='relogin') {
    const outer = url => url.pathname===session && !url.search
    const anonymous = route => route.fulfill({json:{authenticated:false,sharedLogin:true}})
    await page.route(outer,anonymous)
    const [first] = await Promise.all([identity,page.reload()])
    row.anonymous=first.status()===200 && (await first.json()).authenticated===false
    assert.ok(row.anonymous)
    const user=page.getByLabel('用户名',{exact:true})
    await user.waitFor()
    check(2)
    assert.equal(await editor.isVisible(),false)
    await user.fill('fixture')
    await page.getByLabel('密码',{exact:true}).fill('synthetic-fixture')
    await page.unroute(outer,anonymous)
    const again=page.waitForResponse(res=>outer(new URL(res.url())) && res.request().method()==='GET')
    const login=page.waitForResponse(res=>new URL(res.url()).pathname==='/api/v2/auth/login' && res.request().method()==='POST')
    const [restored,signed]=await Promise.all([again,login,act(role(page,'登录'))])
    row.signed=signed.status()===200 && (await signed.json()).authenticated===true
    assert.ok(row.signed)
    auth=restored
  } else {
    ;[auth]=await Promise.all([identity,page.reload()])
  }
"""
VISIBLE = """
  const either=ready.or(item)
  await either.filter({visible:true}).first().waitFor()
  row.surface=[await either.count(),await either.first().isVisible(),await ready.isVisible()]
"""


def instrument():
    code = controls.instrument().decode()
    for old, new in (
        ("[...Object.keys(details),'partial']", "[...Object.keys(details),'partial','relogin']"),
        ("detail:details[row.kind]", "detail:details[row.kind==='relogin'?'forbidden':row.kind]"),
        ("  const [auth]=await Promise.all([identity,page.reload()])", "  let auth" + LOGIN),
        ("  await ready.or(item).first().waitFor()", VISIBLE),
        (
            "row.kind==='partial'?'network':row.kind",
            "row.kind==='partial'?'network':row.kind==='relogin'?'forbidden':row.kind",
        ),
        ("{forbidden:403,denied:403,", "{forbidden:403,relogin:403,denied:403,"),
    ):
        code = replace_once(code, old, new)
    return code.encode()


if __name__ == "__main__":
    execute = bound(controls.execute, instrument=instrument, JOBS=JOBS, __file__=__file__)
    raise SystemExit(bound(base.main, execute=execute)())
