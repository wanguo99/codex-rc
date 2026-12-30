// Applied only inside the diagnostic browser probe. Do not change requests,
// responses, timeouts, AbortSignals or event propagation.
function watchReads() {
  const counters = { choices: 0, reads: [] }
  let activeChange = null
  let sibling = null
  window.addEventListener(
    'change',
    (event) => {
      if (event.target?.type !== 'file' || !event.target.files?.length) return
      counters.choices++
      activeChange = event
    },
    true,
  )

  // readCommandControl starts H086 and the operation list synchronously
  // before its first await. readProjectDirectory alone starts no operation
  // list. Other isolated reads remain unattributed.
  function begin(args, armed, paused) {
    if ((args[1]?.method ?? 'GET') !== 'GET' || typeof args[0] !== 'string') return {}
    const path = args[0].split('?')[0]
    if (path.endsWith('/operations') && sibling) {
      sibling.paired = true
      return { companion: sibling }
    }
    if (!path.endsWith('/control')) return {}
    const phase = !armed
      ? 'before'
      : !counters.choices
        ? 'picker'
        : activeChange?.eventPhase
          ? 'change'
          : 'after'
    const row = {
      phase,
      paired: false,
      startedPaused: paused,
      received: false,
      queued: false,
      queuedCompanion: false,
      held: false,
    }
    counters.reads.push(row)
    sibling = row
    queueMicrotask(() => {
      if (sibling === row) sibling = null
    })
    return { row }
  }
  return { counters, begin }
}
