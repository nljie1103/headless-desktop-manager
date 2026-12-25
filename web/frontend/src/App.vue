<script setup lang="ts">
import DesktopChoice from './DesktopChoice.vue'
import TaskHistory from './TaskHistory.vue'
import PackageCatalog from './PackageCatalog.vue'
import HostSettings from './HostSettings.vue'
import RustDeskService from './RustDeskService.vue'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { chooseDesktopResolution, normalizeDesktopPixelRatio, shouldRestoreDesktopResolution } from './desktopSizing'

type Json = Record<string, any>
type Page = 'overview' | 'desktop-env' | 'desktop' | 'software' | 'rustdesk' | 'diagnosis' | 'tasks' | 'updates'

const page = ref<Page>('overview')
const loginUsername = ref('')
const sessionChecking = ref(true)
const showLoginPassword = ref(false)
const authenticatedUsername = ref('')
function preference(key: string) { try { return localStorage.getItem(key) } catch { return null } }
function savePreference(key: string, value: string) { try { localStorage.setItem(key, value) } catch { /* Storage can be unavailable. */ } }
const savedTheme = preference('hdm.theme')
const theme = ref<'light' | 'dark'>(savedTheme === 'dark' || (savedTheme !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light')
const sidebarCollapsed = ref(preference('hdm.sidebar.collapsed') === null ? matchMedia('(max-width: 720px)').matches : preference('hdm.sidebar.collapsed') === '1')
function applyTheme() {
  document.documentElement.classList.toggle('dark', theme.value === 'dark')
  document.documentElement.dataset.theme = theme.value
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme.value === 'dark' ? '#09090b' : '#ffffff')
  savePreference('hdm.theme', theme.value)
}
function toggleTheme() { theme.value = theme.value === 'light' ? 'dark' : 'light'; applyTheme() }
function toggleSidebar() { sidebarCollapsed.value = !sidebarCollapsed.value; savePreference('hdm.sidebar.collapsed', sidebarCollapsed.value ? '1' : '0') }
applyTheme()
const loginPassword = ref('')

const APP_BASE_PATH = (() => {
  const match = location.pathname.match(/^\/([A-Za-z0-9_-]{1,64})(?:\/|$)/)
  return match ? '/' + match[1] : ''
})()
function appPath(path: string) {
  return APP_BASE_PATH + path
}
const connected = ref(false)
const loading = ref(false)
const error = ref('')
const overview = ref<Json | null>(null)
const diagnosis = ref<Json | null>(null)
const software = ref<Json | null>(null)
const softwareLoading = ref(false)
const softwareError = ref('')
const softwarePackageInput = ref('')
const softwareActionLoading = ref(false)
const softwareActionError = ref('')
const softwarePlan = ref<Json | null>(null)
const softwarePlanVisible = ref(false)
const softwareTask = ref<Json | null>(null)
const taskError = ref('')
const updateTaskError = ref('')
const updateTaskLoading = ref(false)
const historyRefresh = ref(0)
const launchNote = ref('')
async function launchApp(app: Json) {
  if (!window.confirm('确认在当前图形桌面启动 '+app.name+'？')) return
  launchNote.value = ''
  try {
    const result = await api('/api/v1/software/launch', {method:'POST', body:JSON.stringify({identifier:app.id, confirm:true})}) as Json
    launchNote.value = result.message
  } catch(e) { launchNote.value = e instanceof Error ? e.message : '启动失败' }
}
const softwareTaskLoading = ref(false)
let softwareTaskTimer: ReturnType<typeof setInterval> | undefined
const updateInfo = ref<Json | null>(null)
const updateTask = ref<Json | null>(null)
const updateLoading = ref(false)
const updateInstalling = ref(false)
const updateError = ref('')
const installedVersions = computed(() => updateTask.value?.versions ?? [])
const canRollback = computed(() => Boolean(updateTask.value?.rollback_target))
let updatePollTimer: ReturnType<typeof setInterval> | undefined
const softwareQuery = ref('')
const softwareView = ref<'apps' | 'packages' | 'catalog'>('apps')
const desktopStage = ref<HTMLElement | null>(null)
const desktopScreen = ref<HTMLElement | null>(null)
const desktopViewport = ref<HTMLElement | null>(null)
const desktopFit = ref(true)
const desktopResizeMode = ref<'scale' | 'sync'>('scale')
const desktopResizeModeStatus = ref('保持 Linux 桌面原有分辨率，仅在浏览器内缩放画面。')
const desktopDevicePixelRatio = ref(1)
const desktopSyncOriginalResolution = ref<string | null>(null)
const desktopLastManagedResolution = ref<string | null>(null)
const desktopFullscreenActive = ref(false)
const desktopResolution = ref('')
const desktopResolutionLoading = ref(false)
const desktopDisplayInfo = ref<Json | null>(null)
const desktopFramebufferSize = ref('等待连接')
const desktopBandwidthLimit = ref(0)
const desktopStreamStats = ref<Json | null>(null)
const remoteClipboardText = ref('')
function clipboardTextTooLarge(text: string) {
  return new TextEncoder().encode(text).byteLength > 1_048_576
}
const desktopActionStatus = ref('')
const desktopQuality = ref(6)
const desktopCompression = ref(2)
const desktopBandwidthProfile = ref('balanced')
let desktopStatsTimer: ReturnType<typeof setInterval> | undefined
let desktopResizeObserver: ResizeObserver | undefined
let desktopAutoResizeTimer: ReturnType<typeof setTimeout> | undefined
let desktopAutoResizePendingSize: { width: number; height: number } | null = null
let desktopRestorePromise: Promise<void> | null = null
let desktopRestorePending = false
let desktopFitBeforeFullscreen: boolean | null = null
const desktopClient = shallowRef<any>(null)
const desktopStatus = ref<Json | null>(null)
const desktopConnecting = ref(false)
const desktopConnected = ref(false)
const desktopError = ref('')
const desktopNeedsPassword = ref(false)
const desktopPassword = ref('')
const desktopName = ref('Linux Desktop')
let desktopConnectTimer: ReturnType<typeof setTimeout> | undefined
const chain = ref<Json | Json[] | null>(null)
const desktopInventory = ref<Json | null>(null)
const desktopInventoryLoading = ref(false)
const desktopInventoryError = ref('')
const liveResources = ref<Json | null>(null)
const resourceHistory = ref<number[]>([])
let resourceTimer: ReturnType<typeof setInterval> | undefined
const lastUpdated = ref('')

const navPaths: Record<string, string> = {
  overview: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  'desktop-env': 'M3 5h18v14H3z M3 9h18 M7 7h.01 M10 7h.01',
  desktop: 'M3 4h18v13H3z M8 21h8 M12 17v4',
  software: 'M12 3 3 8l9 5 9-5-9-5z M3 8v9l9 5 9-5V8 M12 13v9',
  rustdesk: 'M5 12h14 M15 8l4 4-4 4 M9 8l-4 4 4 4 M3 3h18v18H3z',
  diagnosis: 'M3 12h4l3-7 4 14 3-7h4',
  tasks: 'M8 6h13 M8 12h13 M8 18h13 M3 6h.01 M3 12h.01 M3 18h.01',
  updates: 'M20 11a8 8 0 0 0-14-5L3 9 M3 4v5h5 M4 13a8 8 0 0 0 14 5l3-3 M21 20v-5h-5',
}
const nav = [
  { id: 'overview', label: '总览', icon: '◫', group: '工作台' },
  { id: 'desktop-env', label: '桌面环境', icon: '▧', group: '系统管理' },
  { id: 'desktop', label: '远程桌面', icon: '▣', group: '系统管理' },
  { id: 'software', label: '软件中心', icon: '▦', group: '系统管理' },
  { id: 'rustdesk', label: 'RustDesk管理', icon: '⌁', group: '系统管理' },
  { id: 'diagnosis', label: '诊断中心', icon: '⌕', group: '维护' },
  { id: 'tasks', label: '任务中心', icon: '≡', group: '维护' },
  { id: 'updates', label: '在线更新', icon: '⇧', group: '维护' },
] as const

const system = computed(() => overview.value?.system ?? {})
const display = computed(() => overview.value?.display ?? {})
const rustdesk = computed(() => overview.value?.rustdesk ?? {})
const resources = computed(() => liveResources.value ?? overview.value?.resources ?? {})
const sessions = computed(() => overview.value?.sessions ?? [])
const chainNodes = computed(() => Array.isArray(chain.value) ? chain.value : ((chain.value as Json | null)?.nodes ?? (chain.value as Json | null)?.stages ?? []))
const findings = computed(() => diagnosis.value?.findings ?? diagnosis.value?.checks ?? [])
const webVersion = document.querySelector<HTMLMetaElement>('meta[name="hdm-version"]')?.content ?? 'dev'
const backendVersion = ref('')
const version = computed(() => overview.value?.hdm_version ?? '—')
const osName = computed(() => system.value?.pretty_name ?? system.value?.prettyName ?? system.value?.id ?? '系统信息待读取')
const architecture = computed(() => system.value?.architecture ?? '—')
const versionWarning = computed(() => {
  const engine=String(version.value).replace(/^v/,'')
  if(backendVersion.value && backendVersion.value!==webVersion) return '当前页面 v'+webVersion+'，网页服务 v'+backendVersion.value+'。请刷新页面。'
  if(backendVersion.value && engine!=='—' && engine!==backendVersion.value) return '当前网页服务 v'+backendVersion.value+'，已安装 v'+engine+'。请在主机上执行 sudo systemctl restart hdm-web.service，随后刷新。'
  return ''
})
async function checkVersion(){
  if(document.hidden) return
  try {
    const response=await fetch(appPath('/api/v1/health'),{cache:'no-store'})
    if(response.ok)backendVersion.value=(await response.json()).web_version||''
  } catch { /* polling handles temporary restarts */ }
}
function reloadWeb(){window.location.reload()}
const cpuHistory = computed(() => resourceHistory.value.slice(-90))
const curve = computed(()=>cpuHistory.value.map((v,i)=>((i+0.5)*900/cpuHistory.value.length)+','+(100-v)).join(' '))
const sampleClock = computed(()=>liveResources.value?.sampled_at ? new Date(liveResources.value.sampled_at*1000).toLocaleTimeString() : '')
const diskMount = ref('')
const network = computed(() => resources.value?.network ?? {})
const rootDisk = computed(() => resources.value?.disk?.root ?? overview.value?.resources?.disk ?? {})
const mountList = computed<Json[]>(()=>resources.value?.disk?.mounts ?? [])
const dataDisk = computed(() => mountList.value.find(item=>item.mount===diskMount.value) ?? resources.value?.disk?.data ?? {})
const filteredApps = computed(() => {
  const query = softwareQuery.value.trim().toLocaleLowerCase()
  const apps = software.value?.applications ?? []
  if (!query) return apps
  return apps.filter((app: Json) => [app.name, app.description, app.id, ...(app.categories ?? [])].join(' ').toLocaleLowerCase().includes(query))
})
const filteredPackages = computed(() => {
  const query = softwareQuery.value.trim().toLocaleLowerCase()
  const packages = software.value?.packages ?? []
  if (!query) return packages
  return packages.filter((item: Json) => (item.name + ' ' + item.version).toLocaleLowerCase().includes(query))
})
function formatBytes(value: unknown) {
  if(value==null) return '—'
  const bytes = Number(value)
  if (!Number.isFinite(bytes) || bytes < 0) return '—'
  if (bytes >= 1024 ** 3) return (bytes / 1024 ** 3).toFixed(1) + ' GiB'
  if (bytes >= 1024 ** 2) return (bytes / 1024 ** 2).toFixed(0) + ' MiB'
  return bytes + ' B'
}
function formatRate(value: unknown) {
  if(value==null) return '—'
  const bytes = Number(value)
  if (!Number.isFinite(bytes) || bytes < 0) return '—'
  if (bytes >= 1024 ** 2) return (bytes / 1024 ** 2).toFixed(1) + ' MiB/s'
  if (bytes >= 1024) return (bytes / 1024).toFixed(0) + ' KiB/s'
  return bytes.toFixed(0) + ' B/s'
}
function formatKbps(value: unknown) {
  const number = Number(value)
  if (!Number.isFinite(number) || number < 0) return '—'
  if (number >= 1000) return (number / 1000).toFixed(2) + ' Mbps'
  return number.toFixed(0) + ' Kbps'
}
function formatPercent(value: unknown) {
  if(value==null) return '—'
  const number = Number(value)
  return Number.isFinite(number) ? number.toFixed(1) + '%' : '—'
}
const activePage = computed(() => nav.find(item => item.id === page.value)?.label ?? '总览')

function statusLabel(value: unknown) {
  if (value === true || value === 'active' || value === 'ok') return '正常'
  if (value === false || value === 'inactive' || value === 'failed' || value === 'bad') return '异常'
  if (value === 'not_tested' || value === 'manual') return '未实测'
  if (value === 'unknown') return '待核实'
  if (value === 'warning') return '需关注'
  if (value === 'action') return '需处理'
  return value ? String(value) : '未知'
}
function statusClass(value: unknown) {
  if (value === true || value === 'active' || value === 'ok') return 'good'
  if (value === false || value === 'inactive' || value === 'failed' || value === 'bad') return 'bad'
  if (value === 'warning' || value === 'action' || value === 'manual') return 'warning'
  return 'muted'
}
async function api(path: string, options: RequestInit = {}): Promise<Json | Json[]> {
  const headers = new Headers(options.headers)
  if (options.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const response = await fetch(appPath(path), { cache:'no-store', ...options, headers, credentials: 'same-origin' })
  if (response.status === 401) { if (connected.value) resetSession(); error.value = '登录已过期，请重新登录。'; throw new Error(error.value) }
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail ?? 'API 请求失败：' + response.status)
  return response.json()
}
const resourceError=ref('')
let sampling=false
async function refreshResources() {
  if(sampling) return
  if (!connected.value) return
  try {
    sampling=true
    const controller=new AbortController()
    const timeout=setTimeout(()=>controller.abort(),15000)
    const snapshot = await api('/api/v1/system/resources',{signal:controller.signal})
      .finally(()=>clearTimeout(timeout)) as Json
    if(!connected.value)return
    const last=liveResources.value
    const dt=snapshot.monotonic-last?.monotonic
    if(!snapshot.cpu_history && last && dt>0 && dt<60){
      if(snapshot.ticks && last.ticks && snapshot.cpu){
        const total=snapshot.ticks[0]-last.ticks[0], idle=snapshot.ticks[1]-last.ticks[1]
        if(total>0 && idle>=0 && idle<=total) snapshot.cpu.usage_percent=100*(total-idle)/total
      }
      for(const key of ['rx_bytes','tx_bytes']){
        const diff=snapshot.network?.[key]-last.network?.[key]
        if(diff>=0) snapshot.network[key+'_per_second']=diff/dt
      }
    }
    resourceError.value=''
    liveResources.value = snapshot
    const value = Number(snapshot.cpu?.usage_percent)
    if (Array.isArray(snapshot.cpu_history)) resourceHistory.value=snapshot.cpu_history
    else if (snapshot.cpu?.usage_percent!=null && Number.isFinite(value)) resourceHistory.value = [...resourceHistory.value, value].slice(-36)
  } catch (e) {
    if (e instanceof Error && e.message.includes('登录已过期')) {
      connected.value = false
      stopResourcePolling()
      error.value = e.message
    }
    resourceError.value='采样中断，显示上次读数，正在重试。'
  } finally { sampling=false }
}
function startResourcePolling() {
  stopResourcePolling()
  void refreshResources()
  resourceTimer = setInterval(() => { void refreshResources() }, 3000)
}
function stopResourcePolling() {
  if (resourceTimer) clearInterval(resourceTimer)
  resourceTimer = undefined
}
function updateDesktopPixelRatio() {
  desktopDevicePixelRatio.value = normalizeDesktopPixelRatio(
    typeof window === 'undefined' ? 1 : window.devicePixelRatio,
  )
}
function handleDesktopFullscreenChange() {
  const active = document.fullscreenElement === desktopStage.value
  if (active && !desktopFullscreenActive.value) {
    desktopFitBeforeFullscreen = desktopFit.value
    desktopFit.value = true
    if (desktopClient.value) desktopClient.value.scaleViewport = true
  } else if (!active && desktopFullscreenActive.value) {
    const restoreFit = desktopFitBeforeFullscreen
    desktopFitBeforeFullscreen = null
    const fit = desktopResizeMode.value === 'sync' ? true : (restoreFit ?? desktopFit.value)
    desktopFit.value = fit
    if (desktopClient.value) desktopClient.value.scaleViewport = fit
  }
  desktopFullscreenActive.value = active
  updateDesktopPixelRatio()
}
function handleDesktopWindowResize() {
  updateDesktopPixelRatio()
  const viewport = desktopViewport.value
  if (viewport) scheduleDesktopAutoResize(viewport.clientWidth, viewport.clientHeight)
}
function handleDesktopPageHide() {
  const original = desktopSyncOriginalResolution.value
  const managed = desktopLastManagedResolution.value
  const current = String(desktopDisplayInfo.value?.current ?? '')
  if (!connected.value || !shouldRestoreDesktopResolution(original, managed, current)) return
  try {
    void fetch(appPath('/api/v1/desktop/display'), {
      method: 'POST',
      keepalive: true,
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ resolution: original, expected_current: managed }),
    }).catch(() => undefined)
  } catch {
    // The browser may already be shutting down; controlled disconnect also attempts restoration.
  }
}
watch(desktopViewport, (element, previous) => {
  if (previous) desktopResizeObserver?.unobserve(previous)
  if (!element) {
    clearDesktopAutoResize()
    return
  }
  desktopResizeObserver?.observe(element)
  if (desktopResizeMode.value === 'sync') {
    scheduleDesktopAutoResize(element.clientWidth, element.clientHeight)
  }
}, { flush: 'post' })
onMounted(() => {
  void checkVersion()
  document.addEventListener('visibilitychange',checkVersion)
  updateDesktopPixelRatio()
  document.addEventListener('fullscreenchange', handleDesktopFullscreenChange)
  window.addEventListener('resize', handleDesktopWindowResize, { passive: true })
  window.addEventListener('pagehide', handleDesktopPageHide)
  if (typeof ResizeObserver !== 'undefined') {
    desktopResizeObserver = new ResizeObserver(entries => {
      const entry = entries[entries.length - 1]
      if (entry) scheduleDesktopAutoResize(entry.contentRect.width, entry.contentRect.height)
    })
    if (desktopViewport.value) desktopResizeObserver.observe(desktopViewport.value)
  }
  void restoreSession()
})
onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange',checkVersion)
  stopSetupPolling()
  document.removeEventListener('fullscreenchange', handleDesktopFullscreenChange)
  window.removeEventListener('resize', handleDesktopWindowResize)
  window.removeEventListener('pagehide', handleDesktopPageHide)
  desktopResizeObserver?.disconnect()
  desktopResizeObserver = undefined
  clearDesktopAutoResize()
  stopResourcePolling()
  stopUpdatePolling()
  stopSoftwareTaskPolling()
  disconnectDesktop()
  if (desktopStatsTimer) clearInterval(desktopStatsTimer)
})

