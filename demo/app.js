import { advanceWizard, createInitialState, finishWizard, sendMockMessage, wizardSteps } from "./state.js";

const root = document.querySelector("#app");
let state = createInitialState();
let modalOpen = false;
let callFilter = "全部";

const iconPaths = {
  grid: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  phone: '<path d="M21 16.4v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.4 19.4 0 0 1-6-6A19.8 19.8 0 0 1 1.1 3.7 2 2 0 0 1 3.1 1.5h3a2 2 0 0 1 2 1.7c.1 1 .4 2 .7 2.9a2 2 0 0 1-.5 2.1L7 9.5a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.5c.9.3 1.9.6 2.9.7a2 2 0 0 1 1.7 2z"/>',
  message: '<path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8z"/>',
  cpu: '<rect x="5" y="5" width="14" height="14" rx="2"/><path d="M9 9h6v6H9zM9 1v4m6-4v4M9 19v4m6-4v4M1 9h4m-4 6h4m14-6h4m-4 6h4"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="m19.4 15 .1.1a1.7 1.7 0 1 1-2.4 2.4l-.1-.1a1.7 1.7 0 0 0-2.9 1.2v.2a1.7 1.7 0 1 1-3.4 0v-.2a1.7 1.7 0 0 0-2.9-1.2l-.1.1a1.7 1.7 0 1 1-2.4-2.4l.1-.1a1.7 1.7 0 0 0-1.2-2.9H4a1.7 1.7 0 1 1 0-3.4h.2a1.7 1.7 0 0 0 1.2-2.9l-.1-.1a1.7 1.7 0 1 1 2.4-2.4l.1.1a1.7 1.7 0 0 0 2.9-1.2V2a1.7 1.7 0 1 1 3.4 0v.2a1.7 1.7 0 0 0 2.9 1.2l.1-.1a1.7 1.7 0 1 1 2.4 2.4l-.1.1a1.7 1.7 0 0 0 1.2 2.9h.2a1.7 1.7 0 1 1 0 3.4h-.2a1.7 1.7 0 0 0-1.2 2.9z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  chevron: '<path d="m9 18 6-6-6-6"/>',
  down: '<path d="m7 10 5 5 5-5"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  signal: '<path d="M2 20h.01M7 20v-4m5 4v-8m5 8V8m5 12V4"/>',
  wifi: '<path d="M5 12.5a11 11 0 0 1 14 0M8.5 16a5.5 5.5 0 0 1 7 0M12 19h.01"/>',
  arrow: '<path d="M7 17 17 7M7 7h10v10"/>',
  more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
  send: '<path d="m22 2-7 20-4-9-9-4 20-7ZM22 2 11 13"/>',
  close: '<path d="m18 6-12 12M6 6l12 12"/>',
  shield: '<path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11z"/><path d="m9 12 2 2 4-4"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  sim: '<rect x="5" y="2" width="14" height="20" rx="2"/><path d="M8 7h8v11H8z"/>',
  bars: '<path d="M3 3v18h18M8 15l4-4 3 3 6-7"/>',
};

