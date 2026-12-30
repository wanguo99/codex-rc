      const session = await page.context().newCDPSession(page)
      await session.send('Network.enable')
      const callers = []
      session.on('Network.requestWillBeSent', ({ request, initiator }) => {
        if (request.method !== 'GET' || new URL(request.url).pathname !== path + '/control') return
        const frames = initiator.stack?.callFrames || []
        const offsets = frames
          .filter((frame) => frame.url.endsWith('/assets/__CHUNK__') && frame.lineNumber === 1)
          .map((frame) => frame.columnNumber)
        callers.push(offsets.slice(0, 12))
      })