async function restoreSession() {
  try {
    const response = await fetch(appPath('/api/v1/auth/session'), { credentials: 'same-origin', cache: 'no-store' })
    if (!response.ok) return
    const session = await response.json()
    if (session.authenticated !== true) return
    authenticatedUsername.value = typeof session.username === 'string' ? session.username : ''
    connected.value = true
    void loadData()
  } catch { resetSession() }
  finally { sessionChecking.value = false }
}

async function login() {
  if (loading.value || sessionChecking.value || connected.value) return
  if (!loginUsername.value.trim() || !loginPassword.value) {
    error.value = '请输入登录用户名和密码。'
    return
  }
  loading.value = true
  error.value = ''
  try {
    const username = loginUsername.value.trim()
    const response = await fetch(appPath('/api/v1/auth/login'), {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password: loginPassword.value }),
    })
    if (!response.ok) {
      const detail = (await response.json().catch(() => ({}))).detail
      throw new Error(typeof detail === 'string' ? detail : '登录失败，请检查用户名和密码。')
    }
    authenticatedUsername.value = username
    loginUsername.value = ''
    loginPassword.value = ''
    showLoginPassword.value = false
    page.value = 'overview'
    connected.value = true
    await loadData()
  } catch (e) { error.value = e instanceof Error ? e.message : '无法连接 HDM API' }
  finally { loading.value = false }
}

async function loadData() {
  if (!connected.value) return
  loading.value = true
  error.value = ''
  try {
    startResourcePolling()
    void checkVersion()
    const [status, findingsResult, stages] = await Promise.allSettled([
      api('/api/v1/system/overview'),
      api('/api/v1/system/diagnosis'),
      api('/api/v1/system/desktop-chain'),
    ])
    if (!connected.value) return
    if(status.status==='fulfilled') overview.value=status.value as Json
    if(findingsResult.status==='fulfilled') diagnosis.value=findingsResult.value as Json
    if(stages.status==='fulfilled') chain.value=stages.value
    const failed=[status,findingsResult,stages].find(item=>item.status==='rejected')
    if(failed?.status==='rejected') error.value=failed.reason?.message||'部分诊断暂时不可用'
    if (page.value === 'software') void loadSoftware()
    lastUpdated.value = new Date().toLocaleString()
  } catch (e) { error.value = e instanceof Error ? e.message : '无法连接 HDM API' }
  finally { loading.value = false }
}
function resetSession() {
  connected.value = false
  stopResourcePolling()
  stopUpdatePolling()
  stopSoftwareTaskPolling()
  clearDesktopSyncSnapshot()
  disconnectDesktop()
  loginUsername.value = ''
  loginPassword.value = ''
  showLoginPassword.value = false
  authenticatedUsername.value = ''
  overview.value = null
  diagnosis.value = null
  software.value = null
  taskError.value = updateTaskError.value = launchNote.value = ''
  softwareTask.value = null
  softwarePlan.value = null
  softwarePlanVisible.value = false
  softwareActionError.value = ''
  liveResources.value = null
  chain.value = null
  desktopInventory.value = null
  stopSetupPolling()
  desktopChoice.value={}
  setupError.value=""
  desktopStatus.value = null
  updateInfo.value = null
  updateTask.value = null
  resourceHistory.value = []
  lastUpdated.value = ''
  page.value = 'overview'
}
async function logout() {
  if (desktopSyncOriginalResolution.value) await restoreDesktopSyncResolution('退出登录前恢复桌面分辨率')
  try { await api('/api/v1/auth/logout', { method: 'POST' }) }
  catch (e) {
    if (connected.value) { error.value = e instanceof Error ? e.message : '退出登录失败，请重试。'; return }
  }
  resetSession()
  error.value = ''
}

