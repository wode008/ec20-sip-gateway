import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { displayRegistration, displayNetworkMode, describeURCPort, canReplyToSMS, describeDevice, describeSIPCredentials, displayOperator, filterCalls, formatCheckTime, smsConversations, smsStatuses } from './format.js'

test('设备总览显示实际 SIP 账号及中文网络注册状态', () => {
  const app = readFileSync(new URL('./App.vue', import.meta.url), 'utf8')
  const overview = app.split('<template v-if="page===\'overview\'">')[1].split('</div>\n            <section')[0]
  assert.match(overview, /SIP 账号 {{boot\.sip}}/)
  assert.match(overview, /displayRegistration\(device\.gsmregistrationstatus\)/)
  assert.doesNotMatch(overview, /<div>Linphone /)
})

test('网络注册状态显示中文，并保留未来驱动返回的未知状态', () => {
  const states = [
    ['Registered, home network', '已注册（本运营商网络）'],
    ['Registered, roaming', '已注册（漫游网络）'],
    ['Not registered, not searching', '未注册，未搜索网络'],
    ['Not registered, but searching', '未注册，正在搜索网络'],
    ['Registration denied', '网络拒绝注册'],
    ['Unknown', '注册状态未知'],
    [null, '—'],
    ['Future status', 'Future status'],
  ]
  for (const [input, output] of states) assert.equal(displayRegistration(input), output)
  assert.equal(displayRegistration(' registered, HOME network '), states[0][1])
})

test('已注册时将驱动默认制式显示为未确认，并保留真实的服务缺失状态', () => {
  for (const registration of ['Registered, home network', 'Registered, roaming']) {
    for (const mode of ['No Service', 'Unknown', '', undefined]) {
      assert.equal(displayNetworkMode({gsmregistrationstatus: registration, mode}), '制式未确认（已注册网络）')
    }
    for (const mode of ['LTE', 'WCDMA', 'GSM/GPRS']) {
      assert.equal(displayNetworkMode({gsmregistrationstatus: registration, mode}), mode)
    }
  }
  for (const registration of ['Not registered, but searching', 'Registration denied', 'Unknown', undefined]) {
    assert.equal(displayNetworkMode({gsmregistrationstatus: registration, mode:'No Service'}), '暂无服务')
  }
  assert.equal(displayNetworkMode({mode:'Unknown'}), '制式未识别')
  assert.equal(displayNetworkMode(), '制式未识别')
})

test('未接来电只包含呼入未接听记录，未知号码仍可展示', () => {
  const missed = {direction:'in',number:null,status:'NO ANSWER'}
  const rows = [missed, {direction:'out',number:'10086',status:'NO ANSWER'}, {direction:'in',number:'10086',status:'ANSWERED'}]
  assert.deepEqual(filterCalls(rows, 'missed', ''), [missed])
  assert.deepEqual(filterCalls(rows, 'missed', '10086'), [])
})

test('短信按号码聚合且可搜索历史内容，不合并未知发件地址与有效号码', () => {
  const rows = [
    {id:'3',number:'10086',body:'最新'},
    {id:'2',number:'',body:'未知'},
    {id:'1',number:'10086',body:'历史记录'},
  ]
  const groups = smsConversations(rows)
  assert.deepEqual(groups.map(item => item.number), ['10086', ''])
  assert.equal(groups[0].latest, rows[0])
  assert.deepEqual(groups[0].messages, [rows[0], rows[2]])
  assert.deepEqual(smsConversations(rows, ' 历史 '), [groups[0]])
  assert.deepEqual(smsConversations(rows, '10086'), [groups[0]])
  assert.deepEqual(smsConversations(rows, '无匹配'), [])
})

test('只有网关支持的数字号码可以在会话里回复', () => {
  assert.equal(canReplyToSMS('+8613800000000'), true)
  assert.equal(canReplyToSMS('10086'), true)
  for (const value of ['', 'ChinaMobile', '10086;123', '+', '1'.repeat(21)]) {
    assert.equal(canReplyToSMS(value), false)
  }
})

