import assert from 'node:assert/strict'

export async function assertLiveTranscript(page, liveSelection, eventSocket) {
  assert.equal(await page.locator('.turn-completion').count(), 0)
  await page.waitForFunction(() => !!document.querySelector('.transcript .message'))
  // The fixture HTTP history intentionally contains no streamed item. Only
  // the selected authenticated WSS subscription can make it visible.
  assert.ok(liveSelection && liveSelection.scope?.target === 'east')
  const streamReply = (reset, turns) =>
    eventSocket.send(
      JSON.stringify({
        type: 'transcript.live',
        schemaVersion: 2,
        subscription: liveSelection.subscription,
        targetId: liveSelection.scope.target,
        epoch: liveSelection.scope.epoch,
        threadId: liveSelection.scope.threadId,
        reset,
        turns,
      }),
    )
  const liveTurn = { id: 'turn', status: 'inProgress', hasActivity: true, items: [] }
  streamReply(true, [
    {
      ...liveTurn,
      items: [{ id: 'streamed-reply', type: 'agentMessage', status: 'inProgress', text: '实时输出第一行' }],
    },
  ])
  const streamed = page.locator('.transcript .message.agent').filter({ hasText: '实时输出第一行' })
  await streamed.waitFor()
  assert.equal(await streamed.count(), 1)
  streamReply(false, [
    {
      ...liveTurn,
      items: [
        { id: 'streamed-reply', type: 'agentMessage', status: 'inProgress', delta: '\n实时输出第二行' },
      ],
    },
  ])
  await streamed.getByText('实时输出第二行', { exact: false }).waitFor()
  assert.equal(await streamed.count(), 1)
  assert.match(await streamed.innerText(), /实时输出第一行[\s\S]*实时输出第二行/)
  // A late patch from another selection must not be rendered.
  eventSocket.send(
    JSON.stringify({
      type: 'transcript.live',
      schemaVersion: 2,
      subscription: liveSelection.subscription - 1,
      targetId: 'east',
      epoch: liveSelection.scope.epoch,
      threadId: liveSelection.scope.threadId,
      reset: false,
      turns: [{ ...liveTurn, items: [{ id: 'streamed-reply', type: 'agentMessage', delta: '不应该显示' }] }],
    }),
  )
  await page.waitForTimeout(100)
  assert.equal(await page.getByText('不应该显示', { exact: false }).count(), 0)
  streamReply(false, [
    {
      ...liveTurn,
      status: 'completed',
      startedAt: 1765100000,
      completedAt: 1765100330,
      durationMs: 330000,
      items: [{ id: 'streamed-reply', type: 'agentMessage', status: 'completed', delta: '\n实时输出完成' }],
    },
  ])
  await streamed.getByText('实时输出完成', { exact: false }).waitFor()
  await page.locator('.turn-completion').filter({ hasText: 'Worked for 5m 30s' }).waitFor()
  streamReply(true, [])
  await streamed.waitFor({ state: 'detached' })
}
