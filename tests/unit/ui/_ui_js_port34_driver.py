"""Run functions cut out of a UI page script, with the vendored jQuery over a ``domino`` document (shared by test_ui_js_port34_*).

``run_chunks`` cuts each ``(from, to)`` pair out of a page script (from the first ``from`` marker to the first ``to`` after it; a
``from`` that starts with ``?`` is skipped when absent), runs them with ``pre`` before and ``call`` after inside one function whose
scope holds ``$``, ``t``, ``window``, ``document``, ``payload`` and ``bootstrap``, and returns what ``call`` returns (awaited) in ``result``
along with the text and the number of ``img``/``script`` elements under ``root``.

Skipped when node or a ``domino`` package is absent: point ``BW_TEST_DOMINO`` at one, or ``npm install domino`` in the repository root.
"""

import json
import os
from pathlib import Path
from shutil import which
from subprocess import run

import pytest

ROOT = Path(__file__).resolve().parents[3]
PAGES = ROOT / "src/ui/app/static/js/pages"
COMPONENTS = ROOT / "src/ui/app/static/js/components"
JQUERY = ROOT / "src/ui/app/static/libs/jquery/jquery.min.js"
DOMINO = Path(os.environ.get("BW_TEST_DOMINO") or ROOT / "node_modules/domino")

needs_dom = pytest.mark.skipif(which("node") is None or not DOMINO.is_dir(), reason="node and a domino package are required (BW_TEST_DOMINO)")

DRIVER = r"""
const fs = require("fs");
const [pagePath, jqueryPath, dominoPath, specJson, payload] = process.argv.slice(2);
const spec = JSON.parse(specJson);
const domino = require(dominoPath);
const win = domino.createWindow("<!doctype html><html><body></body></html>");
const mod = { exports: {} };
new Function("module", "exports", "window", "document", fs.readFileSync(jqueryPath, "utf8"))(mod, mod.exports, win, win.document);
const $ = mod.exports.fn ? mod.exports : mod.exports(win);

const source = fs.readFileSync(pagePath, "utf8");
const body = spec.chunks.map(([from, to]) => {
  const optional = from.startsWith("?");
  const marker = optional ? from.slice(1) : from;
  const start = source.indexOf(marker);
  if (start < 0) {
    if (optional) return "";
    throw new Error(`${marker} not found`);
  }
  const end = source.indexOf(to, start);
  if (end < 0) throw new Error(`${to} not found after ${marker}`);
  return source.slice(start, end + to.length);
}).join("\n");

const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const shown = [];
const bootstrap = { Modal: function (el) { this.show = () => shown.push(el); } };
const t = (key, fallback) => (spec.catalog || {})[key] || fallback || key;
win.document.body.innerHTML = spec.html || "";
for (const file of spec.scripts || []) {
  new Function("window", "document", fs.readFileSync(file, "utf8"))(win, win.document);
}

(async () => {
  let error = null;
  let result = null;
  try {
    result = await new AsyncFunction("$", "bootstrap", "t", "payload", "window", "document",
      `${spec.pre || ""}\n${body}\n${spec.call}`)($, bootstrap, t, payload, win, win.document);
  } catch (e) {
    error = String((e && e.message) || e);
  }
  const $root = $(spec.root || "body");
  process.stdout.write(JSON.stringify({
    error,
    result,
    injected: $root.find("img, script").length,
    text: $root.text(),
    shown: shown.length,
  }));
})();
"""


def run_chunks(tmp_path, page, spec, payload=""):
    driver = tmp_path / "driver.cjs"
    driver.write_text(DRIVER, encoding="utf-8")
    done = run(
        ["node", str(driver), str(PAGES / page), str(JQUERY), str(DOMINO), json.dumps(spec), payload],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)
