import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import './styles/tokens.css'
import { router } from './router'
import { setupConnectivityListeners } from './stores/connectivity'
import { setupErrorBoundary } from './utils/errorBoundary'

const app = createApp(App)

setupErrorBoundary(app)

app.use(createPinia())
app.use(router)

setupConnectivityListeners()

app.mount('#app')
