const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const script = readFileSync(join(__dirname, "..", "flex-preview", "flex-preview.js"), "utf8");
const dataScript = readFileSync(join(__dirname, "..", "flex-preview", "flex-preview-data.js"), "utf8");
const contents = {
  type: "bubble",
  body: {
    type: "box",
    layout: "vertical",
    contents: [{ type: "text", text: '校園 "JSON"\n第二行', size: "sm" }],
  },
};

class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.events = {};
    this.attributes = {};
    this.dataset = {};
    this.style = { setProperty() {} };
  }
  append(...children) { this.children.push(...children); }
  setAttribute(key, value) { this.attributes[key] = value; }
  addEventListener(name, handler) { this.events[name] = handler; }
  showModal() { this.open = true; }
  close() { this.open = false; }
  scrollIntoView() {}
  focus() { this.focused = true; }
  select() { this.selected = true; }
}

function setup(clipboard, previewContents = contents, userText = "") {
  const gallery = new Element("div");
  const fields = { gallery, "sample-picker": new Element("select"), "action-detail": new Element("p") };
  fields.inspector = new Element("dialog");
  fields["next-sample"] = new Element("button");
  fields["locale-picker"] = new Element("select");
  fields["locale-picker"].value = "zh";
  fields["intro-only"] = new Element("input");
  fields["sample-count"] = new Element("span");
  fields["sample-picker"].value = "all";
  const warnings = [];
  vm.runInNewContext(script, {
    document: {
      getElementById: (id) => fields[id],
      createElement: (tag) => new Element(tag),
    },
    window: {
      FLEX_PREVIEW: [{
        id: "sample", lang: "zh", title: "Sample", description: "Example", userText,
        messages: [{ type: "text", text: "本汪幫你找到了！" }, { type: "flex", altText: "Sample", contents: previewContents }],
      }],
      addEventListener() {},
    },
    navigator: { clipboard },
    URL: { createObjectURL: () => "blob:preview", revokeObjectURL() {} },
    URLSearchParams, Blob,
    console: { warn: (...args) => warnings.push(args) },
  });
  const [tools, fallback] = gallery.children[0].children[3].children;
  const [copy, feedback] = tools.children;
  return { copy, feedback, fallback, warnings, fields };
}

test("generated data expands repeated subtrees without sharing mutable objects", () => {
  const context = { window: {} };
  vm.runInNewContext(dataScript, context);
  const samples = context.window.FLEX_PREVIEW;
  assert.ok(samples.length > 2);
  const first = samples.find((s) => s.id === "ai").messages[0].contents;
  const second = samples.find((s) => s.id === "ai-en").messages[0].contents;
  assert.deepEqual(JSON.parse(JSON.stringify(first.styles)), JSON.parse(JSON.stringify(second.styles)));
  assert.notEqual(first.styles, second.styles);
  assert.notEqual(first.styles.body, second.styles.body);
});

test("copy writes the exact Flex container, not the message array", async () => {
  let copied;
  const state = setup({ writeText: async (json) => { copied = json; } });
  await state.copy.events.click();
  assert.deepEqual(JSON.parse(copied), contents);
  assert.equal(state.feedback.textContent, "已複製，可貼進 Flex Simulator。");
  assert.equal(state.fallback.hidden, true);
  assert.equal(state.copy.disabled, false);
  assert.equal(state.warnings.length, 0);
});

test("denied clipboard access exposes selectable JSON and permits retry", async () => {
  let deny = true;
  const state = setup({
    writeText: async () => { if (deny) throw new Error("Permission denied"); },
  });
  await state.copy.events.click();
  assert.deepEqual(JSON.parse(state.fallback.value), contents);
  assert.equal(state.fallback.hidden, false);
  assert.equal(state.fallback.focused, true);
  assert.equal(state.fallback.selected, true);
  assert.match(state.feedback.textContent, /手動複製/);
  assert.equal(state.copy.disabled, false);
  assert.equal(state.copy.textContent, "複製 JSON");
  assert.equal(state.warnings.length, 1);
  deny = false;
  await state.copy.events.click();
  assert.equal(state.fallback.hidden, true);
  assert.match(state.feedback.textContent, /已複製/);
});

test("missing Clipboard API provides the same explicit manual fallback", async () => {
  const state = setup(undefined);
  await state.copy.events.click();
  assert.equal(state.fallback.hidden, false);
  assert.deepEqual(JSON.parse(state.fallback.value), contents);
  assert.match(state.feedback.textContent, /無法自動複製/);
});

test("the intro is a separate bubble before Flex and responds to preview filters", () => {
  const { fields } = setup();
  const section = fields.gallery.children[0];
  const [intro, card] = section.children[2].children;
  assert.equal(intro.children[0].textContent, "本汪幫你找到了！");
  assert.equal(card.children[0].children[0].className, "flex-bubble");
  fields["intro-only"].checked = true;
  fields["intro-only"].events.change();
  assert.equal(fields.gallery.dataset.mode, "intro");
  assert.equal(section.hidden, false);
  fields["locale-picker"].value = "en";
  fields["locale-picker"].events.change();
  assert.equal(section.hidden, true);
});

test("onboarding buttons preview the next sample in the chosen language", () => {
  for (const [data, expected] of [
    ["v=1&a=onboarding.start&lang=en", "quest"],
    ["v=1&a=onboarding.task&n=library&done=bus&lang=en", "quest-library"],
  ]) {
    const { fields } = setup(undefined, {
      type: "bubble",
      body: {
        type: "box", layout: "vertical",
        contents: [{ type: "button", action: { type: "postback", label: "Next", data } }],
      },
    });
    const card = fields.gallery.children[0].children[2].children[1].children[0].children[0];
    card.children[0].children[0].events.click();
    assert.equal(fields.inspector.open, true);
    assert.ok(fields["action-detail"].textContent.includes(data));
    assert.equal(fields["next-sample"].hidden, false);
    fields["next-sample"].onclick();
    assert.equal(fields.inspector.open, false);
    assert.equal(fields["locale-picker"].value, "en");
    assert.equal(fields["sample-picker"].value, expected);
  }
});

test("menu rows keep their visible labels and show the user's question before the reply", () => {
  const action = {
    type: "postback", label: "查看工讀資訊", data: "v=1&a=info.jobs&lang=zh",
    displayText: "最近校內哪裡在徵人呀？",
  };
  const { fields } = setup(undefined, {
    type: "bubble",
    body: {
      type: "box", layout: "vertical",
      contents: [{
        type: "box", layout: "vertical", action,
        contents: [{ type: "text", text: action.label, wrap: true, size: "sm" }],
      }],
    },
  }, "校園最近有什麼新鮮事？");
  const [question, intro, card] = fields.gallery.children[0].children[2].children;
  assert.equal(question.textContent, "校園最近有什麼新鮮事？");
  assert.equal(intro.children[0].textContent, "本汪幫你找到了！");
  const row = card.children[0].children[0].children[0].children[0];
  assert.equal(row.tag, "button");
  assert.equal(row.children[0].textContent, action.label);
  row.events.click();
  assert.ok(fields["action-detail"].textContent.includes(action.displayText));
  fields["next-sample"].onclick();
  assert.equal(fields["sample-picker"].value, "jobs");
});
