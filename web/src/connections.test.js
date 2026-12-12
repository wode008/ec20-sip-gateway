import test from 'node:test'
import assert from 'node:assert/strict'
import { serviceConnectionInfo, copyConnectionInfo } from './connections.js'

test('连接信息使用服务器实际端口，不使用反向代理地址或包含账号密码', () => {
  const info = serviceConnectionInfo({ host: '192.168.10.5', sip: 'private-user', password: 'private-secret', services: { webPort: '9080', sipPort: 5060, rtpStart: 10000, rtpEnd: 10049 } })
  assert.equal(info.webURL, 'http://192.168.10.5:9080')
  assert.match(info.text, /10000–10049 \/ UDP/)
  assert.doesNotMatch(info.text, /private-/)
  assert.match(info.text, /NAT/)
})
test('HTTPS 剪贴板成功时复制完整连接信息', async () => {
  let copied
  assert.equal(await copyConnectionInfo('连接信息', { clipboard: { writeText: async text => { copied = text } } }), true)
  assert.equal(copied, '连接信息')
})
test('HTTP 或剪贴板被拒绝时回退复制，并清理临时元素和恢复焦点', async () => {
  for (const success of [true, false]) {
    let removed = false, focused = false, selected = false
    const field = { style: {}, select() { selected = true }, remove() { removed = true } }
    const doc = { body: { appendChild() {} }, activeElement: { focus() { focused = true } }, createElement: () => field, execCommand: () => success }
    assert.equal(await copyConnectionInfo('连接信息', { clipboard: { writeText: async () => { throw Error('denied') } } }, doc), success)
    assert.equal(field.value, '连接信息')
    assert.ok(removed && focused && selected)
  }
  assert.equal(await copyConnectionInfo('连接信息', {}, undefined), false)
})
