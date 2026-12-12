import test from "node:test";
import assert from "node:assert/strict";
import { advanceWizard, createInitialState, finishWizard, sendMockMessage, wizardSteps } from "./state.js";

test("初始化向导逐步前进并在最后一步完成", () => {
  let state = createInitialState();
  assert.equal(state.setupDone, false);
  for (let index = 1; index < wizardSteps.length; index += 1) state = advanceWizard(state);
  assert.equal(state.wizardStep, wizardSteps.length - 1);
  state = advanceWizard(state);
  assert.equal(state.setupDone, true);
  assert.equal(state.view, "overview");
});

test("预览入口可以直接打开控制台并标记演示模式", () => {
  const state = finishWizard(createInitialState(), true);
  assert.equal(state.setupDone, true);
  assert.equal(state.previewMode, true);
  assert.equal(state.view, "overview");
});

test("发送模拟短信会更新会话预览和消息列表", () => {
  const initial = createInitialState();
  const state = sendMockMessage(initial, 0, "  我晚点到。  ", "刚刚");
  assert.equal(state.messages[0].preview, "我晚点到。");
  assert.equal(state.messages[0].items.at(-1).text, "我晚点到。");
  assert.equal(state.messages[0].items.at(-1).direction, "out");
  assert.equal(initial.messages[0].items.length, 3, "模拟状态更新不应修改初始数据");
});
