<script setup lang="ts">
import { computed, ref, watch } from 'vue'
type Entry = {
  task_id: string; action: string; package?: string; status: string; message: string
  updated_at: number; started_at: number; log_tail: string; exit_code?: number
}
const props = defineProps<{api: (path: string) => Promise<any>, revision: string, busy: boolean}>()
defineEmits<{retry: [action: 'install'|'remove', name: string]}>()
const labels: Record<string,string> = {install:'安装', remove:'卸载', update:'在线更新', rollback:'回滚'}
const items = ref<Entry[]>([])
const filter = ref('')
const notice = ref('')
const visible = computed(() => items.value.filter(t => !filter.value || t.action === filter.value))
let serial = 0
watch(() => props.revision, async () => {
  const current = ++serial
  try {
    const result = await props.api('/api/v1/tasks')
    if (current !== serial) return
    items.value = result.items ?? []
    notice.value = result.warning || ''
  } catch { notice.value = '任务历史暂不可用，请刷新重试。' }
}, {immediate:true})
function download(task: Entry) {
  const url = URL.createObjectURL(new Blob([task.message, '\n', task.log_tail], {type:'text/plain'}))
  const link = document.createElement('a')
  link.href = url
  link.download = 'hdm-' + task.task_id + '.log'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
async function copy(task: Entry) {
  try { await navigator.clipboard.writeText(task.log_tail || task.message); notice.value = '日志已复制。' }
  catch { notice.value = '浏览器无法访问剪贴板，请手动复制或下载。' }
}
</script>
<template>
  <article class="task-card">
    <div class="task-card-heading"><b>最近 50 条任务</b>
      <select v-model="filter" aria-label="筛选任务"><option value="">全部类型</option>
        <option v-for="(label,key) in labels" :key="key" :value="key">{{ label }}</option>
      </select>
    </div>
    <p role="status">{{ notice }}</p>
    <p v-if="!visible.length && !notice">暂无已完成的任务。</p>
    <details v-for="t in visible" :key="t.task_id">
      <summary>{{ labels[t.action] }} {{ t.package }} · {{ t.status === 'success' ? '成功' : '失败' }} · {{ new Date(t.updated_at*1000).toLocaleString() }} · {{ Math.max(0,t.updated_at-t.started_at) }} 秒</summary>
      <p>{{ t.message }} · 退出码 {{ t.exit_code ?? '—' }}</p>
      <pre class="task-log">{{ t.log_tail || '没有额外输出' }}</pre>
      <div class="tools">
        <button class="text-button" @click="copy(t)">复制日志</button>
        <button class="text-button" @click="download(t)">下载日志尾部</button>
        <button v-if="t.status === 'failed' && t.package && (t.action==='install'||t.action==='remove')" class="text-button" :disabled="busy" @click="$emit('retry', t.action, t.package)">重新预览</button>
      </div>
    </details>
  </article>
</template>
<style scoped>
details{border-top:1px solid var(--border);padding:12px 0;font-size:12px;overflow-wrap:anywhere}
summary,select{cursor:pointer}select{padding:6px;border-radius:6px;background:var(--background);color:inherit;border:1px solid var(--border)}
.tools{display:flex;flex-wrap:wrap;gap:14px}
</style>