function icon(name, size = 18) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${iconPaths[name] || iconPaths.grid}</svg>`;
}

function esc(value = "") {
  return String(value).replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
}

function toast(message) {
  state.toast = message;
  render();
  window.setTimeout(() => {
    if (state.toast === message) {
      state.toast = "";
      render();
    }
  }, 2400);
}

function wizardMarkup() {
  const step = state.wizardStep;
  const panels = [
    `<div class="field-grid two">
      <label class="field"><span>管理员账号</span><input name="adminName" value="${esc(state.adminName)}" autocomplete="username" required /></label>
      <label class="field"><span>设置管理密码</span><input name="adminPassword" type="password" value="" placeholder="至少 8 位字符" autocomplete="new-password" required minlength="8" /></label>
    </div>
    <div class="helper-box">${icon("shield", 17)}<span>该账号用于管理 NAS 上的网关配置，不影响 Linphone 的 SIP 登录。</span></div>`,
    `<div class="device-found-card">
      <div class="device-found-icon">${icon("cpu", 25)}</div>
      <div class="device-found-main"><div class="device-title-row"><strong>Quectel EC20CEFAG</strong><span class="pill success"><i></i> 已发现</span></div><p>设备已连接 · USB 音频可用 · AT 串口已就绪</p><div class="device-meta"><span>端口 <b>/dev/ttyUSB2</b></span><span>音频 <b>hw:1,0</b></span><span>固件 <b>EC20CEFAGR08A03</b></span></div></div>
    </div>
    <div class="detect-grid"><div class="detect-item"><span class="detect-check">${icon("check", 14)}</span><div><b>SIM 卡</b><small>已识别 · PIN 已解锁</small></div></div><div class="detect-item"><span class="detect-check">${icon("check", 14)}</span><div><b>蜂窝网络</b><small>中国移动 · LTE · 信号良好</small></div></div><div class="detect-item"><span class="detect-check">${icon("check", 14)}</span><div><b>通话音频</b><small>USB Audio Class 已就绪</small></div></div></div>
    <button class="text-button detect-again" type="button" data-action="detect">${icon("wifi", 15)} 重新检测设备</button>`,
    `<div class="field-grid two">
      <label class="field"><span>SIP 用户名</span><input name="sipUser" value="${esc(state.sipUser)}" required /></label>
      <label class="field"><span>SIP 密码</span><div class="input-action"><input name="sipPassword" type="password" value="${esc(state.sipPassword)}" required minlength="8" /><button type="button" aria-label="显示密码" data-action="toggle-password">显示</button></div></label>
    </div>
    <label class="field"><span>SIP 服务器地址</span><div class="input-with-tag"><input name="sipHost" value="${esc(state.sipHost)}" required /><span class="input-tag">局域网</span></div></label>
    <div class="helper-box">${icon("phone", 17)}<span>稍后在 Linphone 中添加此账号。语音和短信都通过此账号连接。</span></div>`,
    `<div class="review-list">
      <div class="review-row"><span>管理账号</span><strong>${esc(state.adminName || "admin")}</strong></div>
      <div class="review-row"><span>蜂窝设备</span><strong><span class="tiny-dot"></span> EC20CEFAG · 在线</strong></div>
      <div class="review-row"><span>蜂窝网络</span><strong>中国移动 · LTE</strong></div>
      <div class="review-row"><span>Linphone 账号</span><strong>${esc(state.sipUser)} @ ${esc(state.sipHost)}</strong></div>
    </div>
    <div class="helper-box warm">${icon("shield", 17)}<span>配置仅保存在本演示页面的临时状态中，刷新页面后会重新开始。</span></div>`,
  ];
  const stepCaption = ["创建管理入口", "确认网关设备", "连接 Linphone", "检查并完成"][step];
  const buttonLabel = step === wizardSteps.length - 1 ? "完成初始化" : "继续";
  return `<main class="wizard-layout">
    <aside class="wizard-side">
      <div class="brand brand-light"><div class="brand-mark">${icon("signal", 22)}</div><div><strong>cellar</strong><small>EC20 GATEWAY</small></div></div>
      <div class="wizard-side-copy"><span class="eyebrow">FIRST-TIME SETUP</span><h1>让你的 NAS<br />成为一部电话。</h1><p>跟随几个简单步骤，连接 EC20 网关，并将 Linphone 配置到你的家庭网络。</p></div>
      <div class="side-art"><div class="orbit orbit-one"></div><div class="orbit orbit-two"></div><div class="orbit-core">${icon("signal", 35)}</div><div class="orbit-node node-a"></div><div class="orbit-node node-b"></div><div class="orbit-node node-c"></div><span class="art-label">CELLULAR ↔ SIP</span></div>
      <div class="wizard-side-foot"><span class="secure-dot"></span> 仅在家庭局域网内运行</div>
    </aside>
    <section class="wizard-main">
      <div class="wizard-top"><div class="setup-label">网关初始化 <span>·</span> ${step + 1} / ${wizardSteps.length}</div><button class="skip-link" type="button" data-action="preview">跳过向导，查看演示 ${icon("arrow", 15)}</button></div>
      <div class="wizard-content">
        <div class="step-track">${wizardSteps.map((item, index) => `<div class="track-item ${index < step ? "done" : ""} ${index === step ? "active" : ""}"><span class="track-circle">${index < step ? icon("check", 14) : `0${index + 1}`}</span><span>${item}</span></div>${index < wizardSteps.length - 1 ? `<i class="track-line ${index < step ? "done" : ""}"></i>` : ""}`).join("")}</div>
        <div class="wizard-heading"><span class="eyebrow">步骤 0${step + 1} / 04</span><h2>${wizardSteps[step]}</h2><p>${stepCaption}</p></div>
        <form id="wizard-form" class="wizard-form">${panels[step]}
          <div class="wizard-actions">${step > 0 ? `<button class="button button-secondary" type="button" data-action="back">${icon("chevron", 16)} 上一步</button>` : `<span class="action-note">约 2 分钟完成</span>`}<button class="button button-primary" type="submit">${buttonLabel}${step < wizardSteps.length - 1 ? icon("chevron", 16) : icon("check", 16)}</button></div>
        </form>
      </div>
      <footer class="wizard-footer"><span>cellar gateway <b>·</b> 演示版</span><span>需要帮助？ <a href="#" data-action="help">查看快速指南</a></span></footer>
    </section>
    ${state.toast ? `<div class="toast">${icon("check", 17)} ${esc(state.toast)}</div>` : ""}
  </main>`;
}

const navItems = [
  { key: "overview", label: "设备总览", icon: "grid" },
  { key: "calls", label: "通话记录", icon: "phone", count: "8" },
  { key: "messages", label: "短信", icon: "message", count: "2" },
  { key: "device", label: "设备与线路", icon: "cpu" },
];

const callRows = [
  { name: "陈工", number: "186 1234 5678", kind: "呼出", status: "已接听", duration: "04:32", time: "今天 11:18", icon: "out" },
  { name: "妈妈", number: "138 0013 8000", kind: "呼入", status: "已接听", duration: "12:06", time: "今天 09:42", icon: "in" },
  { name: "未知号码", number: "025 8456 2910", kind: "呼入", status: "未接来电", duration: "—", time: "今天 08:16", icon: "missed" },
  { name: "快递员", number: "180 2158 0096", kind: "呼入", status: "已接听", duration: "01:47", time: "昨天 16:20", icon: "in" },
  { name: "李医生", number: "139 8765 4321", kind: "呼出", status: "已接听", duration: "03:18", time: "昨天 10:05", icon: "out" },
  { name: "未知号码", number: "021 5568 7712", kind: "呼入", status: "未接来电", duration: "—", time: "周一 19:34", icon: "missed" },
];

function sidebar() {
  return `<aside class="app-sidebar">
    <div class="brand brand-dark"><div class="brand-mark">${icon("signal", 21)}</div><div><strong>cellar</strong><small>EC20 GATEWAY</small></div></div>
    <div class="nav-caption">工作台</div>
    <nav class="main-nav">${navItems.map((item) => `<button class="nav-item ${state.view === item.key ? "active" : ""}" data-view="${item.key}">${icon(item.icon, 18)}<span>${item.label}</span>${item.count ? `<em>${item.count}</em>` : ""}</button>`).join("")}</nav>
    <div class="nav-caption nav-caption-spaced">系统</div>
    <nav class="main-nav"><button class="nav-item ${state.view === "settings" ? "active" : ""}" data-view="settings">${icon("settings", 18)}<span>系统设置</span></button></nav>
    <div class="sidebar-spacer"></div>
    <div class="sidebar-health"><div class="health-top"><span class="tiny-dot"></span><strong>网关运行正常</strong>${icon("more", 16)}</div><p>EC20CEFAG · 已连接</p><div class="health-line"><i></i></div><small>设备健康度 <b>100%</b></small></div>
    <div class="sidebar-user"><div class="user-avatar">林</div><div><strong>林先生</strong><small>管理员</small></div><button class="icon-button muted" aria-label="用户菜单">${icon("more", 18)}</button></div>
  </aside>`;
}

function topbar(title, subtitle) {
  return `<header class="topbar"><div class="topbar-title"><span class="topbar-context">网关管理</span>${icon("chevron", 14)}<strong>${title}</strong></div><div class="topbar-actions"><div class="lan-chip"><span class="tiny-dot"></span> 家庭局域网</div><div class="demo-chip">演示数据</div><button class="icon-button top-help" data-action="help" aria-label="帮助">?</button><div class="top-avatar">林</div></div></header>`;
}

function statusPill(text, type = "success") {
  return `<span class="pill ${type}"><i></i>${text}</span>`;
}

function metricCard(label, value, unit, delta, iconName, color, note) {
  return `<article class="metric-card"><div class="metric-top"><span>${label}</span><span class="metric-icon ${color}">${icon(iconName, 18)}</span></div><div class="metric-value">${value}<small>${unit}</small></div><div class="metric-bottom"><span class="metric-delta">${delta}</span><span>${note}</span></div></article>`;
}

function overviewPage() {
  const bars = [34, 49, 40, 67, 52, 76, 59, 88, 62, 45, 73, 56, 84, 64, 93, 71, 48, 66, 82, 57, 74, 48, 65, 88];
  return `<div class="page-head"><div><div class="eyebrow">星期一，11 月 9 日</div><h1>设备总览</h1><p>你的家庭通信网关正在正常工作。</p></div><div class="page-head-actions"><button class="button button-secondary" data-action="refresh">${icon("signal", 16)} 刷新状态</button><button class="button button-primary" data-view="device">设备详情 ${icon("chevron", 15)}</button></div></div>
    ${state.previewMode ? `<div class="preview-banner"><span>${icon("shield", 17)}</span><div><b>这是一个交互式界面演示</b><small>页面数据为模拟内容，不会拨打真实电话或发送短信。</small></div><button data-action="dismiss-preview" aria-label="关闭提示">${icon("close", 16)}</button></div>` : ""}
    <section class="metric-grid">${metricCard("今日通话", "08", "次", "+2", "phone", "mint", "较昨日")}${metricCard("通话时长", "27", "分", "+12%", "clock", "blue", "本周平均")}${metricCard("短信收发", "12", "条", "9 收 · 3 发", "message", "peach", "今日")}${metricCard("SIP 客户端", "01", "个", "已注册", "wifi", "lavender", "Linphone")}</section>
    <section class="overview-grid">
      <article class="panel device-panel"><div class="panel-heading"><div><div class="eyebrow">蜂窝网关</div><h2>设备状态</h2></div><button class="icon-button" data-view="device" aria-label="设备详情">${icon("arrow", 17)}</button></div>
        <div class="device-status-row"><div class="device-emblem">${icon("cpu", 27)}</div><div class="device-ident"><strong>EC20CEFAG</strong><span>Quectel · 4G LTE 模块</span></div>${statusPill("在线")}</div>
        <div class="device-details"><div><span>SIM 卡</span><b>${icon("sim", 15)} 已就绪</b></div><div><span>移动网络</span><b><span class="signal-bars"><i></i><i></i><i></i><i></i></span> 中国移动 · LTE</b></div><div><span>USB 音频</span><b>${icon("check", 15)} hw:1,0</b></div><div><span>信号强度</span><b>−72 <small>dBm</small></b></div></div>
        <div class="device-foot"><span>${icon("clock", 14)} 已运行 6 天 14 小时</span><span>最近检测 1 分钟前</span></div>
      </article>
      <article class="panel chart-panel"><div class="panel-heading"><div><div class="eyebrow">使用概览</div><h2>通话趋势</h2></div><button class="select-button">最近 7 天 ${icon("down", 14)}</button></div>
        <div class="chart-legend"><span><i class="legend-in"></i>呼入</span><span><i class="legend-out"></i>呼出</span><b>32 <small>次通话</small></b></div>
        <div class="bar-chart">${bars.map((height, index) => `<div class="bar-pair"><i class="bar-in" style="height:${Math.max(9, Math.round(height * .64))}%"></i><i class="bar-out" style="height:${Math.max(7, Math.round(height * .42))}%"></i></div>`).join("")}</div>
        <div class="chart-axis"><span>周一</span><span>周二</span><span>周三</span><span>周四</span><span>周五</span><span>周六</span><span>今天</span></div>
      </article>
    </section>
    <section class="overview-grid lower-grid">
      <article class="panel table-panel"><div class="panel-heading"><div><div class="eyebrow">最近动态</div><h2>通话记录</h2></div><button class="link-button" data-view="calls">查看全部 ${icon("chevron", 14)}</button></div>
        <div class="compact-table"><div class="table-head"><span>联系人</span><span>类型</span><span>时间</span><span>时长</span></div>${callRows.slice(0, 4).map((call) => `<div class="table-row"><div class="contact-cell"><span class="call-kind ${call.icon}">${call.icon === "out" ? "↗" : call.icon === "missed" ? "↙" : "↙"}</span><span><b>${call.name}</b><small>${call.number}</small></span></div><span class="type-label">${call.kind}</span><span class="time-label">${call.time}</span><span class="duration-label">${call.duration}</span></div>`).join("")}</div>
      </article>
      <article class="panel message-panel"><div class="panel-heading"><div><div class="eyebrow">消息中心</div><h2>最近短信</h2></div><button class="link-button" data-view="messages">查看全部 ${icon("chevron", 14)}</button></div>
        <div class="recent-messages">${state.messages.slice(0, 3).map((item, index) => `<button class="recent-message" data-view="messages" data-conversation="${index}"><span class="contact-avatar ${item.color}">${item.initials}</span><span class="recent-message-text"><b>${esc(item.name)}</b><small>${esc(item.preview)}</small></span><time>${esc(item.time)}</time>${item.unread ? `<i class="unread-dot"></i>` : ""}</button>`).join("")}</div>
        <button class="compose-button" data-action="new-message">${icon("plus", 16)} 新建短信</button>
      </article>
    </section>`;
}

function callsPage() {
  const filtered = callRows.filter((row) => {
    const query = state.callQuery.toLowerCase();
    const matchesQuery = `${row.name} ${row.number}`.toLowerCase().includes(query);
    const matchesFilter = callFilter === "全部" || row.kind === callFilter || row.status === callFilter;
    return matchesQuery && matchesFilter;
  });
  return `<div class="page-head"><div><div class="eyebrow">通话管理</div><h1>通话记录</h1><p>查看通过 EC20 网关拨出和接入的电话。</p></div><button class="button button-secondary" data-action="export">${icon("arrow", 15)} 导出记录</button></div>
    <section class="panel records-panel"><div class="records-toolbar"><div class="filter-tabs">${["全部", "呼入", "呼出", "未接来电"].map((filter) => `<button class="filter-tab ${callFilter === filter ? "selected" : ""}" data-filter="${filter}">${filter}</button>`).join("")}</div><label class="search-box">${icon("search", 16)}<input id="call-search" value="${esc(state.callQuery)}" placeholder="搜索联系人或号码" /></label></div>
      <div class="records-table"><div class="table-head"><span>联系人</span><span>方向</span><span>状态</span><span>时间</span><span>通话时长</span><span></span></div>${filtered.map((row, index) => `<div class="table-row"><div class="contact-cell"><span class="contact-avatar ${["peach", "blue", "lavender", "green"][index % 4]}">${row.name.slice(0, 1)}</span><span><b>${row.name}</b><small>${row.number}</small></span></div><span class="direction-cell ${row.kind === "呼出" ? "outbound" : "inbound"}">${row.icon === "out" ? "↗" : "↙"} ${row.kind}</span><span>${row.status === "未接来电" ? `<span class="status-text danger">● ${row.status}</span>` : `<span class="status-text">● ${row.status}</span>`}</span><span class="time-label">${row.time}</span><span class="duration-label">${row.duration}</span><button class="icon-button" data-action="call-detail" aria-label="通话详情">${icon("more", 17)}</button></div>`).join("") || `<div class="empty-state">没有匹配的通话记录</div>`}</div>
      <div class="table-footer">显示 ${filtered.length} 条记录 <span>1–${filtered.length} 条，共 28 条</span></div>
    </section>`;
}

function messagesPage() {
  const selected = state.messages[state.selectedConversation] || state.messages[0];
  return `<div class="page-head"><div><div class="eyebrow">短信管理</div><h1>短信</h1><p>通过 EC20 蜂窝网络收发的短信会同步到 Linphone。</p></div><button class="button button-primary" data-action="new-message">${icon("plus", 16)} 新建短信</button></div>
    <section class="panel inbox-panel"><div class="inbox-list"><div class="inbox-title"><strong>收件箱</strong><button class="icon-button" aria-label="筛选">${icon("more", 17)}</button></div><label class="search-box inbox-search">${icon("search", 15)}<input placeholder="搜索联系人或消息" /></label>
      <div class="conversation-list">${state.messages.map((item, index) => `<button class="conversation-item ${index === state.selectedConversation ? "active" : ""}" data-conversation="${index}"><span class="contact-avatar ${item.color}">${item.initials}</span><span class="conversation-main"><span><b>${esc(item.name)}</b><time>${esc(item.time)}</time></span><small>${esc(item.preview)}</small></span>${item.unread ? `<i class="unread-badge">${item.unread}</i>` : ""}</button>`).join("")}</div>
    </div><div class="chat-panel"><div class="chat-head"><span class="contact-avatar ${selected.color}">${selected.initials}</span><div><b>${esc(selected.name)}</b><small>${esc(selected.number)}</small></div><span class="sms-route">${icon("sim", 14)} EC20 短信</span><button class="icon-button" data-action="conversation-info" aria-label="会话信息">${icon("more", 18)}</button></div>
      <div class="chat-messages"><div class="chat-date">今天</div>${selected.items.map((item) => `<div class="chat-message ${item.direction === "out" ? "outgoing" : "incoming"}"><p>${esc(item.text)}</p><small>${esc(item.time)} ${item.direction === "out" ? `<span class="delivered">✓ 已发送</span>` : ""}</small></div>`).join("")}</div>
      <form id="chat-form" class="chat-composer"><div class="composer-route">${icon("sim", 14)} 通过 EC20 发送 · 单条短信</div><div class="composer-row"><textarea name="message" placeholder="输入短信内容…" rows="1" required></textarea><button class="send-button" type="submit" aria-label="发送短信">${icon("send", 17)}</button></div><div class="composer-hint"><span>消息将作为运营商短信发送</span><span><b class="char-count">0</b> / 70 字</span></div></form>
    </div></section>`;
}

function devicePage() {
  return `<div class="page-head"><div><div class="eyebrow">设备管理</div><h1>设备与线路</h1><p>查看 EC20 模块、SIM 卡和 SIP 线路状态。</p></div><button class="button button-secondary" data-action="refresh">${icon("signal", 16)} 重新检测</button></div>
    <section class="device-page-grid"><article class="panel device-summary"><div class="panel-heading"><div><div class="eyebrow">蜂窝网关</div><h2>EC20CEFAG</h2></div>${statusPill("在线")}</div><p class="muted-copy">Quectel EC20 CE · 固件 EC20CEFAGR08A03</p><div class="large-device-illustration">${icon("cpu", 52)}<span class="device-glow"></span></div><div class="device-summary-footer"><span>运行时间 <b>6 天 14 小时</b></span><span>USB ID <b>2c7c:0125</b></span></div></article>
      <article class="panel detail-panel"><div class="panel-heading"><div><div class="eyebrow">连接详情</div><h2>设备信息</h2></div><button class="icon-button">${icon("more", 17)}</button></div><div class="detail-list"><div><span>设备状态</span><b>${statusPill("已连接")}</b></div><div><span>串口设备</span><b class="code-value">/dev/ttyUSB2</b></div><div><span>USB 音频</span><b class="code-value">hw:1,0 · 已就绪</b></div><div><span>SIM 卡状态</span><b><span class="tiny-dot"></span> 已识别，PIN 已解锁</b></div><div><span>运营商</span><b>中国移动</b></div><div><span>网络制式</span><b>LTE · Band 3</b></div><div><span>信号强度</span><b>−72 dBm <span class="signal-bars"><i></i><i></i><i></i><i></i></span></b></div><div><span>本机号码</span><b class="muted-value">SIM 卡未提供号码</b></div></div></article>
      <article class="panel sip-line-panel"><div class="panel-heading"><div><div class="eyebrow">SIP 服务</div><h2>Linphone 线路</h2></div>${statusPill("已注册")}</div><div class="sip-profile"><div class="sip-avatar">${icon("phone", 22)}</div><div><b>${esc(state.sipUser)} @ ${esc(state.sipHost)}</b><small>UDP · 局域网账户</small></div></div><div class="line-stats"><div><span>最近注册</span><b>刚刚</b></div><div><span>当前通话</span><b>空闲</b></div><div><span>通话容量</span><b>1 路</b></div></div><button class="link-button" data-view="settings">管理 SIP 账号 ${icon("chevron", 14)}</button></article></section>`;
}

function settingsPage() {
  return `<div class="page-head"><div><div class="eyebrow">偏好与配置</div><h1>系统设置</h1><p>管理网关访问、Linphone 账号和演示体验。</p></div><button class="button button-primary" data-action="save-settings">保存更改</button></div>
    <div class="settings-layout"><aside class="settings-tabs"><button class="selected">${icon("phone", 16)} SIP 账号</button><button>${icon("shield", 16)} 安全与访问</button><button>${icon("bars", 16)} 系统诊断</button></aside>
      <section class="panel settings-panel"><div class="settings-section"><div><h2>Linphone SIP 账号</h2><p>用于手机软电话连接此网关。</p></div><span class="pill success"><i></i> 已启用</span></div><div class="settings-fields"><label class="field"><span>用户名</span><input name="settingsSipUser" value="${esc(state.sipUser)}" /></label><label class="field"><span>服务器地址</span><input name="settingsSipHost" value="${esc(state.sipHost)}" /></label><label class="field"><span>传输协议</span><select><option>UDP（局域网推荐）</option><option>TCP</option></select></label></div><div class="settings-divider"></div><div class="settings-section"><div><h2>局域网访问</h2><p>网页管理和 SIP 服务当前仅允许家庭网络访问。</p></div><span class="status-text"><span class="tiny-dot"></span> 已开启</span></div><div class="settings-callout">${icon("shield", 18)}<span><b>本地网络模式</b><small>当前版本未开放外网访问。手机需连接家庭 Wi-Fi 才能使用 Linphone。</small></span></div><div class="settings-divider"></div><div class="settings-section"><div><h2>演示与初始化</h2><p>重新查看首次部署配置流程。</p></div><button class="button button-secondary" data-action="restart-wizard">重新打开向导</button></div></section></div>`;
}

function newMessageModal() {
  return `<div class="modal-backdrop" data-action="close-modal"><section class="modal" role="dialog" aria-modal="true" aria-labelledby="new-sms-title"><div class="modal-heading"><div><div class="eyebrow">新建会话</div><h2 id="new-sms-title">新建短信</h2></div><button class="icon-button" data-action="close-modal" aria-label="关闭">${icon("close", 18)}</button></div><form id="new-sms-form"><label class="field"><span>收件人号码</span><input name="number" placeholder="例如 138 0013 8000" required /></label><label class="field"><span>短信内容</span><textarea name="message" rows="3" placeholder="输入短信内容…" required></textarea></label><div class="modal-note">${icon("sim", 15)} 将通过 EC20 蜂窝网络发送</div><div class="modal-actions"><button class="button button-secondary" type="button" data-action="close-modal">取消</button><button class="button button-primary" type="submit">${icon("send", 15)} 模拟发送</button></div></form></section></div>`;
}

function pageContent() {
  if (state.view === "calls") return callsPage();
  if (state.view === "messages") return messagesPage();
  if (state.view === "device") return devicePage();
  if (state.view === "settings") return settingsPage();
  return overviewPage();
}

function render() {
  if (!state.setupDone) {
    root.innerHTML = wizardMarkup();
    return;
  }
  const titles = { overview: "设备总览", calls: "通话记录", messages: "短信", device: "设备与线路", settings: "系统设置" };
  root.innerHTML = `<div class="app-shell">${sidebar()}<div class="app-main">${topbar(titles[state.view] || "设备总览")}<main class="page-content">${pageContent()}</main><footer class="app-footer"><span>cellar gateway <b>·</b> 0.1.0-demo</span><span>所有设备与通信数据均为模拟数据</span></footer></div>${modalOpen ? newMessageModal() : ""}${state.toast ? `<div class="toast">${icon("check", 17)} ${esc(state.toast)}</div>` : ""}</div>`;
}

function handleClick(event) {
  if (modalOpen && event.target.classList.contains("modal-backdrop")) {
    modalOpen = false;
    render();
    return;
  }
  const button = event.target.closest("button, a, [data-view]");
  if (!button) return;
  const view = button.dataset.view;
  if (view) {
    state.view = view;
    if (button.dataset.conversation !== undefined) state.selectedConversation = Number(button.dataset.conversation);
    render();
    return;
  }
  if (button.dataset.conversation !== undefined) {
    state.selectedConversation = Number(button.dataset.conversation);
    render();
    return;
  }
  const filter = button.dataset.filter;
  if (filter) {
    callFilter = filter;
    render();
    return;
  }
  const action = button.dataset.action;
  if (!action) return;
  if (action === "preview") {
    state = finishWizard(state, true);
    render();
  } else if (action === "back") {
    state.wizardStep = Math.max(0, state.wizardStep - 1);
    render();
  } else if (action === "restart-wizard") {
    state.setupDone = false;
    state.previewMode = false;
    state.wizardStep = 0;
    render();
  } else if (action === "dismiss-preview") {
    state.previewMode = false;
    render();
  } else if (action === "refresh" || action === "detect") {
    toast(action === "detect" ? "设备检测完成：EC20CEFAG 状态正常" : "状态已刷新：所有服务运行正常");
  } else if (action === "new-message") {
    modalOpen = true;
    render();
    root.querySelector('#new-sms-form input[name="number"]')?.focus();
  } else if (action === "close-modal") {
    modalOpen = false;
    render();
  } else if (action === "save-settings") {
    const user = root.querySelector('[name="settingsSipUser"]')?.value.trim();
    const host = root.querySelector('[name="settingsSipHost"]')?.value.trim();
    if (user) state.sipUser = user;
    if (host) state.sipHost = host;
    toast("设置已保存（演示）");
  } else if (action === "export") {
    toast("导出功能将在正式版本提供");
  } else if (action === "toggle-password") {
    const input = button.parentElement.querySelector("input");
    input.type = input.type === "password" ? "text" : "password";
    button.textContent = input.type === "password" ? "显示" : "隐藏";
  } else if (action === "help" || action === "call-detail" || action === "conversation-info") {
    toast("这是界面演示，操作不会连接真实设备");
  }
}

function handleSubmit(event) {
  const form = event.target;
  if (form.id === "wizard-form") {
    event.preventDefault();
    const formData = new FormData(form);
    if (formData.has("adminName")) state.adminName = formData.get("adminName").trim() || "admin";
    if (formData.has("sipUser")) state.sipUser = formData.get("sipUser").trim() || "1001";
    if (formData.has("sipPassword")) state.sipPassword = formData.get("sipPassword");
    if (formData.has("sipHost")) state.sipHost = formData.get("sipHost").trim() || "192.168.31.18";
    if (state.wizardStep === wizardSteps.length - 1) {
      state = finishWizard(state, false);
      render();
      return;
    }
    state = advanceWizard(state);
    render();
  }
  if (form.id === "chat-form") {
    event.preventDefault();
    const message = new FormData(form).get("message");
    state = sendMockMessage(state, state.selectedConversation, message);
    render();
    toast("短信已发送（模拟）");
  }
  if (form.id === "new-sms-form") {
    event.preventDefault();
    const formData = new FormData(form);
    const number = formData.get("number").trim();
    const message = formData.get("message").trim();
    let index = state.messages.findIndex((conversation) => conversation.number.replaceAll(" ", "") === number.replaceAll(" ", ""));
    if (index < 0) {
      const digits = number.replace(/\D/g, "");
      const displayNumber = digits.length === 11 ? digits.replace(/(\d{3})(\d{4})(\d{4})/, "$1 $2 $3") : number;
      state.messages.unshift({ number: displayNumber, name: displayNumber, initials: displayNumber.slice(0, 1), color: "lavender", unread: 0, preview: "", time: "刚刚", items: [] });
      index = 0;
    }
    state.selectedConversation = index;
    state.view = "messages";
    state = sendMockMessage(state, index, message);
    modalOpen = false;
    render();
    toast("短信已发送（模拟）");
  }
}

function handleInput(event) {
  if (event.target.id === "call-search") {
    state.callQuery = event.target.value;
    const query = state.callQuery.toLowerCase();
    root.querySelectorAll(".records-table .table-row").forEach((row) => {
      row.hidden = !row.textContent.toLowerCase().includes(query);
    });
  }
  if (event.target.matches('.chat-composer textarea')) {
    const counter = root.querySelector(".char-count");
    if (counter) counter.textContent = event.target.value.length;
  }
}

root.addEventListener("click", handleClick);
root.addEventListener("submit", handleSubmit);
root.addEventListener("input", handleInput);
render();
