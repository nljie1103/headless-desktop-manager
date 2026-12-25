<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
type Choice = Record<string,string>
const props = defineProps<{ saved:Record<string,any>, pending:boolean, api:(path:string,opts?:RequestInit)=>Promise<any> }>()
const emit = defineEmits<{save:[choice:Choice],stop:[]}>()
const fields = [
  {key:'desktop',title:'桌面环境', options:{gnome:'GNOME',xfce:'XFCE',mate:'MATE',kde:'KDE Plasma',external:'外部服务提供'}},
  {key:'protocol',title:'图形协议', options:{xorg:'Xorg / X11',wayland:'Wayland',vnc:'沿用外部 VNC'}},
  {key:'manager',title:'登录管理器', options:{none:'不启用',keep:'保持系统现状',gdm3:'GDM3',lightdm:'LightDM','lightdm-auto':'LightDM 无人值守（专用账户）',sddm:'SDDM'}},
  {key:'output',title:'显示输出', options:{keep:'保持当前输出',physical:'物理显示器',dummy:'Xorg Dummy',vkms:'VKMS',xvfb:'Xvfb',tigervnc:'TigerVNC 虚拟显示'}},
  {key:'access',title:'远程访问', options:{web:'网页桌面', 'web-rustdesk':'网页 + RustDesk 同屏',vnc:'已有本机 VNC',rdp:'原生 RDP（xrdp）'}}
]
const choice=reactive<Choice>({mode:'',desktop:'',protocol:'',manager:'',output:'',access:''})
const issues=ref<string[]>([])
const checking=ref(false)
const system=computed(()=>choice.mode==='system')
const complete=computed(()=>Object.values(choice).every(Boolean))
const running=computed(()=>props.saved.ready && props.saved.access!=='rdp')
const locked=computed(()=>props.pending || running.value || props.saved.setup?.state==='starting')
watch(()=>props.saved, value=>{
  for(const key of Object.keys(choice)) choice[key]=value[key] || ''
},{immediate:true})
watch(()=>JSON.stringify(choice), async (body,_,cleanup)=>{
  let active=true
  cleanup(()=>{ active=false })
  issues.value=[]
  checking.value=complete.value
  if(!complete.value) return
  try{
    const data=await props.api('/api/v1/desktop/compatibility',{method:'POST',body})
    if(active) issues.value=data.issues
  }catch{if(active) issues.value=['无法检查兼容性，请刷新后重试。']}
  finally{if(active) checking.value=false}
},{immediate:true})
</script>
<template>
  <section class="panel full-panel choice">
    <div class="panel-heading"><div><h3>桌面与远程访问</h3>
      <p>选择模式并填写五项配置。保存只记录选择，开启时才会执行系统操作。</p>
    </div></div>
    <div class="modes">
      <label v-for="m in ['virtual','system']" :key="m" :class="{selected:choice.mode===m}">
        <span><input type="radio" name="desk-mode" :value="m" v-model="choice.mode" :disabled="locked" />{{ m==='system'?'系统桌面':'独立虚拟桌面' }}</span>
        <small>{{ m==='system'?'共享已登录的本机 X11 会话，跟随 RustDesk。':'独立会话与主机分开，或接入已有 VNC / RDP。' }}</small>
      </label>
    </div>
    <div class="options">
      <label v-for="f in fields" :key="f.key">{{ f.title }}
        <select v-model="choice[f.key]" :name="f.key" :disabled="locked">
          <option value="" disabled>请选择{{ f.title }}</option>
          <option v-for="(title,key) in f.options" :key="key" :value="key">{{ title }}</option>
        </select>
      </label>
    </div>
    <p v-if="system && choice.manager==='lightdm-auto'">需预装 LightDM、所选 X11 桌面及显示驱动，并配置 RustDesk 服务及键鼠权限。保存后在远程桌面单独开启。重启将自动登录无 sudo 权限的 hdm-seat，主机控制台可直接操作此桌面。</p>
    <p v-else-if="system">登录管理器和显示输出用于核对当前主机，不切换登录服务。需要唯一已解锁的本地 X11 用户、单屏及该用户的 RustDesk 捕获进程。网页连接时在原桌面确认。</p>
    <p v-else-if="choice.access==='rdp'">请选择外部服务提供、X11、不启用登录管理器、保持当前输出。使用已配置的 xrdp 和原生客户端，可能创建单独会话。</p>
    <p v-else-if="choice.access==='vnc'">请选择外部服务提供、沿用外部 VNC、不启用登录管理器、保持当前输出。保留原服务的认证要求。</p>
    <p v-else-if="choice.mode">独立会话无需登录管理器，可选 TigerVNC 或 Xvfb。实验性嵌套 Wayland 需要 GNOME Shell 支持嵌套或 XFCE 4.20+ 与 labwc。</p>
    <div v-if="issues.length" class="error-banner" role="alert"><div v-for="item in issues" :key="item">{{ item }}</div></div>
    <p v-else-if="complete" role="status">{{ checking?'正在校验…':'组合符合规则。启动时还会检查主机实际环境。' }}</p>
    <el-button v-if="running" type="danger" plain :loading="pending" @click="emit('stop')">{{ system?'结束网页共享':'停止网页桌面' }}</el-button>
    <el-button v-else type="primary" :loading="pending" :disabled="!complete || locked || checking || !!issues.length" @click="emit('save',{...choice})">保存并前往远程桌面</el-button>
  </section>
</template>
<style scoped>
.choice{margin-bottom:16px}.options,.modes{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,215px),1fr));gap:14px;margin:18px 0}
label{display:grid;gap:8px;font-size:13px;min-width:0}.modes label,select{border:1px solid var(--border);border-radius:8px;background:var(--background);color:inherit;padding:12px;min-width:0}
.modes label{cursor:pointer}.modes .selected{border-color:var(--el-color-primary,#409eff)}input{vertical-align:middle;margin-right:8px}
p,small{font-size:12px;color:var(--muted-foreground);line-height:1.7}
</style>
