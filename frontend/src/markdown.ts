import MarkdownIt, { type Token } from 'markdown-it'
import DOMPurify from 'dompurify'
import hljs from 'highlight.js/lib/core'
import python from 'highlight.js/lib/languages/python'
import javascript from 'highlight.js/lib/languages/javascript'
import typescript from 'highlight.js/lib/languages/typescript'
import bash from 'highlight.js/lib/languages/bash'
import json from 'highlight.js/lib/languages/json'
import xml from 'highlight.js/lib/languages/xml'
import css from 'highlight.js/lib/languages/css'
import sql from 'highlight.js/lib/languages/sql'
for (const [name, language] of Object.entries({ python, javascript, typescript, bash, json, xml, css, sql }))
  hljs.registerLanguage(name, language)
hljs.registerAliases(['sh', 'shell', 'zsh'], { languageName: 'bash' })
hljs.registerAliases(['js'], { languageName: 'javascript' })
hljs.registerAliases(['ts'], { languageName: 'typescript' })
hljs.registerAliases(['html'], { languageName: 'xml' })

const markdown = new MarkdownIt({
  html: false,
  linkify: false,
  breaks: true,
  highlight(code, language) {
    if (code.length > 12000 || !hljs.getLanguage(language)) return ''
    try {
      return hljs.highlight(code, { language, ignoreIllegals: true }).value
    } catch {
      return ''
    }
  },
})
const streamingOptions = { ...markdown.options, highlight: null }
// Parse math only outside normal code/escaped text. Preserve raw source for safe fallback.
markdown.inline.ruler.before('escape', 'rc_math', (state, silent) => {
  const start = state.pos
  if (state.src[start] !== '$') return false
  const display = state.src[start + 1] === '$'
  const delimiter = display ? '$$' : '$'
  const contentStart = start + delimiter.length
  if (!display && /\s/.test(state.src[contentStart] ?? ' ')) return false
  let end = state.src.indexOf(delimiter, contentStart)
  while (end >= 0 && state.src[end - 1] === '\\') end = state.src.indexOf(delimiter, end + delimiter.length)
  if (end < 0 || end + delimiter.length > state.posMax || end === contentStart || end - contentStart > 2000)
    return false
  const content = state.src.slice(contentStart, end)
  if (!display && (content.includes('\n') || /\s$/.test(content) || /[0-9]/.test(state.src[end + 1] ?? '')))
    return false
  if (!silent) {
    const token = state.push('rc_math', 'span', 0)
    token.content = content
    token.meta = { display }
  }
  state.pos = end + delimiter.length
  return true
})
markdown.renderer.rules.rc_math = (tokens, idx) => {
  const token = tokens[idx]
  const display = token.meta?.display === true
  const delimiter = display ? '$$' : '$'
  return `<span class="rc-math-source" data-math-formula="${display ? 'display' : 'inline'}">${markdown.utils.escapeHtml(delimiter + token.content + delimiter)}</span>`
}

// Local path links, images, scripts and remotely fetched assets are not allowed in transcripts.
markdown.validateLink = (url) => /^https?:\/\//i.test(url)
markdown.renderer.rules.image = (tokens, idx) => markdown.utils.escapeHtml(tokens[idx].content || '[图片]')
// Keep wide tables scrollable with a keyboard as well as touch, without fetching resources.
markdown.renderer.rules.table_open = () =>
  '<div class="table-wrap"><div class="table-actions"><button class="outline table-open" type="button" data-open-table="true">阅读表格</button><button class="outline" type="button" data-copy-table="true">复制表格</button></div><div class="table-scroll" role="region" aria-label="消息表格" tabindex="0"><table>'
markdown.renderer.rules.table_close = () => '</table></div></div>'
for (const cell of ['th', 'td']) {
  markdown.renderer.rules[`${cell}_open`] = (tokens, idx, options, _env, self) =>
    self.renderToken(tokens, idx, options) + '<span class="table-cell-text">'
  markdown.renderer.rules[`${cell}_close`] = (tokens, idx, options, _env, self) =>
    '</span>' + self.renderToken(tokens, idx, options)
}
const linkOpen =
  markdown.renderer.rules.link_open ??
  ((tokens, idx, options, _env, self) => self.renderToken(tokens, idx, options))
