import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import { router } from './router'
import { setupConnectivityListeners } from './stores/connectivity'

const app = createApp(App)

app.use(createPinia())
app.use(router)

setupConnectivityListeners()

app.mount('#app')