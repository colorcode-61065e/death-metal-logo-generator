import react from '@vitejs/plugin-react'
import { rm } from 'node:fs/promises'
import { resolve } from 'node:path'
import { defineConfig } from 'vite'
import type { Plugin } from 'vite'

function excludeLocalNeoRetroFontFromProduction(): Plugin {
  let outputPath = ''
  return {
    name: 'exclude-local-neo-retro-font-from-production',
    apply: 'build',
    configResolved(config) {
      outputPath = resolve(config.root, config.build.outDir, 'fonts/legend/kaisotai-next-up-b-600.woff2')
    },
    async closeBundle() {
      await rm(outputPath, { force: true })
    },
  }
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), excludeLocalNeoRetroFontFromProduction()],
  // Pyodide only runs in a module worker (the Death Metal Logo Generator's worker imports it).
  worker: { format: 'es' },
})
