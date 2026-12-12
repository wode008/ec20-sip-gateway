export const wizardSteps = ["管理员账号", "设备检测", "SIP 账号", "确认配置"];

export function createInitialState() {
  return {
    setupDone: false,
    previewMode: false,
    wizardStep: 0,
    view: "overview",
    selectedConversation: 0,
    messages: [
      {
        number: "138 0013 8000",
        name: "妈妈",
        initials: "妈",
        color: "peach",
        unread: 1,
        preview: "晚上到家记得告诉我。",
        time: "10:42",
        items: [
          { direction: "in", text: "周末回家吃饭吗？我做你爱吃的红烧鱼。", time: "昨天 18:26" },
          { direction: "out", text: "好呀，我周六下午到。", time: "昨天 18:31" },
          { direction: "in", text: "晚上到家记得告诉我。", time: "今天 10:42" },
        ],
      },
      {
        number: "186 1234 5678",
        name: "陈工",
        initials: "陈",
        color: "blue",
        unread: 0,
        preview: "收到，明天见。",
        time: "昨天",
        items: [
          { direction: "out", text: "设备资料我发你邮箱了。", time: "昨天 14:10" },
          { direction: "in", text: "收到，明天见。", time: "昨天 14:33" },
        ],
      },
      {
        number: "10086",
        name: "中国移动",
        initials: "移",
        color: "green",
        unread: 0,
        preview: "您的套餐余量提醒…",
        time: "周一",
        items: [{ direction: "in", text: "您的套餐余量提醒：本月剩余流量 18.6GB。", time: "周一 09:00" }],
      },
      {
        number: "139 8765 4321",
        name: "李医生",
        initials: "李",
        color: "lavender",
        unread: 0,
        preview: "好的，检查报告已收到。",
        time: "周日",
        items: [{ direction: "out", text: "我把检查报告发过去了。", time: "周日 11:22" }, { direction: "in", text: "好的，检查报告已收到。", time: "周日 11:40" }],
      },
    ],
    adminName: "admin",
    sipUser: "1001",
    sipPassword: "ec20-demo-2026",
    sipHost: "192.168.31.18",
    callQuery: "",
    toast: "",
  };
}

export function advanceWizard(state) {
  if (state.wizardStep < wizardSteps.length - 1) {
    return { ...state, wizardStep: state.wizardStep + 1 };
  }
  return { ...state, setupDone: true, previewMode: false, view: "overview" };
}

export function finishWizard(state, preview = false) {
  return { ...state, setupDone: true, previewMode: preview, view: "overview" };
}

export function sendMockMessage(state, conversationIndex, text, time = "刚刚") {
  const cleanText = String(text ?? "").trim();
  if (!cleanText) return state;
  const messages = state.messages.map((conversation, index) => {
    if (index !== conversationIndex) return conversation;
    return {
      ...conversation,
      preview: cleanText,
      time,
      items: [...conversation.items, { direction: "out", text: cleanText, time }],
    };
  });
  return { ...state, messages };
}
