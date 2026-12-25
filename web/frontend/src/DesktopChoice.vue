<script setup lang="ts">
import { computed, ref, watch } from 'vue'
const props = defineProps<{saved:Record<string,any>, pending:boolean}>()
const emit = defineEmits<{save:[desktop:string,protocol:string],stop:[]}>()
const desktop=ref('')
const protocol=ref('')
watch(()=>props.saved, value=>{
  desktop.value=value.desktop || ''
  protocol.value=value.protocol || ''
},{immediate:true})
const locked=computed(()=>props.pending || props.saved.ready || props.saved.setup?.state==='starting')
const valid=computed(()=>desktop.value && protocol.value && !(desktop.value==='mate' && protocol.value==='wayland'))
function change(){
  if(desktop.value==='external') protocol.value='vnc'
  else if(protocol.value==='vnc') protocol.value=''
}
</script>
<template>
  <section class="panel full-panel choice">
    <div class="panel-heading"><div><h3>网页桌面设置</h3>
      <p>{{ saved.desktop ? '保存后进入远程桌面，点击开启才会准备所需组件。' : '请先选择桌面环境和图形协议。HDM 不会替你选择或修改系统登录桌面。' }}</p>
    </div></div>
    <div class="options">
      <label>桌面环境
        <select v-model="desktop" :disabled="locked" @change="change">
          <option value="" disabled>请选择桌面环境</option>
          <option value="gnome">GNOME</option><option value="xfce">XFCE</option>
          <option value="mate">MATE</option><option value="external">使用已有本机 VNC</option>
        </select>
      </label>
      <label>图形协议
        <select v-model="protocol" :disabled="locked || desktop==='external'">
          <option value="" disabled>请选择图形协议</option>
          <option value="xorg">Xorg / X11</option><option value="wayland">Wayland（嵌套，实验性）</option>
          <option v-if="desktop==='external'" value="vnc">由现有 VNC 会话提供</option>
        </select>
      </label>
    </div>
    <p v-if="desktop==='mate' && protocol==='wayland'">当前未提供 MATE 的 Wayland 启动方式，请调整选择。</p>
    <p v-else-if="protocol==='wayland'">使用独立虚拟屏幕承载 Wayland 合成器。需要支持嵌套模式的 GNOME Shell 或 XFCE 4.20+ 与 labwc，无法启动时不会改用 X11。</p>
    <p v-else-if="protocol==='xorg'">通过 TigerVNC 的 X11 虚拟显示运行独立会话。GNOME 需要发行版保留 X11 支持。</p>
    <p v-if="saved.ready">请先保存桌面中的工作并停止当前会话，然后再更换组合。</p>
    <el-button v-if="saved.ready" type="danger" plain :loading="pending" @click="emit('stop')">停止网页桌面</el-button>
    <el-button v-else type="primary" :loading="pending" :disabled="!valid || locked" @click="emit('save',desktop,protocol)">保存并前往远程桌面</el-button>
  </section>
</template>
<style scoped>
.choice{margin-bottom:16px}.options{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:16px;margin:18px 0}
label{display:grid;gap:8px;font-size:13px}select{border:1px solid var(--border);border-radius:8px;background:var(--background);color:inherit;padding:10px;min-width:0}
p{font-size:12px;color:var(--muted-foreground);line-height:1.7}
</style>
