// Cold first-use complement to the geometry probe. Observe focus before
// any fill, click or key operation could move it into the answer field.
import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { parseArgs } from 'node:util'

const { values } = parseArgs({ options: { frontend: { type: 'string' } } })
assert.ok(values.frontend)
const load = (name) => import(pathToFileURL(resolve(values.frontend, 'tests', name + '.mjs')).href)
const { engine } = await load('fixture-browser')
const { withWorkspaceFixture } = await load('workspace/fixture')
const { loginWorkspace } = await load('workspace/login')
const { presentQuestions } = await load('workspace/question-cards')
const checks = []
for (const blocking of [true, false]) {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      page.setDefaultTimeout(5000)
      let modules = 0
      page.on('request', (request) => {
        if (/\/assets\/QuestionEditor-[^/]+\.js$/.test(request.url())) modules++
      })
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      presentQuestions(
        ctx,
        [{ id: 'scope', header: '范围', question: '核对范围', isOther: true, options: [] }],
        blocking,
      )
      const dock = page.locator('.interaction-window-stack')
      await dock.getByRole('button', { name: '输入', exact: true }).tap()
      const input = dock.getByPlaceholder('输入其他操作或答案')
      await input.waitFor()
      const focused = await input.evaluate((el) => document.activeElement === el)
      assert.deepEqual([ctx.commandWrites, ctx.windowWrites, ctx.interactionWrites], [[], [], []])
      checks.push({ engine, blocking, focused, modules })
    },
    { hasTouch: true, viewport: { width: 390, height: 844 } },
  )
}
console.log(JSON.stringify(checks))
assert.deepEqual(
  checks.map((r) => r.focused),
  [true, true],
  'The first gesture must focus each answer field',
)
