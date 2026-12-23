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
let overviewUnavailable = false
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
  if (path.startsWith('/api/')) {
    if (!authenticated) return json(401,{})
    if (overviewUnavailable && path.endsWith('/overview')) return json(503,{detail:'暂时无法读取主机'})
    return json(200,{hdm_version:'5.6.6',system:{id:'ubuntu',pretty_name:'Ubuntu 24.04'},cpu:{usage_percent:12}})
  }
  try {
    const file = path.startsWith('/assets/') ? join(dist,path.slice(1)) : join(dist,'index.html')
    const type = file.endsWith('.js') ? 'application/javascript' : file.endsWith('.css') ? 'text/css' : 'text/html'
    res.writeHead(200,{'Content-Type':type});res.end(await readFile(file))
  } catch {res.end()}
})
await new Promise(resolve => fixture.listen(0,'127.0.0.1',resolve))
const url = 'http://127.0.0.1:'+fixture.address().port+'/demo/'
const profile=await mkdtemp(join(tmpdir(),'hdm-browser-'))
const chromium=spawn(process.env.CHROMIUM_BIN || 'chromium',['--headless=new','--no-sandbox','--disable-dev-shm-usage','--remote-debugging-port=0','--window-size=1280,900','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'})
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
  await input('#login-username','test-user');await input('#login-password','wrong');await click('.login-submit')
  await waitFor('!!document.querySelector(".login-error")')
  assert.equal(await evaluate('!!document.querySelector(".sidebar")'),false)
  await input('#login-password','123456');await click('.login-submit')
  await waitFor('!!document.querySelector(".sidebar") && document.body.textContent.includes("Ubuntu 24.04")')
  assert.equal(await evaluate('!!document.querySelector(".login-form")'),false)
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
  overviewUnavailable=true
  await click('.top-actions button[title="刷新状态"]')
  await waitFor('!!document.querySelector(".error-banner")')
  assert.equal(await evaluate('!!document.querySelector(".sidebar")'),true)
  overviewUnavailable=false
  await click('.logout-avatar')
  await waitFor('!!document.querySelector(".login-form")')
  assert.equal(await evaluate('document.querySelector("#login-username").value'),'')
  assert.equal(await evaluate('!!document.querySelector(".sidebar")'),false)
  await input('#login-username','test-user');await input('#login-password','123456');await click('.login-submit')
  await waitFor('!!document.querySelector(".sidebar")')
  authenticated=false
  await click('.top-actions button[title="刷新状态"]')
  await waitFor('!!document.querySelector(".login-form")')
  assert.equal(await evaluate('!!document.querySelector(".sidebar")'),false)
  console.log('PASS Chromium: standalone empty login, bad/correct credentials, sidebar collapse/expand, theme persistence, reload, API failure, logout, expired session')
} finally {
  ws?.close()
  chromium.kill()
  fixture.closeAllConnections();fixture.close()
  await sleep(300)
  await rm(profile,{recursive:true,force:true,maxRetries:5})
}
