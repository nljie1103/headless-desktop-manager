<script setup lang="ts">
import {ref,onMounted} from 'vue'
const props=defineProps<{api:(path:string,options?:RequestInit)=>Promise<any>,mirrors?:boolean}>()
const state=ref<Record<string,any>>({})
const pending=ref(false), note=ref(''), problem=ref('')
const server=ref(''),relay=ref(''),key=ref(''),password=ref(''),mirror=ref('official')
const flags:Record<string,string>={'enable-keyboard':'键盘与鼠标','enable-clipboard':'剪贴板','enable-file-transfer':'文件传输','enable-audio':'音频','enable-tunnel':'TCP 隧道','enable-remote-restart':'远程重启','enable-record-session':'录制会话','allow-remote-config-modification':'修改远程配置'}
async function run(action:string,values:Record<string,string>={},message=''){
  if(pending.value || (message && !confirm(message))) return
  pending.value=true
  note.value=problem.value=''
  try{
    const data=await props.api('/api/v1/system/operations',{method:'POST',body:JSON.stringify({action,...values,confirm:!!message})})
    state.value=data
    if(action==='info'||action==='servers'){
      server.value=data.server||''
      relay.value=data.relay||''
    }
    if(message) note.value=props.mirrors?'源文件已更新，APT 索引刷新成功。':'操作已完成。请使用另一台设备核实连接和实际权限。'
  }catch(e){problem.value=e instanceof Error?e.message:'操作失败'}
  finally{pending.value=false;password.value='';key.value=''}
}
const describe=(flag:string,data:any)=>data?.permissions?.[flag]==='Y'?'允许':data?.permissions?.[flag]==='N'?'禁止':'未核实'
function permission(flag:string,value:string){
  const risk=flag==='allow-remote-config-modification' && value==='Y'?'连接方将能修改 RustDesk 配置。此权限不授予 Linux sudo。':''
  void run('permission',{flag,value},(value==='Y'?'允许':'禁止')+flags[flag]+'？'+risk+'将切换到自定义模式，原先单项限制可能重新生效。'+warning)
}
const warning='操作可能重启 RustDesk 并断开现有连接。请保留 SSH 管理通道。'
function refresh(){if(props.mirrors) void run('mirror',{mirror:'status'});else void run('info')}
onMounted(refresh)
</script>
<template>
<section class="host-settings">
  <div class="panel-heading"><h3>{{mirrors?'系统 APT 镜像源':'RustDesk管理'}}</h3><el-button :disabled="pending" @click="refresh">重新读取</el-button></div>
  <p v-if="pending" role="status">正在处理，请勿重复提交…</p>
  <p v-if="note" role="status">{{note}}</p><div v-if="problem" class="error-banner">{{problem}}</div>
  <fieldset :disabled="pending">
  <template v-if="mirrors">
    <p>当前源 {{state.hosts?.join(' · ') || '未识别'}}。适用于 Debian / Ubuntu 主仓库，保留独立安全源与第三方仓库。</p>
    <select v-model="mirror" aria-label="系统软件源"><option value="official">官方源</option><option value="tuna">清华 TUNA</option><option value="ustc">中国科学技术大学</option><option value="aliyun">阿里云</option></select>
    <el-button :disabled="pending" @click="run('mirror',{mirror},'备份并切换全机 APT 主仓库，刷新索引？')">应用到全机</el-button>
    <el-button v-if="state.backup" :disabled="pending" @click="run('mirror',{mirror:'restore'},'恢复原有源并刷新索引？')">恢复原镜像</el-button>
  </template>
  <template v-else>
    <div class="host-row"><b>设备 ID　{{state.id||'尚未获取'}}</b><span>版本 {{state.version||'未检测到'}}</span>
    <el-button type="primary" :disabled="pending" @click="run('install',{},'安装官方最新发布的 RustDesk 客户端并启用服务？'+warning)">安装或更新最新版</el-button></div>
    <p>使用「桌面与远程访问」中部署的系统桌面。网页与 RustDesk 共用同一屏幕时，请选择双端同屏并启用键鼠权限。</p>
    <p>系统服务 {{state.service||'未检测到'}} · 公钥 {{state.has_key?'已配置':'未核实'}}</p>
    <div class="host-inputs"><label>ID 服务器<input v-model.trim="server" placeholder="域名或 IP，可含端口"/></label>
    <label>中继服务器<input v-model.trim="relay" placeholder="域名或 IP，可含端口"/></label>
    <label>服务器公钥<input v-model.trim="key" autocomplete="off" placeholder="Key"/></label></div>
    <el-button :disabled="pending||!server||!relay||!key" @click="run('servers',{server,relay,key},'应用三项服务器配置？'+warning)">一键应用服务器配置</el-button>
    <div class="host-row"><input v-model="password" type="password" autocomplete="new-password" placeholder="新的 RustDesk 永久密码"/>
    <el-button :disabled="pending||!password" @click="run('password',{password},'设置永久密码并启用密码验证？'+warning)">设置永久密码</el-button></div>
    <h3>权限管理</h3>
    <p>模式 {{state.mode==='full'?'完全访问':state.mode==='view'?'仅查看':state.mode==='custom'?'自定义':'未核实'}} · 由受限系统代理执行管理员操作。修改远程配置不授予系统 sudo 权限。服务器策略可能覆盖本机权限。</p>
    <p v-if="state.config_error" role="alert">{{state.config_error}}</p>
    <p v-if="state.seat?.status!=='ok'">{{state.seat?.status==='ambiguous'?'检测到多个图形用户，请先保留一个活动桌面。':'未核实活动桌面用户配置，下面只显示系统服务读数。'}}</p>
    <div class="host-inputs">
      <div v-for="(label,flag) in flags" :key="flag" class="permission-item" :data-permission="flag">
        <b>{{label}}</b>
        <p>系统服务 · {{describe(String(flag),state)}}
          <span v-if="state.seat?.status==='ok'"> / {{state.seat.name}} · {{describe(String(flag),state.seat)}}</span>
        </p>
        <strong v-if="state.seat?.status==='ok' && describe(String(flag),state)!==describe(String(flag),state.seat)">权限不一致</strong>
        <div><el-button v-for="v in ['Y','N']" :key="v" size="small" :disabled="pending || state.seat?.status==='ambiguous'" @click="permission(String(flag),v)">{{v==='Y'?'允许':'禁止'}}</el-button></div>
      </div>
    </div>
  </template>
  </fieldset>
</section>
</template>
<style scoped>
.permission-item{border-radius:12px;padding:14px;font-size:14px;background:var(--background);border:1px solid var(--border)}.permission-item strong{color:#d97706;display:block;margin-bottom:8px}.host-settings{margin:18px 0;padding:18px;border:1px solid var(--border);border-radius:14px;background:var(--card)}
fieldset{border:0;padding:0;min-width:0;margin:0}.host-inputs{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,258px),1fr));gap:14px;margin:14px 0}
.host-row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;justify-content:space-between;margin:12px 0;font-size:13px}
input,select{background:var(--background);color:inherit;padding:10px;border:1px solid var(--border);border-radius:8px;max-width:100%;margin-right:10px}
label{font-size:13px}label input{width:100%;margin-top:8px}p{font-size:13px;color:var(--muted-foreground);line-height:1.6}
</style>
