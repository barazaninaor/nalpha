import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  base: process.env.VITE_BASE_PATH ?? '/',
  build: {
    rolldownOptions: {
      output: {
        // The picture reader looks for its language file by this exact name.
        assetFileNames: (file) => (file.names[0]?.endsWith('.traineddata.gz') ? 'assets/eng.traineddata.gz' : 'assets/[name]-[hash][extname]'),
      },
    },
  },
})
