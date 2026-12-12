// Ports describe the gateway's listeners, not a proxy's public mappings.
export function serviceConnectionInfo(boot) {
  const s = boot?.services || {}
  const host = boot?.host || '—'
  const webPort = String(s.webPort || '8080')
  const sipPort = s.sipPort || 5060
  const rtpRange = `${s.rtpStart || 10000}–${s.rtpEnd || 10049}`
  const webURL = `http://${host}:${webPort}`
  return { webPort, sipPort, rtpRange, webURL,
    text: `本机地址：${host}\n网页管理后台：${webURL}（TCP / HTTP）\nSIP 信令：${host}:${sipPort} / UDP\nRTP 通话音频：${rtpRange} / UDP\n公网接打电话还需配置公网地址和 NAT，仅转发端口不保证正常通话。` }
}

export async function copyConnectionInfo(text, nav = globalThis.navigator, doc = globalThis.document) {
  try {
    if (nav?.clipboard?.writeText) {
      await nav.clipboard.writeText(text)
      return true
    }
  } catch { /* HTTP LAN pages may not have clipboard permission. */ }
  if (!doc?.body) return false
  const previous = doc.activeElement
  const field = doc.createElement('textarea')
  field.value = text
  field.readOnly = true
  field.style.cssText = 'position:fixed;left:-9999px;top:0'
  try {
    doc.body.appendChild(field)
    field.select()
    return !!doc.execCommand?.('copy')
  } catch { return false }
  finally { field.remove(); previous?.focus?.() }
}
