import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'

const markdown = new MarkdownIt({ html: false, linkify: false, breaks: true })
// Local path links, images, scripts and remotely fetched assets are not allowed in transcripts.
markdown.validateLink = (url) => /^https?:\/\//i.test(url)
markdown.renderer.rules.image = (tokens, idx) => markdown.utils.escapeHtml(tokens[idx].content || '[图片]')
const linkOpen = markdown.renderer.rules.link_open ?? ((tokens, idx, options, _env, self) => self.renderToken(tokens, idx, options))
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
    ALLOWED_TAGS: ['div','span','p','br','hr','strong','em','s','blockquote','ul','ol','li','h1','h2','h3','h4','h5','h6','a','table','thead','tbody','tr','th','td','pre','code','button'],
    ALLOWED_ATTR: ['class','href','title','target','rel','type','data-copy-code','start'],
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
    const ranges = selection ? Array.from({length:selection.rangeCount},(_,i)=>selection.getRangeAt(i).cloneRange()) : []
    const input = document.createElement('textarea')
    input.value = text
    input.readOnly = true
    input.style.position = 'fixed'
    input.style.opacity = '0'
    input.style.pointerEvents = 'none'
    document.body.appendChild(input)
    try {
      input.focus({preventScroll:true})
      input.select()
      input.setSelectionRange(0, text.length)
      return document.execCommand('copy')
    } catch { return false }
    finally {
      input.remove()
      focused?.focus({preventScroll:true})
      if (selection) { selection.removeAllRanges(); for (const range of ranges) selection.addRange(range) }
    }
  }
}
