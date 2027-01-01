import { check } from './check.mjs'

// Never persist terminal content. Return only comparisons on intercepted frames.
const sent = (binary, index, expected) =>
  !!binary[index] && Buffer.from(binary[index]).equals(Buffer.from(expected))
const button = (panel, name) => panel.getByRole('button', { name, exact: true })
const attribute = (panel, name) =>
  button(panel, name).getAttribute(name === '更多按键' ? 'aria-expanded' : 'aria-pressed')
const aux = (panel) => panel.locator('.terminal-keyboard .aux').first().locator('button').allTextContents()
const mode = (panel, kind) => panel.locator('.terminal-keyboard.' + kind).count()
const focused = (panel) => panel.locator('.native-input:focus').count()

async function afterCharacter(panel) {
  return panel
    .locator('.terminal-keyboard')
    .evaluate((el) => [
      el.classList.contains('command'),
      el.querySelector('.line button:not(.special)')?.textContent.trim().charCodeAt(0),
      el.querySelector('.line [aria-pressed]')?.getAttribute('aria-pressed'),
      el.querySelector('.aux [aria-pressed]')?.getAttribute('aria-pressed'),
      document.activeElement?.matches('.native-input'),
    ])
}

export async function shift({ panel, binary }, page, row) {
  if (row !== 0) return
  if (page === 1) {
    check(
      'W23-455',
      [await attribute(panel, '大写'), await afterCharacter(panel), binary.length],
      ['true', [true, 81, 'true', 'false', false], 0],
    )
  }
  if (page === 3) {
    check(
      'W23-459',
      [await attribute(panel, '更多符号'), await afterCharacter(panel), binary.length],
      ['true', [true, 91, 'true', 'false', false], 0],
    )
  }
}

