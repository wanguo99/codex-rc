  const diagNames = ['get', 'response', 'fetchRejected', 'beginBody', 'finished', 'typeError', 'abortError', 'syntaxError', 'otherError', 'aborted', 'resourceFailedBefore', 'resourceFailedDuring']
  for (const name of diagNames) events['diag_' + name] = 0
  page.on('console', msg => {
    if (msg.type() !== 'debug' || !msg.text().startsWith('usage-check:')) return
    const name = msg.text().slice('usage-check:'.length)
    if (diagNames.includes(name)) events['diag_' + name]++
  })
  page.on('requestfailed', q => {
    if (q.method() === 'GET' && q.url() === base + '/limits')
      events[cancelling ? 'diag_resourceFailedDuring' : 'diag_resourceFailedBefore']++
  })
  await page.addInitScript(() => {
    if (window !== top) return
    const mark = key => console.debug('usage-check:' + key)
    const quota = value => typeof value === 'string' && value.endsWith('/limits')
    const dispatch = window.fetch
    const parse = Response.prototype.json
    window.fetch = function (...args) {
      const result = dispatch.apply(this, args)
      if (quota(args[0])) {
        mark('get')
        result.then(() => mark('response'), () => mark('fetchRejected'))
        args[1]?.signal?.addEventListener('abort', () => mark('aborted'), {once: true})
      }
      return result
    }
    Response.prototype.json = function (...args) {
      const result = parse.apply(this, args)
      if (quota(this.url)) {
        mark('beginBody')
        result.then(() => mark('finished'), e => {
          if (e instanceof TypeError) mark('typeError')
          else if (e instanceof DOMException && e.name === 'AbortError') mark('abortError')
          else if (e instanceof SyntaxError) mark('syntaxError')
          else mark('otherError')
        })
      }
      return result
    }
  })
