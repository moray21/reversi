import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

export default defineConfig(() => {
  const isGitHubPages = process.env.GITHUB_PAGES === 'true'
  const base = isGitHubPages ? '/reversi/' : '/'

  return {
    plugins: [
      react(),
      tailwindcss(),
      ...(isGitHubPages
        ? [
            VitePWA({
              registerType: 'autoUpdate',
              injectRegister: 'auto',
              manifest: {
                id: base,
                name: 'Reversi',
                short_name: 'Reversi',
                description: 'クライアントサイド完結のオセロ（リバーシ）AI 対局アプリ',
                lang: 'ja',
                start_url: base,
                scope: base,
                display: 'standalone',
                theme_color: '#030712',
                background_color: '#030712',
                icons: [
                  {
                    src: `${base}pwa-192x192.png`,
                    sizes: '192x192',
                    type: 'image/png',
                    purpose: 'any',
                  },
                  {
                    src: `${base}pwa-512x512.png`,
                    sizes: '512x512',
                    type: 'image/png',
                    purpose: 'any',
                  },
                  {
                    src: `${base}pwa-512x512-maskable.png`,
                    sizes: '512x512',
                    type: 'image/png',
                    purpose: 'maskable',
                  },
                ],
              },
              workbox: {
                globPatterns: ['**/*.{js,css,html,ico,png,svg,wasm,woff2}'],
                maximumFileSizeToCacheInBytes: 16 * 1024 * 1024,
                cleanupOutdatedCaches: true,
              },
            }),
          ]
        : []),
    ],
    base,
  }
})