function clearDesktopSyncSnapshot() {
  desktopSyncOriginalResolution.value = null
  desktopLastManagedResolution.value = null
}
async function restoreDesktopSyncResolution(reason: string) {
  if (desktopRestorePromise) return desktopRestorePromise
  const original = desktopSyncOriginalResolution.value
  const managed = desktopLastManagedResolution.value
  if (!original || !managed) return
  if (desktopResolutionLoading.value) {
    desktopRestorePending = true
    return
  }

  desktopRestorePromise = (async () => {
    desktopResolutionLoading.value = true
    try {
      const restored = await api('/api/v1/desktop/display', {
        method: 'POST',
        body: JSON.stringify({ resolution: original, expected_current: managed }),
      }) as Json
      desktopDisplayInfo.value = restored
      const actual = String(restored.current ?? '')
      desktopResolution.value = (restored.available_modes ?? []).includes(actual) ? actual : ''
      desktopFramebufferSize.value = actual ? actual.replace('x', ' × ') : '未知'
      if (restored.changed === false && restored.reason === 'already_at_target') {
        desktopResizeModeStatus.value = '原始桌面分辨率已经恢复，无需再次修改。'
        clearDesktopSyncSnapshot()
        return
      }
      if (restored.changed === false && restored.reason === 'current_resolution_changed') {
        desktopResizeModeStatus.value = '检测到分辨率已被其他操作更改，未覆盖当前设置。'
        clearDesktopSyncSnapshot()
        return
      }
      if (actual !== original) throw new Error('显示服务未确认恢复到原始分辨率')
      desktopResizeModeStatus.value = reason + '，已恢复原始分辨率 ' + actual.replace('x', ' × ')
      clearDesktopSyncSnapshot()
    } catch (e) {
      const message = e instanceof Error ? e.message : '未知错误'
      desktopResizeModeStatus.value = reason + '，原始分辨率恢复失败：' + message
    } finally {
      desktopResolutionLoading.value = false
      desktopRestorePromise = null
      if (desktopRestorePending) {
        desktopRestorePending = false
        void restoreDesktopSyncResolution('桌面连接结束')
      }
    }
  })()
  return desktopRestorePromise
}
function clearDesktopAutoResize() {
  if (desktopAutoResizeTimer) clearTimeout(desktopAutoResizeTimer)
  desktopAutoResizeTimer = undefined
  desktopAutoResizePendingSize = null
}
function scheduleDesktopAutoResize(width: number, height: number) {
  if (desktopResizeMode.value !== 'sync' || !desktopConnected.value) return
  if (!Number.isFinite(width) || !Number.isFinite(height) || width < 1 || height < 1) return

  desktopAutoResizePendingSize = { width, height }
  if (desktopAutoResizeTimer) clearTimeout(desktopAutoResizeTimer)
  desktopAutoResizeTimer = setTimeout(() => {
    desktopAutoResizeTimer = undefined
    const size = desktopAutoResizePendingSize
    desktopAutoResizePendingSize = null
    if (!size || desktopResizeMode.value !== 'sync' || !desktopConnected.value) return
    if (desktopResolutionLoading.value) {
      desktopAutoResizePendingSize = size
      return
    }

    const target = chooseDesktopResolution(
      desktopDisplayInfo.value?.available_modes,
      size.width,
      size.height,
      desktopDevicePixelRatio.value,
    )
    if (!target) {
      desktopResizeModeStatus.value = '无法根据当前窗口尺寸和显示器模式计算合适分辨率。'
      return
    }
    const current = String(desktopDisplayInfo.value?.current ?? '')
    if (target === current) {
      desktopResizeModeStatus.value = '已匹配当前窗口 · ' + target.replace('x', ' × ')
        + ' · DPR ' + desktopDevicePixelRatio.value.toFixed(2) + '×'
      return
    }
    void applyDesktopResolution(target, true)
  }, 550)
}
async function setDesktopResizeMode(mode: 'scale' | 'sync') {
  if (!desktopConnected.value || desktopResolutionLoading.value || (mode === desktopResizeMode.value && !(mode === 'scale' && desktopSyncOriginalResolution.value))) return
  clearDesktopAutoResize()
  if (mode === 'scale') {
    const hadSnapshot = Boolean(desktopSyncOriginalResolution.value)
    desktopResizeMode.value = 'scale'
    if (hadSnapshot) {
      await restoreDesktopSyncResolution('已退出分辨率同步')
    } else {
      desktopResizeModeStatus.value = '保持 Linux 桌面原有分辨率，仅在浏览器内缩放画面。'
    }
    return
  }

  if (desktopSyncOriginalResolution.value) {
    await restoreDesktopSyncResolution('重新启用同步前')
    if (desktopSyncOriginalResolution.value) {
      desktopResizeModeStatus.value = '上一次分辨率恢复尚未完成，暂不重新开启同步。'
      return
    }
  }
  await loadDesktopDisplay()
  const current = String(desktopDisplayInfo.value?.current ?? '')
  const modes = desktopDisplayInfo.value?.available_modes ?? []
  if (!desktopDisplayInfo.value?.available || !current || !modes.includes(current)) {
    desktopResizeModeStatus.value = '当前桌面分辨率无法安全记录，未开启自动同步。'
    return
  }

  desktopSyncOriginalResolution.value = current
  desktopLastManagedResolution.value = current
  desktopResizeMode.value = 'sync'
  desktopFit.value = true
  if (desktopFullscreenActive.value) desktopFitBeforeFullscreen = true
  if (desktopClient.value) desktopClient.value.scaleViewport = true
  updateDesktopPixelRatio()
  desktopResizeModeStatus.value = '同步模式已开启；按设备像素比 ' + desktopDevicePixelRatio.value.toFixed(2)
    + '× 计算目标分辨率，窗口稳定后自动调整。'
  const viewport = desktopViewport.value
  if (viewport) scheduleDesktopAutoResize(viewport.clientWidth, viewport.clientHeight)
}
async function loadDesktopDisplay() {
  if (!connected.value) return
  try {
    const info = await api('/api/v1/desktop/display') as Json
    desktopDisplayInfo.value = info
    const current = String(info.current ?? '')
    desktopResolution.value = (info.available_modes ?? []).includes(current) ? current : ''
    desktopFramebufferSize.value = current ? current.replace('x', ' × ') : '未知'
  } catch (e) {
    desktopDisplayInfo.value = null
    desktopError.value = e instanceof Error ? e.message : '读取显示模式失败'
  }
}
async function refreshDesktopStats() {
  if (!connected.value) return
  try {
    const stats = await api('/api/v1/desktop/metrics') as Json
    desktopStreamStats.value = stats
    desktopBandwidthLimit.value = Number(stats.limit_kbps ?? 0)
  } catch (e) {
    if (e instanceof Error && e.message.includes('登录已过期')) {
      connected.value = false
      stopResourcePolling()
      disconnectDesktop()
      error.value = e.message
    }
  }
}
function startDesktopStatsPolling() {
  if (desktopStatsTimer) clearInterval(desktopStatsTimer)
  void refreshDesktopStats()
  desktopStatsTimer = setInterval(() => { void refreshDesktopStats() }, 1000)
}
const desktopChoice=ref<Json>({})
const setupPending=ref(false)
const setupError=ref('')
let setupTimer: ReturnType<typeof setTimeout> | undefined
let setupSerial=0
function stopSetupPolling(){
  setupSerial++
  clearTimeout(setupTimer)
}
async function readChoice(autoConnect=false) {
  stopSetupPolling()
  const serial=setupSerial
  try {
    const result=await api('/api/v1/desktop/profile') as Json
    if(serial!==setupSerial || !connected.value) return
    desktopChoice.value=result
    if (page.value==='desktop' && result.desktop && !['rdp','rustdesk'].includes(result.access) && result.setup?.state!=='starting') {
      desktopStatus.value=await api('/api/v1/desktop/status') as Json
      if(serial!==setupSerial || !connected.value) return
    }
    if(!result.desktop && page.value==='desktop') {
      return
    }
    if(result.setup?.state==='failed'){
      const reasons:Json={deployment:'无法应用启动配置，请检查部署日志。',desktop:'发行版缺少所选桌面的 X11 会话。',custom:'已有自定义登录或显示配置，未覆盖。',pam:'缺少自动登录支持。',physical:'未检测到物理显示器。',vkms:'当前内核没有 VKMS。',dummy:'缺少 Dummy 驱动。',account:'未进入已授权的 hdm-seat 专用桌面，请检查自动登录配置并重启。',seat:'需要一个已解锁的本地图形用户会话。',protocol:'系统共享需要 X11，会话协议不匹配。',manager:'当前登录管理器与所选项不符。',display:'无法核对活动显示编号。',capture:'无法核实桌面或单屏输出。同屏模式还需同一用户和显示编号的 RustDesk 捕获进程。',rustdesk:'请先安装并启动 RustDesk 本机服务。',rdp:'请检查已安装的 xrdp 服务及配置。',locked:'其他软件任务正在运行',packages:'软件包安装失败，请检查 APT 软件源',xfce_wayland:'当前软件源需要提供 XFCE 4.20 或以上版本',compatibility:'发行版不支持所选协议，未切换到其他协议',session:'图形会话未能完成启动',service:'系统服务启动失败'}
      setupError.value=reasons[result.setup.stage] || '桌面准备失败，请检查系统服务日志。'
    } else if(result.setup?.state==='starting'){
      setupTimer=setTimeout(()=>void readChoice(true),2000)
    } else if(autoConnect && !['rdp','rustdesk'].includes(result.access) && result.ready && page.value==='desktop') {
      void connectDesktop()
    }
  } catch(e) { if(serial===setupSerial) setupError.value=e instanceof Error?e.message:'无法读取桌面配置。' }
}
async function manageDesktop(operation:string,choice:Json=desktopChoice.value){
  if(setupPending.value) return
  const {mode,desktop,protocol,manager,output,access}=choice
  const system=mode==='system'
  const unattended=system && manager?.endsWith('-auto')
  if(operation==='deploy' && !confirm('安装 '+desktop+' / X11、'+manager+'、'+output+' 及 '+access+' 所需软件并应用启动配置。软件安装可能启动服务或中断会话。'+(manager==='none'?'将关闭系统图形登录服务。':'')+(access!=='web'?'将安装并启用 RustDesk 服务。':'')+(unattended?'将创建无 sudo 权限的 hdm-seat 并开机自动登录。主机控制台可直接操作桌面，网页免原桌面确认。':'')+'请保留 SSH 通道。不会自动重启，继续？')) return
  if(operation==='restore' && !confirm('恢复原登录管理器和显示输出配置，下次启动生效。继续？')) return
  if(operation==='stop' && !confirm(system?'仅停止网页共享，保留系统桌面与 RustDesk。确定继续？':'停止将关闭独立桌面中的所有程序。请先保存工作。确认停止？')) return
  const prompt=access==='rdp'?'安装并启动 xrdp？服务会按主机配置监听网络，HDM 不会修改防火墙。':
    access==='rustdesk'?'安装并启用 RustDesk 服务？请单独设置访问密码和控制权限。':
    system?(access==='web'?'仅共享本机 X11 桌面。':'按需安装和启用 RustDesk，并核验同屏。')+(unattended?'核验专用账户后直接连接，继续？':'请在原桌面确认访问请求。继续？'):
    '确定安装 '+desktop.toUpperCase()+' / '+protocol+' / '+output+' 所需组件并开启独立网页桌面？'
  if(operation==='start' && !confirm(prompt)) return
  setupPending.value=true
  setupError.value=''
  stopSetupPolling()
  try {
    await api('/api/v1/desktop/profile/'+operation,{method:'POST',body:JSON.stringify({mode,desktop,protocol,manager,output,access,confirm:true})})
    if(!connected.value) return
    if(operation==='select') {
      desktopStatus.value=null
      desktopDisplayInfo.value=null
      desktopChoice.value=choice
      selectPage('desktop')
    }
    else {
      if(operation==='stop') disconnectDesktop()
      await readChoice(operation==='start')
    }
  } catch(e){ setupError.value=e instanceof Error?e.message:'操作失败。' }
  finally{ setupPending.value=false }
}
function openDesktop(){
  if (!desktopChoice.value.desktop) return
  if(desktopChoice.value.ready || desktopChoice.value.access==='vnc') void connectDesktop()
  else void manageDesktop('start')
}
const deskStarting=computed(()=>setupPending.value || desktopChoice.value.setup?.state==='starting')
const deskLabel=computed(()=>deskStarting.value?'正在准备桌面…':desktopChoice.value.ready || desktopChoice.value.access==='vnc'?'连接桌面':desktopChoice.value.mode==='system'?(desktopChoice.value.access==='web'?'开启网页共享':'开启同屏共享'):'一键开启网页桌面')

