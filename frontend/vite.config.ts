import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { defineConfig, transformWithEsbuild, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'

function themeBootstrap(): Plugin {
  const filename = fileURLToPath(new URL('./src/documentTheme.ts', import.meta.url))
  const palette = new URL('./src/browser-chrome.css', import.meta.url)
  const devPath = '/assets/theme-bootstrap.js'
  async function themeHead(url: string) {
    // Keep the canvas and both palettes available with the HTML recovery shell
    // even if a stylesheet or the asynchronous application entry is missing.
    const css = (await readFile(palette, 'utf8')).trim()
    return `<style id="document-palette">\n${css}\n</style>\n<script src="${url}"></script>\n</head>`
  }
  async function compile() {
    // Compile the same module used by Vue as a classic script so it executes
    // in the head after the inline canvas palette and before the body can paint.
    const source = await readFile(filename, 'utf8')
    const { code } = await transformWithEsbuild(source + '\nbootstrapDocumentTheme()', filename, {
      format: 'iife',
      minify: true,
      treeShaking: true,
    })
    return code
  }
  return {
    name: 'codex-rc-theme-bootstrap',
    configureServer(server) {
      server.middlewares.use(devPath, async (_request, response, next) => {
        try {
          response.setHeader('Content-Type', 'text/javascript')
          response.setHeader('Cache-Control', 'no-store')
          response.end(await compile())
        } catch (error) {
          next(error)
        }
      })
    },
    transformIndexHtml: {
      order: 'post',
      handler: async (html, { server }) =>
        server ? html.replace('</head>', await themeHead(devPath)) : html,
    },
    generateBundle: {
      order: 'post',
      async handler(_options, bundle) {
        const html = bundle['index.html']
        if (html?.type !== 'asset' || typeof html.source !== 'string')
          throw new Error('Theme bootstrap requires the public index.html')
        const asset = this.emitFile({ type: 'asset', name: 'theme-bootstrap.js', source: await compile() })
        html.source = html.source.replace('</head>', await themeHead('/' + this.getFileName(asset)))
      },
    },
  }
}

// MarkdownIt constructs LinkifyIt even with linkify:false. Only its disabled
// bare-URL rules use this object. Explicit links and <https://...> use the
// normal parser, validateLink and sanitizer. Keep other importers untouched.
function omitBareUrlMatcher(): Plugin {
  const id = '\0codex-rc:disabled-linkify'
  return {
    name: 'codex-rc-omit-bare-url-matcher',
    apply: 'build',
    enforce: 'pre',
    resolveId(source, importer) {
      if (source === 'linkify-it' && importer?.endsWith('/markdown-it/dist/markdown-it.mjs')) return id
    },
    load(source) {
      if (source === id) return 'export class LinkifyIt {}'
    },
  }
}

// The highlighters ship long arrays of literal keywords. Pack only
// simple word lists, retaining their exact spelling, order and duplicates.
function compactGrammarLists(): Plugin {
  return {
    name: 'codex-rc-compact-grammar-lists',
    apply: 'build',
    enforce: 'pre',
    transform(source, id) {
      if (!/\/highlight\.js\/es\/languages\/(?:css|sql|bash|python)\.js$/.test(id)) return
      return source.replace(
        /^([ \t]*const [A-Z_]+ = )\[([^\]]+)\]/gm,
        (literal, declaration, body: string) => {
          const list = body.replace(/\/\/[^\n]*/g, '')
          if (!/^\s*(?:'[\w-]+'|"[\w-]+")(?:,\s*(?:'[\w-]+'|"[\w-]+")){19,},?\s*$/.test(list)) return literal
          return declaration + JSON.stringify(list.match(/[\w-]+/g)!.join(' ')) + ".split(' ')"
        },
      )
    },
  }
}

