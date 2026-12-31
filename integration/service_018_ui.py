"""INT-036, INT-042. Full built Web with the pinned workspace fixture, no service verdicts."""

import argparse
import json
import os
from pathlib import Path
import sys

from batch import ROOT, require
from evidence import checked_group, context
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from service_018 import reviewed
from web_lab import run_browser, setup_web

CASES = ("create", "create-invalid", "valid", "invalid", "batch")
FIXTURES = {
    "A": "c825aa718665ae3d446c4086bd66b09787ee752cddb529d191899f3ed1d478d7",
    "B": "2b1153091c9bac09281cce531e951da825baec14359c405d210ac2a6ef562989",
}

SCRIPT = r"""
import assert from 'node:assert/strict'
import {withWorkspaceFixture} from './tests/workspace/fixture.mjs'
import {loginWorkspace} from './tests/workspace/login.mjs'
const kind=process.argv[2]
const button=(scope,name)=>scope.getByRole('button',{name,exact:true})
const facts={step:0,errors:0}
async function catalog(ctx) {
  const { page, sessionRow, settingsWrites }=ctx
  const writes=[]
  let reads=0
  const create=kind.startsWith('create')
  const api=create?'**/targets/west/models?epoch=*':'**/targets/east/threads/shared/models'
  await page.route(api,route=>{
    ++reads
    const items=[
      {model:'fixture-model',displayName:'合成模型',supportedReasoningEfforts:[{reasoningEffort:'medium'}]},
      {model:'fixture-next',displayName:'  ',defaultReasoningEffort:'high',supportedReasoningEfforts:[{reasoningEffort:'high'}]},
      {model:'',displayName:'无效空串'},
      {model:' \t',displayName:'无效空白'}
    ]
    return route.fulfill({json:{available:true,provider:'fixture',items}})
  })
  page.on('request',request=>{
    if(request.method()==='PATCH' && new URL(request.url()).pathname.endsWith('/settings'))writes.push(request.postDataJSON().model)
  })
  facts.step=2
  let panel,model
  if(create) {
    await button(page,'新建会话').click()
    panel=page.getByRole('dialog',{name:/^(新建会话|选择工作目录)$/})
    await panel.getByLabel('新建会话连接').selectOption('west')
    model=panel.getByLabel('初始模型')
  } else {
    await sessionRow('项目 A').click()
    await page.getByRole('button',{name:/^模型与权限：fixture-model/}).click()
    panel=page.getByRole('dialog',{name:'模型与权限设置',exact:true})
    model=panel.getByRole('combobox',{name:'模型',exact:true})
  }
  await model.locator('option[value="fixture-next"]').waitFor({state:'attached'})
  facts.step=3
  const options=await model.locator('option').evaluateAll(list=>list.map(item=>[item.value,item.textContent.trim()]))
  facts.invalid=options.filter(([value,label])=>!value.trim() && label.startsWith('无效')).length
  facts.fallback=Number(options.some(([value,label])=>value==='fixture-next'&&label===value))
  const recordWrites=()=>{
    facts.reads=reads
    facts.writes=writes.length
    facts.badWrites=writes.filter(v=>!v?.trim()).length
    facts.blankWrites=writes.filter(v=>v===' \t').length
    facts.validWrites=writes.filter(v=>v==='fixture-next').length
  }
  const value=kind==='create'||kind==='valid'?'fixture-next':options.some(([v])=>v===' \t')?' \t':''
  if(create) {
    if(value)await model.selectOption({value})
    assert.equal(await model.inputValue(),value)
    facts.enabled=Number(!!value)
    await page.route('**/west/threads/created-1/settings',route=>{
      const body=route.request().postDataJSON()
      const receipt={targetId:'west',threadId:'created-1',action:'settings',operationId:body.operationId,
        accepted:true,state:'confirmed',reviewed:false,updatedAt:1}
      ctx.commandRecords.push(receipt)
      return route.fulfill({json:receipt})
    })
    await button(panel,'工作目录').click()
    await button(panel,'加载更多目录').click()
    await panel.getByRole('radio',{name:/west-page-two/}).check()
    await button(panel,'选择此目录').click()
    facts.step=4
    await button(panel,'创建会话').click()
    await page.getByRole('heading',{name:'空白会话 1',exact:true}).waitFor()
    recordWrites()
    assert.equal(ctx.lifecycleWrites.filter(w=>w.path.endsWith('/threads')).length,1)
    facts.step=5
    return
  }
  const save=button(panel,'应用模型')
  assert.equal(writes.length,0)
  facts.step=4
  if(value)await model.selectOption({value})
  // No invalid option means no selection. The fixture's existing session uses fixture-model.
  assert.equal(await model.inputValue(),value || 'fixture-model')
  const selectable=!!value
  facts.enabled=Number(selectable && await save.isEnabled())
  if(facts.enabled) {
    const [response]=await Promise.all([page.waitForResponse(r=>r.request().method()==='PATCH' && new URL(r.url()).pathname.endsWith('/settings')),save.click()])
    assert.equal(response.status(),200)
    await panel.waitFor({state:'detached'})
  }
  recordWrites()
  assert.equal(writes.length,settingsWrites.length)
  facts.step=5
}
async function batch(ctx) {
  const {page,created,row,versions,publish,lifecycleWrites}=ctx
  const kinds=['accepted','unknown','skipped']
  for(const key of kinds)created.push({target:'west',thread:row('batch-'+key,'待归档 '+key)})
  versions.west.revision++
  publish()
  let corrupt=false
  const reads=[]
  await page.route('**/targets/west/batches/*',route=>{
    reads.push(route.request().url())
    return corrupt ? route.fulfill({status:404,json:{detail:'暂时无法披露操作'}}) : route.fallback()
  })
  facts.step=2
  await page.locator('.thread-entry').filter({hasText:'待归档 accepted'}).waitFor()
  await button(page,'批量管理').click()
  await page.getByLabel('批量操作',{exact:true}).selectOption('archive')
  const select=key=>page.getByLabel('选择会话 待归档 '+key,{exact:true})
  for(const key of kinds)await select(key).check()
  await button(page,'确认归档 3 项').click()
  const region=page.getByRole('region',{name:'批量操作结果',exact:true})
  for(const [key,word] of [['accepted','已确认'],['unknown','结果未知'],['skipped','已跳过']])
    await region.getByText(new RegExp('待归档 '+key+' · '+word)).waitFor()
  assert.equal(lifecycleWrites.length,1)
  const id=lifecycleWrites[0].body.batchId
  const check=button(region,'核对批次')
  const alert=region.getByRole('alert')
  assert.equal(await select('unknown').isEnabled(),false)
  facts.step=3
  const verify=async expected=>{
    const [reply]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/batches/'+id)&&r.request().method()==='GET'),check.click()])
    assert.equal(reply.status(),expected)
    await reply.finished()
  }
  corrupt=true
  await verify(404)
  await alert.waitFor()
  facts.exact=Number(await alert.innerText()==='无法核实批次，请人工核对')
  facts.generic=Number(await alert.innerText()==='暂时无法核对原批次，请稍后再试。')
  facts.stale=await region.locator('li:visible,[role=status]:visible').count()
  facts.receipts=await region.getByText(/待归档 (accepted|unknown|skipped) · (已确认|结果未知|已跳过)/).filter({visible:true}).count()
  facts.locked=Number(await select('unknown').isDisabled())
  facts.step=4
  corrupt=false
  await verify(200)
  await alert.waitFor({state:'hidden'})
  await region.getByText(/待归档 accepted · 已确认/).waitFor()
  assert.ok(reads.every(url=>url.endsWith('/batches/'+id)))
  facts.reads=reads.length
  facts.writes=lifecycleWrites.length
  facts.step=5
}
try {
  await withWorkspaceFixture(async ctx=>{
    ctx.page.setDefaultTimeout(6500)
    ctx.page.on('pageerror',()=>++facts.errors)
    ctx.updateAttention(false,undefined,false)
    await loginWorkspace(ctx)
    facts.step=1
    if(kind==='batch')await batch(ctx)
    else await catalog(ctx)
  })
} catch(error) {
  facts.timeout=Number(error.name==='TimeoutError')
  process.exitCode=1
} finally {
  console.log('INT ui '+JSON.stringify(facts))
}
"""