let desktopGeneration = 0
async function connectDesktop() {
  const generation = desktopGeneration
  if (!connected.value || desktopConnecting.value || desktopConnected.value) return
  desktopConnecting.value = true
  desktopError.value = ''
  desktopNeedsPassword.value = false
  desktopPassword.value = ''
  try {
    let status = await api('/api/v1/desktop/status') as Json
    for (let i=0; status.managed && status.novnc_available && !status.available && i<20; i++) {
      await new Promise(resolve=>setTimeout(resolve,1500))
      if (generation !== desktopGeneration) return
      status = await api('/api/v1/desktop/status') as Json
    }
    if (generation !== desktopGeneration) return
    if (status.configured === false) { disconnectDesktop(); void readChoice(); return }
    desktopStatus.value = status
    if (!status.available) throw new Error(status.reason || '浏览器桌面当前不可用')
    const response = await fetch(appPath('/api/v1/desktop/session'), {
      method: 'POST',
      credentials: 'same-origin',
    })
    if (response.status === 401) { if (connected.value) resetSession(); error.value = '登录已过期，请重新登录。'; throw new Error(error.value) }
    if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail ?? '创建桌面会话失败：' + response.status)
    const session = await response.json()
    const novncModuleUrl: string = appPath('/novnc/core/rfb.js')
    const { default: RFB } = await import(/* @vite-ignore */ novncModuleUrl)
    if (generation !== desktopGeneration) return
    if (!desktopScreen.value) throw new Error('桌面显示区域尚未准备好')
    const websocketUrl = (location.protocol === 'https:' ? 'wss:' : 'ws:') + '//' + location.host + appPath('/api/v1/desktop/ws')
    const client = new RFB(desktopScreen.value, websocketUrl, {
      shared: true,
      wsProtocols: ['binary', 'hdm-ticket.' + session.ticket],
    })
    client.scaleViewport = true
    client.resizeSession = false
    client.qualityLevel = desktopQuality.value
    client.compressionLevel = desktopCompression.value
    client.viewOnly = false
    client.showDotCursor = true
    client.background = 'rgb(11, 17, 27)'
    client.addEventListener('connect', () => {
      if (generation !== desktopGeneration) { client.disconnect(); return }
      if (desktopConnectTimer) clearTimeout(desktopConnectTimer)
      desktopConnectTimer = undefined
      desktopConnected.value = true
      desktopConnecting.value = false
      desktopFit.value = true
      client.scaleViewport = true
      desktopError.value = ''
      if(desktopChoice.value.mode!=='system') void loadDesktopDisplay()
      startDesktopStatsPolling()
      client.focus()
    })
    client.addEventListener('disconnect', (event: any) => {
      if (generation !== desktopGeneration) return
      if (desktopConnectTimer) clearTimeout(desktopConnectTimer)
      desktopConnectTimer = undefined
      desktopConnected.value = false
      desktopConnecting.value = false
      clearDesktopAutoResize()
      desktopResizeMode.value = 'scale'
      if (desktopSyncOriginalResolution.value) void restoreDesktopSyncResolution('桌面连接中断')
      desktopNeedsPassword.value = false
      desktopPassword.value = ''
      desktopFramebufferSize.value = '未连接'
      remoteClipboardText.value = ''
      desktopActionStatus.value = ''
      if (desktopStatsTimer) clearInterval(desktopStatsTimer)
      desktopStatsTimer = undefined
      if (!event.detail?.clean && page.value === 'desktop') desktopError.value = '桌面连接已意外中断，请重新连接。'
      if (desktopClient.value === client) desktopClient.value = null
    })
    client.addEventListener('clipboard', (event: any) => {
      const text = typeof event.detail?.text === 'string' ? event.detail.text : ''
      if (clipboardTextTooLarge(text)) {
        remoteClipboardText.value = ''
        desktopActionStatus.value = '远程剪贴板文本超过 1 MB，未暂存'
        return
      }
      remoteClipboardText.value = text
      desktopActionStatus.value = text ? '已收到远程剪贴板文本' : ''
    })
    client.addEventListener('desktopname', (event: any) => {
      desktopName.value = event.detail?.name || 'Linux Desktop'
    })
    client.addEventListener('securityfailure', (event: any) => {
      desktopError.value = event.detail?.reason || 'VNC 安全握手失败'
    })
    client.addEventListener('credentialsrequired', () => {
      desktopNeedsPassword.value = true
      desktopError.value = '此桌面启用了 VNC 密码认证，请输入该 VNC 会话密码。'
    })
    desktopClient.value = client
    desktopConnectTimer = setTimeout(() => {
      if (!desktopConnected.value && desktopConnecting.value) {
        desktopError.value = '桌面连接超时，请检查 VNC 服务和反向代理的 WebSocket 配置。'
        disconnectDesktop()
      }
    }, desktopChoice.value.mode==='system' ? 40000 : 15000)
  } catch (e) {
    desktopError.value = e instanceof Error ? e.message : '无法建立桌面连接'
    desktopConnecting.value = false
    desktopConnected.value = false
  }
}
function disconnectDesktop() {
  desktopGeneration++
  const client = desktopClient.value
  clearDesktopAutoResize()
  desktopResizeMode.value = 'scale'
  if (desktopSyncOriginalResolution.value) void restoreDesktopSyncResolution('正在断开桌面连接')
  if (desktopConnectTimer) clearTimeout(desktopConnectTimer)
  desktopConnectTimer = undefined
  desktopClient.value = null
  desktopConnected.value = false
  desktopConnecting.value = false
  desktopNeedsPassword.value = false
  desktopPassword.value = ''
  desktopFramebufferSize.value = '未连接'
  remoteClipboardText.value = ''
  desktopActionStatus.value = ''
  if (desktopStatsTimer) clearInterval(desktopStatsTimer)
  desktopStatsTimer = undefined
  if (client) {
    try { client.disconnect() } catch { /* the remote socket may already be closed */ }
  }
}
function submitDesktopPassword() {
  if (!desktopPassword.value || !desktopClient.value) return
  desktopClient.value.sendCredentials({ password: desktopPassword.value })
  desktopPassword.value = ''
  desktopNeedsPassword.value = false
  desktopError.value = ''
}
function desktopCtrlAltDel() {
  desktopClient.value?.sendCtrlAltDel()
}
async function desktopFullscreen() {
  const target = desktopStage.value
  if (!target) return
  try {
    if (document.fullscreenElement) await document.exitFullscreen()
    else await target.requestFullscreen()
  } catch (e) {
    desktopError.value = e instanceof Error ? e.message : '无法进入全屏模式'
  }
}
function toggleDesktopFit() {
  if (desktopResizeMode.value === 'sync') return
  desktopFit.value = !desktopFit.value
  if (desktopFullscreenActive.value) desktopFitBeforeFullscreen = desktopFit.value
  if (desktopClient.value) desktopClient.value.scaleViewport = desktopFit.value
}
function applyDesktopEncoding() {
  if (!desktopClient.value) return
  desktopClient.value.qualityLevel = desktopQuality.value
  desktopClient.value.compressionLevel = desktopCompression.value
}
async function copyRemoteClipboard() {
  if (!remoteClipboardText.value) return
  if (!navigator.clipboard?.writeText) {
    desktopActionStatus.value = '当前浏览器不支持剪贴板写入'
    return
  }
  try {
    await navigator.clipboard.writeText(remoteClipboardText.value)
    desktopActionStatus.value = '远程文本已复制到本机剪贴板'
  } catch {
    desktopActionStatus.value = '浏览器未授权写入本机剪贴板'
  }
}
async function sendLocalClipboard() {
  if (!desktopClient.value) return
  if (!navigator.clipboard?.readText) {
    desktopActionStatus.value = '当前浏览器不支持剪贴板读取'
    return
  }
  try {
    const text = await navigator.clipboard.readText()
    if (!text) {
      desktopActionStatus.value = '本机剪贴板没有文本'
      return
    }
    if (clipboardTextTooLarge(text)) {
      desktopActionStatus.value = '剪贴板文本超过 1 MB，已拒绝发送'
      return
    }
    desktopClient.value.clipboardPasteFrom(text)
    desktopActionStatus.value = '本机文本已发送到远程桌面'
  } catch {
    desktopActionStatus.value = '浏览器未授权读取本机剪贴板'
  }
}
function saveDesktopScreenshot() {
  const canvas = desktopScreen.value?.querySelector('canvas') as HTMLCanvasElement | null
  if (!canvas) {
    desktopActionStatus.value = '当前没有可保存的桌面画面'
    return
  }
  canvas.toBlob(blob => {
    if (!blob) {
      desktopActionStatus.value = '生成桌面截图失败'
      return
    }
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = 'hdm-desktop-' + new Date().toISOString().replace(/[:.]/g, '-') + '.png'
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1500)
    desktopActionStatus.value = '桌面截图已保存为 PNG'
  }, 'image/png')
}
function setDesktopBandwidthProfile(profile: 'smooth' | 'balanced' | 'quality') {
  desktopBandwidthProfile.value = profile
  const values = profile === 'smooth' ? [5, 7] : profile === 'quality' ? [9, 1] : [6, 3]
  desktopQuality.value = values[0]
  desktopCompression.value = values[1]
  applyDesktopEncoding()
}
async function applyDesktopResolution(value: string, automatic = false) {
  if (!value || !desktopClient.value || desktopResolutionLoading.value) return
  if (automatic && desktopResizeMode.value !== 'sync') return
  if (!automatic) clearDesktopAutoResize()
  if (value === String(desktopDisplayInfo.value?.current ?? '')) return
  if (!automatic && desktopResizeMode.value === 'scale') clearDesktopSyncSnapshot()

  desktopResolutionLoading.value = true
  if (automatic) {
    desktopResizeModeStatus.value = '正在将远程桌面调整为 ' + value.replace('x', ' × ') + '…'
  } else {
    desktopError.value = ''
  }
  try {
    desktopDisplayInfo.value = await api('/api/v1/desktop/display', {
      method: 'POST',
      body: JSON.stringify({ resolution: value }),
    }) as Json
    const current = String(desktopDisplayInfo.value.current ?? value)
    desktopResolution.value = current
    desktopFramebufferSize.value = current.replace('x', ' × ')
    if (desktopSyncOriginalResolution.value) desktopLastManagedResolution.value = current
    if (automatic) {
      desktopResizeModeStatus.value = '已根据窗口大小同步为 ' + current.replace('x', ' × ')
    } else {
      desktopResizeModeStatus.value = desktopResizeMode.value === 'sync'
        ? '已手动设置为 ' + current.replace('x', ' × ') + '；下次窗口变化时会重新匹配。'
        : '远程桌面分辨率已手动设置为 ' + current.replace('x', ' × ')
    }
  } catch (e) {
    const message = e instanceof Error ? e.message : '远程分辨率请求失败'
    if (automatic) {
      desktopResizeModeStatus.value = '自动调整失败，已保留原分辨率：' + message
    } else {
      desktopError.value = message
    }
    await loadDesktopDisplay()
  } finally {
    desktopResolutionLoading.value = false
    if (desktopRestorePending) {
      desktopRestorePending = false
      void restoreDesktopSyncResolution('桌面连接结束')
      return
    }
    if (desktopResizeMode.value === 'sync' && desktopAutoResizePendingSize) {
      const pending = desktopAutoResizePendingSize
      desktopAutoResizePendingSize = null
      scheduleDesktopAutoResize(pending.width, pending.height)
    }
  }
}
async function applyDesktopBandwidthLimit(value: number) {
  if (!desktopConnected.value) return
  try {
    desktopStreamStats.value = await api('/api/v1/desktop/bandwidth', {
      method: 'POST',
      body: JSON.stringify({ max_kbps: Number(value) }),
    }) as Json
    desktopBandwidthLimit.value = Number(desktopStreamStats.value.limit_kbps ?? value)
  } catch (e) {
    desktopBandwidthLimit.value = Number(desktopStreamStats.value?.limit_kbps ?? 0)
    desktopError.value = e instanceof Error ? e.message : '设置画面传输限速失败'
  }
}
async function loadSoftware() {
  if (!connected.value || softwareLoading.value) return
  softwareLoading.value = true
  softwareError.value = ''
  try {
    software.value = await api('/api/v1/system/software') as Json
  } catch (e) {
    softwareError.value = e instanceof Error ? e.message : '读取软件清单失败'
  } finally {
    softwareLoading.value = false
  }
}

function stopSoftwareTaskPolling() {
  if (softwareTaskTimer) clearInterval(softwareTaskTimer)
  softwareTaskTimer = undefined
}

function startSoftwareTaskPolling() {
  if (softwareTaskTimer) return
  softwareTaskTimer = setInterval(() => { void refreshSoftwareTask() }, 2000)
}

async function refreshSoftwareTask() {
  if (!connected.value || softwareTaskLoading.value) return
  softwareTaskLoading.value = true
  taskError.value = ''
  try {
    const previousTask = softwareTask.value
    sampling=true
    const snapshot = await api('/api/v1/software/task') as Json
    if (!connected.value || previousTask !== softwareTask.value) return
    softwareTask.value = snapshot
    if (softwareTask.value.status === 'running') {
      startSoftwareTaskPolling()
    } else {
      stopSoftwareTaskPolling()
      if (softwareTask.value.status === 'success' && (softwareTask.value.task_id !== previousTask?.task_id || previousTask?.status !== "success" || softwareTask.value.updated_at !== previousTask?.updated_at)) {
        if (software.value) void loadSoftware()
        if (desktopInventory.value) void loadDesktopInventory()
        void loadData()
      }
    }
  } catch (e) {
    taskError.value = e instanceof Error ? e.message : '读取软件任务失败。'
  } finally {
    softwareTaskLoading.value = false
  }
}

async function requestSoftwareAction(action: 'install' | 'remove', packageName = softwarePackageInput.value) {
  const target = packageName.trim()
  if (!target || softwareActionLoading.value) return
  softwareActionLoading.value = true
  softwareActionError.value = ''
  try {
    softwarePlan.value = await api('/api/v1/software/plan', {
      method: 'POST',
      body: JSON.stringify({ action, package: target }),
    }) as Json
    softwarePlanVisible.value = true
  } catch (e) {
    softwareActionError.value = e instanceof Error ? e.message : '无法生成软件包操作预览。'
  } finally {
    softwareActionLoading.value = false
  }
}

