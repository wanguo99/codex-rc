import { check } from './check.mjs'

export async function text(page, r, content) {
  check('W16-061', [r.entry.name, r.points], ['文件.txt', 120])
  for (const [id, offset, count] of [
    ['W16-062', 0, 1],
    ['W16-063', 1, 1],
    ['W16-064', 2, 2],
    ['W16-065', 4, 2],
  ]) {
    check(id, r.badNames.slice(offset, offset + count), Array(count).fill('文件名无效。'))
  }
  const families = [
    ['W16-066', ['Pdf']],
    ['W16-067', ['doc', 'DOCX']],
    ['W16-068', ['xls', 'xlsx']],
    ['W16-069', ['ppt', 'PPTX']],
    ['W16-070', ['odt', 'ods', 'odp']],
    ['W16-071', ['ZIP']],
  ]
  const suffixes = await page.evaluate(
    async (names) => {
      const { readTextAttachment } = await import('/src/domain/fileAttachments.ts')
      return Promise.all(
        names.map((ext) =>
          readTextAttachment(new File(['fixture'], 'filename.' + ext, { type: 'text/plain' })).then(
            () => false,
            (e) => e.message,
          ),
        ),
      )
    },
    families.flatMap(([, ext]) => ext),
  )
  let index = 0
  for (const [id, ext] of families) {
    const error = Array(ext.length).fill('请选择 UTF-8 文本文件。')
    check(
      id,
      [r.suffixes.slice(index, index + ext.length), suffixes.slice(index, index + ext.length)],
      [error, error],
    )
    index += ext.length
  }
  check('W16-072', [r.entry.content, r.invalidBytes], [content, '请选择 UTF-8 文本文件。'])
  check('W16-074', r.invalid.slice(0, 2), Array(2).fill('请选择非空的 UTF-8 文本文件。'))
  check('W16-075', r.invalid.slice(2), Array(5).fill('请选择非空的 UTF-8 文本文件。'))
  check('W16-076', r.bytes, Buffer.byteLength(r.entry.name) + Buffer.byteLength(content))
  const classification = await page.evaluate(async () => {
    const { prepareAttachments } = await import('/src/features/composer/prepareAttachments.ts')
    const classify = async (name, type, replace = null) => {
      const images = replace === null ? [] : ['unchanged'],
        files = []
      const { error, overflow } = await prepareAttachments(
        [new File(['plain'], name, { type })],
        images,
        files,
        replace,
        () => true,
      )
      return [error, images, files, overflow.length]
    }
    return [
      await classify('valid.png', 'text/plain'),
      await classify('text.txt', 'text/plain', 0),
      await classify('not.png', 'image/gif'),
      await classify('bad.txt', 'image/png'),
    ]
  })
  const unsupported = '图片仅支持 PNG、JPEG、WebP。'
  check('W16-040', classification.slice(0, 2), [
    ['', [], [{ name: 'valid.png', content: 'plain' }], 0],
    [unsupported, ['unchanged'], [], 0],
  ])
  check('W16-043', classification[2], [unsupported, [], [], 0])
  check('W16-044', classification[3], ['无法解码图片，请检查文件。', [], [], 0])

  for (const [id, trigger] of [
    ['W16-012', 'selection'],
    ['W16-013', 'archive'],
  ]) {
    // Invalidate a read before its first file resolves. Re-enter the same
    // selection immediately to expose generation errors, not just stale IDs.
    const result = await page.evaluate(async (trigger) => {
      const { useSessionDrafts, useAttachments } = await import('/src/features/composer/index.ts')
      const item = { target: 'east', epoch: 'current', threadId: 'sample' }
      const other = { ...item, threadId: 'peer' }
      const selected = Vue.ref(item),
        archived = Vue.ref(false)
      let drafts, attachments
      const app = Vue.createApp({
        setup() {
          drafts = useSessionDrafts(() => 'owner')
          attachments = useAttachments(
            drafts,
            {},
            selected,
            archived,
            { canSend: Vue.ref(true), busy: Vue.ref(false) },
            Vue.ref(false),
            (scope) => !archived.value && scope.threadId === selected.value.threadId,
            () => undefined,
          )
          return () => null
        },
      })
      app.mount(document.createElement('div'))
      try {
        let signal, release
        const started = new Promise((resolve) => {
          signal = resolve
        })
        const pending = new Promise((resolve) => {
          release = resolve
        })
        const reads = []
        function file(name) {
          const file = new File(['ok'], name, { type: 'text/plain' })
          file.arrayBuffer = async () => {
            reads.push(name)
            signal()
            await pending
            return new TextEncoder().encode('ok').buffer
          }
          return file
        }
        attachments.pasteFiles([file('first'), file('second')])
        await started
        const busy = attachments.attachmentReading.value
        if (trigger === 'selection') selected.value = other
        else archived.value = true
        const cleared = !attachments.attachmentReading.value
        selected.value = item
        archived.value = false
        release()
        await new Promise(requestAnimationFrame)
        return [
          busy,
          cleared,
          reads,
          drafts.fileAttachments(item),
          drafts.fileAttachments(other),
          attachments.fileError.value,
          attachments.offer.value,
        ]
      } finally {
        app.unmount()
      }
    }, trigger)
    check(id, result, [true, true, ['first'], [], [], '', null])
  }
}

export function budget(info, limit) {
  check(
    'W16-060',
    [info.mixed, info.rest[0], info.zero[1]],
    [
      [
        [
          ['raw', limit],
          ['名', limit],
        ],
        '',
        ['A', '长ab'],
      ],
      [['later', limit]],
      '请选择非空的 UTF-8 文本文件。',
    ],
  )
}

export function images(info) {
  for (const [id, index, type] of [
    ['W16-045', 0, 'png'],
    ['W16-046', 1, 'jpeg'],
    ['W16-047', 2, 'webp'],
  ]) {
    const [mime, width, height, , same] = info.observed[index]
    check(id, [mime, width, height, same, info.error], ['data:image/' + type, 4, 4, true, ''])
  }
  const [type, w, h, white, same] = info.observed[3]
  check('W16-049', [w, h, same], [4096, 6, false])
  check('W16-051', [type, white, info.count], ['data:image/jpeg', true, 0])
}

export function compress(info) {
  check(
    'W16-052',
    [info.records, info.images, info.active, info.released],
    [
      [
        [1, 4096, 4, 0.9, 'image/jpeg'],
        [1, 3072, 3, 0.8, 'image/jpeg'],
        [2, 4096, 4, 0.9, 'image/jpeg'],
        [2, 3072, 3, 0.8, 'image/jpeg'],
        [2, 2304, 2, 0.8, 'image/jpeg'],
        [2, 1728, 1, 0.8, 'image/jpeg'],
        [2, 1296, 1, 0.8, 'image/jpeg'],
      ],
      1,
      0,
      true,
    ],
  )
  check('W16-055', [info.overs, info.error, info.images], [[['乙', '压缩后图片仍过大']], '', 1])
}

export function failed(out) {
  const [context, encoding, large, reader, browser] = out.results
  check('W16-053', context, ['无法压缩图片', ''])
  check('W16-054', encoding, ['无法压缩图片', ''])
  check('W16-050', [large, out.closed], [['无法压缩图片', ''], 5])
  check('W16-056', reader, [null, '图片读取失败'])
  check('W16-057', browser, [null, '无法读取图片。'])
  check('W16-039', [/^paste-[\da-f-]{36}\.png$/.test(out.name), out.size], [true, 3])
}
