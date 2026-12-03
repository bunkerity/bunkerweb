const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

// The access rule of the Logs page mode, run outside ACE. ace.define only records the factories, then
// the highlight-rules factory is evaluated with the two ACE modules it needs replaced by stubs.
const source = fs.readFileSync(
  path.join(
    __dirname,
    "../../src/ui/app/static/js/pages/ace-mode-bunkerweb_log.js",
  ),
  "utf8",
);
const factories = {};
const context = vm.createContext({
  console,
  ace: {
    define: (name, _deps, factory) => {
      factories[name] = factory;
    },
    require: () => {},
  },
});
vm.runInContext(source, context);

function loadRules() {
  const stubs = {
    "../lib/oop": {
      inherits: (child, parent) => {
        child.prototype = Object.create(parent.prototype);
        child.prototype.constructor = child;
      },
    },
    "./text_highlight_rules": {
      TextHighlightRules: Object.assign(function TextHighlightRules() {}, {
        prototype: { normalizeRules() {} },
      }),
    },
  };
  const exports = {};
  factories["ace/mode/bunkerweb_log_highlight_rules"](
    (name) => stubs[name],
    exports,
    {},
  );
  return new exports.BunkerWebLogHighlightRules().$rules.start;
}

const RULES = loadRules();

// What ACE does with one line: the first rule whose regex matches at the start wins, and the line is
// consumed whole when that match is the line.
function tokenize(line) {
  for (const rule of RULES) {
    const match = new RegExp(rule.regex, "u").exec(line);
    if (!match || match.index !== 0) continue;
    const tokens = Array.isArray(rule.token) ? rule.token : [rule.token];
    return {
      consumed: match[0] === line,
      groups: match.slice(1),
      tokens,
      rule,
    };
  }
  return null;
}

const HOST = "www.example.com";
const CLIENT = "172.29.91.1";
const AGENT = "Mozilla/5.0 (X11; Linux x86_64) Test Agent/1.0 (+spaces here)";

function line({ user, status = 200, bytes = "612", agent = AGENT, id } = {}) {
  const reqid = id || "4cd365b51df7144ba21d9543cb0bd495";
  return `${HOST} ${CLIENT} - ${reqid} ${user} [02/Dec/2026:10:12:13 +0000] "GET /index.html HTTP/1.1" ${status} ${bytes} "-" "${agent}"`;
}

// The shapes the default line takes now: a name that fits the class, or a dash.
const USERS = [
  "alice",
  "a@b.c",
  "a+b",
  "a%20b",
  "a_b-c.d",
  "x".repeat(256),
  "-",
];

test("every user slot the default format can print is consumed by the access rule", () => {
  for (const user of USERS) {
    for (const status of [200, 301, 401, 403, 404, 503]) {
      const result = tokenize(line({ user, status }));
      assert.ok(result, `no rule for ${user} ${status}`);
      assert.ok(
        result.rule.token.includes("log.user"),
        `the access rule did not take the line for ${user} ${status}`,
      );
      assert.equal(result.consumed, true, `${user} ${status} not consumed`);
    }
  }
});

test("the user value comes out under log.user", () => {
  for (const user of USERS) {
    const result = tokenize(line({ user }));
    assert.equal(result.groups.length, result.tokens.length);
    const index = result.tokens.indexOf("log.user");
    assert.ok(index >= 0);
    assert.equal(result.groups[index], user);
    // The neighbours stay what they were: request id before, timestamp after.
    assert.equal(result.tokens[index - 2], "log.reqid");
    assert.equal(result.tokens[index + 2], "log.timestamp");
  }
});

test("a user agent with spaces is still one quoted field", () => {
  const result = tokenize(line({ user: "alice" }));
  const quoted = result.groups.filter(
    (_, i) => result.tokens[i] === "log.quoted",
  );
  assert.equal(quoted[quoted.length - 1], `"${AGENT}"`);
});

test("an empty body size is a dash and still tokenizes", () => {
  const result = tokenize(line({ user: "alice", bytes: "-" }));
  assert.equal(result.consumed, true);
  assert.equal(result.groups[result.tokens.indexOf("log.user")], "alice");
});

test("a line that opens an entry is a start of entry for the folding mode", () => {
  for (const user of USERS) {
    assert.equal(context.bwlogIsLogStart(line({ user })), true);
  }
});

// The contrast: the raw name the old default printed. A name with a space adds a field, the access
// rule no longer fits, and the line falls to the plain-text rule. The new default never prints it.
test("a raw name with a space is not an access line (what the guard now prevents)", () => {
  for (const user of ["a b", "mallory smith"]) {
    const result = tokenize(line({ user }));
    assert.ok(result);
    assert.equal(result.rule.token.includes("log.user"), false);
  }
});
