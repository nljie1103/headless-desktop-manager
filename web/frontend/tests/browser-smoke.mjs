// Real Chromium UI regression against a local API fixture; no production host or credentials.
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { spawn } from 'node:child_process'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const dist = fileURLToPath(new URL('../dist/', import.meta.url))
let authenticated = false
let profileChoice = {}
let overviewUnavailable = false
let lastPermission
let sample=0
let packageTaskStatus = {status:'idle',message:'尚无软件包任务',log_tail:''}
let installedPackages = [{name:'curl',version:'8.5.0'},{name:'firefox',version:'130.0'}]
const fixture = createServer(async (req,res) => {
  const path = new URL(req.url, 'http://localhost').pathname.replace(/^\/demo/, '')
  const json = (status, data) => { res.writeHead(status, {'Content-Type':'application/json'}); res.end(JSON.stringify(data)) }
  if (path === '/api/v1/auth/login') {
    let body = ''; for await (const chunk of req) body += chunk
    const {username,password} = JSON.parse(body)
    if (username !== 'test-user' || password !== '123456') return json(401,{detail:'用户名或密码错误。'})
    authenticated = true; return json(200,{authenticated:true})
  }
  if (path === '/api/v1/auth/session') return authenticated ? json(200,{authenticated:true,username:'test-user'}) : json(401,{})
  if (path === '/api/v1/auth/logout') { authenticated = false; return json(200,{authenticated:false}) }
  if (path === '/api/v1/system/resources'){
    sample++
    return json(200,{cpu:{usage_percent:25},ticks:[sample*100,sample*75],monotonic:sample*3,network:{rx_bytes:sample*6144,tx_bytes:sample*3072},disk:{data:{mount:'/mnt/store',usage_percent:42}}})
  }
  if (path === '/api/v1/system/operations') {
    let body='';for await(const chunk of req) body+=chunk
    const op=JSON.parse(body)
    if(op.action==='permission')lastPermission=op
    return json(200,op.action==='mirror'?{hosts:['deb.debian.org']}:{id:'123456789',permissions:{'enable-keyboard':'Y'}})
  }
  if (path === '/api/v1/system/software') return authenticated ? json(200,{schema:1,package_count:installedPackages.length,application_count:1,packages:installedPackages,applications:[{id:'firefox.desktop',name:'Firefox',package:'firefox',description:'Web Browser'}]}) : json(401,{})
  if (path === '/api/v1/desktop/compatibility') { for await (const chunk of req) {} return json(200,{issues:[]}) }
  if (path === '/api/v1/desktop/profile') return json(200,profileChoice)
  if (path === '/api/v1/desktop/profile/select') {
    let body=''; for await(const chunk of req) body+=chunk
    profileChoice=JSON.parse(body)
    return json(200,profileChoice)
  }
  if (path === '/api/v1/system/desktop-environments') return json(200,{
    graphics:{installed:{xfce:true,xorg:true},cards:[{name:'card0',driver:'virtio_gpu'}],connected:[]},environments:[],sessions:{Xorg:[],Wayland:[]},display_manager:{},active_graphical_sessions:{items:[]},capabilities:{}
  })
  if (path === '/api/v1/tasks') return json(200,{items:[{...packageTaskStatus,started_at:packageTaskStatus.updated_at-3}]})
  if (path === '/api/v1/software/search') return json(200,{items:[{name:'htop',version:'3.2'}],total:1})
  if (path === '/api/v1/rustdesk') return json(200,{LoadState:'loaded',ActiveState:'active',MainPID:'9876'})
  if (path === '/api/v1/software/plan') {
    if (!authenticated) return json(401,{})
    let body=''; for await (const chunk of req) body += chunk
    const {action,package:pkg}=JSON.parse(body)
    return json(200,{action,package:pkg,plan_hash:'f'.repeat(64),already_installed:false,changes:{install:action==='install'?[pkg,'libfixture']:[],remove:action==='remove'?[pkg]:[]},download_size:'12 MB',disk_change:'35 MB',warning:action==='install'?'软件包维护脚本会以系统权限运行。':'仅卸载目标软件包。'})
  }
  if (path === '/api/v1/software/action') {
    if (!authenticated) return json(401,{})
    let body=''; for await (const chunk of req) body += chunk
    const {action,package:pkg,confirm}=JSON.parse(body)
    if (confirm !== true) return json(422,{detail:'需要确认'})
    installedPackages = action==='install' ? [...installedPackages,{name:pkg,version:'1.0'}] : installedPackages.filter(item=>item.name!==pkg)
    packageTaskStatus={task_id:'fixture-task',status:'success',action,package:pkg,message:pkg+(action==='install'?' 安装完成。':' 卸载完成。'),updated_at:Math.floor(Date.now()/1000),exit_code:0,log_tail:'APT fixture completed'}
    return json(202,packageTaskStatus)
  }
  if (path === '/api/v1/software/task') return authenticated ? json(200,packageTaskStatus) : json(401,{})
  if (path === '/api/v1/update/task') return authenticated ? json(200,{status:'idle',message:'尚无更新任务',versions:[]}) : json(401,{})
  if (path.startsWith('/api/')) {
    if (!authenticated) return json(401,{})
    if (overviewUnavailable && path.endsWith('/overview')) return json(503,{detail:'暂时无法读取主机'})
    return json(200,{hdm_version:'5.6.16',system:{id:'ubuntu',pretty_name:'Ubuntu 24.04'},cpu:{usage_percent:12}})
  }
  try {
    const file = path.startsWith('/assets/') ? join(dist,path.slice(1)) : join(dist,'index.html')
    const type = file.endsWith('.js') ? 'application/javascript' : file.endsWith('.css') ? 'text/css' : 'text/html'
    res.writeHead(200,{'Content-Type':type});res.end(await readFile(file))
  } catch {res.end()}
})
await new Promise(resolve => fixture.listen(0,'127.0.0.1',resolve))
const live=process.env.HDM_LIVE_URL
const url = live || 'http://127.0.0.1:'+fixture.address().port+'/demo/'
const profile=await mkdtemp(join(tmpdir(),'hdm-browser-'))
const chromium=spawn(process.env.CHROMIUM_BIN || (process.env.GITHUB_ACTIONS ? 'google-chrome' : 'chromium'),['--headless=new','--no-sandbox','--disable-dev-shm-usage','--remote-debugging-port=0','--window-size=1280,900','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
async function until(fn) { for(let i=0;i<100;i++){try{const v=await fn();if(v)return v}catch{}await sleep(100)}throw new Error('Timed out waiting for browser state') }
let ws
try {
  const port=await until(async()=>Number((await readFile(join(profile,'DevToolsActivePort'),'utf8')).split('\n')[0]))
  const pages=await (await fetch('http://127.0.0.1:'+port+'/json/list')).json()
  ws=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl)
  await new Promise((resolve,reject)=>{ws.onopen=resolve;ws.onerror=reject})
  let id=0;const pending=new Map()
  ws.onmessage=e=>{const data=JSON.parse(e.data);if(pending.has(data.id)){pending.get(data.id)(data);pending.delete(data.id)}}
  const call=(method,params={})=>new Promise((resolve,reject)=>{const n=++id;pending.set(n,r=>r.error?reject(new Error(r.error.message)):resolve(r.result));ws.send(JSON.stringify({id:n,method,params}))})
  const evaluate=async expression=>{const r=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value}
  const waitFor=expression=>until(()=>evaluate(expression))
  const click=selector=>evaluate('document.querySelector('+JSON.stringify(selector)+').click()')
  const reload=async()=>{await call('Page.reload');await sleep(500)}
  const input=(selector,value)=>evaluate('(()=>{const e=document.querySelector('+JSON.stringify(selector)+');e.value='+JSON.stringify(value)+';e.dispatchEvent(new Event("input",{bubbles:true}))})()')
  await call('Page.navigate',{url})
  await waitFor('!!document.querySelector(".login-form")')
  assert.equal(await evaluate('document.querySelector("#login-username").value'),'')
  assert.equal(await evaluate('document.querySelector("#login-password").value'),'')
  assert.equal(await evaluate('!!document.querySelector(".sidebar")'),false)
  if(live) {
    assert.match(live,/^http:\/\/127\.0\.0\.1:\d+\/demo\/$/)
    await input('#login-username','admin')
    await input('#login-password',process.env.HDM_LIVE_PASSWORD)
    await click('.login-submit')
    await waitFor('!!document.querySelector(".sidebar")')
    const health=await fetch(url+'api/v1/health')
    assert.equal(health.headers.get('cache-control'),'no-store')
    const version=(await health.json()).web_version
    assert.equal(version,(await readFile(new URL('../../../VERSION',import.meta.url),'utf8')).trim())
    assert.equal(await evaluate('document.querySelector("meta[name=hdm-version]").content'),version)
    await waitFor('document.querySelectorAll(".cpu-sparkline>span").length>=2 && !!document.querySelector(".cpu-sparkline polyline")')
    const sample=await evaluate('fetch("api/v1/system/resources").then(r=>r.json())')
    assert.ok(sample.cpu_history.length>=2 && sample.cpu_history.every(x=>x>=0 && x<=100))
    assert.ok(sample.disk.root.total_bytes>0)
    assert.ok(sample.network.names.length && Number.isFinite(sample.network.rx_bytes_per_second) && Number.isFinite(sample.network.tx_bytes_per_second))
    const nav=label=>click('.nav-item[aria-label="'+label+'"]')
    await nav('远程桌面')
    await waitFor('document.querySelector(".desktop-missing")?.textContent.includes("前往选择桌面环境")')
    await click('.desktop-missing button')
    await waitFor('document.querySelectorAll(".pick-head").length===5 && document.querySelector(".drm-info")!==null')
    await nav('RustDesk管理')
    await waitFor('document.body.textContent.includes("修改远程配置")')
    await nav('软件中心')
    await waitFor('document.querySelector(".software-tabs") && document.body.textContent.includes("系统 APT 镜像源")')
    const apps=await evaluate('fetch("api/v1/system/software").then(r=>r.json()).then(data=>data.applications)')
    if(apps.some(a=>a.package)){
      await waitFor('!!document.querySelector(".application-card .package-remove-button")')
      assert.ok(await evaluate('document.querySelector(".application-card .package-remove-button").getBoundingClientRect().height>0'))
    }
    console.log('PASS live Chromium + FastAPI + CLI',version,'CPU samples',sample.cpu_history.length,'network interfaces',sample.network.names.length,'desktop apps',apps.length,'mapped',apps.filter(a=>a.package).length)
  } else {
  await input('#login-username','test-user');await input('#login-password','wrong');await click('.login-submit')
  await waitFor('!!document.querySelector(".login-error")')
  assert.equal(await evaluate('!!document.querySelector(".sidebar")'),false)
  await input('#login-password','123456');await click('.login-submit')
  await waitFor('!!document.querySelector(".sidebar") && document.body.textContent.includes("Ubuntu 24.04")')
  assert.equal(await evaluate('!!document.querySelector(".login-form")'),false)
  await waitFor('document.querySelectorAll(".cpu-sparkline>span").length>=2 && document.body.textContent.includes("2 KiB/s") && document.body.textContent.includes("/mnt/store")')
  await click('.sidebar-toggle');await waitFor('document.querySelector(".shell").classList.contains("sidebar-collapsed")')
  await sleep(250)
  assert.equal(await evaluate('document.querySelector(".sidebar").getBoundingClientRect().width'),64)
  const before=await evaluate('document.documentElement.dataset.theme')
  await click('.theme-button')
  const after=await evaluate('document.documentElement.dataset.theme')
  assert.notEqual(before,after)
  await reload();await waitFor('!!document.querySelector(".sidebar")')
  assert.equal(await evaluate('document.documentElement.dataset.theme'),after)
  assert.equal(await evaluate('document.querySelector(".shell").classList.contains("sidebar-collapsed")'),true)
  await click('.sidebar-toggle');await sleep(250)
  assert.equal(await evaluate('document.querySelector(".sidebar").getBoundingClientRect().width'),240)

  // Software center: plan first, confirm explicitly, then inspect the persistent task.
  await evaluate('Array.from(document.querySelectorAll(".nav-item")).find(e=>e.textContent.includes("软件中心")).click()')
  await waitFor('!!document.querySelector(".software-install-form") && document.body.textContent.includes("Firefox")')
  await waitFor('!!document.querySelector(".application-card .package-remove-button") && document.body.textContent.includes("deb.debian.org")')
  await click('.application-card .package-remove-button')
  await waitFor('document.querySelector(".software-confirm-dialog")?.textContent.includes("firefox")')
  await click('.software-confirm-actions button:first-child')
  await click('.software-tabs button:last-child')
  await input('.software-toolbar input','htop')
  await waitFor('document.body.textContent.includes("预览安装")')
  await input('.software-toolbar input','')
  await input('.software-install-form input','htop')
  await click('.software-install-form button[type="submit"]')
  await waitFor('!!document.querySelector(".software-confirm-dialog")')
  assert.equal(await evaluate('document.querySelector(".software-confirm-dialog").textContent.includes("htop")'),true)
  assert.equal(await evaluate('document.querySelector(".software-confirm-dialog").textContent.includes("libfixture")'),true)
  await click('.software-confirm-actions button:last-child')
  await waitFor('document.body.textContent.includes("htop 安装完成。")')
  await waitFor('document.querySelector("details summary")?.textContent.includes("htop")')
  assert.equal(await evaluate('document.body.textContent.includes("APT fixture completed")'),true)

  // Uninstall is also a preview + explicit confirmation, not a direct row action.
  await evaluate('Array.from(document.querySelectorAll(".nav-item")).find(e=>e.textContent.includes("软件中心")).click()')
  await waitFor('!!document.querySelector(".software-tabs button")')
  await evaluate('Array.from(document.querySelectorAll(".software-tabs button")).find(e=>e.textContent.includes("全部软件包")).click()')
  await waitFor('Array.from(document.querySelectorAll(".package-row")).some(e=>e.textContent.includes("htop"))')
  await evaluate('Array.from(document.querySelectorAll(".package-row")).find(e=>e.textContent.includes("htop")).querySelector(".package-remove-button").click()')
  await waitFor('!!document.querySelector(".software-confirm-dialog")')
  assert.equal(await evaluate('document.querySelector(".software-confirm-dialog").textContent.includes("确认卸载软件包")'),true)
  await click('.software-confirm-actions button:last-child')
  await waitFor('document.body.textContent.includes("htop 卸载完成。")')
  await evaluate('Array.from(document.querySelectorAll(".nav-item")).find(e=>e.textContent.includes("任务中心")).click()')
  await waitFor('document.body.textContent.includes("后台任务")')
  assert.equal(await evaluate('document.body.textContent.includes("软件包管理")'),true)
  await evaluate('Array.from(document.querySelectorAll(".nav-item")).find(e=>e.textContent.includes("总览")).click()')

  await evaluate('Array.from(document.querySelectorAll(".nav-item")).find(e=>e.textContent.includes("RustDesk管理")).click()')
  await waitFor('document.body.textContent.includes("9876") && document.body.textContent.includes("123456789")')
  await evaluate('window.confirm=()=>true')
  await click('[data-permission="allow-remote-config-modification"] button')
  await waitFor('document.querySelector(".host-settings")?.textContent.includes("操作已完成")')
  assert.deepEqual(lastPermission,{action:"permission",flag:"allow-remote-config-modification",value:"Y",confirm:true})
  await evaluate('Array.from(document.querySelectorAll(".nav-item")).find(e=>e.textContent.includes("总览")).click()')
  await evaluate('Array.from(document.querySelectorAll(".nav-item")).find(e=>e.textContent.includes("远程桌面")).click()')
  await waitFor('!!document.querySelector(".desktop-missing")')
  await click('.desktop-missing button')
  await waitFor('document.querySelectorAll(".pick-head").length===5')
  await waitFor('document.body.textContent.includes("virtio_gpu")')
  await click('[data-field="desktop"]')
  assert.equal(await evaluate('document.querySelector("[data-option]").dataset.option'),'xfce')
  await click('[data-field="protocol"]')
  assert.equal(await evaluate('document.querySelector("[data-option=wayland]").disabled'),true)
  await click('[data-option="xorg"]')
  for (const [field,value] of Object.entries({desktop:"gnome",manager:"gdm3",output:"dummy",access:"web"})){
    await click('[data-field="'+field+'"]')
    await click('[data-option="'+value+'"]')
  }
  await waitFor('!document.querySelector(".save-choice").disabled')
  await click('.save-choice')
  await waitFor('!!document.querySelector(".desktop-toolbar-actions")')
  assert.equal(profileChoice.desktop,'gnome')
  assert.equal(profileChoice.protocol,'xorg')
  assert.equal(profileChoice.mode,'system')
  assert.equal(profileChoice.access,'web')
  await evaluate('Array.from(document.querySelectorAll(".nav-item")).find(e=>e.textContent.includes("总览")).click()')
  overviewUnavailable=true
  await click('.top-actions button[title="刷新状态"]')
  await waitFor('!!document.querySelector(".error-banner")')
  assert.equal(await evaluate('!!document.querySelector(".sidebar")'),true)
  overviewUnavailable=false
  await click('.logout-avatar')
  await waitFor('!!document.querySelector(".login-form")')
  assert.equal(await evaluate('document.querySelector("#login-username").value'),'')
  await input('#login-username','test-user');await input('#login-password','123456');await click('.login-submit')
  await waitFor('!!document.querySelector(".sidebar")')
  await waitFor('!!document.querySelector(".top-actions button[title=\\"刷新状态\\"]")')
  authenticated=false
  await click('.top-actions button[title="刷新状态"]')
  await waitFor('!!document.querySelector(".login-form")')
  assert.equal(await evaluate('!!document.querySelector(".sidebar")'),false)
  console.log('PASS Chromium: login/session, sidebar/theme, software install/remove previews and confirmation, task center, API failure and logout')
  }
} finally {
  ws?.close()
  chromium.kill()
  fixture.closeAllConnections();fixture.close()
  await sleep(300)
  await rm(profile,{recursive:true,force:true,maxRetries:5})
}