async function confirmSoftwareAction() {
  const plan = softwarePlan.value
  if (!plan || plan.already_installed || softwareActionLoading.value) return
  softwareActionLoading.value = true
  softwareActionError.value = ''
  try {
    softwareTask.value = await api('/api/v1/software/action', {
      method: 'POST',
      body: JSON.stringify({ action: plan.action, package: plan.package, confirm: true, plan_hash: plan.plan_hash }),
    }) as Json
    softwarePlanVisible.value = false
    softwarePlan.value = null
    softwarePackageInput.value = ''
    page.value = 'tasks'
    await loadTaskCenter()
    if (softwareTask.value?.status === 'success') {
      if (software.value) void loadSoftware()
      if (desktopInventory.value) void loadDesktopInventory()
    }
    if (softwareTask.value?.status === 'running') startSoftwareTaskPolling()
  } catch (e) {
    softwareActionError.value = e instanceof Error ? e.message : '无法启动软件包操作。'
  } finally {
    softwareActionLoading.value = false
  }
}

function cancelSoftwarePlan() {
  if (softwareActionLoading.value) return
  softwarePlanVisible.value = false
  softwarePlan.value = null
}

async function loadTaskCenter() {
  historyRefresh.value++
  await Promise.all([refreshSoftwareTask(), refreshUpdateTask()])
}
async function loadUpdateInfo() {
  if (!connected.value) return
  updateLoading.value = true
  updateError.value = ''
  try {
    updateInfo.value = await api('/api/v1/update') as Json
  } catch (e) {
    updateError.value = e instanceof Error ? e.message : '检查更新失败。'
  } finally {
    updateLoading.value = false
  }
}
async function refreshUpdateTask() {
  if (!connected.value || updateTaskLoading.value) return
  updateTaskLoading.value = true
  updateTaskError.value = ''
  try {
    const previousTask = updateTask.value
    sampling=true
    const snapshot = await api('/api/v1/update/task') as Json
    if (!connected.value || previousTask !== updateTask.value) return
    updateTask.value = snapshot
    if (updateTask.value.status === 'running') startUpdatePolling()
    else {
      stopUpdatePolling()
      if (updateTask.value.status === 'success' && (updateTask.value.task_id !== previousTask?.task_id || previousTask?.status !== "success" || updateTask.value.updated_at !== previousTask?.updated_at)) {
        void loadUpdateInfo()
        void loadData()
      }
    }
  } catch (e) {
    updateTaskError.value = e instanceof Error ? e.message : '读取更新任务失败。'
  } finally { updateTaskLoading.value = false }
}
function startUpdatePolling() {
  if (updatePollTimer) return
  updatePollTimer = setInterval(() => { void refreshUpdateTask() }, 2500)
}
function stopUpdatePolling() {
  if (updatePollTimer) clearInterval(updatePollTimer)
  updatePollTimer = undefined
}
async function copyUpdateDigest() {
  const digest = String(updateInfo.value?.sha256 ?? '')
  if (!digest || !navigator.clipboard?.writeText) return
  try {
    await navigator.clipboard.writeText(digest)
  } catch {
    updateError.value = '无法访问剪贴板，请手动复制 SHA256。'
  }
}
async function rollbackPreviousRelease() {
  if (updateInstalling.value) return
  const previous = updateTask.value?.rollback_target
  if (!previous) {
    updateError.value = '没有可回滚的历史版本。'
    return
  }
  const confirmed = window.confirm(
    '确定将 HDM 从当前版本回滚到 v' + previous + '？只切换 HDM 管理器代码，不会更改系统桌面或 RustDesk。'
  )
  if (!confirmed) return
  updateInstalling.value = true
  updateError.value = ''
  try {
    await api('/api/v1/update/rollback', {
      method: 'POST',
      body: JSON.stringify({ confirm: true, target: previous }),
    })
    await refreshUpdateTask()
    startUpdatePolling()
  } catch (e) {
    updateError.value = e instanceof Error ? e.message : '无法启动回滚。'
  } finally {
    updateInstalling.value = false
  }
}
async function installLatestRelease() {
  if (!updateInfo.value?.update_available || updateInstalling.value) return
  const confirmed = window.confirm(
    '确定将 HDM 更新到 v' + updateInfo.value.latest_version + '？此操作只更新 HDM 管理器代码，不会更新 Ubuntu、GNOME 或 RustDesk。旧版本目录会保留。'
  )
  if (!confirmed) return
  updateInstalling.value = true
  updateError.value = ''
  try {
    await api('/api/v1/update/install', {
      method: 'POST',
      body: JSON.stringify({ confirm: true }),
    })
    await refreshUpdateTask()
    startUpdatePolling()
  } catch (e) {
    updateError.value = e instanceof Error ? e.message : '无法启动更新。'
  } finally {
    updateInstalling.value = false
  }
}
async function loadDesktopInventory() {
  if (!connected.value) return
  desktopInventoryLoading.value = true
  desktopInventoryError.value = ''
  try {
    desktopInventory.value = await api('/api/v1/system/desktop-environments') as Json
  } catch (e) {
    desktopInventoryError.value = e instanceof Error ? e.message : '桌面环境检测失败。'
  } finally {
    desktopInventoryLoading.value = false
  }
}
function selectPage(id: Page) {
  if (page.value === 'desktop' && id !== 'desktop') disconnectDesktop()
  page.value = id
  if (matchMedia('(max-width: 720px)').matches && !sidebarCollapsed.value) toggleSidebar()
  if (id === 'diagnosis' && !diagnosis.value && connected.value) loadData()
  if (id === 'software' && !software.value && connected.value) void loadSoftware()
  stopSetupPolling()
  setupError.value=''
  if (id==='desktop' || id==='desktop-env') void readChoice()
  if (id === 'desktop-env') void loadDesktopInventory()
  if (id === 'updates' && connected.value) { void loadUpdateInfo(); void refreshUpdateTask() }
  if (id === 'tasks' && connected.value) void loadTaskCenter()
}
</script>

