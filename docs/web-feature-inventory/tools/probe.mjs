// Optional discovery pass, separate export, never used as regression evidence.
// Add source coordinates in memory without touching the files or the API.
import { createHash } from 'node:crypto'
import { createRequire } from 'node:module'
import { join, resolve, basename, relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { readFileSync, writeFileSync, existsSync, appendFileSync } from 'node:fs'
import assert from 'node:assert/strict'

const lab = resolve(process.env.RC_INVENTORY_LAB ?? process.argv[2] ?? '.')
const root = join(lab, 'run/frontend')
const load = createRequire(join(root, 'package.json'))
const flag = join(lab, 'observation-only')
const fingerprint = createHash('sha256')
  .update(readFileSync(fileURLToPath(import.meta.url)))
  .digest('hex')
const assertLab = () => {
  assert.match(readFileSync(join(lab, 'base'), 'utf8'), /^462e8e2207b156f41b6f9bef44c13a683e8217d3\n$/)
  assert.equal(readFileSync(flag, 'utf8').trim(), fingerprint, 'Changed control probe')
}

export function markControls() {
  assertLab()
  const { parse } = load('vue/compiler-sfc')
  const cat = JSON.parse(readFileSync(join(lab, 'scan.json'), 'utf8')).catalog
  return {
    name: 'web-inventory-observation',
    enforce: 'pre',
    transform(source, id) {
      if (!id.startsWith(root + '/src/') || !id.endsWith('.vue')) return
      const path = relative(root, id)
      const { descriptor: d, errors } = parse(source, { filename: path })
      assert.deepEqual(errors, [])
      if (!d.template) return
      const edits = []
      const hits = new Set(cat[path].hits.filter((h) => h[2] !== 'relay').map((h) => h[0]))
      const visit = (node) => {
        if (node.type === 1 && node.tagType === 0 && hits.has(node.loc.start.line)) {
          const pos = node.loc.start.offset + 1 + node.tag.length
          edits.push([pos, ' data-rc-observe="' + basename(path, '.vue') + '.' + node.loc.start.line + '"'])
        }
        for (const c of node.children ?? []) visit(c)
      }
      visit(d.template.ast)
      for (const [pos, attr] of edits.reverse()) source = source.slice(0, pos) + attr + source.slice(pos)
      return { code: source, map: null }
    },
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  assert.equal(process.cwd(), root)
  assert.ok(!existsSync(join(root, 'dist')), 'Use a separate catalog observation lab')
  writeFileSync(flag, fingerprint + '\n', { flag: 'wx' })
  assertLab()
  const { build } = load('vite')
  await build({ root, plugins: [markControls()] })
}

const recorded = new Set()
export async function observeControls(context) {
  assertLab()
  if (process.env.RC_INVENTORY_SUITE === 'workspace') settleAvatarSwipe(context)
  const destination = join(lab, 'logs', 'observations.tsv')
  const suite = process.env.RC_INVENTORY_SUITE
  assert.match(suite, /^[a-z0-9:-]+$/)
  await context.exposeBinding('__reportRcControls', ({ frame }, records) => {
    if (!/^https?:\/\/(127[.]0[.]0[.]1|localhost):\d+\//.test(frame.url()) || !Array.isArray(records)) return
    const batch = []
    for (const point of records) {
      if (typeof point !== 'string' || !/^[A-Za-z][A-Za-z0-9]*\.\d+\t[a-z][a-z.-]{0,30}$/.test(point))
        continue
      if (!recorded.has(point)) {
        recorded.add(point)
        batch.push(suite + '\t' + point + '\n')
      }
    }
    if (batch.length) appendFileSync(destination, batch.join(''))
  })
  const captures = []
  for (const [path, meta] of Object.entries(
    JSON.parse(readFileSync(join(lab, 'scan.json'), 'utf8')).catalog,
  )) {
    for (const [start, , , , actions] of meta.hits) {
      for (const match of actions.matchAll(/@([a-z]+)(?:\.\w+)*?\.capture\b/g))
        captures.push(basename(path, '.vue') + '.' + start + '@' + match[1])
    }
  }
  await context.addInitScript((captures) => {
    if (!['127.0.0.1', 'localhost'].includes(location.hostname)) return
    const sent = new Set()
    const mark = (el, event, batch) => {
      const site = el.getAttribute('data-rc-observe')
      if (!site) return
      const point = site + '\t' + event
      if (!sent.has(point)) {
        sent.add(point)
        batch.push(point)
      }
    }
    const report = (batch) => {
      if (batch.length) window.__reportRcControls(batch).catch(() => {})
    }
    let scheduled = false
    const scan = () => {
      scheduled = false
      const batch = []
      for (const el of document.querySelectorAll('[data-rc-observe]')) {
        mark(el, 'mounted', batch)
        if (!el.matches(':disabled') && !el.closest('[inert]')) mark(el, 'available', batch)
      }
      report(batch)
    }
    new MutationObserver(() => {
      if (!scheduled) {
        scheduled = true
        requestAnimationFrame(scan)
      }
    }).observe(document, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: ['disabled', 'inert'],
    })
    const keys = new Map([
      ['Enter', 'enter'],
      [' ', 'space'],
      ['Escape', 'escape'],
      ['Tab', 'tab'],
      ['ArrowUp', 'up'],
      ['ArrowDown', 'down'],
      ['ArrowLeft', 'left'],
      ['ArrowRight', 'right'],
      ['Home', 'home'],
      ['End', 'end'],
    ])
    for (const type of [
      'pointerdown',
      'pointerup',
      'pointercancel',
      'pointermove',
      'lostpointercapture',
      'touchstart',
      'touchmove',
      'touchend',
      'touchcancel',
      'mousedown',
      'click',
      'dblclick',
      'contextmenu',
      'mouseenter',
      'mouseleave',
      'pointerenter',
      'pointerleave',
      'focus',
      'blur',
      'focusin',
      'focusout',
      'keydown',
      'keyup',
      'change',
      'paste',
      'input',
      'beforeinput',
      'compositionstart',
      'compositionend',
      'submit',
      'close',
      'scroll',
      'toggle',
      'wheel',
      'copy',
      'error',
      'load',
      'dragstart',
      'dragover',
      'drop',
    ]) {
      document.addEventListener(
        type,
        (e) => {
          const batch = []
          for (const node of e.composedPath()) {
            if (!(node instanceof Element) || !node.hasAttribute('data-rc-observe')) continue
            if (
              node !== e.target &&
              !e.bubbles &&
              !captures.includes(node.getAttribute('data-rc-observe') + '@' + type)
            )
              continue
            mark(node, type, batch)
            if ((type === 'keydown' || type === 'keyup') && keys.has(e.key))
              mark(node, type + '.' + keys.get(e.key), batch)
            if (type === 'change' && node instanceof HTMLSelectElement) {
              for (const option of node.selectedOptions) mark(option, 'chosen', batch)
            }
          }
          report(batch)
        },
        { capture: true, passive: true },
      )
    }
  }, captures)
}

// The avatar swipe tests scrolling before a separate long-press drag. With
// rapid CDP input, a fling can also request the next history page, changing
// the three-row fixture. Let the finger rest before lifting after that swipe.
// Keep the browser's own scroll, pagination, drag and order checks intact.
function settleAvatarSwipe(context) {
  const connect = context.newCDPSession.bind(context)
  context.newCDPSession = async (page) => {
    const session = await connect(page)
    const send = session.send.bind(session)
    let avatar = false
    session.send = async (method, params) => {
      if (method === 'Input.dispatchTouchEvent') {
        const { type, touchPoints } = params
        if (type === 'touchStart') {
          avatar =
            touchPoints.length === 1 &&
            (await page.evaluate(
              ({ x, y }) => !!document.elementFromPoint(x, y)?.closest('.thread-entry .avatar'),
              touchPoints[0],
            ))
        } else if (type === 'touchEnd' && avatar) {
          avatar = false
          await new Promise((resolve) => setTimeout(resolve, 150))
        }
      }
      return send(method, params)
    }
    return session
  }
}
