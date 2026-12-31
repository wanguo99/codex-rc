"""INT-016. Visit a real imported legacy connection before one deliberate H075."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import require
from candidate_controls import bound
from scripts.build.common import digest
import service_018 as service
from timing_review import change

FIXTURE = "5befc66915ee7669ebd62b7c54c4fb27bce6fe734b90bff1dacae5de22f9fa2a"

BROWSER = r"""
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { json } from 'node:stream/consumers'
const { url, password, base } = await json(process.stdin)
assert.match(url, /^https:\/\/127\.0\.0\.1:\d+$/)
const { origin, port, host } = new URL(url)
assert.ok(origin===url && Number(port)>1023 && !['7002','8001'].includes(port))
assert.match(base,/^targets\/[A-Za-z0-9_-]+$/)
const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
const browser = await chromium.launch({
 args:['--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']
})
let stage=0, actual=0, fallback=0, code=0, reconnect=0, blocked=0, errors=0
try {
 const context=await browser.newContext({ignoreHTTPSErrors:true,serviceWorkers:'block'})
 const link=url+'/api/v2/'+base
 await context.route('**/*',route=>{
   const req=route.request()
   if (new URL(req.url()).origin===url){
     if(req.method()==='GET')return route.continue()
     if(req.method()==='POST'&&req.url()===url+'/api/v2/auth/login')return route.continue()
     if(req.method()==='POST'&&req.url()===link+'/reconnect' && ++reconnect===1)return route.continue()
   }
   ++blocked
   return route.abort()
 })
 await context.routeWebSocket(u=>u.href!=='wss://'+host+'/api/v2/events', socket=>{++blocked;return socket.close()})
 const page=await context.newPage()
 page.on('pageerror',()=>++errors)
 page.setDefaultTimeout(10000)
 const button=(el,name)=>el.getByRole('button',{name,exact:true})
 stage=1
 await page.goto(url+'/login')
 await page.fill('#login-name','worker')
 await page.fill('#login-password',password)
 await page.locator('button[type=submit]').click()
 stage=2
 await button(page,'连接管理').click()
 const panel=page.getByRole('dialog',{name:'连接管理',exact:true})
 const row=panel.locator('[data-environment-id="'+base.split('/')[1]+'"]')
 await row.locator('.device-state[data-state=offline]').waitFor()
 stage=3
 const [read]=await Promise.all([page.waitForResponse(r=>r.url()===link+'/status' && r.request().method()==='GET'),button(row,'详情').click()])
 const state=await read.json()
 assert.ok(read.status()===200 && state.state==='offline' && state.errorCode==='import_verification_required')
 code=1
 const details=page.getByRole('dialog',{name:'连接详情',exact:true})
 await details.getByText(/导入后需验证此连接|连接已结束，请重新验证/).waitFor()
 const visible=await details.innerText()
 actual=Number(visible.includes('导入后需验证此连接'))
 fallback=Number(visible.includes('连接已结束，请重新验证'))
 stage=4
 await button(details,'关闭连接详情').click()
 assert.equal(reconnect,0)
 const [manual]=await Promise.all([page.waitForResponse(r=>r.url()===link+'/reconnect'&&r.request().method()==='POST'),button(row,'连接').click()])
 const sent=manual.request().postDataJSON()
 assert.deepEqual(Object.keys(sent),['operationId'])
 assert.match(sent.operationId,/^[a-f0-9-]{36}$/)
 const reply=await manual.json()
 assert.ok(manual.status()===202 && reply.operationId===sent.operationId && reply.state==='connecting')
 stage=5
 await row.locator('.device-state[data-state=online]').waitFor()
 assert.equal(reconnect,1)
 assert.equal(blocked+errors,0)
 stage=6
 process.stdout.write(sent.operationId)
} catch {
 process.exitCode=1
} finally {
 console.error('INT import-ui',stage,code,actual,fallback,reconnect,blocked,errors)
 await browser.close()
}
"""

READBACK = """
        import json
        proc=await asyncio.create_subprocess_exec(
            "node",str(Path(__file__).with_name("import-ui.mjs")),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        )
        try:
            args=json.dumps(dict(url=url,password=password,base=base)).encode()
            result,_=await asyncio.wait_for(proc.communicate(args),90)
            check(proc.returncode==0,"browser reconnect")
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        manual=await settled(client,base,"online")
        check(manual["operationId"]==result.decode(),"manual operation settled")
"""


def driver(raw):
    require(sha256(raw).hexdigest() == FIXTURE, "Review import verifier")
    return change(raw.decode(), '        manual = await reconnect(client, base, "online")', READBACK)


def run(args):
    def stage(*opts):
        lab = service.stage(*opts)
        wrapper = lab / "scripts/test_rust_import_recovery.py"
        wrapper.write_text(driver(wrapper.read_bytes()))
        (lab / "scripts/import-ui.mjs").write_text(BROWSER)
        return lab

    args.suite = ["import_recovery"]
    register = change(
        service.REGISTER,
        "driver.main()",
        """driver.OPTIONS["import_recovery"]=["--case","legacy"]
driver.main()""",
    )
    command = bound(service.command, REGISTER=register)
    launch = bound(service.run, execute=bound(service.execute, stage=stage, command=command))
    status = launch(args)
    folder = args.output
    report = json.loads((folder / "service.json").read_text())
    row = {k: v for k, v in report.items() if k not in ("suites", "results")}
    log = folder / "captures/import_recovery.log"
    traces = re.findall(
        r"^INT import-ui (\d+) ([01]) ([01]) ([01]) (\d+) (\d+) (\d+)$", log.read_text(), re.M
    )
    require(len(traces) <= 1 and (status or len(traces) == 1), "Expected one import check")
    fields = "step code expected fallback reconnect blocked errors".split()
    observation = dict(zip(fields, map(int, traces[0]), strict=True)) if traces else {}
    ok = not status and observation == dict(
        step=6, code=1, expected=1, fallback=0, reconnect=1, blocked=0, errors=0
    )
    row.update(
        observation=observation,
        accepted=ok,
        detail=digest(log),
        fixture=FIXTURE,
        selector=sha256(register.encode()).hexdigest(),
        toolImport=digest(Path(__file__)),
        driver=digest(folder / "lab/scripts/test_rust_import_recovery.py"),
        browser=digest(folder / "lab/scripts/import-ui.mjs"),
    )
    with (folder / "import-ui.json").open("x") as result:
        print(json.dumps(row, separators=(",", ":")), file=result)
    print(args.pair, observation, flush=True)
    return int(not ok)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pair", required=True, choices=("C", "D"))
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(parser.parse_args()))
