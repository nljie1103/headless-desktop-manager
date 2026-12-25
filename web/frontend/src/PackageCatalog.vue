<script setup lang="ts">
import {ref, watch} from 'vue'
const props = defineProps<{api: (path:string)=>Promise<any>, query:string, busy:boolean}>()
defineEmits<{install:[name:string]}>()
const page = ref(1)
const total = ref(0)
const error = ref('')
const loading = ref(false)
const items = ref<{name:string; version:string|null; installed:string|null}[]>([])
watch(() => props.query, () => { page.value=1 })
watch([() => props.query.trim(), page], ([q,n], _, cleanup) => {
  items.value=[]
  total.value=0
  error.value=''
  loading.value=false
  if(q.length < 2) return
  let active=true
  loading.value=true
  const timer=setTimeout(async () => {
    try {
      const data=await props.api('/api/v1/software/search?q='+encodeURIComponent(q)+'&page='+n)
      if(active){ items.value=data.items; total.value=data.total }
    } catch(e){ if(active) error.value=e instanceof Error ? e.message : '搜索失败' }
    finally { if(active) loading.value=false }
  },350)
  cleanup(()=>{active=false;clearTimeout(timer)})
},{immediate:true})
</script>
<template>
  <div class="package-list">
    <p class="empty-state" role="status">{{ error || (query.trim().length < 2 ? '输入至少两个字符，搜索本机 APT 索引。' : loading ? '正在搜索…' : '匹配 '+total+' 个包名 · 第 '+page+' 页') }}</p>
    <div v-for="item in items" :key="item.name" class="package-row">
      <span>{{ item.name }}</span><code>{{ item.version || '无候选版本' }}</code>
      <span v-if="item.installed">已装 {{ item.installed }}</span>
      <button v-else class="text-button" :disabled="busy || !item.version" @click="$emit('install',item.name)">预览安装</button>
    </div>
    <div v-if="page>1 || total>15" class="task-card-actions">
      <el-button :disabled="page===1 || loading" @click="page--">上一页</el-button>
      <el-button :disabled="page*15>=total || loading" @click="page++">下一页</el-button>
    </div>
  </div>
</template>
