const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");
const { runInNewContext } = require("node:vm");

const source = readFileSync(join(__dirname, "..", "frontend", "js", "messages.js"), "utf8")
  .replace(/^import .*;$/gm, "")
  .replaceAll("export ", "");

test("finishing a tool localizes a result preview without shadowing the translator", () => {
  const label = { textContent: "" };
  const pre = { textContent: "Args: {}" };
  const appended = [];
  const tool = {
    classList: { add() {}, remove() {} },
    querySelector(selector) {
      if (selector === ".label") return label;
      if (selector === "pre") return pre;
      if (selector === "summary") return { append: (...items) => appended.push(...items) };
      throw new Error(`Unexpected selector: ${selector}`);
    },
  };
  const node = { querySelector: () => tool };
  const { finishTool } = runInNewContext(`${source}
    ({ finishTool })`, {
    CSS: { escape: (value) => value },
    document: { createElement: () => ({ className: "", textContent: "" }) },
    el: {},
    language: () => "en",
    state: {},
    t: (key) => ({ tool_ok: "Done", tool_result: "Result" })[key] || key,
  });

  finishTool(node, "call-1", { ok: true, duration_ms: 125, result_preview: '{"answer":1}' });

  assert.equal(label.textContent, "Done");
  assert.equal(pre.textContent, 'Args: {}\nResult: {"answer":1}');
  assert.equal(appended[0].textContent, "0.1s");
});
