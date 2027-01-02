"""019 H101. Distinguish XHR dispatch from actual bytes delivered on independent loopback sockets."""

from pathlib import Path

from batch import require
from candidate_controls import bound
import decision_070 as base
from goal_flows import replace_once
from scripts.build.common import digest

JOBS = ("forbidden", "denied", "unavailable", "network", "partial")
WATCH = """
  row.sends=[]
  row.received=[]
  const sockets = new Map()
  const incoming = []
  const requests = channel('http.server.request.start')
  function receive({request,response}) {
    if (!request.url.includes('/project-files?')) return
    const socket=request.socket
    if (!sockets.has(socket)) sockets.set(socket,sockets.size+1)
    incoming.push({number:sockets.get(socket),response})
  }
  requests.subscribe(receive)
  page.once('close',()=>requests.unsubscribe(receive))
  await page.addInitScript(()=>{
    const send=XMLHttpRequest.prototype.send
    XMLHttpRequest.prototype.send=function(payload) {
      if (payload instanceof File) console.log('INT070 XHR '+payload.size)
      return send.apply(this,arguments)
    }
  })
  page.on('console', message=>{
    const found=/^INT070 XHR (\\d+)$/.exec(message.text())
    if (found) row.sends.push(Number(found[1]))
  })
"""
WIRE = """
    const {number,response}=incoming[index]
    const match=uploads.findIndex((n,i)=>n===h['x-rc-file-name'] && data.equals(file(i).buffer))
    row.received.push([number,match,h['x-rc-project-directory-version']==='a'.repeat(64)?1:2])
"""
PARTIAL = """
      if (row.kind==='partial') {
        response.writeHead(200,{'Content-Length':100,'Content-Type':'application/json'})
        await new Promise(resolve=>response.write('{"name":',resolve))
        return route.abort()
      }
"""


def instrument():
    require(
        digest(base.SCRIPT) == "cd45250254af684c400c6d3d6d3cae7f856a60613dbd92fb027b1d1ab08af9a6",
        "Review first input",
    )
    code = "import { channel } from 'node:diagnostics_channel'\n" + base.SCRIPT.read_text()
    for old, new in (
        ("  unavailable:", "  denied: 'SSH 用户无权写入此工程目录。',\n  unavailable:"),
        (
            "for (const kind of Object.keys(details))",
            "for (const kind of [...Object.keys(details),'partial'])",
        ),
        ("  row.browser =", WATCH + "  row.browser ="),
        ("    const expected=[0,1,3][index]", WIRE + "    const expected=[0,1,3][index]"),
        (
            "      const status=row.kind==='forbidden'?403:503",
            PARTIAL + "      const status=row.kind==='unavailable'?503:403",
        ),
        ("row.message===row.kind", "row.message===(row.kind==='partial'?'network':row.kind)"),
        ("row.trace.find(e=>e[0]===id", "row.trace.findLast(e=>e[0]===id"),
        (
            "{forbidden:403,network:0,unavailable:503}",
            "{forbidden:403,denied:403,network:0,partial:0,unavailable:503}",
        ),
        ("  row.phase='complete'", "  assert.deepEqual(row.sends,[11,131072,44])\n  row.phase='complete'"),
    ):
        code = replace_once(code, old, new)
    return code.encode()


def execute(matrix, folder, browsers, journal):
    script = folder / base.SCRIPT.name
    with script.open("xb") as fd:
        fd.write(instrument())
    source = digest(Path(base.__file__))
    require(
        source == "d0907e973c978188c518bc4711c8a737bcfff5bad8ab6986dc11f9518b5a5605", "Changed first driver"
    )
    journal.data.update(original=source)
    bound(base.execute, SCRIPT=script, JOBS=JOBS, __file__=__file__)(matrix, folder, browsers, journal)


if __name__ == "__main__":
    raise SystemExit(bound(base.main, execute=execute)())