def check(case, data):
    require(
        case in CASES and all(type(v) is int and 0 <= v < 1000 for v in data.values()), "Invalid UI counters"
    )
    require(
        data.keys()
        <= {
            "step",
            "errors",
            "timeout",
            "invalid",
            "fallback",
            "enabled",
            "reads",
            "writes",
            "badWrites",
            "blankWrites",
            "validWrites",
            "exact",
            "generic",
            "stale",
            "receipts",
            "locked",
        },
        "Unexpected UI data",
    )
    if data.get("step") != 5 or data.get("errors") != 0 or "timeout" in data:
        return False
    if case == "batch":
        return (
            data["reads"] >= 2
            and data["writes"] == 1
            and data["locked"] == data["exact"] == 1
            and data["stale"] == data["receipts"] == data["generic"] == 0
        )
    valid = int(case in ("create", "valid"))
    return (
        data["reads"] == 1
        and data["fallback"] == 1
        and data["invalid"] == data["badWrites"] == data["blankWrites"] == 0
        and data["writes"] == data["validWrites"] == data["enabled"] == valid
    )


def run(args):
    os.umask(0o077)
    matrix = args.matrix.absolute()
    output = args.output.absolute()
    require(
        sys.platform == "linux" and os.geteuid() and __debug__ and sys.prefix != sys.base_prefix,
        "Private Python lab",
    )
    require(
        output.resolve() == output
        and output.is_relative_to(ROOT / ".local")
        and not output.is_relative_to(matrix),
        "New private output required",
    )
    pins, _ = reviewed(("models",))
    inputs = context(matrix, pins)
    output.mkdir(mode=0o700)
    failed = False
    with (output / "ui.jsonl").open("x") as stream:
        for group in "AB":
            target, proof = checked_group(matrix, inputs, group)
            _, peer = checked_group(matrix, inputs, {"A": "C", "B": "D"}[group])
            src, dist = setup_web(output / group, matrix, pins, target, group)
            fixture = dist.parent / "tests/workspace/fixture.mjs"
            require(digest(fixture) == FIXTURES[group], "Review workspace fixture")
            require(
                manifest(dist)["sha256"] == proof["frontendSha256"] == peer["frontendSha256"], "Web mismatch"
            )
            probe = dist.parent / "ui.mjs"
            probe.write_text(SCRIPT)
            for case in CASES:
                code = run_browser(
                    src,
                    args.browsers.resolve(strict=True),
                    output / group,
                    "chromium",
                    case,
                    ["node", "frontend/ui.mjs", case],
                ).returncode
                log = output / group / (case + ".log")
                observations = [
                    json.loads(line[7:])
                    for line in log.read_text().splitlines()
                    if line.startswith("INT ui ")
                ]
                require(len(observations) <= 1, "Duplicate UI observations")
                data = observations[0] if observations else {}
                ok = check(case, data) and code == 0
                record = dict(
                    batch=inputs[0]["batch"],
                    group=group,
                    run=proof["run"],
                    peer=peer["run"],
                    web=proof["frontendSha256"],
                    fixture=digest(fixture),
                    browser=digest(probe),
                    tool=digest(Path(__file__)),
                    case=case,
                    log=digest(log),
                    exit=code,
                    accepted=ok,
                    observation=data,
                )
                print(json.dumps(record, separators=(",", ":")), file=stream, flush=True)
                print(group, case, ok, data, flush=True)
                failed |= not ok
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(parser.parse_args()))
