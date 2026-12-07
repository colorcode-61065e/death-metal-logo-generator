import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // Pyodide only runs in a module worker (the generator's worker imports it).
  worker: { format: 'es' },
})
