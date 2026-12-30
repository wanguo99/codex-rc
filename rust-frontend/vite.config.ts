import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig, transformWithEsbuild, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'
import * as sfc from 'vue/compiler-sfc'

// Keep the build graph out of the server package. In particular, don't expose
// Rollup's module paths or source identifiers as an HTTP asset.
function budgetGraph(): Plugin {
  return {
    name: 'codex-rc-budget-graph',
    apply: 'build',
    async writeBundle(_, bundle) {
      const chunks = Object.values(bundle)
        .filter((item) => item.type === 'chunk')
        .map((chunk) => ({
          name: chunk.name,
          file: chunk.fileName,
          imports: chunk.imports,
          css: [...(chunk.viteMetadata?.importedCss ?? [])],
          entry: chunk.isEntry,
          dynamic: chunk.isDynamicEntry,
        }))
      const directory = new URL('./.vite/', import.meta.url)
      await mkdir(directory, { recursive: true })
      await writeFile(new URL('budget-graph.json', directory), JSON.stringify(chunks))
    },
  }
}

// A dynamic import runs only after its host's static dependencies have been
// fetched. Keep the dependencies and stylesheets needed by the lazy view.
// This changes preload hints only, never actual imports or budget data.
function skipLoadedPreloads(): Plugin {
  const ready = new Map<string, Set<string>>()
  const importOnly = new Set<string>()
  // A failed modulepreload can be retried by import() when the stylesheet
  // arrives later. These entries expose one failure and a manual refresh.
  // A second terminal request could consume a still-live preconnection.
  const manualRetry = new Set([
    'SessionManagement',
    'SessionMenuEditor',
    'SessionBatchPanel',
    'WorkspaceDialog',
    'LifecycleDialog',
    'OperationHistoryPanel',
    'SettingsDialog',
    'ManagementPanel',
    'TutorialPanel',
    'TaskProgress',
    'SshTerminal',
    'HistorySearchPanel',
    'QuotaDetailsDialog',
    'ModelPermissionsDialog',
  ])
  return {
    name: 'codex-rc-skip-loaded-preloads',
    apply: 'build',
    config() {
      return {
        build: {
          modulePreload: {
            resolveDependencies(_, dependencies, { hostType, hostId }) {
              const loaded = hostType === 'js' && ready.get(hostId)
              if (!loaded) return dependencies
              // Preserve styles and shared dependencies. Suppress the entry
              // hint in every host, including the settings port for tasks.
              return dependencies.filter((path) => !loaded.has(path) && !importOnly.has(path))
            },
          },
        },
      }
    },
    // Vite writes the preload arrays after Rollup hashes the host. Keep this
    // new policy separate from previously cached versions of the same code.
    augmentChunkHash(chunk) {
      if (chunk.dynamicImports.length) return 'static-preloads-v4'
    },
    generateBundle: {
      order: 'pre',
      handler(_, bundle) {
        ready.clear()
        importOnly.clear()
        for (const host of Object.values(bundle)) {
          if (host.type !== 'chunk') continue
          if (manualRetry.has(host.name)) importOnly.add(host.fileName)
          if (!host.dynamicImports.length) continue
          if (host.name === 'TaskProgress') host.dynamicImports.forEach((path) => importOnly.add(path))
          const loaded = new Set<string>()
          function visit(path: string) {
            const item = bundle[path]
            if (!item || item.type !== 'chunk' || loaded.has(path)) return
            loaded.add(path)
            item.imports.forEach(visit)
          }
          host.imports.forEach(visit)
          ready.set(host.fileName, loaded)
        }
      },
    },
  }
}

