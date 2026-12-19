// Synthetic loopback only. Measure rendered frames on one browser clock, excluding warm-up rows (i < 0).
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'
import { sendLiveFrame } from './live-transcript.mjs'
import assert from 'node:assert/strict'
for (let group = 1; group <= 3; group++)
  await withWorkspaceFixture(async (ctx) => {
    const { page, controls, sessionRow } = ctx
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    for (let i = -5; i < 100; i++) {
      const name = i % 2 === 0 ? 'A' : 'B'
      const data = await sessionRow('项目 ' + name)
        .locator('.thread-row')
        .evaluate(async (node, name) => {
          const start = performance.now()
          node.click()
          let title
          while (performance.now() - start < 5000) {
            await new Promise(requestAnimationFrame)
            if (!document.querySelector('.chat-header')?.innerText.includes('项目 ' + name)) continue
            title ??= performance.now() - start
            if (document.querySelector('.transcript')?.innerText.includes('项目 ' + name + ' 最近消息'))
              return { title, history: performance.now() - start }
          }
          throw Error('Missing selected row or history ' + name)
        }, name)
      console.log(JSON.stringify({ group, i, ...data }))
    }
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    for (let n = 0; n < 100 && controls.liveSelection?.scope?.target !== 'east'; n++)
      await page.waitForTimeout(20)
    assert.equal(controls.liveSelection?.scope?.target, 'east')
    for (let i = -5; i < 100; i++) {
      const mark = '[sample-' + i + ']'
      const start = await page.evaluate(() => performance.now())
      const item = {
        id: 'streamed-reply',
        type: 'agentMessage',
        status: 'inProgress',
        ...(i === -5 ? { text: mark } : { delta: mark }),
      }
      sendLiveFrame(controls, i === -5, [
        { id: 'turn', status: 'inProgress', hasActivity: true, items: [item] },
      ])
      const delta = await page.evaluate(
        async ({ mark, start }) => {
          while (performance.now() - start < 5000) {
            await new Promise(requestAnimationFrame)
            if (document.querySelector('.transcript')?.innerText.includes(mark))
              return performance.now() - start
          }
          throw Error('Missing live frame ' + mark)
        },
        { mark, start },
      )
      console.log(JSON.stringify({ group, i, delta }))
    }
    assert.equal(ctx.commandWrites.length, 0)
  })