markdown.renderer.rules.link_open = (tokens, idx, options, env, self) => {
  tokens[idx].attrSet('target', '_blank')
  tokens[idx].attrSet('rel', 'noopener noreferrer')
  return linkOpen(tokens, idx, options, env, self)
}
const shellLanguages = new Set([
  'bash',
  'sh',
  'shell',
  'zsh',
  'fish',
  'console',
  'powershell',
  'pwsh',
  'cmd',
  'bat',
])
function codeFrame(content: string, language: string, label: string, preview = '') {
  return `<div class="code-block">${preview}<div class="code-header"><span>${markdown.utils.escapeHtml(language)}</span><button type="button" aria-label="${label}" data-copy-code="${label}">复制</button></div>${content}</div>`
}
function flowchartSlot({ content, map, info }: Token, language: string) {
  if (!/^(mermaid|flowchart)$/i.test(language) || !map || !content.endsWith('\n')) return ''
  // markdown-it accepts an open fence through EOF. A closed fence has two
  // delimiter lines in its map, even inside a list or blockquote.
  if (map[1] - map[0] !== (content.match(/\n/g)?.length ?? 0) + 2) return ''
  const body = content.trimStart().replace(/^---[ \t]*\n[\s\S]*?\n---[ \t]*\n/, '')
  const header = body.split('\n').find((line) => line.trim() && !line.trimStart().startsWith('%%'))
  if (!header) return ''
  if (/^\s*(?:flowchart|graph)\b/i.test(header)) return '<div class="flowchart-slot"></div>'
  if (language.toLowerCase() !== 'flowchart') return ''
  // A shorthand flowchart fence may put the direction in the opening line.
  const direction =
    info
      .trim()
      .match(/^flowchart\s+(LR|RL|TB|BT|TD)$/i)?.[1]
      .toUpperCase() ?? 'TD'
  return `<div class="flowchart-slot" data-flowchart="flowchart ${direction}"></div>`
}
const fence = markdown.renderer.rules.fence!
markdown.renderer.rules.fence = (tokens, idx, options, env, self) => {
  const token = tokens[idx]
  const language = token.info.trim().split(/\s+/)[0] || '代码'
  const label = shellLanguages.has(language.toLowerCase()) ? '复制命令' : '复制代码'
  return codeFrame(fence(tokens, idx, options, env, self), language, label, flowchartSlot(token, language))
}
const indentedCode = markdown.renderer.rules.code_block!
markdown.renderer.rules.code_block = (tokens, idx, options, env, self) =>
  codeFrame(indentedCode(tokens, idx, options, env, self), '代码', '复制代码')

function sanitizeMarkdown(html: string): string {
  return DOMPurify.sanitize(html, {
    ALLOWED_TAGS: [
      'div',
      'span',
      'p',
      'br',
      'hr',
      'strong',
      'em',
      's',
      'blockquote',
      'ul',
      'ol',
      'li',
      'h1',
      'h2',
      'h3',
      'h4',
      'h5',
      'h6',
      'a',
      'table',
      'thead',
      'tbody',
      'tr',
      'th',
      'td',
      'pre',
      'code',
      'button',
    ],
    ALLOWED_ATTR: [
      'class',
      'href',
      'title',
      'target',
      'rel',
      'type',
      'data-copy-code',
      'data-flowchart',
      'data-copy-table',
      'data-open-table',
      'data-math-formula',
      'start',
      'role',
      'aria-label',
      'tabindex',
    ],
    ALLOW_DATA_ATTR: false,
    ALLOW_ARIA_ATTR: false,
  })
}

type MarkdownBlock = { rendered: string; html: string }

// Parse the full document so references and unfinished structures follow the
// usual Markdown rules, but keep unchanged blocks in the DOM during streaming.
export function renderMarkdownBlocks(text: string, streaming: boolean, previous: MarkdownBlock[]) {
  const env = {}
  const tokens = markdown.parse(text, env)
  const options = streaming ? streamingOptions : markdown.options
  const blocks: MarkdownBlock[] = []
  for (let start = 0; start < tokens.length;) {
    let end = start + 1
    while (end < tokens.length && (tokens[end].level > 0 || tokens[end].nesting < 0)) end++
    const rendered = markdown.renderer.render(tokens.slice(start, end), options, env)
    const cached = previous[blocks.length]
    blocks.push(cached?.rendered === rendered ? cached : { rendered, html: sanitizeMarkdown(rendered) })
    start = end
  }
  return blocks
}