function themeBootstrap(): Plugin {
  const filename = fileURLToPath(new URL('./src/shared/browser/documentTheme.ts', import.meta.url))
  const palette = new URL('./src/browser-chrome.css', import.meta.url)
  const devPath = '/assets/theme-bootstrap.js'
  async function themeHead(url: string) {
    // Keep the canvas and both palettes available with the HTML recovery shell
    // even if a stylesheet or the asynchronous application entry is missing.
    // This CSS is inline HTML, so Vite's normal CSS minification never sees it.
    const { code } = await transformWithEsbuild(await readFile(palette, 'utf8'), 'browser-chrome.css', {
      loader: 'css',
      minifyWhitespace: true,
    })
    const css = code.trim()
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
    if (/\b(?:require|import)\s*\(/.test(code)) throw new Error('Theme bootstrap must run without imports')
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

// Reuse highlight.js's ordinary keyword arrays, including their order and
// any subsequent sorting. Skip mixed expressions and multi-word phrases.
function keywordLists(): Plugin {
  const sizes: Record<string, number> = { css: 744, sql: 493, bash: 226, python: 121 }
  return {
    name: 'codex-rc-keyword-lists',
    apply: 'build',
    async buildStart() {
      for (const language of Object.keys(sizes)) {
        const entry = await this.resolve('highlight.js/lib/languages/' + language)
        if (!entry?.id.endsWith('/highlight.js/es/languages/' + language + '.js'))
          this.error('Expected the installed highlight.js module for ' + language)
      }
    },
    enforce: 'pre',
    transform(source, id) {
      const language = /\/highlight\.js\/es\/languages\/(\w+)\.js$/.exec(id)?.[1]
      if (!language || !Object.hasOwn(sizes, language)) return
      let count = 0
      const result = source.replace(
        /^( *const [A-Z_]+ = )\[\n([^\]]+)\n *\]/gm,
        (declaration, prefix, body: string) => {
          const words = body
            .split('\n')
            .filter((line) => !line.trimStart().startsWith('//'))
            .map((line) => /^ +(['"])([\w|-]+)\1,?(?: +\/\/.*)?$/.exec(line)?.[2])
          if (words.length < 12 || words.includes(undefined)) return declaration
          count += words.length
          return prefix + JSON.stringify(words.join(' ')) + ".split(' ')"
        },
      )
      if (count !== sizes[language])
        this.error('Review highlight.js keyword lists for ' + language + ': ' + count)
      return result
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

// Keep KaTeX's own registrations, in order. Share the repeated mode, font
// and group only across adjacent calls with literal trailing arguments.
function groupSymbols(source: string) {
  const symbol =
    /^defineSymbol\(((?:math|text), (?:main|ams), [a-z]+), ("(?:[^"\\]|\\.)*", "(?:[^"\\]|\\.)*"(?:, true)?)\);$/
  const lines = source.split('\n')
  let count = 0
  for (let i = 0; i < lines.length; i++) {
    const first = lines[i].match(symbol)
    if (!first) continue
    const rows = ['[' + first[2] + ']']
    let next
    while ((next = lines[i + rows.length]?.match(symbol)) && next[1] === first[1])
      rows.push('[' + next[2] + ']')
    if (rows.length >= 3) {
      count += rows.length
      lines.splice(i, rows.length, 'rcSymbols(' + first[1] + ',[' + rows.join(',') + ']);')
    }
  }
  if (!source.includes('var version = "0.19.1";') || /rcSymbols/.test(source) || count !== 463)
    throw new Error('Review KaTeX symbol registrations after updating KaTeX: ' + count)
  return (
    lines.join('\n') +
    `
    function rcSymbols(mode, font, group, rows) {
      for (const row of rows) defineSymbol(mode, font, group, ...row)
    }
  `
  )
}

// KaTeX stores each glyph as [depth, height, italic, skew, width].
// Encode the exact values by frequency so the common metrics get short indexes.
// Glyph arrays stay independent, including glyphs with identical dimensions.
function compactMetrics(): Plugin {
  const entry = '/katex/dist/katex.mjs'
  return {
    name: 'codex-rc-compact-metrics',
    enforce: 'pre',
    apply: 'build',
    async buildStart() {
      if (!(await this.resolve('katex'))?.id.endsWith(entry))
        this.error('Expected the installed KaTeX module at ' + entry)
    },
    transform(source, id) {
      if (!id.endsWith(entry)) return
      source = groupSymbols(source)
      const declaration = /var fontMetricsData = (\{[\s\S]*?\n\});/
      const literal = source.match(declaration)?.[1]
      if (!literal || /rcGlyph|rcValues/.test(source)) this.error('Review KaTeX metrics after updating KaTeX')
      const fonts = JSON.parse(literal) as Record<string, Record<string, number[]>>
      const glyphs = Object.values(fonts).flatMap((font) => Object.values(font))
      const counts = new Map<number, number>()
      for (const glyph of glyphs) {
        if (!Array.isArray(glyph) || glyph.length !== 5 || !glyph.every(Number.isFinite))
          this.error('Unexpected KaTeX glyph')
        for (const v of glyph) if (v !== 0) counts.set(v, (counts.get(v) ?? 0) + 1)
      }
      const values = [0, ...[...counts].sort((a, b) => b[1] - a[1]).map(([v]) => v)]
      const index = new Map(values.map((v, i) => [v, i]))
      // The bundled metrics are exact multiples of 0.00001. Store their
      // integer units compactly, failing on any future precision change.
      const units = values.map((value) => {
        const n = Math.round(value * 100000)
        if (!Number.isSafeInteger(n) || !Object.is(n / 100000, value))
          this.error('Unexpected KaTeX metric precision')
        return n.toString(36)
      })
      // Store sorted code point deltas and a five-bit mask for nonzero
      // metrics. The mask fits in one digit, so zeros need no index.
      // Unsigned base-32 varints keep common deltas and indexes one character
      // long. ASCII 48..111 includes a backslash, escaped by JSON.stringify.
      function encode(n: number): string {
        if (!Number.isSafeInteger(n) || n < 0) throw new Error('Unexpected KaTeX metric index')
        if (n < 32) return String.fromCharCode(48 + n)
        return String.fromCharCode(80 + (n % 32)) + encode(Math.floor(n / 32))
      }
      const entries = Object.entries(fonts).map(([name, font]) => {
        let last = 0
        let text = ''
        for (const [code, glyph] of Object.entries(font)) {
          if (String(Number(code)) !== code || Number(code) > 0x10ffff)
            this.error('Unexpected KaTeX code point')
          text += encode(Number(code) - last)
          last = Number(code)
          const present = glyph.reduce((mask, v, i) => (v === 0 ? mask : mask | (1 << i)), 0)
          text += encode(present)
          for (const v of glyph) if (v !== 0) text += encode(index.get(v)!)
        }
        return JSON.stringify(name) + ':rcGlyph(' + JSON.stringify(text) + ')'
      })
      const factory = `
        const rcValues=${JSON.stringify(units.join(' '))}.split(' ').map(n=>parseInt(n,36)/100000)
        function rcGlyph(text){
          let i=0, code=0
          const font={}
          function read(){
            let n=0, weight=1, digit
            do {
              digit=text.charCodeAt(i++)-48
              n+=(digit&31)*weight
              weight*=32
            } while(digit>=32)
            return n
          }
          while(i<text.length) {
            code+=read()
            const present=read(), metrics=[]
            for (let j=0; j<5; j++) metrics.push((present & (1<<j)) ? rcValues[read()] : 0)
            font[code]=metrics
          }
          return font
        }
      `
      return source.replace(declaration, () => factory + 'var fontMetricsData = {' + entries.join(',') + '};')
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
      // Both sizing classes have identical specificity. Share the common
      // reset/size suffix without changing declaration order or font metrics.
      // Leave any differently shaped selector untouched on a library update.
      const paired =
        /(^|})\.katex \.fontsize-ensurer(\.reset-size\d+\.size\d+),\.katex \.katex-sizing\2(?=\{)/g
      return css
        .replace(paired, '$1.katex :is(.fontsize-ensurer,.katex-sizing)$2')
        .replace(
          /(url\((fonts\/KaTeX_[\w-]+)\.woff2\) format\("woff2"\)),url\(\2\.woff\) format\("woff"\),url\(\2\.ttf\) format\("truetype"\)/g,
          '$1',
        )
    },
  }
}

// For panels and forms the Vue static vnode cache costs more code than
// rendering the fixed labels inline. Keep the default compiler settings for
// the transcript, session rows, editor, interactions, terminal and new features.
const sourceRoot = fileURLToPath(new URL('./src/', import.meta.url))
function inlineLabels(filename: string) {
  const view = relative(sourceRoot, filename).replaceAll('\\', '/')
  return (
    /^(?:app|features\/(?:account|administration|connections|directories|lifecycle|models|navigation|operations|planTools|settings|tasks|tutorial|usage))\//.test(
      view,
    ) ||
    /^(?:HistorySearchPanel|MessageSearchPanel|ThreadDetails|workspace\/(?:SessionManagement|SessionWorkspace)|features\/composer\/PromptPicker)\.vue$/.test(
      view,
    )
  )
}

// Reuse a small set of literal keys in large application chunks. The public
// property names, receivers and access order stay intact. Leave optional
// accesses and all source-map builds to the standard bundler.
function sharePropertyKeys(): Plugin {
  const prefix = '__rcPropertyKey'
  const threshold = 24
  return {
    name: 'codex-rc-share-property-keys',
    apply: 'build',
    async renderChunk(code, chunk, options) {
      if (options.sourcemap || !chunk.moduleIds.some((id) => id.startsWith(sourceRoot))) return
      if (code.split('.value', threshold + 1).length <= threshold) return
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
      if ((counts.get('value') ?? 0) < threshold) return
      // A minified [ab] saves at least two bytes over a five-letter access,
      // five over an eight-letter one and nine over a twelve-letter one.
      // Six long accesses already cover the binding with room to spare.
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
    budgetGraph(),
    sharePropertyKeys(),
    skipLoadedPreloads(),
    vue({
      compiler: {
        ...sfc,
        compileScript(component, options) {
          const template = options.templateOptions?.compilerOptions
          if (options.isProd && options.inlineTemplate && template && inlineLabels(component.filename))
            template.hoistStatic = false
          return sfc.compileScript(component, options)
        },
      },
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
    compactMetrics(),
    mathFonts(),
    themeBootstrap(),
    omitBareUrlMatcher(),
    shareJavaScriptGrammar(),
    keywordLists(),
  ],
  build: {
    sourcemap: false,
    // Keep every KaTeX face independently cacheable. A formula that uses
    // only the main font should not transfer the small Size3 delimiters.
    assetsInlineLimit(filename) {
      if (/[/\\]katex[/\\]dist[/\\]fonts[/\\]KaTeX_[\w-]+\.woff2$/.test(filename)) return false
    },
    rollupOptions: {
      output: {
        // Avoid repeating side-effect imports in each lazy entry. Vite still
        // preloads dependencies through the complete static import graph.
        hoistTransitiveImports: false,
        onlyExplicitManualChunks: true,
        manualChunks(id) {
          // Vue core, DOM rendering and the SFC helper all load at login.
          // Group them so lazy components share a single runtime import.
          if (id.includes('/node_modules/@vue/') || id === '\0plugin-vue:export-helper') return 'vue'
          if (/\/src\/(transcript|domain\/liveTranscript|adapters\/events\/frames)\.ts$/.test(id))
            return 'transcript'
          if (
            /\/src\/(?:features\/planTools\/PlanRelease\.vue|adapters\/v2\/planRelease\.ts)(?:\?|$)/.test(id)
          )
            return 'PlanRelease'
          // Only tool settings are shared with the connection sheet. Keep requests,
          // prompts and their receipt handling in the task panel.
          if (
            /\/src\/(?:features\/planTools\/(?:index\.ts|PlanToolSettings\.vue|usePlanTools\.ts)|adapters\/v2\/planTool\.ts)(?:\?|$)/.test(
              id,
            )
          )
            return 'planControls'
          if (
            /\/src\/(?:workspace\/(?:ComposerStatus|PlanModeSwitch)\.vue|application\/commands\/usePlanMode\.ts|domain\/planRequest\.ts|WorkingIndicator\.vue|turnTiming\.ts)(?:\?|$)/.test(
              id,
            )
          )
            return 'composerStatus'
          if (
            id.endsWith('/src/domain/transcriptProjection.ts') ||
            id.endsWith('/src/application/queries/transcriptReads.ts') ||
            /\/src\/workspace\/(transcriptStore|timelineCache|historyWindow|timelineBudget|readingAnchor|transcriptSync)\.ts$/.test(
              id,
            )
          )
            return 'transcriptStore'
          // Status and window management are shared by the menu and the lazy
          // terminal pane. Keep xterm itself outside this small initial chunk.
          if (
            /\/src\/(?:features\/terminal\/useTerminalWorkspace|adapters\/terminal\/(?:index|socket)|application\/queries\/useTerminalReports|domain\/terminalStatus)\.ts$/.test(
              id,
            )
          )
            return 'terminalControls'
          // The entry configures both message limits and terminal availability.
          // Keep their shared module independent of startApp so later dynamic
          // imports do not preload the HTML entry again in WebKit.
          if (id.endsWith('/src/domain/composer.ts') || id.endsWith('/src/shared/browser/deployment.ts'))
            return 'deployment'
          // These small utilities always load together for the session list.
          // Keep a single transfer also reused by the lazy picker, search,
          // connection management and terminal, with no eager import at login.
          if (
            /\/src\/shared\/ui\/FullscreenIcon\.vue(?:\?|$)/.test(id) ||
            /\/src\/(?:shared\/browser\/(?:rowDrag|media)|messageSearch|connectionHealth|domain\/terminalResume)\.ts$/.test(
              id,
            )
          )
            return 'workspaceShared'
          // Keep the preference snapshot and its retry lifecycle together.
          if (/\/src\/(features\/catalog\/preferencesStore|domain\/preferences)\.ts$/.test(id))
            return 'sessionPreferences'
        },
      },
    },
    chunkSizeWarningLimit: 507,
    minify: 'terser',
    terserOptions: { maxWorkers: 2, module: true, ecma: 2020, compress: { passes: 3 } },
  },
})
