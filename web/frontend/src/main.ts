import { createApp } from 'vue'
import { ElButton, ElInput } from 'element-plus'
import 'element-plus/theme-chalk/base.css'
import 'element-plus/theme-chalk/el-button.css'
import 'element-plus/theme-chalk/el-input.css'
import './style.css'
import App from './App.vue'

const app = createApp(App)
app.component('ElButton', ElButton)
app.component('ElInput', ElInput)
app.mount('#app')
