"""Run the landing page's renderer and classifiers with an instrumented DOM.

Layout work counts rows exposed to geometry reads after DOM writes, not browser
milliseconds. Node wall time is recorded separately; no browser timing is claimed.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[3] / "src/ui/app/static/js/pages"

HARNESS = r"""
const assert = require('node:assert/strict');
const {performance} = require('node:perf_hooks');
let dirty = false, layoutRows = 0, reads = 0, peak = 0, built = 0;
let clock = 0, timerId = 0;
const timers = new Map(), listeners = new Map(), connections = [];
class Element {
  constructor(fragment = false) {
    this.fragment = fragment; this.children = []; this.dataset = {};
    this.handlers = {}; this.style = {}; this.value = ''; this.hidden = false;
    this._text = ''; this.scrollTop = 0; this.clientHeight = 200;
    this.classList = {toggle() {}};
  }
  set textContent(text) { this._text = String(text); this.children = []; }
  get textContent() { return this._text + this.children.map(c => c.textContent).join(''); }
  get childElementCount() { return this.children.length; }
  get firstElementChild() { return this.children[0]; }
  get scrollHeight() {
    reads++;
    if (dirty) { layoutRows += this.children.length; dirty = false; }
    return this.children.length * 20;
  }
  appendChild(child) {
    if (child.fragment) this.children.push(...child.children);
    else this.children.push(child);
    if (this === stream) { dirty = true; peak = Math.max(peak, this.children.length); }
    return child;
  }
  append(child) { return this.appendChild(child); }
  replaceChildren(...items) { this.children = []; items.forEach(c => this.appendChild(c)); dirty = true; }
  removeChild(child) { this.children.splice(this.children.indexOf(child), 1); dirty = true; }
  addEventListener(name, fn) { this.handlers[name] = fn; }
  setAttribute() {}
  querySelector() { return null; }
}
const stream = new Element();
stream.dataset.sources = Array.from({length: 8}, (_, i) => `source${i}.log`).join(',');
const elements = Object.fromEntries(['log-pause', 'log-level-filter', 'log-grep',
  'log-expand', 'log-source-count', 'log-trimmed-notice'].map(id => [id, new Element()]));
elements['log-level-filter'].value = 'all';
const document = {
  readyState: 'loading',
  getElementById: id => id === 'log-stream' ? stream : elements[id],
  createElement: () => { built++; return new Element(); },
  createTextNode: text => { const el = new Element(); el.textContent = text; return el; },
  createDocumentFragment: () => new Element(true),
};
const window = {
  location: {pathname: '/prefix/logs'},
  addEventListener: (name, fn) => listeners.set(name, fn),
};
function setTimeout(fn, delay) { const id = ++timerId; timers.set(id, {fn, at: clock + delay}); return id; }
function clearTimeout(id) { timers.delete(id); }
function advance(ms = 100) {
  const until = clock + ms;
  for (let n = 0; n < 1000; n++) {
    const next = [...timers.entries()].filter(([, t]) => t.at <= until).sort((a, b) => a[1].at - b[1].at)[0];
    if (!next) { clock = until; return; }
    timers.delete(next[0]); clock = next[1].at; next[1].fn();
  }
  throw Error('timer did not yield');
}
class EventSource {
  static CLOSED = 2;
  constructor(url) { this.url = url; connections.push(this); }
  close() { this.closed = true; }
}
function boot() {
  document.readyState = 'complete';
  if (listeners.has('load')) listeners.get('load')();
  const es = connections.at(-1);
  assert.ok(es, 'load starts stream'); es.onopen(); return es;
}
function send(es, type, content, source = 'source0.log') {
  es.onmessage({data: JSON.stringify({type, content, source})});
}
function seed(es) {
  for (let i = 0; i < 8; i++) send(es, 'refresh', '', `source${i}.log`);
  advance();
}
"""


def _run(body):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is needed to exercise the log renderer")
    classifier = (JS / "logs-classify.js").read_text().replace("export ", "")
    page = (JS / "logs-live.js").read_text().split('from "./logs-classify.js";', 1)[1]
    result = subprocess.run([node, "-e", HARNESS + classifier + page + body], capture_output=True, text=True, timeout=30)
    print(result.stdout)
    assert result.returncode == 0, result.stdout + result.stderr


def test_logs_live_waits_for_load_and_closes_on_pagehide():
    _run(r"""