// highlight.js embeds its complete JavaScript factory in the TypeScript
// module. Share the code, but still create a separate grammar for each language.
function shareJavaScriptGrammar(): Plugin {
  const languages = '/highlight.js/es/languages/'
  return {
    name: 'codex-rc-share-javascript-grammar',
    apply: 'build',
    enforce: 'pre',
    async transform(source, id) {
      if (id.endsWith(languages + 'javascript.js'))
        return "export { javascript as default } from './typescript.js'"
      if (!id.endsWith(languages + 'typescript.js')) return
      const js = await readFile(id.replace(/typescript\.js$/, 'javascript.js'), 'utf8')
      const factory = js.replace(/export \{ javascript as default \};\s*$/, '')
      if (factory === js || !source.startsWith(factory))
        this.error('Review the shared JavaScript grammar after updating highlight.js')
      return source + '\nexport { javascript }'
    },
  }
}

// KaTeX stores each glyph as [depth, height, italic, skew, width].
// Keep every original number and array, but omit trailing zero arguments.
function compactMetrics(): Plugin {
  return {
    name: 'codex-rc-compact-metrics',
    enforce: 'pre',
    apply: 'build',
    transform(source, id) {
      if (!id.endsWith('/katex/dist/katex.mjs')) return
      const declaration = /var fontMetricsData = (\{[\s\S]*?\n\});/
      const literal = source.match(declaration)?.[1]
      if (!literal || source.includes('rcGlyph')) this.error('Review KaTeX metrics after updating KaTeX')
      const table = literal.replace(/\[[^\]]+\]/g, (glyph) => {
        const values = JSON.parse(glyph)
        if (values.length !== 5 || !values.every(Number.isFinite)) this.error('Unexpected KaTeX glyph')
        const [depth, height, italic, skew, width] = glyph
          .slice(1, -1)
          .split(',')
          .map((v) => v.trim())
        const args = [width, height, depth, italic, skew]
        while (args.length > 1 && args.at(-1) === '0') args.pop()
        return 'rcGlyph(' + args.join(',') + ')'
      })
      const factory = 'function rcGlyph(w,h=0,d=0,i=0,s=0){return [d,h,i,s,w]}'
      return source.replace(declaration, factory + 'var fontMetricsData = ' + table + ';')
    },
  }
}

// All supported browsers use WOFF2. Remove only duplicate formats for
// the very same face before Vite collects the URLs as immutable assets.
function mathFonts(): Plugin {
  return {
    name: 'codex-rc-math-fonts',
    enforce: 'pre',
    apply: 'build',
    transform(css, id) {
      if (!id.endsWith('/katex/dist/katex.min.css')) return
      return css.replace(
        /(url\((fonts\/KaTeX_[\w-]+)\.woff2\) format\("woff2"\)),url\(\2\.woff\) format\("woff"\),url\(\2\.ttf\) format\("truetype"\)/g,
        '$1',
      )
    },
  }
}

