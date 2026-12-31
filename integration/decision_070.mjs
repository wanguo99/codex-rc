import assert from 'node:assert/strict'
import { EventEmitter, once } from 'node:events'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const view = process.argv[2]
const touch = view === 'touch'
const config = { viewport: touch ? { width: 390, height: 844 } : { width: 1280, height: 800 }, hasTouch: touch }
const uploads = ['first.bin', 'held.bin', 'never.bin', 'held.bin']
const file = i => ({name:uploads[i],mimeType:'application/octet-stream',buffer:Buffer.alloc(i===1 ? 131072 : (i+1)*11, 65+i)})
const details = {
  forbidden: '授权已变化，请重新登录。',
  unavailable: '工程文件上传未确认，请核对目标目录后重试。',
  network: '上传连接异常，请核对目标目录后重试。',
}
const pause = page => page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
const act = item => touch ? item.tap() : item.click()
const role = (page,name) => page.getByRole('button', { name, exact:true })
async function choose(page) {
  await act(role(page,'更多附件选项'))
  const [picker] = await Promise.all([page.waitForEvent('filechooser'),act(role(page,'上传到工程目录'))])
  return picker
}

async function exercise(ctx, row) {
  const { page, assetServer, controls, versions, commandWrites } = ctx
  row.browser = page.context().browser().version()
  page.on('pageerror', () => row.errors++)
  page.on('crash', () => row.errors++)
  ctx.updateAttention(false,undefined,false)
  await loginWorkspace(ctx)
  const enter = () => act(ctx.sessionRow('项目 A').locator('.thread-row'))
  const ready = role(page,'更多附件选项').and(page.locator(':enabled'))
  await enter()
  await ready.waitFor()
  const editor = page.getByLabel('会话消息输入')
  await editor.fill('保留测试草稿')
  const gate = Promise.withResolvers()
  const arrived = new EventEmitter()
  const base = '/api/v2/targets/east/threads/shared/'
  const target = base + 'project-files'
  const session = '/api/v2/auth/session'
  const observations = new Map()
  page.on('request', req => {
    const url = new URL(req.url())
    const op = url.pathname === base+'control' ? 'H086'
      : url.pathname.endsWith('/project-files') ? 'H101'
      : url.pathname === session && !url.search ? 'H027'
      : req.method() === 'POST' && url.pathname.endsWith('/messages') ? 'H096' : null
    if (!op) return
    const id = observations.size+1
    observations.set(req,id)
    row.trace.push([id,op,row.phase])
  })
  page.on('response', res => {
    const id=observations.get(res.request())
    if (id) row.trace.push([id,res.status(),row.phase])
  })
  page.on('requestfailed', req => {
    const id=observations.get(req)
    if (id) row.trace.push([id,0,row.phase])
  })
  const count = label => row.trace.filter(r=>r[1]===label).length
  const check = n => {
    row.counts.push([n,row.wire.length,count('H101'),count('H096'),commandWrites.length])
    assert.deepEqual(row.counts.at(-1),[n,n,n,0,0])
  }
  await page.route('**/project-files?*',route=>route.continue())
  assetServer.serveApi(async route => {
    const req=route.request()
    const url=new URL(req.url())
    const h=req.headers()
    const data=req.postDataBuffer()
    const index=row.wire.length
    const expected=[0,1,3][index]
    const version=(index===2?'b':'a').repeat(64)
    const valid=expected!==undefined && req.method()==='POST' && url.pathname===target &&
      url.searchParams.get('connectionEpoch')===String(versions.east.epoch) &&
      h['x-rc-device']==='fixture-device' && h['x-rc-project-directory-version']===version &&
      h['x-rc-file-name']===uploads[expected] && data.equals(file(expected).buffer)
    row.wire.push([row.phase,data.length,valid])
    if(index===1) {
      arrived.emit('held')
      await gate.promise
      if (row.kind==='network') return route.abort()
      const status=row.kind==='forbidden'?403:503
      return route.fulfill({status,json:{code:'HTTP_'+status,detail:details[row.kind],requestId:'00000000-0000-4000-8000-000000000070'}})
    }
    if(!valid) return route.fulfill({status:409,json:{detail:'Fixture refused'}})
    return route.fulfill({status:201,json:{name:uploads[expected],size:data.length,projectDirectoryVersion:version}})
  })
  row.phase='choose'
  const picker=await choose(page)
  row.phase='queue'
  const held=once(arrived,'held',{signal:AbortSignal.timeout(30000)})
  held.catch(()=>{})
  try {
    await picker.setFiles([0,1,2].map(file))
    await held
    await page.locator('.project-upload-progress').filter({hasText:'held.bin'}).waitFor()
    check(2)
    assert.ok(row.wire.every(r=>r[2]))
    row.steps.push('held')
  } finally {
    row.phase='reply'
    gate.resolve()
  }
  const stopped=page.getByRole('status').filter({hasText:/已完成 1\/3，已停止 · held\.bin/})
  await stopped.waitFor()
  await page.locator('.project-upload-progress').waitFor({state:'detached'})
  const text=await stopped.innerText()
  row.message=Object.keys(details).find(key=>text.includes(details[key]))??'other'
  row.draft=(await editor.inputValue())==='保留测试草稿'
  row.steps.push('stopped')
  await pause(page)
  check(2)
  row.phase='recheck'
  controls.controlStatusOverride={projectDirectoryVersion:'b'.repeat(64)}
  const identity=page.waitForResponse(res=>new URL(res.url()).pathname===session && !new URL(res.url()).search && res.request().method()==='GET')
  const scope=page.waitForResponse(async res=>{
    if(new URL(res.url()).pathname!==base+'control' || res.request().method()!=='GET' || res.status()!==200) return false
    const data=await res.json()
    return data.targetId==='east' && data.epoch===versions.east.epoch && data.thread?.id==='shared' && data.projectDirectoryVersion==='b'.repeat(64)
  })
  scope.catch(()=>{})
  const [auth]=await Promise.all([identity,page.reload()])
  row.authorized=auth.status()===200 && (await auth.json()).authenticated===true
  assert.ok(row.authorized)
  const item=ctx.sessionRow('项目 A').locator('.thread-row')
  await ready.or(item).first().waitFor()
  if(!await ready.isVisible()) await enter()
  await ready.waitFor()
  await scope
  await pause(page)
  check(2)
  row.steps.push('authorized')
  row.phase='manual'
  const fresh=await choose(page)
  check(2)
  row.phase='reselect'
  await fresh.setFiles(file(3))
  await page.getByText('已上传到工程目录 · held.bin',{exact:true}).waitFor()
  await pause(page)
  check(3)
  row.steps.push('reselected')
  row.phase='verdict'
  assert.ok(row.draft && row.message===row.kind && row.errors===0 && row.wire.every(r=>r[2]))
  const up=row.trace.filter(r=>r[1]==='H101').map(([id])=>row.trace.find(e=>e[0]===id && typeof e[1]==='number')?.[1])
  assert.deepEqual(up,[201,{forbidden:403,network:0,unavailable:503}[row.kind],201])
  row.phase='complete'
}

for (const kind of Object.keys(details)) {
  const row={kind,view,phase:'setup',trace:[],counts:[],wire:[],steps:[],errors:0,passed:false}
  try {
    await withWorkspaceFixture(ctx=>exercise(ctx,row),config)
    row.passed=true
  } catch(error) {
    row.reason=error.name==='AssertionError'?'assertion':error.name==='TimeoutError'?'timeout':'other'
    row.line=Number(error.stack?.match(/decision_070\.mjs:(\d+)/)?.[1]??0)
    process.exitCode=1
  } finally {
    console.log(JSON.stringify(row))
  }
}
