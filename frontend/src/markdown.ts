import MarkdownIt from 'markdown-it'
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
// Local path links, images, scripts and remotely fetched assets are not allowed in transcripts.
markdown.validateLink = (url) => /^https?:\/\//i.test(url)
markdown.renderer.rules.image = (tokens, idx) => markdown.utils.escapeHtml(tokens[idx].content || '[图片]')
// Keep wide tables scrollable with a keyboard as well as touch, without fetching resources.
markdown.renderer.rules.table_open = () =>
  '<div class="table-wrap"><button class="outline table-open" type="button" data-open-table="true">阅读表格</button><div class="table-scroll" role="region" aria-label="表格，可横向滚动" tabindex="0"><table>'
markdown.renderer.rules.table_close = () => '</table></div></div>'
const linkOpen =
  markdown.renderer.rules.link_open ??
  ((tokens, idx, options, _env, self) => self.renderToken(tokens, idx, options))
markdown.renderer.rules.link_open = (tokens, idx, options, env, self) => {
  tokens[idx].attrSet('target', '_blank')
  tokens[idx].attrSet('rel', 'noopener noreferrer')
  return linkOpen(tokens, idx, options, env, self)
}
const fence = markdown.renderer.rules.fence!
markdown.renderer.rules.fence = (tokens, idx, options, env, self) => {
  const language = markdown.utils.escapeHtml(tokens[idx].info.trim().split(/\s+/)[0] || '代码')
  return `<div class="code-block"><div class="code-header"><span>${language}</span><button type="button" data-copy-code="true">复制</button></div>${fence(tokens, idx, options, env, self)}</div>`
}

export function renderMarkdown(text: string): string {
  return DOMPurify.sanitize(markdown.render(text), {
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
      'data-open-table',
      'start',
      'role',
      'aria-label',
      'tabindex',
    ],
    ALLOW_DATA_ATTR: false,
    ALLOW_ARIA_ATTR: false,
  })
}

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    // Older browsers or untrusted development certificates may block the Clipboard API.
    const focused = document.activeElement as HTMLElement | null
    const selection = document.getSelection()
    const ranges = selection
      ? Array.from({ length: selection.rangeCount }, (_, i) => selection.getRangeAt(i).cloneRange())
      : []
    const input = document.createElement('textarea')
    input.value = text
    input.readOnly = true
    input.style.position = 'fixed'
    input.style.opacity = '0'
    input.style.pointerEvents = 'none'
    document.body.appendChild(input)
    try {
      input.focus({ preventScroll: true })
      input.select()
      input.setSelectionRange(0, text.length)
      return document.execCommand('copy')
    } catch {
      return false
    } finally {
      input.remove()
      focused?.focus({ preventScroll: true })
      if (selection) {
        selection.removeAllRanges()
        for (const range of ranges) selection.addRange(range)
      }
    }
  }
}
