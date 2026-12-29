import assert from 'node:assert/strict'
import test from 'node:test'
import { allowsCustom, assembleAnswers, validAnswer } from '../src/domain/questionAnswers.ts'

const fixed = { id: 'colour', question: '颜色', options: [{ label: '蓝' }, { label: '绿' }] }
const text = { id: 'note', question: '备注' }

test('W18-342–349 an issuer controls free text and the editor preserves an accepted original', () => {
  assert.equal(allowsCustom(fixed), false)
  assert.equal(allowsCustom(text), true)
  assert.equal(allowsCustom({ ...fixed, isOther: true }), true)
  assert.equal(validAnswer(fixed, '蓝'), true)
  assert.equal(validAnswer(fixed, ' 蓝 '), false)
  assert.equal(validAnswer({ ...fixed, isOther: true }, ' 备注 '), true)
  assert.equal(validAnswer(text, ' \t\n'), false)
  assert.equal(validAnswer(text, 'x'.repeat(8000)), true)
  assert.equal(validAnswer(text, 'x'.repeat(8001)), false)
})

test('W18-390/392 assemble a single complete answer in issued order without unrequested fields', () => {
  const group = [fixed, text]
  assert.equal(assembleAnswers(group, { note: '已填写' }), null)
  assert.equal(assembleAnswers(group, { colour: '蓝', note: '  ' }), null)
  assert.equal(assembleAnswers(group, { colour: '蓝', note: 'x'.repeat(8001) }), null)
  assert.equal(assembleAnswers(group, { colour: '旧选项', note: '已填写' }), null)
  const answer = assembleAnswers(group, { note: '  保留  ', other: '忽略', colour: '绿' })
  assert.deepEqual(Object.keys(answer), ['colour', 'note'])
  assert.deepEqual(answer, { colour: ['绿'], note: ['  保留  '] })
  assert.deepEqual(assembleAnswers([{ ...text, id: '__proto__' }], { ['__proto__']: '已填写' }), {
    ['__proto__']: ['已填写'],
  })
})
