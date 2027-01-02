import katex from 'katex'
import DOMPurify from 'dompurify'
import 'katex/dist/katex.min.css'

// Bound both parsing and expansion. All generated nodes are sanitized, and no
// commands that trust links, inline user HTML or external resources are allowed.
export function renderFormulas(root: HTMLElement) {
  for (const node of [...root.querySelectorAll<HTMLElement>('.rc-math-source[data-math-formula]')].slice(
    0,
    20,
  )) {
    if (node.dataset.rendered) continue
    const display = node.dataset.mathFormula === 'display'
    const delimiter = display ? 2 : 1
    const formula = (node.textContent ?? '').slice(delimiter, -delimiter)
    if (!formula || formula.length > 2000) continue
    try {
      const html = katex.renderToString(formula, {
        displayMode: display,
        throwOnError: true,
        trust: false,
        strict: 'error',
        maxSize: 10,
        maxExpand: 500,
        output: 'htmlAndMathml',
      })
      node.innerHTML = DOMPurify.sanitize(html, {
        USE_PROFILES: { html: true, mathMl: true, svg: true },
        FORBID_TAGS: ['script', 'style', 'link', 'a', 'img', 'iframe', 'foreignObject'],
        FORBID_ATTR: ['href', 'src', 'xlink:href', 'formaction'],
      })
      node.dataset.rendered = 'true'
    } catch {
      // Invalid or unsupported LaTeX stays as original literal text.
      node.dataset.rendered = 'fallback'
    }
  }
}
