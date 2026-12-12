export const smsStatuses = {
  queued: '等待模块发送', unknown: '提交结果未知', failed: '发送失败',
  submitted: '已提交蜂窝网络', pending: '等待转发 Linphone', forwarded: '已交给 SIP 服务', delivered: 'Linphone 已确认接收',
}

export function filterCalls(rows, direction, query) {
  const q = query.replace(/\s/g, '')
  return rows.filter(row =>
    (!direction || (direction === 'missed' ? row.direction === 'in' && row.status === 'NO ANSWER' : row.direction === direction)) &&
    (row.number || '').replace(/\s/g, '').includes(q))
}

export function smsPeerNumber(number) {
  return (number || '').replace(/^(?:\+86|0086)(1[3-9][0-9]{9})$/, '$1')
}

export function smsConversations(rows, query = '') {
  const groups = new Map()
  const term = query.trim().toLowerCase()
  const numberTerm = smsPeerNumber(term)
  for (const row of rows) {
    const number = smsPeerNumber(row.number)
    if (!groups.has(number)) groups.set(number, { number, latest: row, messages: [] })
    groups.get(number).messages.push(row)
  }
  return [...groups.values()].filter(group => !term || group.number.toLowerCase().includes(numberTerm) ||
    group.messages.some(row => (row.number || '').toLowerCase().includes(term)) ||
    group.messages.some(row => row.body.toLowerCase().includes(term)))
}

export function canReplyToSMS(number) {
  return /^\+?[0-9]{1,20}$/.test(number)
}

export function displayTime(value) {
  return value ? new Date(value.replace(' ', 'T') + 'Z').toLocaleString() : '—'
}

export function formatCheckTime(value) {
  return value ? new Date(value).toLocaleString() : '尚未检测'
}

export function describeSIPCredentials(username) {
  return username
    ? { configured: true, username, password: '已设置（受保护，不可查看）' }
    : { configured: false, username: '未设置', password: '未设置' }
}

const operators = new Map([
  ['中国移动', ['中国移动', '移动', 'CMCC', 'CHNCMCC', 'CHNMOBILE', 'CHINAMOBILE', '46000']],
  ['中国联通', ['中国联通', '联通', 'CHNCU', 'CHNUNICOM', 'CHINAUNICOM', '46001']],
  ['中国电信', ['中国电信', '电信', 'CTCC', 'CHNCT', 'CHNCTCC', 'CHINATELECOM']],
  ['中国广电', ['中国广电', '广电', '中国广播电视网络', 'CBN', 'CHNCBN', 'CHNBGD', 'CHINABROADNET', 'CHINABROADCASTINGNETWORK']],
].flatMap(([name, aliases]) => aliases.map(alias => [alias, name])))

export function displayOperator(value) {
  const key = String(value ?? '').trim().toUpperCase().replace(/[\s_-]+/g, '')
  return operators.get(key) ?? (key ? '运营商未识别' : '—')
}

const registrationStates = new Map([
  ['not registered, not searching', '未注册，未搜索网络'],
  ['registered, home network', '已注册（本运营商网络）'],
  ['not registered, but searching', '未注册，正在搜索网络'],
  ['registration denied', '网络拒绝注册'],
  ['unknown', '注册状态未知'],
  ['registered, roaming', '已注册（漫游网络）'],
])

export function displayRegistration(value) {
  const text = String(value ?? '').trim()
  return registrationStates.get(text.toLowerCase()) ?? (text || '—')
}

export function displayNetworkMode(device = {}) {
  const mode = String(device.mode ?? '').trim()
  const registration = String(device.gsmregistrationstatus ?? '').trim().toLowerCase()
  const registered = registration === 'registered, home network' || registration === 'registered, roaming'
  // The driver's initial mode is 0 ("No Service") until a ^MODE update arrives.
  // Registration and radio technology are separate observations.
  if (!mode || ['no service', 'unknown'].includes(mode.toLowerCase())) {
    if (registered) return '制式未确认（已注册网络）'
    return mode.toLowerCase() === 'no service' ? '暂无服务' : '制式未识别'
  }
  return mode
}

export function describeDevice(device, error = '') {
  if (error) {
    if (error.includes('驱动不可用') || error.includes('Asterisk')) {
      return { tone: 'error', title: '驱动暂不可用', detail: '检查 Asterisk 和 EC20 驱动是否正常运行，再重新检测。' }
    }
    return { tone: 'error', title: '设备检测失败', detail: error }
  }
  if (!device) return { tone: 'info', title: '等待设备检测', detail: '点击重新检测以读取模块和线路状态。' }

  const state = (device.state || '').toLowerCase()
  if (state === 'not initialized') {
    return { tone: 'warning', title: '模块尚未初始化', detail: '暂未取得设备信息。检查模块供电与 AT 串口映射后重新检测。' }
  }
  if (state === 'not connected') {
    return { tone: 'warning', title: '模块尚未连接', detail: '驱动未能连接模块。检查 AT 串口映射、设备权限及是否被其他程序占用。' }
  }
  if (device.model) {
    return { tone: 'success', title: '模块已识别', detail: `已读取到 ${device.model}；SIM 卡和网络状态见下方。` }
  }
  if (state) {
    return { tone: 'warning', title: `模块状态：${device.state}`, detail: '驱动有返回状态，但暂未提供型号信息。检查 AT 串口连接后重新检测。' }
  }
  return { tone: 'warning', title: '暂未识别到模块', detail: '驱动尚未返回型号信息。检查 AT 串口映射和设备权限后重新检测。' }
}

export function describeURCPort(device = {}) {
  if (device.urcstatus === 'ok' && device.urcport === 'usbat') return 'USB AT（usbat）· 正常'
  if (device.urcstatus === 'mismatch') return `端口异常（${device.urcport || '未知'}）· 来电通知应发送到 usbat，否则可能无法收到来电`
  if (device.urcstatus === 'busy') return '通话期间暂缓检测，请挂断后重新检测'
  return '未能检测，请确认模块已连接且驱动支持通知端口查询'
}
