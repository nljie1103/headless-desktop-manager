<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
type Choice = Record<string,string>
const props = defineProps<{ saved:Record<string,any>, pending:boolean, api:(path:string,opts?:RequestInit)=>Promise<any> }>()
const emit = defineEmits<{save:[choice:Choice],stop:[]}>()
const fields = [
  {key:'desktop',title:'桌面环境', options:{gnome:'GNOME',xfce:'XFCE',mate:'MATE',kde:'KDE Plasma',external:'外部服务提供'}},
  {key:'protocol',title:'图形协议', options:{xorg:'Xorg / X11',wayland:'Wayland',vnc:'沿用外部 VNC'}},
  {key:'manager',title:'登录管理器', options:{none:'不启用',keep:'保持系统现状',gdm3:'GDM3',lightdm:'LightDM',sddm:'SDDM'}},
  {key:'output',title:'显示输出', options:{keep:'保持当前输出',physical:'物理显示器',dummy:'Xorg Dummy',vkms:'VKMS',xvfb:'Xvfb',tigervnc:'TigerVNC 虚拟显示'}},
  {key:'access',title:'远程访问', options:{web:'仅网页桌面',rustdesk:'仅 RustDesk', 'web-rustdesk':'网页 + RustDesk 同屏',vnc:'已有本机 VNC',rdp:'原生 RDP（xrdp）'}}
]
const choice=reactive<Choice>({mode:'',desktop:'',protocol:'',manager:'',output:'',access:''})
const issues=ref<string[]>([])
const checking=ref(false)
const system=computed(()=>choice.mode==='system')
const complete=computed(()=>Object.values(choice).every(Boolean))
const unattended=ref(false)
const canAuto=computed(()=>system.value && ['gdm3','lightdm','sddm'].includes(choice.manager))
const selected=computed(()=>({...choice,manager:choice.manager+(canAuto.value && unattended.value?'-auto':'')}))
const running=computed(()=>props.saved.ready && !['rdp','rustdesk'].includes(props.saved.access))
function conflict(key:string,value:string){
  const p:Choice={...choice,[key]:value}
  if(!p.mode) return ''
  const accepts=(name:string,...values:string[])=>!p[name] || values.includes(p[name])
  const host=p.mode==='system'
  if(host && !accepts('output','physical','dummy','vkms','keep')) return '系统桌面不能新建虚拟会话'
  if(!host && !accepts('manager','none')) return '独立桌面不启用登录管理器'
  if(!host && !accepts('access','web','rdp','vnc')) return 'RustDesk 需要系统桌面'
  if(host && !accepts('protocol','xorg','vnc')) return '系统共享要求 X11'
  if(p.desktop==='external' || p.protocol==='vnc' || ['vnc','rdp'].includes(p.access) || (!host && p.output==='keep')){
    if(!accepts('desktop','external') || !accepts('manager',host?'keep':'none') || !accepts('output','keep') ||
       !(accepts('access','rdp') && accepts('protocol','xorg') || accepts('access','vnc') && accepts('protocol','vnc')))
      return '外部服务需要外部桌面、保留输出和匹配的协议'
  }else if(!host){
    if(!accepts('output','tigervnc','xvfb')) return '独立网页桌面需要 TigerVNC 或 Xvfb'
    if(p.protocol==='wayland' && !accepts('desktop','xfce','gnome')) return '嵌套 Wayland 仅支持 GNOME 或 XFCE'
  }
  return ''
}
function changeMode(mode:string){
  if(mode===choice.mode) return
  for(const k of Object.keys(choice)) choice[k]=''
  choice.mode=mode
  unattended.value=false
}
watch(canAuto,v=>{if(!v) unattended.value=false})
const locked=computed(()=>props.pending || running.value || props.saved.setup?.state==='starting')
watch(()=>props.saved, value=>{
  for(const key of Object.keys(choice)) choice[key]=value[key] || ''
  unattended.value=choice.manager.endsWith('-auto')
  choice.manager=choice.manager.replace(/-auto$/,'')
},{immediate:true})
watch(()=>JSON.stringify(selected.value), async (body,_,cleanup)=>{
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
        <span><input type="radio" name="desk-mode" :value="m" :checked="choice.mode===m" @change="changeMode(m)" :disabled="locked" />{{ m==='system'?'系统桌面':'独立虚拟桌面' }}</span>
        <small>{{ m==='system'?'使用本机 X11 会话，可单独使用网页或 RustDesk。':'独立会话与主机分开，或接入已有 VNC / RDP。' }}</small>
      </label>
    </div>
    <div class="options">
      <label v-for="f in fields" :key="f.key">{{ f.title }}
        <select v-model="choice[f.key]" :name="f.key" :disabled="locked">
          <option value="">请选择{{ f.title }}</option>
          <option v-for="(title,key) in f.options" :key="key" :value="key" :disabled="!!conflict(f.key,String(key))" :title="conflict(f.key,String(key))">{{ title }}{{ conflict(f.key,String(key)) ? " · "+conflict(f.key,String(key)) : "" }}</option>
        </select>
      </label>
    </div>
    <label v-if="system"><input type="checkbox" v-model="unattended" :disabled="locked || !canAuto" /> 无人值守（选择 GDM3、LightDM 或 SDDM 后可用）</label>
    <p>灰色选项与当前选择冲突。可先将相关选项改回“请选择”。</p>
    <p v-if="system && canAuto && unattended">部署后重启自动登录无 sudo 权限的 hdm-seat。主机控制台可直接操作，网页无需原桌面确认。</p>
    <p v-else-if="system && ['web','web-rustdesk'].includes(choice.access)">共享一个已登录、解锁的单屏 X11 桌面，连接时在原桌面确认。{{ choice.access==='web'?'仅网页模式不安装 RustDesk。':'同屏需 RustDesk 使用同一显示编号并允许键鼠控制。' }}</p>
    <p v-else-if="choice.access==='rdp'">使用原生客户端连接 xrdp，可能创建单独会话。系统模式保留登录管理器和输出，独立模式不启用登录管理器。</p>
    <p v-else-if="choice.access==='vnc'">连接已有本机 VNC，保留原服务的认证要求和输出。</p>
    <p v-else-if="choice.access==='rustdesk'">仅安装和启用 RustDesk，需另行设置客户端权限和访问密码。</p>
    <p v-else-if="!system && choice.mode">独立会话无需登录管理器，可选 TigerVNC 或 Xvfb。实验性嵌套 Wayland 需要 GNOME Shell 支持嵌套或 XFCE 4.20+ 与 labwc。</p>
    <div v-if="issues.length" class="error-banner" role="alert"><div v-for="item in issues" :key="item">{{ item }}</div></div>
    <p v-else-if="complete" role="status">{{ checking?'正在校验…':'组合符合规则。启动时还会检查主机实际环境。' }}</p>
    <el-button v-if="running" type="danger" plain :loading="pending" @click="emit('stop')">{{ system?'结束网页共享':'停止网页桌面' }}</el-button>
    <el-button v-else type="primary" :loading="pending" :disabled="!complete || locked || checking || !!issues.length" @click="emit('save',selected)">保存并前往远程桌面</el-button>
  </section>
</template>
<style scoped>
.choice{margin-bottom:16px}.options,.modes{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,215px),1fr));gap:14px;margin:18px 0}
label{display:grid;gap:8px;font-size:13px;min-width:0}.modes label,select{border:1px solid var(--border);border-radius:8px;background:var(--background);color:inherit;padding:12px;min-width:0}
.modes label{cursor:pointer}.modes .selected{border-color:var(--el-color-primary,#409eff)}input{vertical-align:middle;margin-right:8px}
p,small{font-size:12px;color:var(--muted-foreground);line-height:1.7}
</style>
