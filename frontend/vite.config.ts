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

// Scoped selectors repeat in every component rule. Keep production IDs short
// and reject collisions before emitting any styles.
const owners = new Map<string, string>()
export default defineConfig({
  plugins: [
    vue({
      features: {
        optionsAPI: false,
        componentIdGenerator(path, source, production, hash) {
          if (!production) return hash(path)
          const id = hash(path + source).slice(0, 5)
          const owner = owners.get(id)
          if (owner && owner !== path) throw new Error('Duplicate Vue scope for ' + owner + ' and ' + path)
          owners.set(id, path)
          return id
        },
      },
    }),
    themeBootstrap(),
  ],
  build: {
    sourcemap: false,
    rollupOptions: {
      output: {
        // Internal Vue script chunks can be imported by many lazy views.
        chunkFileNames: ({ name }) =>
          name.includes('.vue_vue_type_') ? 'assets/shared-[hash].js' : 'assets/[name]-[hash].js',
      },
    },
  },
})
