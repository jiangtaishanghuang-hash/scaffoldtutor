import { defineConfig, loadEnv } from 'vite'
import { fileURLToPath, URL } from 'node:url'
import vue from '@vitejs/plugin-vue'
import Components from 'unplugin-vue-components/vite'
import { VantResolver } from '@vant/auto-import-resolver'
import { VitePWA } from 'vite-plugin-pwa'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const pwaEnabled = env.VITE_PWA_ENABLED !== 'false'

  return {
    plugins: [
      vue(),
      Components({ resolvers: [VantResolver()], dts: 'src/components.d.ts' }),
      ...(pwaEnabled
        ? [
            VitePWA({
              registerType: 'autoUpdate',
              injectRegister: 'auto',
              includeAssets: ['favicon.svg'],
              manifest: {
                name: 'ScaffoldTutor 学习系统',
                short_name: '学习系统',
                description: '面向高校项目制课程的人机协同学习系统',
                theme_color: '#1989fa',
                background_color: '#ffffff',
                display: 'standalone',
                start_url: './',
                icons: [
                  {
                    src: 'favicon.svg',
                    sizes: 'any',
                    type: 'image/svg+xml',
                    purpose: 'any'
                  }
                ]
              },
              workbox: {
                globPatterns: ['**/*.{js,css,html,svg,ico,woff,woff2}']
              }
            })
          ]
        : [])
    ],
    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url))
      }
    },
    server: {
      proxy: {
        '/health': { target: 'http://127.0.0.1:8000', changeOrigin: true },
        '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true }
      }
    }
  }
})