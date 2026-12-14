const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");

const frontend = join(__dirname, "..", "frontend");
const html = readFileSync(join(frontend, "index.html"), "utf8");
const css = readFileSync(join(frontend, "style.css"), "utf8");

test("skip link is inside the app made inert during consent", () => {
  const appStart = html.indexOf('<div id="app" class="app">');
  const appEnd = html.indexOf('<div id="overlay" class="overlay">');
  const skip = html.indexOf('<a class="skip-link" href="#input">');
  const input = html.indexOf('<textarea id="input"');
  assert.ok(appStart >= 0 && appEnd > appStart);
  assert.ok(skip > appStart && skip < appEnd);
  assert.ok(input > skip && input < appEnd);
});

test("busy ring has rotation keyframes and reduced-motion disables animations", () => {
  assert.match(css, /\.composer\.busy \.send-btn::after\s*\{[^}]*animation:\s*spin\s+\.8s linear infinite;/);
  assert.match(css, /@keyframes spin\s*\{\s*to\s*\{\s*transform:\s*rotate\(360deg\);\s*\}\s*\}/);
  assert.match(css, /@media \(prefers-reduced-motion: reduce\)\s*\{\s*\*, \*::before, \*::after\s*\{[^}]*animation:\s*none !important;/);
});

test("privacy pages display version with v prefix and share theme controls", () => {
  const privacyCss = readFileSync(join(frontend, "privacy.css"), "utf8");
  assert.doesNotMatch(privacyCss, /#[0-9a-f]{3,8}\b/i, "privacy.css must reuse style.css color tokens");
  assert.ok(!privacyCss.includes(".policy-draft"));
  for (const [file, other] of [["privacy.html", "./privacy-en.html"], ["privacy-en.html", "./privacy.html"]]) {
    const page = readFileSync(join(frontend, file), "utf8");
    assert.match(page, /v<span data-policy-version>1<\/span>/);
    assert.ok(!page.includes("policy-draft"));
    assert.ok(page.includes(`href="${other}"`));
    assert.ok(page.includes('id="themeStatus"'));
    for (const pref of ["system", "light", "dark"]) {
      assert.ok(page.includes(`data-theme-preference="${pref}"`));
    }
    assert.ok(page.includes('<a class="skip-link" href="#policyContent">'));
  }
});
