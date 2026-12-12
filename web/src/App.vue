<script setup>
import { computed, nextTick, onMounted, ref, reactive, watch } from "vue"
import QRCode from "qrcode"
import { serviceConnectionInfo, copyConnectionInfo } from "./connections.js"
import GatewayIcon from "./GatewayIcon.vue"
import { displayRegistration, displayNetworkMode, describeURCPort, smsStatuses, filterCalls, displayTime, displayOperator, describeDevice, describeSIPCredentials, formatCheckTime, smsConversations, smsPeerNumber, canReplyToSMS } from "./format.js"
const boot = ref(null), page = ref('overview'), step = ref(0)
const error = ref(''), note = ref(''), busy = ref(false)
const device = ref(null), deviceError = ref(''), deviceCheckedAt = ref(null), deviceChecking = ref(false)
const calls = ref([]), sms = ref([]), logs = ref([])
const setup = reactive({ admin: 'admin', password: '', sip: '1001', sipPassword: '' })
const login = reactive({ admin: '', password: '' })
const message = reactive({ number: '', body: '' })
const smsQuery = ref(''), selectedNumber = ref(null), composing = ref(false), replyText = ref('')
const chatHistory = ref(null)
const network = reactive({ enabled: false, signalingAddress: '', mediaAddress: '', signalingPort: 5060, localNets: [] })
const networkNets = ref(''), networkLoaded = ref(false), networkRestart = ref(false), networkError = ref('')
async function loadNetwork() {
  networkError.value = ''
  try {
    const data = await api('network')
    Object.assign(network, data.config)
    networkNets.value = data.config.localNets.join('\n')
    networkRestart.value = data.restartRequired
    networkLoaded.value = true
  } catch (e) { networkLoaded.value = false; networkError.value = e.message }
}
async function saveNetwork() {
  await run(async () => {
    const data = await api('network', 'PUT', { ...network, localNets: networkNets.value.split(/[\n,]+/).map(v => v.trim()).filter(Boolean) })
    Object.assign(network, data.config)
    networkNets.value = data.config.localNets.join('\n')
    networkRestart.value = data.restartRequired
    note.value = data.restartRequired ? '公网通话配置已保存。请在无通话时重启网关容器后生效。' : '公网通话配置已保存，与当前运行配置一致。'
  })
}
const settings = reactive({ sip: '', sipPassword: '' })
const linphoneQR = ref(null), qrCanvas = ref(null)
let qrExpiryTimer = null
const connection = ref(null)
const direction = ref(''), query = ref('')
const nav = {overview:'设备总览', calls:'通话记录', sms:'短信', device:'设备与线路', settings:'系统设置', logs:'运行日志'}
const icons = {overview:'grid', calls:'phone', sms:'message', device:'cpu', settings:'settings', logs:'bars'}
const captions = {
  overview:'查看家庭通信网关、设备和最近活动。',
  calls:'查看通过 EC20 网关接入和拨出的电话。',
  sms:'查看蜂窝短信会话和 Linphone 接收状态。',
  device:'查看 EC20 模块、SIM 卡和 SIP 线路状态。',
  settings:'管理 SIP 账号、手机连接方式和服务端口。',
  logs:'查看网关记录的服务事件。',
}
const steps = ['管理员账号', '设备检测', 'SIP 账号', '确认配置']
const callFilters = [{value:'',label:'全部'}, {value:'in',label:'呼入'}, {value:'out',label:'呼出'}, {value:'missed',label:'未接来电'}]
const filtered = computed(() => filterCalls(calls.value, direction.value, query.value))
const conversations = computed(() => smsConversations(sms.value, smsQuery.value))
const conversation = computed(() => conversations.value.find(item => item.number === selectedNumber.value) || conversations.value[0])
const conversationMessages = computed(() => conversation.value?.messages.slice().reverse() || [])
watch(() => conversation.value?.number, () => { replyText.value = '' })
watch([() => conversation.value?.number, () => conversationMessages.value.at(-1)?.id], () => {
  if (chatHistory.value) chatHistory.value.scrollTop = chatHistory.value.scrollHeight
}, { flush: 'post' })
const deviceSummary = computed(() => describeDevice(device.value, deviceError.value))
const services = computed(() => serviceConnectionInfo(boot.value))
const manualCopy = ref(''), copyStatus = ref('')
async function copyServices() {
  manualCopy.value = ''
  copyStatus.value = ''
  const copied = await copyConnectionInfo(services.value.text)
  if (copied) copyStatus.value = '连接信息已复制。'
  else {
    manualCopy.value = services.value.text
    copyStatus.value = '浏览器未允许自动复制，请选中下方文字手动复制。'
  }
}
const sipCredentials = computed(() => describeSIPCredentials(boot.value?.sip))
const facts = computed(() => {
  const d = device.value || {}
  return {'型号':d.model, '固件':d.firmware, '模块状态':d.state, 'AT 串口':d.datasetting,
    '串口状态':d.datastate, '来电通知端口':describeURCPort(d), '音频串口':d.audiosetting, 'SIM 卡':d.sim,
    '网络注册':displayRegistration(d.gsmregistrationstatus), '运营商':displayOperator(d.providername), '网络制式':displayNetworkMode(d),
    '信号强度':d.rssi, '语音能力':d.voice, '短信能力':d.sms,
    '当前通话':d.callschannels, 'Linphone 注册':({yes:'已注册',no:'未注册'})[d.registered]}
})
async function api(path, method='GET', body) {
  const res = await fetch('/api/'+path,{method,headers:body ? {'Content-Type':'application/json'} : {},
    body:body ? JSON.stringify(body) : undefined})
  const data = await res.json()
  if (!res.ok) {
    if (res.status === 401 && boot.value) {
      boot.value.authenticated = false
      connection.value = null
      clearQR()
    }
    throw Error(data.error || '请求失败')
  }
  return data
}
async function run(fn) {
  if (busy.value) return
  busy.value=true; error.value=''; note.value=''
  try { await fn() } catch(e) { error.value=e.message }
  finally { busy.value=false }
}
async function load() {
  boot.value=await api('bootstrap')
  if (boot.value.authenticated) { settings.sip=boot.value.sip; await refresh() }
}
async function detect(first=false) {
  deviceChecking.value=true
  deviceError.value=''
  try { device.value = await api(first?'setup/device':'device') }
  catch(e) { device.value=null; deviceError.value=e.message }
  finally { deviceCheckedAt.value=new Date(); deviceChecking.value=false }
}
async function refresh() {
  const p = page.value
  await Promise.all([
    ...(['device','overview'].includes(p) ? [detect()] : []),
    ...(['calls','overview'].includes(p) ? [api('calls').then(v=>calls.value=v)] : []),
    ...(['sms','overview'].includes(p) ? [api('sms').then(v=>sms.value=v)] : []),
    ...(p==='settings' ? [loadNetwork()] : []),
    ...(p==='logs' ? [api('logs').then(v=>logs.value=v)] : [])
  ])
}
async function go(p) {
  if (busy.value) return
  if (page.value === 'settings' && p !== 'settings') clearQR()
  page.value=p; window.scrollTo(0,0); await run(refresh)
}
async function openConversation(number) {
  if (busy.value) return
  smsQuery.value = ''
  selectedNumber.value = smsPeerNumber(number)
  await go('sms')
}
async function next() {
  await run(async()=>{
    if (step.value===0) { step.value++; await detect(true) }
    else if (step.value===1) step.value++
    else if (step.value===2) step.value++
    else {
      const data=await api('setup','POST',setup)
      connection.value={...data,password:setup.sipPassword}
      setup.password=''; setup.sipPassword=''
      await load()
    }
  })
}
async function signIn() { await run(async()=>{await api('login','POST',login); login.password=''; page.value='overview'; await load()}) }
async function logout() { await run(async()=>{await api('logout','POST'); clearQR(); connection.value=null; await load()}) }
async function send(number, body, isReply = false) {
  await run(async()=>{
    try { await api('sms','POST',{number,body}) }
    catch(e) { await api('sms').then(rows=>sms.value=rows).catch(()=>{}); throw e }
    smsQuery.value = ''
    selectedNumber.value = smsPeerNumber(number)
    if (isReply) replyText.value = ''
    else { message.number = ''; message.body = ''; composing.value = false }
    note.value = '短信已加入发送队列。'
    sms.value = await api('sms')
  })
}
async function save() {
  await run(async()=>{
    const data=await api('settings','PUT',settings)
    clearQR()
    connection.value={...data,password:settings.sipPassword}
    boot.value.sip=data.sip; settings.sipPassword=''; note.value='SIP 账号已更新。'
  })
}
function clearQR() {
  clearTimeout(qrExpiryTimer)
  linphoneQR.value = null
}
async function generateLinphoneQR() {
  await run(async()=>{
    linphoneQR.value=null
    clearTimeout(qrExpiryTimer)
    const result=await api('linphone-qr','POST',{})
    linphoneQR.value=result
    await nextTick()
    await QRCode.toCanvas(qrCanvas.value,result.url,{width:280,margin:2,errorCorrectionLevel:'Q'})
    qrExpiryTimer=setTimeout(()=>{linphoneQR.value=null},result.expiresInSeconds*1000)
  })
}
function downloadLinphoneQR() {
  if (!qrCanvas.value) return
  const link=document.createElement('a')
  link.download='linphone-account.png'
  link.href=qrCanvas.value.toDataURL('image/png')
  link.click()
}
onMounted(()=>run(load))
</script>

