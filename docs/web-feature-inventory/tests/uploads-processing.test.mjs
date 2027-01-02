import { test, assert, component } from './harness.mjs'

test('text attachments preserve UTF-8 contents while checking code points, unsafe controls and file types', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { attachmentSize, readTextAttachment, formatFileAttachment } =
      await import('/src/domain/fileAttachments.ts')
    const read = (name, content = '文件文字') =>
      readTextAttachment(new File([content], name, { type: 'text/plain' }))
    const error = (name, value) =>
      read(name, value).then(
        () => null,
        (e) => e.message,
      )
    const entry = await read('  文件.txt　', '\uFEFF 模拟\t文件\n下一行 \r\n')
    const badNames = await Promise.all(
      [' ', '😀'.repeat(121), 'dir/file', 'a\\b', 'a\u0002b', 'a\u007fb'].map((name) => error(name)),
    )
    const suffixes = await Promise.all(
      ['Pdf', 'doc', 'DOCX', 'xls', 'xlsx', 'ppt', 'PPTX', 'odt', 'ods', 'odp', 'ZIP'].map((ext) =>
        error('f.' + ext),
      ),
    )
    const invalid = await Promise.all(
      ['', '  ', 'a\u0000b', 'a\u000bb', 'a\u000cb', 'a\u001fb', 'a\u007fb'].map((value) =>
        error('a.txt', value),
      ),
    )
    const invalidBytes = await error('f', new Uint8Array([0xff, 0xff]))
    const large = await error('f', new Uint8Array(1024 ** 2 + 1))
    const boundary = await read('😀'.repeat(120))
    return {
      entry,
      bytes: attachmentSize(entry),
      echo: formatFileAttachment(entry),
      badNames,
      suffixes,
      invalid,
      invalidBytes,
      large,
      points: Array.from(boundary.name).length,
    }
  })
  const content = ' 模拟\t文件\n下一行 \r\n'
  // CHECK processing-utf
  assert.deepEqual(result.entry, { name: '文件.txt', content })
  assert.equal(result.bytes, Buffer.byteLength('文件.txt' + content))
  assert.equal(result.echo, '文件附件 文件.txt\n' + content)
  // CHECK processing-name
  assert.equal(result.points, 120)
  assert.deepEqual([...new Set(result.badNames)], ['文件名无效。'])
  // CHECK processing-suffix
  assert.deepEqual([...new Set(result.suffixes)], ['请选择 UTF-8 文本文件。'])
  // CHECK processing-controls
  assert.deepEqual([...new Set(result.invalid)], ['请选择非空的 UTF-8 文本文件。'])
  // CHECK processing-decode
  assert.equal(result.invalidBytes, '请选择 UTF-8 文本文件。')
  assert.equal(result.large, '文件超过附件大小限制。')
})

test('remaining UTF-8 filename and text budgets include previous draft files and survive a rejected item', async (t) => {
  const p = await component(t)
  const info = await p.evaluate(async () => {
    const { prepareAttachments } = await import('/src/workspace/prepareAttachments.ts')
    const { configureLimits } = await import('/src/domain/composer.ts')
    configureLimits({ textFileBytes: 12, projectFileBytes: 30 })
    const files = [{ name: 'A', content: '123' }]
    const check = async (choices, gate = () => true) => {
      const { overflow, error } = await prepareAttachments(choices, [], files, null, gate)
      return [overflow.map((x) => [x.file.name, x.reason]), error, files.map((x) => x.name)]
    }
    const mixed = await check([
      new File(['123456789'], 'raw'),
      new File(['名名'], '名'),
      new File(['好'], '长ab'),
    ])
    let called = 0
    const rest = await check([new File(['aa'], 'later'), new File(['huge'], 'stale')], () => ++called < 2)
    const zero = await check([new File([], 'empty')])
    return { mixed, rest, zero, called }
  })
  const limit = '文本附件合计超限（含文件名，最多 12 字节）'
  // CHECK processing-budget
  assert.deepEqual(info.mixed, [
    [
      ['raw', limit],
      ['名', limit],
    ],
    '',
    ['A', '长ab'],
  ])
  // CHECK processing-serial
  assert.equal(info.called, 2)
  assert.deepEqual(info.rest, [[['later', limit]], '', ['A', '长ab']])
  assert.deepEqual(info.zero, [[], '请选择非空的 UTF-8 文本文件。', ['A', '长ab']])
})

test('image data URLs keep small rasters and shrink a long transparent image onto a white JPEG canvas', async (t) => {
  const p = await component(t)
  const info = await p.evaluate(async () => {
    const { prepareAttachments } = await import('/src/workspace/prepareAttachments.ts')
    const canvas = document.createElement('canvas')
    const make = (width, height, type) => {
      canvas.width = width
      canvas.height = height
      return new Promise((resolve) => canvas.toBlob(resolve, type))
    }
    const inputs = []
    for (const type of ['image/png', 'image/jpeg', 'image/webp']) inputs.push(await make(4, 4, type))
    inputs.push(await make(8192, 12, 'image/png'))
    const images = []
    const { overflow, error } = await prepareAttachments(inputs, images, [], null, () => true)
    const observed = []
    for (const [index, str] of images.entries()) {
      const img = new Image()
      img.src = str
      await img.decode()
      const width = (canvas.width = img.naturalWidth)
      const height = (canvas.height = img.naturalHeight)
      const ctx = canvas.getContext('2d')
      ctx.drawImage(img, 0, 0)
      const white = [...ctx.getImageData(0, 0, 1, 1).data].every((v) => v >= 250)
      const blob = inputs[index]
      const matches = await new Promise((resolve) => {
        const reader = new FileReader()
        reader.onload = () => resolve(reader.result === str)
        reader.readAsDataURL(blob)
      })
      observed.push([str.split(';')[0], width, height, white, matches])
    }
    return { error, count: overflow.length, observed }
  })
  // CHECK processing-small
  assert.equal(info.error, '')
  assert.equal(info.count, 0)
  assert.deepEqual(
    info.observed.slice(0, 3).map(([type, w, h, , match]) => [type, w, h, match]),
    ['png', 'jpeg', 'webp'].map((t) => ['data:image/' + t, 4, 4, true]),
  )
  // CHECK processing-ratio
  assert.deepEqual(info.observed[3], ['data:image/jpeg', 4096, 6, true, false])
})