export async function letter({ panel, binary }, page, row, col) {
  // Each page keeps its own row order and ASCII expectation, including
  // punctuation shared by multiple pages.
  const layouts = [
    [
      [
        ['W23-464', 113],
        ['W23-465', 119],
        ['W23-466', 101],
        ['W23-467', 114],
        ['W23-468', 116],
        ['W23-469', 121],
        ['W23-470', 117],
        ['W23-471', 105],
        ['W23-472', 111],
        ['W23-473', 112],
      ],
      [
        ['W23-474', 97],
        ['W23-475', 115],
        ['W23-476', 100],
        ['W23-477', 102],
        ['W23-478', 103],
        ['W23-479', 104],
        ['W23-480', 106],
        ['W23-481', 107],
        ['W23-482', 108],
      ],
      [
        ['W23-483', 122],
        ['W23-484', 120],
        ['W23-485', 99],
        ['W23-486', 118],
        ['W23-487', 98],
        ['W23-488', 110],
        ['W23-489', 109],
        ['W23-490', 46],
      ],
    ],
    [
      [
        ['W23-491', 81],
        ['W23-492', 87],
        ['W23-493', 69],
        ['W23-494', 82],
        ['W23-495', 84],
        ['W23-496', 89],
        ['W23-497', 85],
        ['W23-498', 73],
        ['W23-499', 79],
        ['W23-500', 80],
      ],
      [
        ['W23-501', 65],
        ['W23-502', 83],
        ['W23-503', 68],
        ['W23-504', 70],
        ['W23-505', 71],
        ['W23-506', 72],
        ['W23-507', 74],
        ['W23-508', 75],
        ['W23-509', 76],
      ],
      [
        ['W23-510', 90],
        ['W23-511', 88],
        ['W23-512', 67],
        ['W23-513', 86],
        ['W23-514', 66],
        ['W23-515', 78],
        ['W23-516', 77],
        ['W23-517', 46],
      ],
    ],
    [
      [
        ['W23-518', 49],
        ['W23-519', 50],
        ['W23-520', 51],
        ['W23-521', 52],
        ['W23-522', 53],
        ['W23-523', 54],
        ['W23-524', 55],
        ['W23-525', 56],
        ['W23-526', 57],
        ['W23-527', 48],
      ],
      [
        ['W23-528', 35],
        ['W23-529', 34],
        ['W23-530', 58],
        ['W23-531', 59],
        ['W23-532', 40],
        ['W23-533', 41],
        ['W23-534', 36],
        ['W23-535', 38],
        ['W23-536', 64],
      ],
      [
        ['W23-537', 46],
        ['W23-538', 44],
        ['W23-539', 63],
        ['W23-540', 33],
        ['W23-541', 39],
        ['W23-542', 124],
        ['W23-543', 95],
        ['W23-544', 61],
      ],
    ],
    [
      [
        ['W23-545', 91],
        ['W23-546', 93],
        ['W23-547', 123],
        ['W23-548', 125],
        ['W23-549', 60],
        ['W23-550', 62],
        ['W23-551', 94],
        ['W23-552', 37],
        ['W23-553', 43],
        ['W23-554', 61],
      ],
      [
        ['W23-555', 95],
        ['W23-556', 126],
        ['W23-557', 92],
        ['W23-558', 124],
        ['W23-559', 58],
        ['W23-560', 59],
        ['W23-561', 96],
        ['W23-562', 35],
        ['W23-563', 36],
      ],
      [
        ['W23-564', 63],
        ['W23-565', 33],
        ['W23-566', 38],
        ['W23-567', 42],
        ['W23-568', 40],
        ['W23-569', 41],
        ['W23-570', 44],
        ['W23-571', 34],
      ],
    ],
  ]
  const [id, code] = layouts[page][row][col]
  const state = await afterCharacter(panel)
  check(
    id,
    [binary.length, sent(binary, 0, [code]), state],
    [1, true, [true, [113, 113, 49, 91][page], String(page === 3), 'false', false]],
  )
  if (page === 3) {
    check('W23-463', [state[1], state[2], await attribute(panel, '更多符号')], [91, 'true', 'true'])
  }
}
export async function control({ panel, binary, p }, page, char) {
  const mapping = [
    {
      q: ['W23-572', 17],
      w: ['W23-573', 23],
      e: ['W23-574', 5],
      r: ['W23-575', 18],
      t: ['W23-576', 20],
      y: ['W23-577', 25],
      u: ['W23-578', 21],
      i: ['W23-579', 9],
      o: ['W23-580', 15],
      p: ['W23-581', 16],
      a: ['W23-582', 1],
      s: ['W23-583', 19],
      d: ['W23-584', 4],
      f: ['W23-585', 6],
      g: ['W23-586', 7],
      h: ['W23-587', 8],
      j: ['W23-588', 10],
      k: ['W23-589', 11],
      l: ['W23-590', 12],
      z: ['W23-591', 26],
      x: ['W23-592', 24],
      c: ['W23-593', 3],
      v: ['W23-594', 'paste'],
      b: ['W23-595', 2],
      n: ['W23-596', 14],
      m: ['W23-597', 13],
    },
    {
      Q: ['W23-598', 17],
      W: ['W23-599', 23],
      E: ['W23-600', 5],
      R: ['W23-601', 18],
      T: ['W23-602', 20],
      Y: ['W23-603', 25],
      U: ['W23-604', 21],
      I: ['W23-605', 9],
      O: ['W23-606', 15],
      P: ['W23-607', 16],
      A: ['W23-608', 1],
      S: ['W23-609', 19],
      D: ['W23-610', 4],
      F: ['W23-611', 6],
      G: ['W23-612', 7],
      H: ['W23-613', 8],
      J: ['W23-614', 10],
      K: ['W23-615', 11],
      L: ['W23-616', 12],
      Z: ['W23-617', 26],
      X: ['W23-618', 24],
      C: ['W23-619', 3],
      B: ['W23-621', 2],
      N: ['W23-622', 14],
      M: ['W23-623', 13],
    },
    { '@': ['W23-624', 0], _: ['W23-625', 31] },
    {
      '[': ['W23-626', 27],
      ']': ['W23-627', 29],
      '^': ['W23-628', 30],
      _: ['W23-629', 31],
      '\\': ['W23-630', 28],
    },
  ]
  const [id, code] = mapping[page][char]
  const clipboard = code === 'paste'
  const result = sent(binary, 0, clipboard ? '示例' : [code])
  const state = await afterCharacter(panel)
  check(
    id,
    [binary.length, result, state, clipboard ? await p.evaluate(() => window.reads) : null],
    [1, true, [true, [113, 113, 49, 91][page], String(page === 3), 'false', false], clipboard ? 1 : null],
  )
}
export async function cancel({ panel, p, binary }, dialog) {
  await dialog.waitFor({ state: 'hidden' })
  check(
    'W23-620',
    [binary.length, await p.evaluate(() => window.reads), await afterCharacter(panel)],
    [0, 2, [true, 113, 'false', 'false', false]],
  )
}
export async function plain({ panel, binary }) {
  check('W23-453', [sent(binary, 0, [43]), binary.length], [true, 2])
  check('W23-454', [sent(binary, 1, [32]), await attribute(panel, 'Ctrl'), binary.length], [true, 'false', 2])
}

export async function expanded({ panel, binary }) {
  check(
    'W23-418',
    [await mode(panel, 'command'), await aux(panel), await attribute(panel, '更多按键'), binary.length],
    [1, ['Ctrl+C', 'Alt', 'Home', 'End'], 'true', 0],
  )
}
export async function command({ panel, binary }, key) {
  const [id, code] = {
    Esc: ['W23-429', [27]],
    Tab: ['W23-430', [9]],
    '←': ['W23-431', [27, 91, 68]],
    '↑': ['W23-432', [27, 91, 65]],
    '↓': ['W23-433', [27, 91, 66]],
    '→': ['W23-434', [27, 91, 67]],
    'Ctrl+C': ['W23-435', [3]],
    Home: ['W23-436', [27, 91, 72]],
    End: ['W23-437', [27, 91, 70]],
    退格: ['W23-438', [127]],
    '/': ['W23-439', [47]],
    '-': ['W23-440', [45]],
    空格: ['W23-441', [32]],
    回车: ['W23-442', [13]],
  }[key]
  check(
    id,
    [binary.length, sent(binary, 0, code), await mode(panel, 'command'), await focused(panel)],
    [1, true, 1, 0],
  )
}

