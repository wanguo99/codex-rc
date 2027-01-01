// A reader can store a position or mark the selected reply as seen. No generic writes.
export function readerAccess({ search = false } = {}) {
  let selected, preference, thread
  function select(base, id) {
    selected = base + '/threads/' + encodeURIComponent(id)
    preference = base + '/preferences'
    thread = id
    return selected
  }
  function permit(req) {
    if (!selected) return false
    if (req.method() === 'POST') return search && req.url() === selected + '/history-search'
    if (req.method() !== 'PATCH') return false
    // A visible active reply can mark only this thread as seen. The fixture starts
    // with empty pins and order. Reject unrelated data and changes to other rows.
    if (req.url() === preference) {
      const { connectionEpoch, scope, revision, data } = req.postDataJSON()
      return (
        !!connectionEpoch &&
        !!scope &&
        Number.isSafeInteger(revision) &&
        Object.keys(data).sort().join() === 'manualOrder,pins,seen' &&
        !data.pins.length &&
        !data.manualOrder.length &&
        Object.keys(data.seen).length === 1 &&
        !!data.seen[thread]
      )
    }
    if (!req.url().startsWith(selected + '/reading?')) return false
    const params = new URL(req.url()).searchParams
    return !!params.get('epoch') && !!params.get('scope') && params.get('archived') === 'false'
  }

  return { select, permit }
}