// Reuse frequent literal keys in application chunks, including those without
// Vue refs (e.g. the on-demand math renderer). The public
// property names, receivers and access order stay intact. Leave optional
// accesses and all source-map builds to the standard bundler.
function sharePropertyKeys(): Plugin {
  const sourceRoot = fileURLToPath(new URL('./src/', import.meta.url))
  const prefix = '__rcPropertyKey'
  const threshold = 48
  return {
    name: 'codex-rc-share-property-keys',
    apply: 'build',
    async renderChunk(code, chunk, options) {
      if (options.sourcemap || !chunk.moduleIds.some((id) => id.startsWith(sourceRoot))) return
      // Small chunks already compress well without creating local bindings.
      if (code.length < 100_000) return
      const ts = await import('typescript')
      const source = ts.createSourceFile('chunk.js', code, ts.ScriptTarget.Latest, false, ts.ScriptKind.JS)
      const offsets: [number, string][] = []
      const counts = new Map<string, number>()
      function visit(node: import('typescript').Node): void {
        ts.forEachChild(node, visit)
        if (ts.isIdentifier(node) && node.text.startsWith(prefix))
          throw new Error('Reserved property key binding')
        if (!ts.isPropertyAccessExpression(node) || node.questionDotToken || !ts.isIdentifier(node.name))
          return
        const key = node.name.text
        const start = node.name.end - key.length - 1
        if (key.length < 5 || code.slice(start, node.name.end) !== '.' + key) return
        offsets.push([start, key])
        counts.set(key, (counts.get(key) ?? 0) + 1)
      }
      visit(source)
      // A minified [ab] saves at least two bytes over a five-letter access,
      // five over an eight-letter one and nine over a twelve-letter one.
      // Twelve long accesses already cover the binding with room to spare.
      // Count exact accesses per chunk so a new component does not require
      // adding its API field names to a hand-maintained list.
      const keys = new Map<string, string>()
      for (const [key, count] of counts)
        if (
          count >= threshold ||
          (count >= threshold / 2 && key.length >= 8) ||
          (count >= threshold / 4 && key.length >= 12)
        )
          keys.set(key, prefix + keys.size)
      if (!keys.size) return
      const names = [...keys].map(([key, name]) => name + '=' + JSON.stringify(key))
      const parts = ['const ' + names.join(',') + ';']
      let cursor = 0
      for (const [start, key] of offsets) {
        const name = keys.get(key)
        if (!name) continue
        if (start < cursor) throw new Error('Overlapping property accesses')
        parts.push(code.slice(cursor, start), '[' + name + ']')
        cursor = start + key.length + 1
      }
      return parts.join('') + code.slice(cursor)
    },
  }
}

const scopeOwners = new Map<string, string>()
export default defineConfig({
  plugins: [
    vue({
      features: {
        optionsAPI: false,
        // Scoped selectors repeat across CSS rules. Fail the build on any collision.
        componentIdGenerator(path, source, production, hash) {
          if (!production) return hash(path)
          const id = Number.parseInt(hash(path + source), 16)
            .toString(36)
            .slice(-4)
          const owner = scopeOwners.get(id)
          if (owner && owner !== path) throw new Error('Vue scope collision: ' + owner + ' and ' + path)
          scopeOwners.set(id, path)
          return id
        },
      },
    }),
    sharePropertyKeys(),
    compactMetrics(),
    mathFonts(),
    themeBootstrap(),
    omitBareUrlMatcher(),
    shareJavaScriptGrammar(),
    compactGrammarLists(),
  ],
  build: {
    sourcemap: false,
    rollupOptions: {
      output: {
        onlyExplicitManualChunks: true,
        manualChunks(id) {
          if (/\/src\/(transcript|liveTranscript)\.ts$/.test(id)) return 'transcript'
          // Both the connection sheet and the plan dialog load these on demand.
          if (
            /\/src\/(?:workspace\/(?:PlanActions|PlanToolSettings)\.vue|adapters\/planTool\.ts)(?:\?|$)/.test(
              id,
            )
          )
            return 'planControls'
          if (
            /\/src\/(?:workspace\/(?:planMode\.ts|ComposerStatus\.vue|PlanModeSwitch\.vue)|WorkingIndicator\.vue|turnTiming\.ts)(?:\?|$)/.test(
              id,
            )
          )
            return 'composerStatus'
          if (
            /\/src\/workspace\/(transcriptStore|timelineCache|historyWindow|timelineBudget|transcriptSync)\.ts$/.test(
              id,
            )
          )
            return 'transcriptStore'
          // Status and window management are shared by the menu and the lazy
          // terminal pane. Keep xterm itself outside this small initial chunk.
          if (/\/src\/workspace\/terminal(Workspace|Status|Socket)\.ts$/.test(id)) return 'terminalControls'
          if (id.endsWith('/src/rowDrag.ts')) return 'rowDrag'
          // Keep the preference snapshot and its retry lifecycle together.
          if (/\/src\/(workspace\/preferencesStore|domain\/preferences)\.ts$/.test(id))
            return 'sessionPreferences'
        },
      },
    },
    chunkSizeWarningLimit: 507,
    minify: 'terser',
    terserOptions: { maxWorkers: 2, module: true, ecma: 2020, compress: { passes: 3 } },
  },
})
