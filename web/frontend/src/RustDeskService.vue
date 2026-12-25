<script setup lang="ts">
import { onMounted, ref } from 'vue'
const props=defineProps<{api:(path:string, options?:RequestInit)=>Promise<any>}>()
const state=ref<Record<string,string>>({})
const error=ref('')
const loading=ref(false)
const actions={start:'启动',stop:'停止',restart:'重启'}
async function run(action?:keyof typeof actions) {
  if(loading.value) return
  if(action && !window.confirm('确认'+actions[action]+' RustDesk 服务？停止或重启会中断现有连接，请保留其他管理通道。')) return
  loading.value=true
  error.value=''
  try {
    state.value=await props.api('/api/v1/rustdesk',action?{method:'POST',body:JSON.stringify({action,confirm:true})}:{})
  } catch(e){error.value=e instanceof Error?e.message:'操作失败'}
  finally{loading.value=false}
}
onMounted(()=>run())
</script>
<template>
  <section class="panel full-panel">
    <div class="panel-heading"><div><h3>RustDesk 客户端</h3><p>显示本机服务状态。外部连通性和身份认证需通过另一台客户端验证。</p></div>
      <el-button :loading="loading" @click="run()">刷新</el-button></div>
    <div v-if="error" class="error-banner">{{ error }}</div>
    <p v-if="state.LoadState==='not-found'">未找到 rustdesk.service，请先安装 RustDesk 客户端。</p>
    <div class="detail-grid"><div v-for="(label,key) in {ActiveState:'运行状态',SubState:'进程状态',UnitFileState:'开机启动',MainPID:'进程 ID'}" :key="key">
      <small>{{ label }}</small><b>{{ state[key] || '—' }}</b></div></div>
    <div v-if="state.LoadState==='loaded'" class="task-card-actions">
      <el-button v-for="(label,key) in actions" :key="key" :disabled="loading || (key==='start' && state.ActiveState==='active') || (key==='stop' && state.ActiveState==='inactive')" @click="run(key)">{{ label }}</el-button>
    </div>
  </section>
</template>