test('呼入筛选仍按归一化号码搜索', () => {
  const rows = [{direction:'out',number:'13800000000'},{direction:'in',number:'138 0000 0000'},{direction:'in',number:'10086'}]
  assert.deepEqual(filterCalls(rows, 'in', '138 0000'), [rows[1]])
})

test('短信队列和提交状态分别显示，不把提交称为送达', () => {
  assert.notEqual(smsStatuses.queued, smsStatuses.submitted)
  assert.doesNotMatch(smsStatuses.submitted, /送达/)
})

test('设备检测把未初始化与未连接说明为不同问题', () => {
  assert.equal(describeDevice({state:'Not initialized'}).title, '模块尚未初始化')
  assert.match(describeDevice({state:'Not initialized'}).detail, /AT 串口映射/)
  assert.equal(describeDevice({state:'Not connected'}).title, '模块尚未连接')
  assert.match(describeDevice({state:'Not connected'}).detail, /设备权限/)
})

test('设备检测能区分驱动错误、已识别模块和未检测状态', () => {
  assert.equal(describeDevice(null, 'Asterisk 或 EC20 驱动不可用').title, '驱动暂不可用')
  assert.equal(describeDevice({model:'EC20'}).title, '模块已识别')
  assert.equal(describeDevice(null).title, '等待设备检测')
})

test('设备检测时间在尚未检测时有明确提示', () => {
  assert.equal(formatCheckTime(null), '尚未检测')
  assert.ok(formatCheckTime('2026-11-09T14:00:00Z'))
})

test('Linphone账号设置页显示账号和密码配置状态，不暴露密码', () => {
  const configured = describeSIPCredentials('1001')
  assert.equal(configured.configured, true)
  assert.equal(configured.username, '1001')
  assert.match(configured.password, /已设置/)
  assert.doesNotMatch(configured.password, /1001/)
  assert.equal(describeSIPCredentials('').configured, false)
})

test('蜂窝运营商根据模块返回的名称显示对应中文', () => {
  for (const [name, expected] of [
    [' CMCC ', '中国移动'],
    ['46000', '中国移动'],
    ['chn-unicom', '中国联通'],
    ['CHN-CT', '中国电信'],
    ['China Broadnet', '中国广电'],
    ['广电', '中国广电'],
  ]) {
    assert.equal(displayOperator(name), expected)
  }
})

test('缺少运营商时显示占位，未知名称用中文提示', () => {
  assert.equal(displayOperator(undefined), '—')
  assert.equal(displayOperator('  '), '—')
  assert.equal(displayOperator('Unknown'), '运营商未识别')
  assert.equal(displayOperator('OTHER-MOBILE'), '运营商未识别')
})

test('国内手机号的本地和国际写法归入同一短信会话', () => {
  const rows = [
    {number:'+8613800000000',direction:'in',body:'收到'},
    {number:'13800000000',direction:'out',body:'发送'},
    {number:'008613800000000',direction:'in',body:'收到'},
    {number:'+12025550123',direction:'in',body:'国际号码'},
    {number:'10086',direction:'in',body:'短号'},
  ]
  const groups = smsConversations(rows)
  assert.deepEqual(groups.map(group => group.number), ['13800000000', '+12025550123', '10086'])
  assert.deepEqual(groups[0].messages, rows.slice(0, 3))
  assert.deepEqual(smsConversations(rows, '+8613800000000'), [groups[0]])
})

test('来电通知端口区分 USB 正常、UART 异常、通话暂缓和未知状态', () => {
  assert.match(describeURCPort({urcstatus:'ok', urcport:'usbat'}), /正常/)
  assert.match(describeURCPort({urcstatus:'mismatch', urcport:'uart1'}), /端口异常（uart1）/)
  assert.match(describeURCPort({urcstatus:'mismatch', urcport:'usbmodem'}), /来电通知应发送到 usbat/)
  assert.match(describeURCPort({urcstatus:'busy'}), /暂缓检测/)
  assert.match(describeURCPort({}), /未能检测/)
})