export async function modifier({ panel, binary }, key, on) {
  const id = { Ctrl: ['W23-444', 'W23-443'], Alt: ['W23-447', 'W23-446'] }[key][Number(on)]
  check(
    id,
    [await attribute(panel, key), await attribute(panel, key === 'Ctrl' ? 'Alt' : 'Ctrl'), binary.length],
    [String(on), 'false', 0],
  )
  if (on) {
    const visual = (el) => [getComputedStyle(el).color, getComputedStyle(el).backgroundColor]
    const selected = ['rgb(16, 23, 33)', 'rgb(141, 228, 194)']
    check(
      'W23-643',
      [
        await attribute(panel, '更多按键'),
        await button(panel, key).evaluate(visual),
        await button(panel, '更多按键').evaluate(visual),
      ],
      ['true', selected, selected],
    )
  }
}
export async function switches({ panel, binary }) {
  const reset = [await attribute(panel, 'Ctrl'), await attribute(panel, 'Alt')]
  check('W23-445', [sent(binary, 2, [24]), reset], [true, ['false', 'false']])
  check('W23-448', [sent(binary, 0, [27, 113]), reset], [true, ['false', 'false']])
  check('W23-449', [sent(binary, 0, [27, 113]), sent(binary, 1, [98])], [true, true])
  check('W23-450', [sent(binary, 3, [27, 27]), reset[1]], [true, 'false'])
  check('W23-451', [sent(binary, 4, [3]), await mode(panel, 'command')], [true, 1])
  check(
    'W23-452',
    [sent(binary, 5, [13]), binary.length, await mode(panel, 'command'), reset[1]],
    [true, 6, 1, 'false'],
  )
}
export async function collapsed({ panel, binary }) {
  check(
    'W23-419',
    [await mode(panel, 'command'), await button(panel, 'Alt').count(), await attribute(panel, '更多按键')],
    [1, 0, 'false'],
  )
  check('W23-421', [await attribute(panel, 'Ctrl'), await focused(panel), binary.length], ['true', 0, 0])
}
export async function released({ panel, binary }) {
  check(
    'W23-420',
    [binary.length, sent(binary, 0, [120]), await attribute(panel, '更多按键')],
    [1, true, 'false'],
  )
}

export async function read(ctx, tap, settle) {
  const { panel, binary } = ctx
  for (const [id, key, code] of [
    ['W23-422', 'Esc', [27]],
    ['W23-423', 'Tab', [9]],
    ['W23-424', '↑', [27, 91, 65]],
    ['W23-425', '↓', [27, 91, 66]],
    ['W23-426', '回车', [13]],
  ]) {
    await tap(panel, key)
    await settle(ctx, 1)
    check(
      id,
      [binary.length, sent(binary, 0, code), await mode(panel, 'read'), await focused(panel)],
      [1, true, 1, 0],
    )
    binary.length = 0
  }
}
export async function screen({ panel, binary }, active) {
  check('W23-392', [await active(), await mode(panel, 'system'), binary.length], [true, 1, 0])
}
export async function system({ panel, binary }) {
  check(
    'W23-414',
    [await mode(panel, 'system'), await aux(panel), await attribute(panel, '更多按键'), binary.length],
    [1, ['Ctrl+C', 'Alt', '←', '→', 'Home', 'End'], 'true', 0],
  )
}
export async function hidden({ panel }) {
  check(
    'W23-415',
    [
      await mode(panel, 'system'),
      await button(panel, 'Alt').count(),
      await attribute(panel, '更多按键'),
      await focused(panel),
    ],
    [1, 0, 'false', 1],
  )
}
export async function edges({ panel, binary }) {
  check('W23-427', [sent(binary, 0, [27, 91, 72]), await mode(panel, 'system')], [true, 1])
  check('W23-428', [sent(binary, 1, [27, 91, 70]), await focused(panel)], [true, 1])
  check(
    'W23-416',
    [sent(binary, 2, [120]), binary.length, await attribute(panel, 'Ctrl')],
    [true, 3, 'false'],
  )
}
export async function retained({ panel, binary }) {
  check(
    'W23-417',
    [await attribute(panel, 'Ctrl'), await attribute(panel, '更多按键'), binary.length],
    ['true', 'false', 3],
  )
}