<template>
<div class="shell" :class="{ 'access-shell': !boot?.authenticated }">
    <aside class="sidebar">
      <div class="brand"><span class="mark"><GatewayIcon name="signal" :size="23"/></span><div><strong>cellar</strong><small>EC20 GATEWAY</small></div></div>
      <template v-if="boot?.authenticated">
        <nav v-for="group in [['overview','calls','sms','device'], ['settings','logs']]" :key="group[0]" :aria-label="group[0]==='overview'?'工作台':'系统'">
          <div class="nav-label">{{group[0]==='overview'?'工作台':'系统'}}</div>
          <button v-for="key in group" :key="key" :aria-current="page===key?'page':undefined" :disabled="busy" @click="go(key)">
            <GatewayIcon :name="icons[key]"/>{{nav[key]}}
          </button>
        </nav>
        <div class="sidebar-foot">
          <div class="sidebar-health"><span class="dot" :data-tone="deviceSummary.tone"></span><div><strong>{{deviceSummary.title}}</strong><small>{{device?.model || 'EC20 网关'}}</small></div></div>
          <button class="logout" :disabled="busy" @click="logout">退出登录</button>
        </div>
      </template>
      <template v-else>
        <div class="welcome"><span class="eyebrow">家庭通信网关</span><h2>让你的 NAS<br>成为一部电话。</h2><p>通过局域网连接 EC20 和 Linphone，在一处管理电话、短信和线路。</p></div>
        <div class="side-art" aria-hidden="true"><span><GatewayIcon name="cpu" :size="54"/></span></div>
        <div class="access-foot"><span class="dot" data-tone="success"></span> 家庭局域网</div>
      </template>
    </aside>
    <main>
      <header class="topbar"><div class="breadcrumb"><span>{{boot?.authenticated?'网关管理':'Cellar'}}</span><GatewayIcon name="chevron" :size="14"/><strong>{{boot?.authenticated ? nav[page] : boot?.configured ? '网关访问' : '首次部署'}}</strong></div><span class="badge"><GatewayIcon name="wifi" :size="15"/>家庭局域网</span></header>
      <div class="content">
        <p v-if="error" class="alert" role="alert">{{error}}</p>
        <p v-if="note" class="success" role="status">{{note}}</p>
        <div v-if="!boot" class="card"><p>{{busy?'正在读取网关状态…':'无法连接网关'}}</p><button v-if="!busy" @click="run(load)">重试</button></div>
        <section v-else-if="!boot.configured" class="card wizard">
          <div class="eyebrow">首次部署 · {{step+1}} / 4</div>
          <ol class="steps"><li v-for="(label,i) in steps" :key="label" :aria-current="i===step?'step':undefined" :class="{done:i<step}"><span>{{i<step?'✓':i+1}}</span>{{label}}</li></ol>
          <h1>{{steps[step]}}</h1>
          <p class="muted">{{['设置进入后台所需的凭据。','确认模块、SIM 卡和串口的检测结果。','创建用于手机软电话的 SIP 账号。','核对配置后即可连接 Linphone。'][step]}}</p>
          <form @submit.prevent="next">
            <template v-if="step===0">
              <p class="muted">尚未初始化。局域网中首次完成此向导的人将创建管理员账号。</p>
              <label>管理员账号<input v-model="setup.admin" required pattern="[A-Za-z0-9_\x2d]{1,32}" autocomplete="username"></label>
              <label>管理密码<input v-model="setup.password" required minlength="12" maxlength="128" type="password" autocomplete="new-password"></label>
            </template>
            <template v-else-if="step===1">
              <div class="device-status" :data-tone="deviceSummary.tone" role="status">
                <strong>{{deviceChecking?'正在检测设备…':deviceSummary.title}}</strong>
                <p>{{deviceSummary.detail}}</p>
                <small>最近检测：{{formatCheckTime(deviceCheckedAt)}}</small>
              </div>
              <dl v-if="device"><template v-for="(value,label) in facts" :key="label"><dt>{{label}}</dt><dd>{{value||'—'}}</dd></template></dl>
              <button type="button" class="secondary" :disabled="busy" @click="run(()=>detect(true))">重新检测</button>
            </template>
            <template v-else-if="step===2">
              <label>SIP 用户名<input v-model="setup.sip" required pattern="[A-Za-z0-9_\x2d]{1,32}" autocomplete="off"></label>
              <label>SIP 密码<input v-model="setup.sipPassword" required minlength="12" maxlength="128" type="password" autocomplete="new-password"></label>
              <p class="muted">密码支持英文字母、数字及 _ + . @ ! -</p>
              <p>服务器：<code>{{boot.host}}:5060</code> · UDP</p>
            </template>
            <dl v-else><dt>管理员</dt><dd>{{setup.admin}}</dd><dt>Linphone 账号</dt><dd>{{setup.sip}} @ {{boot.host}}</dd><dt>EC20</dt><dd>{{device?.model || '尚未识别'}}</dd></dl>
            <div class="actions"><button v-if="step>0" type="button" class="secondary" :disabled="busy" @click="step--">上一步</button><button :disabled="busy">{{step===3?'应用配置':'继续'}}</button></div>
          </form>
        </section>
        <section v-else-if="!boot.authenticated" class="card wizard">
          <div class="eyebrow">管理后台</div><h1>登录网关</h1><p class="muted">使用首次部署时创建的管理员账号。</p>
          <form @submit.prevent="signIn">
            <label>管理员账号<input v-model="login.admin" required autocomplete="username"></label>
            <label>密码<input v-model="login.password" required type="password" autocomplete="current-password"></label>
            <button :disabled="busy">登录</button>
          </form>
        </section>
        <template v-else>
          <div class="page-title">
            <div><div class="eyebrow">CELLAR / {{['settings','logs'].includes(page)?'系统':'工作台'}}</div><h1>{{nav[page]}}</h1><p class="muted">{{captions[page]}}</p></div>
            <div class="page-actions">
              <button class="secondary" :disabled="busy" @click="run(refresh)">{{busy?'处理中…':page==='device'?'重新检测':'刷新'}}</button>
              <button v-if="page==='overview'" :disabled="busy" @click="go('device')">设备详情 <GatewayIcon name="chevron" :size="15"/></button>
              <button v-if="page==='sms'" :disabled="busy" @click="composing=!composing" :aria-expanded="composing"><GatewayIcon name="plus" :size="16"/>{{composing?'收起新建':'新建短信'}}</button>
            </div>
          </div>
          <section v-if="connection" class="card connection">
            <h2>在 Linphone 添加 SIP 账号</h2>
            <dl><dt>服务器</dt><dd><code>{{connection.host}}:5060</code> · UDP</dd><dt>用户名</dt><dd>{{connection.sip}}</dd><dt>密码</dt><dd><details><summary>显示刚设置的密码</summary><code>{{connection.password}}</code></details></dd></dl>
            <button class="secondary" @click="connection=null">完成</button>
          </section>
          <template v-if="page==='overview'">
            <div class="metric-grid">
              <article class="card metric"><div>蜂窝网络 <span class="icon-tile mint"><GatewayIcon name="signal"/></span></div><strong>{{displayOperator(device?.providername)}}</strong><small>{{device?.gsmregistrationstatus ? displayRegistration(device.gsmregistrationstatus) : '等待设备检测'}}</small></article>
              <article class="card metric"><div>SIP 账号 {{boot.sip}} <span class="icon-tile violet"><GatewayIcon name="wifi"/></span></div><strong>{{facts['Linphone 注册']||'未知'}}</strong><small>{{boot.sip}} @ {{boot.host}}</small></article>
              <article class="card metric"><div>当前通话 <span class="icon-tile blue"><GatewayIcon name="phone"/></span></div><strong>{{device?.callschannels??'—'}}</strong><small>单路通话</small></article>
              <article class="card metric"><div>待转发短信 <span class="icon-tile peach"><GatewayIcon name="message"/></span></div><strong>{{sms.filter(row=>row.direction==='in' && row.status==='pending').length}}</strong><small>最近加载的短信记录</small></article>
            </div>
            <section class="card gateway-overview">
              <div class="device-emblem"><GatewayIcon name="cpu" :size="34"/></div>
              <div><div class="eyebrow">蜂窝网关</div><h2>{{device?.model || 'EC20 模块'}}</h2><p class="muted">{{deviceSummary.detail}}</p></div>
              <span class="pill" :data-tone="deviceSummary.tone">{{deviceChecking?'正在检测':deviceSummary.title}}</span>
            </section>
            <div class="grid two">
              <section class="card"><div class="section-heading"><h2>最近通话</h2><button class="text-button" @click="go('calls')">查看全部 <GatewayIcon name="chevron" :size="15"/></button></div>
                <p v-if="!calls.length" class="empty">暂无通话记录</p>
                <ul v-else class="list"><li v-for="row in calls.slice(0,5)" :key="row.id"><div class="record-name"><span class="icon-tile blue">{{row.direction==='in'?'↙':'↗'}}</span><strong>{{row.number||'未知号码'}}</strong></div><span>{{displayTime(row.created)}}</span></li></ul>
              </section>
              <section class="card"><div class="section-heading"><h2>最近短信</h2><button class="text-button" @click="go('sms')">查看全部 <GatewayIcon name="chevron" :size="15"/></button></div>
                <p v-if="!sms.length" class="empty">暂无短信记录</p>
                <ul v-else class="list"><li v-for="row in sms.slice(0,5)" :key="row.id"><button class="recent-message" @click="openConversation(row.number)"><span class="icon-tile mint"><GatewayIcon name="message" :size="16"/></span><span><strong>{{row.number||'未知号码'}}</strong><small>{{row.body}}</small></span><small>{{smsStatuses[row.status]||row.status}}</small></button></li></ul>
              </section>
            </div>
          </template>
          <div v-if="page==='device'" class="device-grid">
            <section class="card device-profile"><div class="eyebrow">蜂窝网关</div><h2>{{device?.model || 'EC20 模块'}}</h2>
              <div class="device-illustration"><GatewayIcon name="cpu" :size="63"/></div>
              <div class="device-status" :data-tone="deviceSummary.tone" role="status">
                <strong>{{deviceChecking?'正在检测设备…':deviceSummary.title}}</strong><p>{{deviceSummary.detail}}</p><small>最近检测：{{formatCheckTime(deviceCheckedAt)}}</small>
              </div>
            </section>
            <section class="card"><div class="section-heading"><h2>模块与注册状态</h2></div>
              <dl class="detail-list"><template v-for="(value,label) in facts" :key="label"><dt>{{label}}</dt><dd>{{value||'—'}}</dd></template></dl>
              <button class="secondary" :disabled="busy" @click="go('settings')">管理 SIP 账号 <GatewayIcon name="chevron" :size="15"/></button>
            </section>
          </div>
          <section v-if="page==='calls'" class="card records">
            <div class="filters"><div class="filter-tabs" aria-label="通话方向"><button v-for="filter in callFilters" :key="filter.value" :aria-pressed="direction===filter.value" @click="direction=filter.value">{{filter.label}}</button></div>
              <label class="search"><GatewayIcon name="search" :size="17"/><input v-model="query" type="search" placeholder="搜索号码" aria-label="搜索通话号码"></label>
            </div>
            <div class="table"><table><thead><tr><th>号码</th><th>方向</th><th>状态</th><th>时长</th><th>时间</th></tr></thead><tbody>
              <tr v-for="row in filtered" :key="row.id"><td><strong>{{row.number||'未知号码'}}</strong></td><td>{{row.direction==='in'?'↙ 呼入':'↗ 呼出'}}</td><td><span class="pill" :data-tone="row.status==='ANSWERED'?'success':'info'">{{({ANSWERED:'已接听','NO ANSWER':'未接听',BUSY:'忙线',FAILED:'失败'})[row.status]||row.status}}</span></td><td>{{row.seconds}} 秒</td><td>{{displayTime(row.created)}}</td></tr>
            </tbody></table></div><p v-if="!filtered.length" class="empty">没有匹配的通话记录。</p><small v-else class="table-count">显示 {{filtered.length}} 条记录</small>
          </section>
          <template v-if="page==='sms'">
            <section v-if="composing" class="card compose"><div class="section-heading"><h2>新建短信</h2><button class="text-button" @click="composing=false">取消</button></div>
              <form @submit.prevent="send(message.number,message.body)"><label>收件人<input v-model.trim="message.number" type="tel" placeholder="+8613800000000" required></label>
                <label>内容<textarea v-model="message.body" rows="3" maxlength="70" required></textarea></label><div class="composer-footer"><small>{{message.body.length}} / 70 · 单条蜂窝短信</small><button :disabled="busy || !canReplyToSMS(message.number)">发送短信</button></div>
              </form>
            </section>
            <section class="card inbox">
              <div class="inbox-list"><h2>短信会话</h2><label class="search"><GatewayIcon name="search" :size="17"/><input v-model="smsQuery" type="search" placeholder="搜索号码或内容" aria-label="搜索短信"></label>
                <div v-if="conversations.length" class="conversation-list" aria-label="短信会话">
                  <button v-for="item in conversations" :key="item.number" :aria-pressed="conversation?.number===item.number" :disabled="busy" @click="selectedNumber=item.number"><span class="icon-tile mint"><GatewayIcon name="message" :size="16"/></span><span><strong>{{item.number||'未知号码'}}</strong><small>{{item.latest.body}}</small></span></button>
                </div><p v-else class="empty">{{smsQuery?'没有匹配的会话':'暂无短信会话'}}</p>
              </div>
              <div v-if="conversation" class="chat">
                <div class="chat-heading"><span class="icon-tile mint"><GatewayIcon name="message"/></span><div><h2>{{conversation.number||'未知号码'}}</h2><small>通过 EC20 收发</small></div></div>
                <div ref="chatHistory" class="chat-history" tabindex="0" aria-label="短信记录"><article v-for="row in conversationMessages" :key="row.id" class="bubble" :class="{out:row.direction==='out'}"><p>{{row.body}}</p><small>{{displayTime(row.created)}} · {{smsStatuses[row.status]||row.status}}</small></article></div>
                <form v-if="canReplyToSMS(conversation.number)" class="chat-composer" @submit.prevent="send(conversation.number,replyText,true)">
                  <label>回复<textarea v-model="replyText" rows="2" maxlength="70" placeholder="输入短信内容…" required></textarea></label><div class="composer-footer"><small>{{replyText.length}} / 70 · 单条蜂窝短信</small><button :disabled="busy || !replyText.trim()"><GatewayIcon name="send" :size="16"/>发送</button></div>
                </form>
                <p v-else class="chat-note muted">此发件地址无法通过 EC20 回复。</p>
              </div>
              <div v-else class="chat chat-empty"><span class="device-emblem"><GatewayIcon name="message" :size="30"/></span><h2>{{smsQuery?'未找到短信':'短信收件箱'}}</h2><p class="muted">{{smsQuery?'试试其他号码或关键词。':'收到的短信和发送记录会出现在这里。'}}</p></div>
            </section>
          </template>
          <div v-if="page==='settings'" class="settings-grid"><section class="card"><div class="section-heading"><h2>Linphone SIP 账号</h2><span class="icon-tile violet"><GatewayIcon name="settings"/></span></div>
            <div class="credential-status" role="status">
              <strong>当前配置</strong>
              <dl><dt>账号</dt><dd>{{sipCredentials.configured?'已设置':'未设置'}} · {{sipCredentials.username}}</dd>
                <dt>密码</dt><dd>{{sipCredentials.password}}</dd></dl>
              <p>后台不会显示已保存的密码。输入新密码并应用后，会替换当前密码。</p>
            </div>
            <form @submit.prevent="save"><label>用户名<input v-model="settings.sip" required></label>
            <label>新 SIP 密码<input v-model="settings.sipPassword" type="password" required minlength="12" maxlength="128" autocomplete="new-password"></label>
            <p class="muted">服务器 {{boot.host}}:5060 · UDP。账号或密码更新后，请重新生成并扫描二维码。</p>
            <button :disabled="busy">应用设置</button></form>
            </section><section class="card linphone-qr">
              <h3>Linphone 扫码配置</h3>
              <p class="muted">生成后用 Linphone 扫描即可导入账号。二维码包含 SIP 密码，请只在可信的家庭局域网内生成和扫描；导入链接 10 分钟后失效。</p>
              <button class="secondary" type="button" :disabled="busy" @click="generateLinphoneQR">生成导入二维码</button>
              <div v-if="linphoneQR" class="qr-result" role="status">
                <canvas ref="qrCanvas" aria-label="Linphone SIP 账号导入二维码"></canvas>
                <div><strong>分机 {{linphoneQR.sip}}</strong><p>用 Linphone 扫码导入，二维码将在 10 分钟后失效。</p>
                  <button class="secondary" type="button" @click="downloadLinphoneQR">下载二维码图片</button></div>
              </div>
          </section>
          <section class="card service-connections">
            <h2>公网通话</h2>
            <p class="muted">通过公网或内网穿透接打电话时，填写外网客户端可访问的地址。此配置需配合 SIP 和 RTP 的 UDP 转发。</p>
            <p v-if="networkError" class="alert" role="alert">{{networkError}}</p>
            <button v-if="!networkLoaded" class="secondary" type="button" :disabled="busy" @click="run(loadNetwork)">重新读取公网配置</button>
            <form v-else @submit.prevent="saveNetwork">
              <label>公网通话模式<select v-model="network.enabled"><option :value="false">关闭（局域网使用）</option><option :value="true">启用公网地址</option></select></label>
              <template v-if="network.enabled">
                <label>公网 SIP 信令地址<input v-model="network.signalingAddress" maxlength="253" :required="network.enabled" placeholder="例如 sip.example.com 或公网 IPv4"></label>
                <label>公网 SIP 端口<input v-model.number="network.signalingPort" type="number" min="1" max="65535" required></label>
                <label>公网音频地址<input v-model="network.mediaAddress" maxlength="253" :required="network.enabled" placeholder="通常与公网 SIP 信令地址相同"></label>
                <p class="muted">地址不含 http://、端口或路径。RTP UDP 10000–10049 需完整转发，并保持公网与本机端口一致。</p>
                <label>局域网网段<textarea v-model="networkNets" rows="3" required placeholder="例如 192.168.10.0/24，每行一个网段"></textarea></label>
                <p class="muted">必须包含本机 {{boot.host}} 所在网段。仅填写实际局域网范围，不要填写 0.0.0.0/0。手机 App 和公网话机需手动使用上方公网 SIP 地址；扫码配置仍使用局域网地址。</p>
              </template>
              <p v-if="networkRestart" role="status">已保存的配置与运行配置不同，重启网关容器后生效。</p>
              <p class="muted">重启会中断通话，请在无通话时操作。保存配置不会自动重启，也不会自动建立端口转发。</p>
              <button :disabled="busy">保存公网配置</button>
            </form>
          </section>
          <section class="card service-connections">
            <div class="section-heading"><h2>服务连接信息</h2></div>
            <dl class="detail-list">
              <dt>本机地址</dt><dd>{{boot.host}}</dd>
              <dt>网页管理后台</dt><dd><code>{{services.webURL}}</code><br><span class="muted">{{services.webPort}} / TCP · HTTP 网页访问</span></dd>
              <dt>SIP 信令</dt><dd><code>{{boot.host}}:{{services.sipPort}}</code><br><span class="muted">UDP · 手机 App、SIP 话机注册和接打电话</span></dd>
              <dt>RTP 通话音频</dt><dd><code>{{services.rtpRange}} / UDP</code><br><span class="muted">传输通话声音</span></dd>
            </dl>
            <button class="secondary" type="button" @click="copyServices">复制连接信息</button>
            <p v-if="copyStatus" role="status">{{copyStatus}}</p>
            <label v-if="manualCopy">手动复制<textarea readonly rows="8" :value="manualCopy" @focus="$event.target.select()"></textarea></label>
            <p class="muted service-help">远程访问后台需转发网页端口。公网接打电话还需处理 SIP、RTP 和公网地址 / NAT 配置，仅转发端口不保证正常通话。本页显示本机服务信息，不代表公网已连通。</p>
          </section></div>
          <section v-if="page==='logs'" class="card"><h2>网关事件</h2><p v-if="!logs.length" class="muted">暂无事件。</p>
            <ul class="list"><li v-for="(row,i) in logs" :key="i"><strong>{{row.message}}</strong><span>{{displayTime(row.created)}}</span></li></ul></section>
        </template>
      </div>
      <footer v-if="boot?.authenticated" class="app-footer"><span>cellar gateway</span><span>{{boot.host}} · SIP UDP 5060</span></footer>
    </main>
  </div>
</template>
