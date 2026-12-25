<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
type Choice = Record<string,string>
const props = defineProps<{ inventory:Record<string,any>|null, saved:Record<string,any>, pending:boolean, api:(path:string,opts?:RequestInit)=>Promise<any> }>()
const emit = defineEmits<{save:[choice:Choice],stop:[]}>()
const fields: {key:string,title:string,options:Choice}[] = [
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
  if(!choice.mode) choice.mode='system'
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
const detected=computed<Choice>(()=>props.inventory?.detected || {})
const detectedText=computed(()=>fields.filter(f=>detected.value[f.key]).map(f=>f.options[detected.value[f.key]]).join(' · '))
function useDetected(){
  for(const f of fields){
    const key=detected.value[f.key]
    if(!choice[f.key] && key && f.options[key] && !conflict(f.key,key)) choice[f.key]=key
  }
}
const opened=ref('')
function leave(event:FocusEvent){
  if(!(event.currentTarget as HTMLElement).contains(event.relatedTarget as Node|null)) opened.value=''
}
const tips:Choice={
  gnome:'Ubuntu 默认桌面，界面简洁，适合资源充足的主机',xfce:'轻量，适合小内存云主机',mate:'传统布局，资源占用适中',kde:'可定制的 Plasma 工作区',external:'沿用外部服务提供的会话',
  xorg:'X11，可直接抓取系统屏幕并共享键鼠',wayland:'现代合成协议，当前共享桥不支持整屏',vnc:'使用已有的本机回环 VNC 服务',
  none:'关闭系统图形登录，需自行启动 X11',keep:'保留本机当前设置',gdm3:'适配 GNOME，部署时启用 X11',lightdm:'轻量登录管理器，适合 XFCE 与 MATE',sddm:'适配 Plasma，支持选择会话',
  dummy:'用 Xorg 虚拟显示驱动提供无头屏幕',vkms:'使用内核虚拟显示模块',physical:'已连接的 DRM 显示输出',xvfb:'内存中的独立 X11 显示',tigervnc:'自带独立虚拟显示服务',
  web:'用 X0tigervnc 共享现有 Xorg，不另开桌面',rustdesk:'通过原生 RustDesk 客户端访问','web-rustdesk':'双端共用同一显示编号和键鼠',rdp:'通过 xrdp 登录，可能创建其他会话'
}
function status(key:string){
  const installed=props.inventory?.graphics?.installed?.[key]
  if(key==='physical') return installed?'已连接':'未检测到连接'
  if(key==='vkms') return installed?'已加载':'未加载'
  return installed===undefined?'':installed?'已安装':'未安装'
}
function options(field:typeof fields[number]){
  const installed=props.inventory?.graphics?.installed||{}
  return Object.entries(field.options).filter(([key])=>!(system.value && ['xvfb','tigervnc'].includes(key)))
    .sort(([a],[b])=>Number(detected.value[field.key]===b)-Number(detected.value[field.key]===a)
      || Number(!!installed[b])-Number(!!installed[a]))
}
function choose(field:string,key:string){
  choice[field]=key
  opened.value=''
}
</script>

<template>
  <section class="panel full-panel choice">
    <div class="panel-heading"><div><h3>桌面与远程访问</h3>
      <p>此配置应用于整台主机。保存后请到远程桌面确认部署，选择已安装的组件可复用当前环境。</p>
    </div></div>
    <div v-if="!system" class="error-banner">当前使用旧版独立桌面。停止后可切换为全机配置。<el-button :disabled="locked" @click="changeMode('system')">改用系统桌面</el-button></div>
    <div v-if="inventory?.graphics" class="drm-info">
      <b>DRM</b> {{inventory.graphics.cards.map((c:any)=>c.name+' · '+c.driver).join('，') || '未发现显卡'}}
      <span>已连接 {{ inventory.graphics.connected.join('，') || '无' }}</span>
      <span>登录管理器 {{inventory.display_manager?.service || '未识别'}}</span>
    </div>
    <p v-if="system && detectedText">主机识别结果　{{detectedText}}
      <el-button size="small" :disabled="locked" @click="useDetected">填入兼容的空白项</el-button>
    </p>
    <p v-if="system && inventory?.graphics?.cards?.length && !inventory.graphics.connected.length">内核已识别 DRM 显卡，未发现已连接的显示器。已有可用 X11 屏幕时可保持当前输出，无头主机也可选择 Dummy 或 VKMS。</p>
    <div class="options" @keydown.esc="opened=''">
      <div v-for="f in fields" :key="f.key" class="pick" @focusout="leave($event)">
        <label>{{f.title}}</label>
        <button type="button" class="pick-head" :aria-expanded="opened===f.key" :data-field="f.key" :disabled="locked" @click="opened=opened===f.key?'':f.key">
          <span>{{ (f.options as Choice)[choice[f.key]] || '请选择'+f.title }}</span><small>{{status(choice[f.key])}} ⌄</small>
        </button>
        <div v-if="opened===f.key" class="pick-menu">
          <button type="button" @click="choose(f.key,'')">清空选择</button>
          <button v-for="[key,title] in options(f)" :key="key" type="button" :data-option="key" :disabled="!!conflict(f.key,key)" @click="choose(f.key,key)">
            <span>{{title}}<em>{{detected[f.key]===key?'已识别 · ':''}}{{status(key)}}</em></span>
            <small>{{tips[key]}}</small><small v-if="conflict(f.key,key)">{{conflict(f.key,key)}}</small>
          </button>
        </div>
      </div>
    </div>
    <label v-if="system"><input type="checkbox" v-model="unattended" :disabled="locked || !canAuto" /> 无人值守（选择 GDM3、LightDM 或 SDDM 后可用）</label>
    <p>灰色选项与当前选择冲突。可先清空相关选项。</p>
    <p v-if="system && canAuto && unattended">部署后重启自动登录无 sudo 权限的 hdm-seat。主机控制台可直接操作，网页无需原桌面确认。</p>
    <p v-else-if="system && ['web','web-rustdesk'].includes(choice.access)">共享一个已登录、解锁的单屏 X11 桌面，连接时在原桌面确认。{{ choice.access==='web'?'仅网页模式不安装 RustDesk。':'同屏需 RustDesk 使用同一显示编号并允许键鼠控制。' }}</p>
    <p v-else-if="choice.access==='rdp'">使用原生客户端连接 xrdp，可能创建单独会话。系统模式保留登录管理器和输出，独立模式不启用登录管理器。</p>
    <p v-else-if="choice.access==='vnc'">连接已有本机 VNC，保留原服务的认证要求和输出。</p>
    <p v-else-if="choice.access==='rustdesk'">仅安装和启用 RustDesk，需另行设置客户端权限和访问密码。</p>
    <p v-else-if="!system && choice.mode">独立会话无需登录管理器，可选 TigerVNC 或 Xvfb。实验性嵌套 Wayland 需要 GNOME Shell 支持嵌套或 XFCE 4.20+ 与 labwc。</p>
    <div v-if="issues.length" class="error-banner" role="alert"><div v-for="item in issues" :key="item">{{ item }}</div></div>
    <p v-else-if="complete" role="status">{{ checking?'正在校验…':'组合符合规则。启动时还会检查主机实际环境。' }}</p>
    <el-button v-if="running" type="danger" plain :loading="pending" @click="emit('stop')">{{ system?'结束网页共享':'停止网页桌面' }}</el-button>
    <el-button v-else class="save-choice" type="primary" :loading="pending" :disabled="!complete || locked || checking || !!issues.length" @click="emit('save',selected)">保存并前往远程桌面</el-button>
  </section>
</template>
<style scoped>
.choice{margin-bottom:16px}.options,.modes{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,215px),1fr));gap:14px;margin:18px 0}
label{display:grid;gap:8px;font-size:13px;min-width:0}.modes label,select{border:1px solid var(--border);border-radius:8px;background:var(--background);color:inherit;padding:12px;min-width:0}
.modes label{cursor:pointer}.modes .selected{border-color:var(--el-color-primary,#409eff)}input{vertical-align:middle;margin-right:8px}
p,small{font-size:12px;color:var(--muted-foreground);line-height:1.7}
.choice{overflow:visible;position:relative;z-index:2}.drm-info{display:flex;gap:12px;flex-wrap:wrap;font-size:13px;color:var(--muted-foreground)}
.pick{position:relative;min-width:0}.pick button{width:100%;background:var(--card);color:inherit;text-align:left;border:0;cursor:pointer;padding:11px;font-size:13px}
.pick .pick-head,.pick-menu span{display:flex;justify-content:space-between;align-items:center;gap:6px}
.pick .pick-head{border:1px solid var(--border);border-radius:9px;margin-top:8px}.pick small{color:var(--muted-foreground);font-size:11px;line-height:1.6}
.pick-menu{position:absolute;z-index:4;width:max(100%,240px);max-width:85vw;max-height:310px;overflow:auto;padding:5px;background:var(--card);border:1px solid var(--border);box-shadow:0 12px 32px #17255823;border-radius:12px}
.pick:last-child .pick-menu{right:0}.pick-menu button:hover,.pick-menu button:focus-visible{background:var(--muted);border-radius:8px}.pick button:disabled{opacity:.54;cursor:not-allowed}.pick-menu em{font-style:normal;color:var(--muted-foreground);font-size:11px}
</style>
