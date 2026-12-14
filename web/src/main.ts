import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import './styles/tokens.css'
import './styles/student.css'
import './styles/teacher.css'
import { router } from './router'
import { setupConnectivityListeners } from './stores/connectivity'
import { setupErrorBoundary } from './utils/errorBoundary'
import { registerMotionDirectives } from './directives/motion'
import { setupGlobalRipple } from './directives/motion'
import { applyMotionPref, isMotionOff } from './utils/motionPref'

const app = createApp(App)

applyMotionPref(isMotionOff())
setupErrorBoundary(app)
registerMotionDirectives(app)
setupGlobalRipple()

app.use(createPinia())
app.use(router)

setupConnectivityListeners()

app.mount('#app')