test('serial compression adapts dimensions, enforces a five-pass cap and releases each bitmap', async (t) => {
  const p = await component(t)
  const info = await p.evaluate(async () => {
    const { prepareAttachments } = await import('/src/workspace/prepareAttachments.ts')
    const { configureLimits } = await import('/src/domain/composer.ts')
    configureLimits({ imageSourceBytes: 320 })
    let active = 0,
      peak = 0,
      count = 0,
      attempt = 0
    const canvases = [],
      records = []
    const create = document.createElement.bind(document)
    window.createImageBitmap = async () => {
      active++
      peak = Math.max(peak, active)
      count++
      const bitmap = create('canvas')
      bitmap.width = 8192
      bitmap.height = 8
      bitmap.close = () => {
        active--
      }
      return bitmap
    }
    const original = HTMLCanvasElement.prototype.toBlob
    HTMLCanvasElement.prototype.toBlob = function (callback, type, quality) {
      records.push([count, this.width, this.height, quality, type])
      canvases.push(this)
      if (count === 1 && ++attempt === 2) return callback(new Blob(['x'], { type }))
      callback(new Blob([new Uint8Array(321)], { type }))
    }
    const images = []
    const file = (n) => new File(['x'], n, { type: 'image/png' })
    let result
    try {
      result = await prepareAttachments([file('甲'), file('乙')], images, [], null, () => true)
    } finally {
      HTMLCanvasElement.prototype.toBlob = original
    }
    return {
      peak,
      active,
      images: images.length,
      records,
      error: result.error,
      overs: result.overflow.map((f) => [f.file.name, f.reason]),
      released: canvases.every((c) => !c.width && !c.height),
    }
  })
  // CHECK processing-adaptive
  assert.equal(info.images, 1)
  assert.deepEqual(info.records.slice(0, 2), [
    [1, 4096, 4, 0.9, 'image/jpeg'],
    [1, 3072, 3, 0.8, 'image/jpeg'],
  ])
  // CHECK processing-five
  assert.deepEqual(
    info.records.slice(2).map(([index, w, h]) => [index, w, h]),
    [
      [2, 4096, 4],
      [2, 3072, 3],
      [2, 2304, 2],
      [2, 1728, 1],
      [2, 1296, 1],
    ],
  )
  assert.deepEqual(info.overs, [['乙', '压缩后图片仍过大']])
  assert.equal(info.error, '')
  // CHECK processing-release
  assert.deepEqual([info.peak, info.active, info.released], [1, 0, true])
})

test('compression, file reader and unsupported browser failures either offer the original or explain the error', async (t) => {
  const p = await component(t)
  const out = await p.evaluate(async () => {
    const { prepareAttachments } = await import('/src/workspace/prepareAttachments.ts')
    const { configureLimits } = await import('/src/domain/composer.ts')
    const make = document.createElement.bind(document)
    const get = HTMLCanvasElement.prototype.getContext,
      encode = HTMLCanvasElement.prototype.toBlob
    const reader = window.FileReader
    const report = async (file) => {
      const { overflow, error } = await prepareAttachments([file], [], [], null, () => true)
      return [overflow[0]?.reason ?? null, error]
    }
    const results = []
    let width = 5120,
      closed = 0
    window.createImageBitmap = async () => {
      const img = make('canvas')
      img.width = width
      img.height = 2
      img.close = () => closed++
      return img
    }
    const raw = new File(['abc'], 'mock.png', { type: 'image/png' })
    HTMLCanvasElement.prototype.getContext = () => null
    results.push(await report(raw))
    HTMLCanvasElement.prototype.getContext = get
    HTMLCanvasElement.prototype.toBlob = (cb) => cb(null)
    results.push(await report(raw))
    width = 12
    const big = new File([new Uint8Array(1_000_001)], 'big.png', { type: 'image/png' })
    results.push(await report(big))
    HTMLCanvasElement.prototype.toBlob = encode
    window.FileReader = class {
      readAsDataURL() {
        this.onerror()
      }
    }
    results.push(await report(raw))
    window.FileReader = class {
      readAsDataURL() {
        throw new DOMException('synthetic browser failure')
      }
    }
    results.push(await report(raw))
    window.FileReader = reader
    configureLimits({ imageSourceBytes: 2 })
    const anonymous = await prepareAttachments(
      [new Blob(['abc'], { type: 'image/png' })],
      [],
      [],
      null,
      () => true,
    )
    return { results, closed, name: anonymous.overflow[0].file.name, size: anonymous.overflow[0].file.size }
  })
  // CHECK processing-canvas
  assert.deepEqual(out.results.slice(0, 3), Array(3).fill(['无法压缩图片', '']))
  // CHECK processing-read
  assert.deepEqual(out.results[3], [null, '图片读取失败'])
  assert.deepEqual(out.results[4], [null, '无法读取图片。'])
  assert.equal(out.closed, 5)
  // CHECK processing-anon
  assert.match(out.name, /^paste-[\da-f-]{36}\.png$/)
  assert.equal(out.size, 3)
})
