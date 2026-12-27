import { assert, button, component, emitted, test } from './harness.mjs'

test('失效的当前模型和推理用禁用占位显示，键盘选择新值后不会选回已退出目录的项', async (t) => {
  const p = await component(t)
  const select = (name) => p.getByRole('combobox', { name, exact: true })
  const model = select('模型'),
    effort = select('推理强度'),
    profile = select('后续轮次权限模式')
  const selected = (field) =>
    field.evaluate((el) => {
      const opt = el.selectedOptions[0]
      return [opt.value, opt.text, opt.disabled]
    })
  for (const name of ['removed', 'active', null]) {
    await p.evaluate(async (model) => {
      window.writes = []
      await window.mount(
        'ModelPermissionsDialog.vue',
        {
          thread: { id: 'sample', model, reasoningEffort: 'old' },
          canChange: true,
          readModels: async () => ({
            available: true,
            items: [
              {
                model: 'active',
                defaultReasoningEffort: 'low',
                supportedReasoningEfforts: [{ reasoningEffort: 'low' }, { reasoningEffort: 'high' }],
              },
            ],
          }),
          readProfiles: async () => ({
            current: 'narrow',
            items: [
              { id: 'narrow', allowed: true },
              { id: 'full', allowed: false },
            ],
          }),
          applySettings: async (command) => window.writes.push(command),
        },
        {},
        ['close'],
      )
    }, name)
    await model.locator('option[value="active"]').waitFor({ state: 'attached' })
    if (name === 'removed') {
      // CHECK proof-late-retired-model
      assert.deepEqual(await selected(model), ['removed', 'removed（目录未提供）', true])
      assert.ok(await button(p, '应用模型').isDisabled())
      await model.press('ArrowDown')
      assert.equal(await model.inputValue(), 'active')
      assert.equal(await effort.inputValue(), 'low')
      assert.equal(await model.locator('option[value="removed"]').count(), 0)
    } else if (name === 'active') {
      // CHECK proof-late-retired-effort
      assert.deepEqual(await selected(effort), ['old', 'old（当前值，目录未提供）', true])
      await effort.press('ArrowDown')
      assert.equal(await effort.inputValue(), 'low')
      assert.equal(await effort.locator('option[value="old"]').count(), 0)
    } else {
      // CHECK proof-late-empty-model
      assert.deepEqual(await selected(model), ['', '请选择模型', false])
      assert.ok(await button(p, '应用模型').isDisabled())
      await model.press('ArrowDown')
    }
    await model.press('ArrowUp')
    // CHECK proof-late-empty-model-key
    assert.deepEqual(await selected(model), ['', '请选择模型', false])
    assert.ok(await button(p, '应用模型').isDisabled())
    assert.ok(await effort.isDisabled())
    await profile.press('ArrowUp')
    // CHECK proof-late-empty-profile-key
    assert.deepEqual(await selected(profile), ['', '请选择权限模式', false])
    assert.ok(await button(p, '应用权限模式').isDisabled())
    await button(p, '关闭').click()
    assert.deepEqual(await emitted(p), [['close']])
    assert.deepEqual(await p.evaluate(() => window.writes), [])
  }
})
