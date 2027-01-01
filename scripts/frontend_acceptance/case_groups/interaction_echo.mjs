import { check } from './check.mjs'

export async function previews(p, request) {
  const data = await p.evaluate(async (item) => {
    const { useOutgoingMessages } = await import('/src/features/operations/index.ts')
    const { ref, nextTick } = window.Vue
    const scope = { target: 'east', epoch: 'first', threadId: 'same' }
    const transcript = ref({ turns: [] })
    const state = useOutgoingMessages(
      { selected: ref(scope), transcript, chat: ref(null), inputVerified: ref(true), historyRead: ref(true) },
      ref(false),
    )
    const good = { answers: { alpha: ['答复'] } }
    const blocked = (req, value = good) => [
      !!state.previewAnswer(scope, req, value),
      !!state.previewQueued(scope, req, value),
      state.outgoing.value.length,
    ]
    const original = item.questions[0]
    const ignored = {
      secret: blocked({ ...item, questions: [{ ...original, isSecret: true }] }),
      approval: blocked({ ...item, method: 'item/commandExecution/requestApproval' }),
      structured: blocked({ ...item, method: 'item/tool/requestUserInput', blocking: true }),
      missing: blocked(item, { answers: { other: ['答复'] } }),
      multiple: blocked(item, { answers: { alpha: ['甲', '乙'] } }),
      empty: blocked(item, { answers: { alpha: [''] } }),
    }
    const quote = (question) => {
      const clear = state.previewQueued(scope, { ...item, questions: [{ ...original, question }] }, good)
      const text = state.outgoing.value.at(-1).text
      clear()
      return text
    }
    const full = quote('x'.repeat(508) + '🌿尾')
    const split = quote('x'.repeat(509) + '🌿尾')
    const lines = quote('首\r中\n尾\r\n终')
    const clear = state.previewQueued(scope, item, good)
    const snapshot = () => {
      const { type, id, text, state: status, requestKey } = state.outgoing.value.at(-1)
      return { type, id, text, state: status, requestKey }
    }
    const queued = snapshot()
    clear()
    const attempt = state.previewAnswer(scope, item, good)
    const sending = snapshot()
    attempt.refused()
    const failed = snapshot()
    const other = { ...scope, target: 'west' }
    state.previewAnswer(other, item, good).refused()
    state.previewAnswer(scope, { ...item, key: 'other' }, good).refused()
    const retry = state.previewAnswer(scope, item, good)
    const describe = () => state.outgoing.value.map((r) => [r.scope.target, r.requestKey, r.state])
    const retrying = describe()
    const operation = '00000000-0000-4000-a000-000000000017'
    retry.submitted(operation)
    transcript.value = { turns: [{ id: 't', items: [{ id: 'm', type: 'userMessage', text: sending.text }] }] }
    await nextTick()
    const provisional = [
      retry.retired(),
      state.visibleBubbles.value.filter((b) => !!b.provisionalEcho).length,
    ]
    state.updateMessage({ id: operation, state: 'confirmed' }, other)
    const elsewhere = retry.retired()
    state.updateMessage({ id: operation, state: 'confirmed' }, scope)
    const settled = [
      retry.retired(),
      describe(),
      state.visibleBubbles.value.filter((b) => !!b.provisionalEcho).length,
    ]
    return { ignored, full, split, lines, queued, sending, failed, retrying, provisional, elsewhere, settled }
  }, request)
  const body = '> 请回答alpha\n\n答复'
  check(
    'W18-526',
    [data.sending.text, data.sending.state, data.sending.requestKey],
    [body, 'submitting', 'alpha'],
  )
  check('W18-527', [data.queued.text, data.queued.state, data.queued.requestKey], [body, 'queued', 'alpha'])
  check(
    'W18-528',
    [data.full, data.split],
    ['> ' + 'x'.repeat(508) + '🌿\n\n答复', '> ' + 'x'.repeat(509) + '\n\n答复'],
  )
  check('W18-529', data.lines, '> 首 中 尾  终\n\n答复')
  const noPreview = [false, false, 0]
  check('W18-530', data.ignored.secret, noPreview)
  check('W18-531', [data.ignored.approval, data.ignored.structured], [noPreview, noPreview])
  check('W18-532', data.ignored.missing, noPreview)
  check('W18-533', data.ignored.multiple, noPreview)
  check('W18-534', data.ignored.empty, noPreview)
  const status = async (item) => {
    await p.evaluate(async (item) => window.mount('ChatItem.vue', { item, delivery: item }), item)
    const label = p.locator('.message.user .message-delivery')
    return [
      await label.getAttribute('role'),
      await label.getAttribute('aria-label'),
      await label.locator('button').count(),
      await label.locator('svg circle').count(),
    ]
  }
  check('W18-535', await status(data.queued), ['status', '已排队，等待发送', 0, 1])
  check('W18-536', await status(data.sending), ['status', '发送中', 0, 0])
  check('W18-537', await status(data.failed), ['status', '发送失败', 0, 0])
  const distinct = [
    ['west', 'alpha', 'rejected'],
    ['east', 'other', 'rejected'],
  ]
  check('W18-538', data.retrying, [...distinct, ['east', 'alpha', 'submitting']])
  check('W18-539', [data.provisional, data.elsewhere, data.settled], [[false, 1], false, [true, distinct, 1]])
}
