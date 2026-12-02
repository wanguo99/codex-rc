import { createApp } from 'vue'
import App from './App.vue'
import './style.css'
import './theme.css'
createApp(App).mount('#app')

if ('serviceWorker' in navigator && window.isSecureContext)
  void navigator.serviceWorker.register('/sw.js').catch(() => {})