<template>
  <main v-if="sessionChecking" class="login-page session-check" aria-busy="true">
    <div class="brand-mark">H</div><p>正在检查登录会话…</p>
  </main>
  <main v-else-if="!connected" class="login-page">
    <header class="login-header"><div class="login-brand"><div class="brand-mark">H</div><strong>HDM</strong></div><button class="icon-button theme-button" type="button" :title="theme === 'dark' ? '切换浅色主题' : '切换深色主题'" :aria-label="theme === 'dark' ? '切换浅色主题' : '切换深色主题'" @click="toggleTheme"><span aria-hidden="true">{{ theme === 'dark' ? '☀' : '☾' }}</span></button></header>
    <section class="login-card">
      <div class="login-intro"><h1>登录控制台</h1><p>输入安装时设置的用户名和密码。</p></div>
      <form class="login-form" @submit.prevent="login">
        <label for="login-username">用户名</label>
        <input id="login-username" v-model="loginUsername" name="username" type="text" autocomplete="username" placeholder="请输入用户名" required :disabled="loading" />
        <label for="login-password">密码</label>
        <div class="login-password-wrap"><input id="login-password" v-model="loginPassword" name="password" :type="showLoginPassword ? 'text' : 'password'" autocomplete="current-password" placeholder="请输入密码" required :disabled="loading" /><button type="button" class="password-toggle" :aria-label="showLoginPassword ? '隐藏密码' : '显示密码'" @click="showLoginPassword = !showLoginPassword">{{ showLoginPassword ? '隐藏' : '显示' }}</button></div>
        <p v-if="error" role="alert" class="login-error">{{ error }}</p>
        <button class="login-submit" type="submit" :disabled="loading">{{ loading ? '正在登录…' : '登录' }}</button>
      </form>
    </section>
    <footer class="login-footer">Headless Desktop Manager · v{{ webVersion }}</footer>
  </main>
  <div v-else class="shell" :class="{ 'sidebar-collapsed': sidebarCollapsed }">
    <aside id="hdm-sidebar" class="sidebar" aria-label="管理导航">
      <div class="brand"><div class="brand-mark">H</div><div><strong>HDM</strong><span>CONTROL CENTER</span></div></div>
      <div class="server-switch"><div class="server-dot" :class="{ online: connected }"></div><div class="server-meta"><b>当前主机</b><small>{{ connected ? osName : '尚未连接' }}</small></div><span class="chevron">⌄</span></div>
      <template v-for="group in ['工作台', '系统管理', '维护']" :key="group">
        <div class="nav-label">{{ group }}</div>
        <button v-for="item in nav.filter(n => n.group === group)" :key="item.id" class="nav-item" :class="{ active: page === item.id }" :title="item.label" :aria-label="item.label" :aria-current="page === item.id ? 'page' : undefined" @click="selectPage(item.id as Page)">
          <span class="nav-icon"><svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path :d="navPaths[item.id]"/></svg></span><span>{{ item.label }}</span><span v-if="item.id === 'tasks' && softwareTask?.status === 'running'" class="nav-soon">运行中</span>
        </button>
      </template>
      <div class="sidebar-bottom"><div class="version-line"><span>HDM Web</span><span>v{{ webVersion }}</span></div><div class="version-line"><span>HDM Engine</span><span>v{{ version }}</span></div><div class="side-foot">Linux Desktop Operations</div></div>
    </aside>

    <main class="main">
      <header class="topbar"><div class="topbar-leading"><button type="button" class="icon-button sidebar-toggle" :aria-expanded="!sidebarCollapsed" aria-controls="hdm-sidebar" :aria-label="sidebarCollapsed ? '展开侧边栏' : '收起侧边栏'" :title="sidebarCollapsed ? '展开侧边栏' : '收起侧边栏'" @click="toggleSidebar"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/></svg></button><div class="breadcrumbs"><span>HDM</span><i>/</i><b>{{ activePage }}</b></div></div><div class="top-actions"><button type="button" class="icon-button theme-button" :title="theme === 'dark' ? '切换浅色主题' : '切换深色主题'" :aria-label="theme === 'dark' ? '切换浅色主题' : '切换深色主题'" @click="toggleTheme"><span aria-hidden="true">{{ theme === 'dark' ? '☀' : '☾' }}</span></button><span class="connection" :class="{ connected }"><i></i>{{ connected ? '已连接' : '未连接' }}</span><button class="icon-button" title="刷新状态" :disabled="loading || !connected" @click="loadData">↻</button><span class="account-name">{{ authenticatedUsername }}</span><button class="avatar logout-avatar" title="退出登录" @click="logout">退出</button></div></header>
      <section class="content">
        <div v-if="versionWarning" class="error-banner" role="alert">{{versionWarning}} <button class="text-button" @click="reloadWeb">刷新页面</button></div>
        <div class="page-heading"><div><div class="eyebrow">HEADLESS DESKTOP MANAGER</div><h1>{{ activePage }}</h1><p>{{ page === 'overview' ? '在一个页面掌握主机桌面、显示与远程访问状态。' : page === 'desktop' ? '通过浏览器直接访问 Linux 图形桌面，无需安装额外客户端。' : page === 'desktop-env' ? '检测已安装的桌面环境与 Xorg / Wayland 会话入口。' : page === 'updates' ? '检查并安全安装 HDM 最新正式版本。' : page === 'software' ? '浏览已安装软件，并安全安装或卸载 Debian 软件包。' : page === 'tasks' ? '跟踪后台系统操作、在线更新和执行日志。' : '查看 HDM 当前可读取的系统信息。' }}</p></div><div class="heading-meta"><span class="live-pulse"></span>状态快照 <small>{{ lastUpdated || '等待首次读取' }}</small></div></div>

          <div v-if="error" class="error-banner">{{ error }}</div>
          <template v-if="page === 'overview'">
            <div class="summary-grid">
              <article class="summary-card"><div class="card-top"><span>操作系统</span><span class="card-symbol">◈</span></div><strong class="summary-value os-value">{{ osName }}</strong><small>{{ architecture }} · HDM v{{ version }}</small></article>
              <article class="summary-card"><div class="card-top"><span>CPU 实时使用率</span><span class="card-symbol">⌁</span></div><strong class="summary-value">{{ formatPercent(resources.cpu?.usage_percent) }}</strong><small>{{ resources.cpu?.logical_cores ?? '—' }} 个逻辑核心 · 1 分钟负载 {{ resources.cpu?.load_1m ?? '—' }}</small></article>
              <article class="summary-card"><div class="card-top"><span>内存使用</span><span class="card-symbol">▥</span></div><strong class="summary-value">{{ formatPercent(resources.memory?.usage_percent) }}</strong><small>{{ formatBytes(resources.memory?.used_bytes) }} / {{ formatBytes(resources.memory?.total_bytes) }}</small></article>
              <article class="summary-card"><div class="card-top"><span>系统盘使用</span><span class="card-symbol">▤</span></div><strong class="summary-value">{{ formatPercent(rootDisk.usage_percent) }}</strong><small>{{ formatBytes(rootDisk.free_bytes) }} 可用 · 根分区</small></article>
              <article class="summary-card"><div class="card-top"><span>图形会话</span><span class="card-symbol">▣</span></div><strong class="summary-value">{{ sessions.length ? sessions.length + ' 个' : '未检测到' }}</strong><small>{{ display.gdm3_service === 'active' ? 'GDM3 运行中' : '登录管理器状态待核实' }}</small></article>
              <article class="summary-card"><div class="card-top"><span>数据盘使用</span><select v-if="mountList.length>1" v-model="diskMount" aria-label="数据挂载点"><option value="">自动</option><option v-for="m in mountList" :key="m.mount" :value="m.mount">{{m.mount}}</option></select><span class="card-symbol">▤</span></div><strong class="summary-value">{{ dataDisk.mount ? formatPercent(dataDisk.usage_percent) : '无独立盘' }}</strong><small>{{ dataDisk.mount ? formatBytes(dataDisk.free_bytes)+' 可用 · '+dataDisk.mount : '没有独立挂载点，请查看系统盘' }}</small></article>
              <article class="summary-card"><div class="card-top"><span>网络接收</span><span class="card-symbol">↓</span></div><strong class="summary-value">{{ formatRate(network.rx_bytes_per_second) }}</strong><small>{{network.names?.join(' · ') || '网卡'}} · 累计 {{formatBytes(network.rx_bytes)}}</small></article>
              <article class="summary-card"><div class="card-top"><span>网络发送</span><span class="card-symbol">↑</span></div><strong class="summary-value">{{ formatRate(network.tx_bytes_per_second) }}</strong><small>{{network.names?.join(' · ') || '网卡'}} · 累计 {{formatBytes(network.tx_bytes)}}</small></article>
              <article class="summary-card"><div class="card-top"><span>远程访问</span><span class="card-symbol">⌘</span></div><strong class="summary-value">{{ statusLabel(rustdesk.service) }}</strong><small>RustDesk 服务 · 外部连接未实测</small></article>
            </div>

            <section class="panel resource-panel"><div class="panel-heading"><div><h3>CPU 实时趋势</h3><p v-if="resourceError">{{ resourceError }}</p><p>每 3 秒刷新 · 最近 {{ cpuHistory.length }} 个采样点 · {{sampleClock}}</p></div><span class="section-tag">{{resourceError?'已中断':cpuHistory.length?'实时':'采样中'}}</span></div>
              <div class="cpu-sparkline">
                <svg v-if="cpuHistory.length>1" viewBox="0 0 900 100" preserveAspectRatio="none" role="img" aria-label="CPU 使用率曲线，纵轴零到百分之一百">
                  <defs><linearGradient id="cpu-fill" x1="0" x2="0" y1="0" y2="1"><stop stop-color="currentColor" stop-opacity=".28"/><stop offset="1" stop-color="currentColor" stop-opacity=".03"/></linearGradient></defs>
                  <polygon :points="(450/cpuHistory.length)+',100 '+curve+' '+(900-450/cpuHistory.length)+',100'" fill="url(#cpu-fill)" />
                  <polyline :points="curve" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>
                </svg><span v-for="(sample, index) in cpuHistory" :key="index" :title="sample.toFixed(1) + '%'" :style="{ height: Math.max(1, sample) + '%' }"></span><div v-if="!cpuHistory.length" class="empty-state">等待第一个采样点…</div></div><div class="resource-foot"><span>当前 {{ formatPercent(resources.cpu?.usage_percent) }}</span>
              <span v-if="cpuHistory.length">峰值 {{formatPercent(Math.max(...cpuHistory))}} · 平均 {{formatPercent(cpuHistory.reduce((sum,v)=>sum+v,0)/cpuHistory.length)}}</span><span>内存 {{ formatPercent(resources.memory?.usage_percent) }}</span><span>运行 {{ Math.floor(Number(resources.uptime_seconds ?? 0) / 3600) }} 小时</span></div></section>

            <div class="section-row"><div><h2>系统状态</h2><p>数据来自现有 HDM 只读诊断接口</p></div><span class="section-tag">READ ONLY</span></div>
            <div class="two-column">
              <section class="panel"><div class="panel-heading"><div><h3>桌面依赖链</h3><p>从显示输出到远程设备 ID</p></div><span class="panel-link">7 STAGES</span></div><div class="chain-list">
                <div v-for="(node, index) in chainNodes" :key="index" class="chain-row"><span class="chain-index">{{ String(index + 1).padStart(2, '0') }}</span><span class="chain-name">{{ node.name ?? node.label ?? node.title ?? '依赖节点' }} <small class="chain-value">{{ node.value ?? node.detail ?? '' }}</small></span><span class="status-pill" :class="statusClass(node.state ?? node.status ?? node.level)">{{ statusLabel(node.state ?? node.status ?? node.level) }}</span></div>
                <div v-if="!chainNodes.length" class="empty-state">当前接口没有返回节点明细。</div>
              </div></section>
              <section class="panel"><div class="panel-heading"><div><h3>诊断摘要</h3><p>优先关注需要处理的项目</p></div><button class="text-button" @click="selectPage('diagnosis')">查看全部 →</button></div><div class="finding-list">
                <div v-for="(item, index) in findings.slice(0, 5)" :key="index" class="finding-row"><span class="finding-dot" :class="item.level"></span><div><b>{{ item.title ?? item.name ?? item.code }}</b><small>{{ item.detail ?? item.message ?? '' }}</small></div></div>
                <div v-if="!findings.length" class="empty-state">暂无诊断条目。</div>
              </div></section>
            </div>
          </template>

          <template v-else-if="page === 'diagnosis'"><section class="panel full-panel"><div class="panel-heading"><div><h3>系统诊断结果</h3><p>来自 HDM Doctor</p></div><el-button :loading="loading" @click="loadData()">重新诊断</el-button></div><div v-for="(item, index) in findings" :key="index" class="diagnosis-row"><span class="status-pill" :class="statusClass(item.level)">{{ statusLabel(item.level) }}</span><div><b>{{ item.title ?? item.name ?? item.code }}</b><p>{{ item.detail ?? item.message }}</p><small>{{ item.next_action ?? '' }}</small></div></div></section></template>

          <template v-else-if="page === 'desktop-env'">
            <div v-if="setupError" class="error-banner">{{ setupError }}</div>
            <DesktopChoice :inventory="desktopInventory" :api="api" :saved="desktopChoice" :pending="setupPending" @save="manageDesktop('select',$event)" @stop="manageDesktop('stop')" />
            <section class="panel full-panel">
              <div class="panel-heading">
                <div><h3>桌面环境检测</h3><p>只读识别已安装的软件包和系统提供的会话入口，不会修改当前桌面。</p></div>
                <el-button :loading="desktopInventoryLoading" @click="loadDesktopInventory">重新检测</el-button>
              </div>
              <div v-if="desktopInventoryError" class="error-banner">{{ desktopInventoryError }}</div>
              <div v-if="desktopInventory" class="desktop-inventory-grid">
                <article v-for="env in desktopInventory.environments" :key="env.name" class="desktop-env-card">
                  <div class="desktop-env-card-top"><b>{{ env.name }}</b><span class="status-pill" :class="env.installed ? 'good' : 'muted'">{{ env.installed ? '已安装' : '未检测到' }}</span></div>
                  <small>{{ env.evidence_packages.length ? '检测依据：' + env.evidence_packages.join('、') : '未发现对应核心软件包' }}</small>
                </article>
              </div>
              <div v-else-if="!desktopInventoryLoading" class="empty-state">尚未读取桌面环境清单。</div>
              <div v-if="desktopInventory" class="desktop-session-columns">
                <div class="desktop-session-card"><b>Xorg 会话入口</b><div v-for="session in desktopInventory.sessions.Xorg" :key="session.id" class="desktop-session-row">{{ session.name }} <small>{{ session.id }}</small></div><small v-if="!desktopInventory.sessions.Xorg.length">未检测到 .desktop 会话文件</small></div>
                <div class="desktop-session-card"><b>Wayland 会话入口</b><div v-for="session in desktopInventory.sessions.Wayland" :key="session.id" class="desktop-session-row">{{ session.name }} <small>{{ session.id }}</small></div><small v-if="!desktopInventory.sessions.Wayland.length">未检测到 .desktop 会话文件</small></div>
              </div>
              <div v-if="desktopInventory" class="desktop-session-columns">
                <div class="desktop-session-card">
                  <b>当前图形登录管理器</b>
                  <div class="desktop-session-row"><span>{{ desktopInventory.display_manager.service }}</span><small>{{ desktopInventory.display_manager.state }} / {{ desktopInventory.display_manager.substate }}</small></div>
                </div>
                <div class="desktop-session-card">
                  <b>正在运行的图形会话</b>
                  <template v-if="desktopInventory.active_graphical_sessions.items.length">
                    <div v-for="session in desktopInventory.active_graphical_sessions.items" :key="session.session_id" class="desktop-session-row">
                      <span>{{ session.user || '用户' }} · {{ session.protocol }}</span><small>{{ session.display || session.seat || '显示信息未知' }} · {{ session.state }}</small>
                    </div>
                  </template>
                  <small v-else>{{ desktopInventory.active_graphical_sessions.available ? '未检测到活动的 Xorg / Wayland 用户会话' : desktopInventory.active_graphical_sessions.reason }}</small>
                  <small v-if="desktopInventory.active_graphical_sessions.truncated">会话数量超过检测上限，清单可能不完整。</small>
                </div>
              </div>
              <div v-if="desktopInventory" class="desktop-capability-note">
                <b>主机登录桌面检测</b>
                <p>已安装软件包、可用会话入口、活动图形会话和登录管理器分别检测，不会将其中一种状态误判为另一种。</p>
                <p>系统桌面为全机配置，网页和 RustDesk 使用同一个已登录的 X11 屏幕。</p>
                <div class="desktop-capability-actions">
                  <el-button @click="selectPage('software')">打开软件中心</el-button>
                </div>
              </div>
            </section>
          </template>

          <template v-else-if="page === 'desktop'">
            <section v-if="!desktopChoice.desktop" class="panel full-panel desktop-missing">
              <h3>远程桌面</h3><div v-if="setupError" class="error-banner">{{setupError}}</div>
              <p>尚未选择桌面环境。请先配置这台机器的桌面、图形协议、登录管理器、显示输出和访问方式。</p>
              <el-button type="primary" @click="selectPage('desktop-env')">前往选择桌面环境</el-button>
            </section>
            <section v-else-if="desktopChoice.access==='rustdesk'" class="panel full-panel">
              <h3>RustDesk 客户端访问</h3>
              <p>{{ desktopChoice.ready?'RustDesk 服务运行中。':'服务尚未运行。' }}请配置 RustDesk 访问密码和键鼠权限，使用原生客户端连接。</p>
              <p v-if="desktopChoice.setup?.state==='deployed'">部署完成，请重启使启动配置生效。</p>
              <div v-if="setupError" class="error-banner">{{ setupError }}</div>
              <el-button v-if="!desktopChoice.backup" :loading="deskStarting" @click="manageDesktop('deploy')">一键安装并应用配置</el-button>
              <el-button v-else @click="manageDesktop('restore')">恢复启动配置</el-button>
              <el-button v-if="!desktopChoice.ready" :disabled="deskStarting" @click="manageDesktop('start')">启动 RustDesk</el-button>
              <el-button @click="selectPage('desktop-env')">更改配置</el-button>
            </section>
            <section v-else-if="desktopChoice.access==='rdp'" class="panel full-panel">
              <h3>原生 RDP</h3><p>使用主机上的 xrdp 登录桌面，不经过浏览器 VNC 代理。请在 RDP 客户端填写主机的实际地址和端口。</p>
              <div v-if="setupError" class="error-banner">{{ setupError }}</div>
              <p v-if="desktopChoice.ready">xrdp 服务运行中。此状态不代表外部网络可达。</p>
              <el-button v-else type="primary" :loading="deskStarting" @click="manageDesktop('start')">安装并启动 xrdp 服务</el-button>
              <el-button @click="readChoice()">刷新状态</el-button>
              <el-button @click="selectPage('desktop-env')">更改配置</el-button>
            </section>
            <section v-else class="panel full-panel desktop-control-panel">
              <div class="panel-heading">
                <div><h3>{{ desktopChoice.access==='web-rustdesk'?'系统桌面 · RustDesk 同屏':'浏览器远程桌面' }}</h3><p>{{ desktopChoice.desktop?.toUpperCase() }} · {{ desktopChoice.protocol }} · 断开后保留会话</p></div>
                <span class="desktop-state" :class="{ online: desktopConnected }"><i></i>{{ desktopConnected ? '桌面已连接' : desktopConnecting ? '正在连接' : '尚未连接' }}</span>
              </div>
              <div v-if="setupError" class="error-banner">{{ setupError }}</div>
              <div class="desktop-capability-actions">
                <el-button @click="selectPage('desktop-env')">更改桌面配置</el-button>
                <template v-if="desktopChoice.mode==='system' && desktopChoice.access!=='vnc' && !desktopChoice.ready && !deskStarting">
                  <el-button v-if="desktopChoice.backup" @click="manageDesktop('restore')">{{ desktopChoice.manager?.endsWith('-auto')?'关闭无人值守并恢复启动配置':'恢复启动配置（下次启动生效）' }}</el-button>
                  <el-button v-else type="primary" @click="manageDesktop('deploy')">一键安装并应用配置</el-button>
                </template>
                <el-button v-if="desktopChoice.ready" type="danger" plain @click="manageDesktop('stop')">{{ desktopChoice.mode==='system'?'结束网页共享':'停止网页桌面' }}</el-button>
              </div>
              <p v-if="desktopChoice.setup?.state==='deployed'">部署完成。启动配置需重启生效，已有匹配会话可直接连接。</p>
              <p v-if="desktopChoice.mode==='system' && desktopChoice.access!=='vnc'" class="desktop-security-note">
                {{ desktopChoice.identity?.display ? '已绑定会话 '+desktopChoice.identity.session+' · DISPLAY '+desktopChoice.identity.display+'。' : '' }}
                <span v-if="desktopChoice.manager?.endsWith('-auto')">{{ desktopChoice.backup?'已配置自动登录。首次应用后请重启主机，进入 hdm-seat 专用桌面后开启同屏，无需原桌面确认。':'请先一键安装并应用配置，再重启主机。关闭后也需重启，专用账户和数据会保留。' }}</span>
                <span v-else>请在原桌面接受共享请求。</span>锁屏、切换用户或捕获进程退出会终止共享。
              </p>
              <div ref="desktopStage" class="desktop-stage">
                <div class="desktop-toolbar">
                  <div class="desktop-toolbar-left"><span class="desktop-app-name">{{ desktopName }}</span><span class="desktop-secure">受 HDM 登录会话保护</span></div>
                  <div class="desktop-toolbar-actions">
                    <el-button v-if="!desktopConnected" type="primary" :loading="desktopConnecting || deskStarting" :disabled="!desktopChoice.desktop" @click="openDesktop">{{ deskLabel }}</el-button>
                    <el-button v-else @click="desktopCtrlAltDel">Ctrl + Alt + Del</el-button>
                    <el-button :disabled="!desktopConnected || !remoteClipboardText" @click="copyRemoteClipboard">复制远程剪贴板</el-button>
                    <el-button :disabled="!desktopConnected" @click="sendLocalClipboard">发送本机剪贴板</el-button>
                    <el-button :disabled="!desktopConnected" @click="saveDesktopScreenshot">截图</el-button>
                    <el-button :disabled="!desktopConnected || desktopResizeMode === 'sync'" @click="toggleDesktopFit">{{ desktopFit ? '原始尺寸' : '适应窗口' }}</el-button>
                    <el-button :disabled="!desktopConnected" @click="desktopFullscreen">{{ desktopFullscreenActive ? '退出全屏' : '全屏' }}</el-button>
                    <el-button v-if="desktopConnected" type="danger" plain @click="disconnectDesktop">断开</el-button>
                  </div>
                </div>
                <div v-if="desktopActionStatus" class="desktop-action-status">{{ desktopActionStatus }}</div>
                <div ref="desktopViewport" class="desktop-viewport" :class="{ 'desktop-viewport-native': !desktopFit }">
                  <div ref="desktopScreen" class="desktop-screen" :class="{ 'desktop-screen-native': !desktopFit }">
                <div v-if="!desktopConnected" class="desktop-placeholder">
                  <div class="desktop-placeholder-icon">▣</div>
                  <b>{{ deskStarting ? '正在准备软件和图形会话，可离开页面后再回来。' : desktopConnecting ? '正在建立安全桌面连接…' : '准备连接 Linux 桌面' }}</b>
                  <span>{{ desktopChoice.mode==='system' ? '只共享现有桌面，不启动其他图形会话。' : desktopStatus?.managed && !desktopChoice.ready ? '首次开启会按所选组合安装所需组件。' : desktopStatus?.available === false ? desktopStatus.reason : '连接后可使用鼠标、键盘、全屏，并通过按钮手动传输文本剪贴板。' }}</span>
                  <el-button v-if="!desktopConnecting" type="primary" :loading="deskStarting" :disabled="!desktopChoice.desktop" @click="openDesktop">{{ deskLabel }}</el-button>
                  </div>
                </div>
              </div>
              </div>
              <div v-if="desktopConnected" class="desktop-tuning">
                <section class="desktop-tuning-group">
                  <div class="desktop-tuning-heading"><b>显示设置</b><span>远程桌面 {{ desktopFramebufferSize }}</span></div>
                  <div class="desktop-tuning-controls">
                    <label class="desktop-select-label">远程分辨率
                      <el-select v-model="desktopResolution" :placeholder="desktopDisplayInfo?.current ? '当前 ' + desktopDisplayInfo.current : '选择分辨率'" :loading="desktopResolutionLoading" :disabled="desktopResolutionLoading || !desktopConnected || !(desktopDisplayInfo?.available_modes?.length)" @change="applyDesktopResolution">
                        <el-option v-for="mode in (desktopDisplayInfo?.available_modes ?? [])" :key="mode" :label="mode.replace('x', ' × ')" :value="mode" />
                      </el-select>
                    </label>
                    <span class="desktop-capability" :class="{ ready: !!desktopDisplayInfo?.available_modes?.length }">{{ desktopDisplayInfo?.available ? '已读取显示服务 · ' + (desktopDisplayInfo.available_modes?.length ?? 0) + ' 个可用模式' : (desktopDisplayInfo?.reason ?? '显示服务不可用') }}</span>
                  </div>
                  <div class="desktop-resize-mode">
                    <div class="desktop-resize-mode-heading">
                      <b>窗口适配策略</b>
                      <span>{{ desktopResizeMode === 'sync' ? '按 DPR ' + desktopDevicePixelRatio.toFixed(2) + '× 匹配真实分辨率' : '仅缩放画面，不修改 Linux 分辨率' }}</span>
                    </div>
                    <div class="desktop-profile-row">
                      <el-button size="small" :disabled="desktopResolutionLoading" :type="desktopResizeMode === 'scale' ? 'primary' : 'default'" @click="setDesktopResizeMode('scale')">智能缩放</el-button>
                      <el-button size="small" :disabled="desktopResolutionLoading || !(desktopDisplayInfo?.available_modes?.length)" :type="desktopResizeMode === 'sync' ? 'primary' : 'default'" @click="setDesktopResizeMode('sync')">同步远程分辨率</el-button>
                    </div>
                    <p class="desktop-resize-mode-status">{{ desktopResizeModeStatus }}</p>
                    <p class="desktop-resize-mode-warning">同步模式会修改 Linux 的真实桌面分辨率，同一桌面的其他用户也会受到影响；退出同步或断开连接时会尝试恢复原始分辨率。若检测到其他操作已修改分辨率，则不会覆盖。窗口稳定 550 毫秒后执行调整。</p>
                  </div>
                </section>
                <section class="desktop-tuning-group">
                  <div class="desktop-tuning-heading"><b>画质与带宽</b><span>实时调整，无需重新连接</span></div>
                  <div class="desktop-profile-row">
                    <el-button size="small" :type="desktopBandwidthProfile === 'smooth' ? 'primary' : 'default'" @click="setDesktopBandwidthProfile('smooth')">流畅优先</el-button>
                    <el-button size="small" :type="desktopBandwidthProfile === 'balanced' ? 'primary' : 'default'" @click="setDesktopBandwidthProfile('balanced')">均衡</el-button>
                    <el-button size="small" :type="desktopBandwidthProfile === 'quality' ? 'primary' : 'default'" @click="setDesktopBandwidthProfile('quality')">画质优先</el-button>
                  </div>
                  <div class="desktop-sliders">
                    <label><span>图像质量 <b>{{ desktopQuality }}/9</b></span><el-slider v-model="desktopQuality" :min="0" :max="9" :step="1" :disabled="!desktopConnected" @change="applyDesktopEncoding" /></label>
                    <label><span>压缩等级 <b>{{ desktopCompression }}/9</b></span><el-slider v-model="desktopCompression" :min="0" :max="9" :step="1" :disabled="!desktopConnected" @change="applyDesktopEncoding" /></label>
                  </div>
                  <div class="desktop-bandwidth-controls">
                    <label class="desktop-select-label">画面下行限速
                      <el-select v-model="desktopBandwidthLimit" :disabled="!desktopConnected" @change="applyDesktopBandwidthLimit">
                        <el-option label="不限速" :value="0" />
                        <el-option label="256 Kbps" :value="256" />
                        <el-option label="512 Kbps" :value="512" />
                        <el-option label="1 Mbps" :value="1024" />
                        <el-option label="2 Mbps" :value="2048" />
                        <el-option label="4 Mbps" :value="4096" />
                        <el-option label="8 Mbps" :value="8192" />
                        <el-option label="16 Mbps" :value="16384" />
                        <el-option label="32 Mbps" :value="32768" />
                      </el-select>
                    </label>
                    <div class="desktop-stream-stats">
                      <span>实时下行 <b>{{ formatKbps(desktopStreamStats?.tx_kbps ?? 0) }}</b></span>
                      <span>实时上行 <b>{{ formatKbps(desktopStreamStats?.rx_kbps ?? 0) }}</b></span>
                    </div>
                  </div>
                  <p class="desktop-bandwidth-note">限速由 HDM 服务端对 VNC 到浏览器的下行数据进行实时节流，连接中修改立即生效；统计为应用层数据速率，不含 TCP/TLS/IP 协议开销。流畅/画质预设只调整编码质量与压缩等级。</p>
                </section>
              </div>
              <div v-if="desktopError" class="error-banner desktop-error">{{ desktopError }}</div>
              <form v-if="desktopNeedsPassword" class="desktop-password-form" @submit.prevent="submitDesktopPassword">
                <el-input v-model="desktopPassword" type="password" show-password placeholder="VNC 会话密码" />
                <el-button type="primary" native-type="submit" :disabled="!desktopPassword">提交密码</el-button>
              </form>
              <div class="desktop-security-note"><b>连接安全</b><span>托管桌面使用本机专用套接字，外部 VNC 仅允许本机回环连接；浏览器必须先通过 HDM 用户名和密码登录，再获取 30 秒有效、只能使用一次的会话票据。桌面 WebSocket 不接受匿名连接，也不向公网开放 VNC 原始端口。剪贴板只在用户点击按钮并获得浏览器权限后传输文本，不会自动同步。</span></div>
              <div class="desktop-detail-grid">
                <div><small>noVNC 浏览器组件</small><b>{{ desktopStatus?.novnc_available ? '已安装' : '未安装' }}</b></div>
                <div><small>本机 VNC 服务</small><b>{{ desktopStatus?.vnc_available ? '正在监听' : '未运行' }}</b></div>
                <div><small>活动图形会话</small><b>{{ sessions.length }}</b></div>
                <div><small>桌面分辨率</small><b>{{ desktopFramebufferSize }}</b></div>
              </div>
            </section>
          </template>

          <template v-else-if="page === 'software'">
            <section class="panel full-panel software-panel">
              <div class="panel-heading">
                <div><h3>软件中心</h3><p>浏览已安装桌面应用和软件包；支持 APT 安装、卸载及变更预览</p></div>
                <span class="section-tag">APT MANAGED</span>
              </div>
              <div v-if="softwareActionError" class="error-banner">{{ softwareActionError }}</div>
              <HostSettings :api="api" mirrors />
              <div class="software-summary">
                <div><b>{{ software?.application_count ?? '—' }}</b><small>桌面应用入口</small></div>
                <div><b>{{ software?.package_count ?? '—' }}</b><small>已安装软件包</small></div>
                <el-button :loading="softwareLoading" @click="loadSoftware">重新扫描</el-button>
              </div>
              <form class="software-install-form" @submit.prevent="requestSoftwareAction('install')">
                <el-input v-model="softwarePackageInput" placeholder="输入 Debian 软件包名称，例如 firefox、htop" :disabled="softwareActionLoading || softwareTask?.status === 'running'" />
                <el-button type="primary" native-type="submit" :loading="softwareActionLoading" :disabled="!softwarePackageInput.trim() || softwareTask?.status === 'running'">安装软件包</el-button>
              </form>
              <div class="software-toolbar">
                <div class="software-tabs">
                  <button :class="{ selected: softwareView === 'apps' }" @click="softwareView = 'apps'">桌面应用</button>
                  <button :class="{ selected: softwareView === 'packages' }" @click="softwareView = 'packages'">全部软件包</button>
                  <button :class="{ selected: softwareView === 'catalog' }" @click="softwareView = 'catalog'">仓库搜索</button>
                </div>
                <el-input v-model="softwareQuery" clearable :placeholder="softwareView==='catalog' ? '搜索 APT 包名…' : '搜索名称、包名或版本…'" />
              </div>
              <div v-if="launchNote" class="software-note" role="status">{{ launchNote }}</div>
              <div v-if="softwareError" class="error-banner">{{ softwareError }}</div>
              <div v-if="softwareLoading && !software" class="empty-large"><b>正在扫描已安装软件…</b></div>
              <PackageCatalog v-else-if="softwareView==='catalog'" :api="api" :query="softwareQuery" :busy="softwareActionLoading || softwareTask?.status==='running'" @install="requestSoftwareAction('install',$event)" />
              <template v-else-if="softwareView === 'apps'">
                <div class="application-grid">
                  <article v-for="app in filteredApps" :key="app.id" class="application-card">
                    <div class="application-icon"><img v-if="app.icon && !app.iconMissing" loading="lazy" :src="appPath('/api/v1/software/icon')+'?name='+encodeURIComponent(app.icon)" alt="" @error="app.iconMissing=true"/><svg v-else width="26" height="26" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.7" fill="none" role="img" aria-label="应用图标"><rect x="3" y="3" width="18" height="18" rx="4"/><path d="M3 9h18M7 6h1m2 0h1M8 12l3 3-3 3m5 0h4"/></svg></div>
                    <div class="application-copy"><b>{{ app.name }}</b><small>{{ app.description || app.categories?.join(' · ') || '桌面应用' }}</small><code>{{ app.package || app.id }}</code><div class="app-actions"><button class="text-button" @click="launchApp(app)">启动应用</button> <button v-if="app.package" class="package-remove-button" :disabled="softwareActionLoading || softwareTask?.status==='running'" @click="requestSoftwareAction('remove',app.package)">卸载</button><small v-else>非 APT 应用或未匹配到软件包，无法安全卸载</small></div></div>
                  </article>
                  <div v-if="!filteredApps.length" class="empty-state">没有匹配的桌面应用。</div>
                </div>
              </template>
              <template v-else>
                <div class="package-list">
                  <div class="package-row package-header"><span>软件包</span><span>已安装版本</span><span>操作</span></div>
                  <div v-for="item in filteredPackages" :key="item.name" class="package-row"><span>{{ item.name }}</span><code>{{ item.version }}</code><button class="package-remove-button" :disabled="softwareActionLoading || softwareTask?.status === 'running'" @click="requestSoftwareAction('remove', item.name)">卸载</button></div>
                  <div v-if="!filteredPackages.length" class="empty-state">没有匹配的软件包。</div>
                </div>
              </template>
              <div class="software-note">安装和卸载通过受限系统代理执行。每次操作先显示 APT 变更预览，阻止隐式移除其他软件包；卸载不会执行 purge 或 autoremove。启动应用需要唯一活跃的本地图形用户会话。</div>
            </section>
          </template>

          <template v-else-if="page === 'rustdesk'"><HostSettings :api="api"/><RustDeskService :api="api" /></template>

          <template v-else-if="page === 'updates'">
            <section class="panel full-panel update-panel">
              <div class="panel-heading">
                <div><h3>HDM 在线更新</h3><p>仅检查并安装 GitHub 最新正式 Release，不会自动安装开发分支代码。</p></div>
                <span class="section-tag">STABLE CHANNEL</span>
              </div>
              <div v-if="updateError || updateTaskError" class="error-banner">{{ updateError || updateTaskError }}</div>
              <div class="update-version-grid">
                <div><small>当前安装版本</small><b>v{{ updateTask?.current_version ?? updateInfo?.current_version ?? version }}</b></div>
                <div><small>最新正式版本</small><b>{{ updateInfo?.latest_version ? 'v' + updateInfo.latest_version : '—' }}</b></div>
                <div><small>安装包大小</small><b>{{ updateInfo?.asset_size ? formatBytes(updateInfo.asset_size) : '—' }}</b></div>
                <div><small>完整性校验</small><b>{{ updateInfo?.integrity ?? '等待检查' }}</b></div>
              </div>
              <div class="update-actions">
                <el-button :loading="updateLoading" :disabled="updateInstalling || updateTask?.status === 'running'" @click="loadUpdateInfo">检查更新</el-button>
                <el-button type="primary" :loading="updateInstalling" :disabled="!updateInfo?.update_available || updateTask?.status === 'running'" @click="installLatestRelease">下载并安装正式版</el-button>
                <el-button :loading="updateInstalling" :disabled="updateTask?.status === 'running' || !canRollback" @click="rollbackPreviousRelease">回滚到上一版本</el-button>
                <span v-if="updateInfo && !updateInfo.update_available" class="update-current">当前已是最新正式版</span>
                <span v-else-if="updateInfo?.update_available" class="update-available">发现新版本</span>
              </div>
              <div v-if="updateInfo" class="update-release-notes">
                <div class="update-section-title"><b>{{ updateInfo.release_name }}</b><small>{{ updateInfo.published_at ? new Date(updateInfo.published_at).toLocaleString() : '' }}</small></div>
                <pre>{{ updateInfo.release_notes || '此版本没有提供更新说明。' }}</pre>
                <div class="update-integrity"><span>SHA256</span><code>{{ updateInfo.sha256 }}</code><button @click="copyUpdateDigest">复制</button></div>
              </div>
              <div class="update-task">
                <div class="update-section-title"><b>已安装版本</b><small>旧版本目录保留，可回滚</small></div>
                <div v-if="installedVersions.length" class="update-version-history">
                  <div v-for="item in installedVersions" :key="item.tag"><b>v{{ item.version }}</b><span>{{ item.current ? '当前使用' : item.version === updateTask?.rollback_target ? '可回滚' : '已保留' }}</span></div>
                </div>
                <div v-else class="update-history-empty">尚未读取到已安装版本记录。</div>
              </div>
              <div class="update-task">
                <div class="update-section-title"><b>更新任务</b><span class="status-pill" :class="updateTask?.status === 'success' ? 'good' : updateTask?.status === 'failed' ? 'bad' : updateTask?.status === 'running' ? 'warning' : 'muted'">{{ updateTask?.status === 'success' ? '已完成' : updateTask?.status === 'failed' ? '失败' : updateTask?.status === 'running' ? '正在更新' : '尚未执行' }}</span></div>
                <p>{{ updateTask?.message ?? '检查更新后，可在此处启动安装并查看任务日志。' }}</p>
                <pre class="update-log">{{ updateTask?.log_tail || '暂无更新日志。' }}</pre>
                <small>更新包必须通过 GitHub Release SHA256 校验及归档安全检查；失败时不会主动切换到未经验证的代码。更新不会重启当前 Web API 服务。</small>
              </div>
            </section>
          </template>

          <template v-else-if="page === 'tasks'">
            <section class="panel full-panel task-center-panel">
              <div class="panel-heading"><div><h3>后台任务</h3><p>自动刷新任务状态；安装和卸载任务独立于 Web 请求运行。</p></div><el-button :loading="softwareTaskLoading" @click="loadTaskCenter">刷新任务</el-button></div>
              <div v-if="softwareActionError" class="error-banner">{{ softwareActionError }}</div>
              <div v-if="taskError || updateTaskError" class="error-banner">{{ taskError || updateTaskError }}</div>
              <article class="task-card">
                <div class="task-card-heading"><div><b>软件包管理</b><small>{{ softwareTask?.package ? softwareTask.package : '尚无软件包操作' }}</small></div><span class="status-pill" :class="softwareTask?.status === 'success' ? 'good' : softwareTask?.status === 'failed' ? 'bad' : softwareTask?.status === 'running' ? 'warning' : 'muted'">{{ softwareTask?.status === 'success' ? '已完成' : softwareTask?.status === 'failed' ? '失败' : softwareTask?.status === 'running' ? '正在执行' : '暂无任务' }}</span></div>
                <p>{{ softwareTask?.message ?? '在软件中心安装或卸载软件包后，任务会显示在这里。' }}</p>
                <div v-if="softwareTask?.task_id" class="task-meta"><span>{{ softwareTask.action === 'install' ? '安装' : '卸载' }} · {{ softwareTask.package }}</span><span>{{ softwareTask.updated_at ? new Date(softwareTask.updated_at * 1000).toLocaleString() : '' }}</span><span v-if="softwareTask.exit_code !== null && softwareTask.exit_code !== undefined">退出代码 {{ softwareTask.exit_code }}</span></div>
                <div v-if="softwareTask?.status === 'running'" class="task-progress"><i></i><span>正在由系统软件包管理器处理，请勿关闭主机或中断 APT。</span></div>
                <pre class="task-log">{{ softwareTask?.log_tail || '暂无任务日志。' }}</pre>
              </article>
              <article class="task-card">
                <div class="task-card-heading"><div><b>HDM 在线更新</b><small>{{ updateTask?.current_version ? '当前 v' + updateTask.current_version : '版本更新任务' }}</small></div><span class="status-pill" :class="updateTask?.status === 'success' ? 'good' : updateTask?.status === 'failed' ? 'bad' : updateTask?.status === 'running' ? 'warning' : 'muted'">{{ updateTask?.status === 'success' ? '已完成' : updateTask?.status === 'failed' ? '失败' : updateTask?.status === 'running' ? '正在更新' : '暂无任务' }}</span></div>
                <p>{{ updateTask?.message ?? '在线更新和回滚的执行状态会同步显示在这里。' }}</p>
                <pre class="task-log">{{ updateTask?.log_tail || '暂无更新日志。' }}</pre>
                <div class="task-card-actions"><button class="text-button" @click="selectPage('updates')">打开在线更新 →</button></div>
              </article>
              <TaskHistory :api="api" :busy="softwareActionLoading || softwareTask?.status==='running'"
                :revision="[historyRefresh,softwareTask?.task_id,softwareTask?.status,updateTask?.task_id,updateTask?.status].join(':')"
                @retry="requestSoftwareAction" />
            </section>
          </template>
        <div v-if="softwarePlanVisible && softwarePlan" class="software-confirm-overlay" role="presentation" @click.self="cancelSoftwarePlan">
          <section class="software-confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="software-confirm-title">
            <div class="software-confirm-heading"><div><h2 id="software-confirm-title">{{ softwarePlan.action === 'install' ? '确认安装软件包' : '确认卸载软件包' }}</h2><p>请核对 APT 将要执行的变更。</p></div><button class="icon-button" type="button" aria-label="关闭" @click="cancelSoftwarePlan">×</button></div>
            <div class="software-confirm-target"><small>目标软件包</small><b>{{ softwarePlan.package }}</b></div>
            <div v-if="softwarePlan.already_installed" class="software-plan-note">{{ softwarePlan.message }}</div>
            <template v-else>
              <div class="software-plan-grid"><div><small>下载量</small><b>{{ softwarePlan.download_size }}</b></div><div><small>磁盘变化</small><b>{{ softwarePlan.disk_change }}</b></div></div>
              <div class="software-plan-list"><b>将安装的软件包（{{ softwarePlan.changes?.install?.length ?? 0 }}）</b><p>{{ softwarePlan.changes?.install?.join('、') || '无' }}</p></div>
              <div class="software-plan-list"><b>将卸载的软件包（{{ softwarePlan.changes?.remove?.length ?? 0 }}）</b><p>{{ softwarePlan.changes?.remove?.join('、') || '无' }}</p></div>
              <div class="software-plan-warning">{{ softwarePlan.warning }}</div>
            </template>
            <div v-if="softwareActionError" class="error-banner">{{ softwareActionError }}</div>
            <div class="software-confirm-actions"><el-button @click="cancelSoftwarePlan">取消</el-button><el-button type="primary" :loading="softwareActionLoading" :disabled="softwarePlan.already_installed" @click="confirmSoftwareAction">{{ softwarePlan.action === 'install' ? '确认安装' : '确认卸载' }}</el-button></div>
          </section>
        </div>
        <footer class="footer">HDM · Headless Desktop Manager <span>安全优先 · 本地优先 · 可恢复</span></footer>
      </section>
    </main>
  </div>
</template>
