      await page.evaluate(
        ({ suffix, chunk }) => {
          const prior = window.fetch
          window.uploadReadSites = []
          window.fetch = function (...args) {
            if (args[1]?.method === 'GET' && args[0] === suffix) {
              const offsets = []
              const prefix = '/assets/' + chunk + ':2:'
              for (const line of (new Error().stack ?? '').split('\n')) {
                if (line.includes(prefix)) offsets.push(parseInt(line.split(prefix)[1], 10) - 1)
              }
              window.uploadReadSites.push(offsets)
            }
            return Reflect.apply(prior, this, args)
          }
        },
        { suffix: path + '/control', chunk: '__CHUNK__' },
      )