assert.equal(connections.length, 0, 'stream must start after load');
elements['log-pause'].handlers.click();
elements['log-pause'].handlers.click();
assert.equal(connections.length, 0, 'resume before load must still wait');
const es = boot();
assert.ok(es.url.startsWith('/prefix/logs/stream/multi?'));
listeners.get('pagehide')();
assert.equal(es.closed, true);
""")


def test_logs_live_burst_has_bounded_dom_and_layout_work():
    _run(r"""
const es = boot(); seed(es);
const started = performance.now();
const checkpoints = [];
for (let i = 0; i < 500; i++) {
  const content = Array.from({length: 100}, (_, j) =>
    `[2026-11-17 12:00:00 +0000] [DEBUG] line ${i * 100 + j}`).join('\n') + '\n';
  send(es, 'append', content);
  // Ten network frames per rendering tick.
  if (i % 10 === 9) advance();
  if ([99, 249, 499].includes(i)) checkpoints.push({lines: (i + 1) * 100, layoutRows, reads, peak, built});
}
advance();
console.log(JSON.stringify({checkpoints, elapsedMs: performance.now() - started}));
assert.ok(peak <= 1000, `DOM exceeded 1000 rows: ${peak}`);
assert.equal(stream.childElementCount, 1000);
assert.ok(stream.textContent.endsWith('line 49999'));
assert.ok(reads <= 110, `per-line geometry reads: ${reads}`);
assert.ok(layoutRows <= 100000, `layout work not batched: ${layoutRows}`);
assert.ok(built <= 160000, `burst rebuilt too many nodes: ${built}`);
assert.ok(performance.now() - started < 5000, '50k lines must drain within 5s under Node');
assert.equal(elements['log-trimmed-notice'].hidden, false);
assert.ok(elements['log-trimmed-notice'].textContent.includes('49,000'));
""")


def test_logs_live_backfill_controls_and_filtered_eviction():
    _run(r"""
const es = boot();
for (let i = 0; i < 8; i++) {
  send(es, 'refresh', Array.from({length: 6250}, (_, j) =>
    `[2026-11-17 12:00:0${i} +0000] [ERROR] source${i} ${j}`).join('\n') + '\n', `source${i}.log`);
}
advance();
assert.equal(stream.childElementCount, 1000);
assert.ok(stream.textContent.includes('source7 6249'), 'latest history retained');
elements['log-level-filter'].value = 'errors';
elements['log-level-filter'].handlers.change(); advance();
assert.equal(stream.childElementCount, 1000);
send(es, 'append', Array.from({length: 1000}, (_, j) => `[DEBUG] new ${j}`).join('\n') + '\n');
advance();
assert.equal(stream.childElementCount, 0, 'filtered-out appends still evict stale visible rows');
elements['log-level-filter'].value = 'all';
elements['log-level-filter'].handlers.change(); advance();
elements['log-grep'].value = 'new 999';
elements['log-grep'].handlers.input(); advance(250);
assert.equal(stream.childElementCount, 1);
send(es, 'append', '[ERROR] new 999 <img src=x onerror=alert(1)>\n'); advance();
assert.ok(stream.textContent.includes('<img src=x onerror=alert(1)>'), 'log remains literal text');
elements['log-expand'].handlers.click();
elements['log-pause'].handlers.click(); assert.equal(es.closed, true);
const count = connections.length; advance(2000);
assert.equal(connections.length, count, 'pause does not reconnect');
elements['log-pause'].handlers.click(); assert.equal(connections.length, count + 1);
const resumed = connections.at(-1); resumed.onopen(); seed(resumed);
assert.equal(stream.childElementCount, 0, 'resume clears old history');
assert.ok(peak <= 1000);
""")
