import { parse, PeleError, register, render } from 'pele/core'
import flowchart from 'pele/diagrams/flowchart'

register(flowchart)

// Layout is CPU-bound. This worker receives only one closed fence, never the
// transcript, credentials, or a DOM. The caller can terminate it at any time.
self.onmessage = ({ data }: MessageEvent<string>) => {
  try {
    const model = parse(data, { limit: 16_000, maxEdges: 240 })
    if (model.type !== 'flowchart' || !model.nodes.size) throw new PeleError('Empty graph')
    if (model.nodes.size > 140 || model.subgraphs.length > 40) throw new PeleError('Size', 'limit')
    const { svg, width, height } = render(model, {
      links: false,
      images: false,
      responsive: false,
      autoDirection: false,
      outputLimit: 320_000,
      padding: 12,
    })
    if (![width, height].every((n) => n > 0 && n <= 12_000)) throw new PeleError('Size', 'limit')
    self.postMessage({ svg, width, height })
  } catch (error) {
    // Parser errors can contain parts of the user's message.
    self.postMessage({ error: error instanceof PeleError && error.code === 'limit' ? 'limit' : 'syntax' })
  }
}
