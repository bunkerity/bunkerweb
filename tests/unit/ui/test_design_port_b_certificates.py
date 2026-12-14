"""Wave 29 lane DB-05, design port part B, certificates page: rows C1 (Plugin and Issuer columns), C2 (grouped row actions)
and C3 (Schedule ACME shown as a greyed PRO preview).

The template is rendered whole over the three built-in certificate sources, then read back with the stdlib HTML parser. The page
script runs over a ``domino`` document (skipped without node and domino, see ``BW_TEST_DOMINO``; a skip is not a pass).
"""

import json
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from shutil import which
from subprocess import run
from os import environ

import pytest
from conftest import english
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parents[3]
UI = ROOT / "src/ui/app"
SCRIPT = (UI / "static/js/pages/certificates.js").read_text(encoding="utf-8")
DOMINO = Path(environ.get("BW_TEST_DOMINO") or ROOT / "node_modules/domino")
needs_dom = pytest.mark.skipif(which("node") is None or not DOMINO.is_dir(), reason="node and a domino package are required (BW_TEST_DOMINO)")

SOURCES = {
    "letsencrypt": {"label": "Let's Encrypt", "renews": True},
    "customcert": {"label": "Custom", "renews": False},
    "selfsigned": {"label": "Self-signed", "renews": True},
    "vault": {"label": "Vault PKI", "description": "Issued by the corporate Vault.", "renews": True},
}


def certificate(identifier, source, issuer, attachments=(), **extra):
    return {
        "id": identifier,
        "name": f"{source}-name",
        "description": "",
        "source": source,
        "status": "valid",
        "common_name": f"{source}.example.com",
        "sans": [],
        "issuer": issuer,
        "key_type": "ec",
        "serial_number": "01",
        "fingerprint": "aa:bb",
        "valid_to": "2027-12-01T00:00:00Z",
        "valid_from": "2026-01-01T00:00:00Z",
        "attachments": [{"service_id": service, "is_primary": True} for service in attachments],
        "renewal_metadata": {},
        "is_orphan": False,
        **extra,
    }


THREE = [
    certificate("c-le", "letsencrypt", "Let's Encrypt R10"),
    certificate("c-custom", "customcert", "DigiCert Global G2 TLS RSA SHA256 2020 CA1", attachments=["app.example"]),
    certificate("c-self", "selfsigned", "selfsigned.example.com"),
]


def render(certificates=THREE, sources=SOURCES, readonly=False, pro=False):
    environment = Environment(
        loader=ChoiceLoader(
            [
                DictLoader({"dashboard.html": "{% block head %}{% endblock %}{% block content %}{% endblock %}{% block scripts %}{% endblock %}"}),
                FileSystemLoader(UI / "templates"),
            ]
        ),
        autoescape=select_autoescape(),
    )
    environment.globals.update(
        csrf_token=lambda: "csrf",
        url_for=lambda endpoint, **values: (
            f"/static/{values['filename']}" if endpoint == "static" else "/certificates" if endpoint == "certificates" else "#"
        ),
    )
    return environment.get_template("certificates.html").render(
        certificates=certificates,
        total=len(certificates),
        truncated=False,
        status_counts={},
        issuer_counts=[],
        upcoming=[],
        certificate_context=[
            {
                "id": item["id"],
                "name": item["name"],
                "description": "",
                "common_name": item["common_name"],
                "source": item["source"],
                "status": item["status"],
                "valid_to": item["valid_to"],
                "key_type": item["key_type"],
                "is_orphan": False,
                "attachments": item["attachments"],
            }
            for item in certificates
        ],
        services=[{"id": "app.example"}],
        sources=sources,
        readonly=readonly,
        is_pro_version=pro,
        style_nonce="style",
        script_nonce="script",
    )


class Node:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.children, self.chunks = tag, dict(attrs), parent, [], []

    @property
    def classes(self):
        return (self.attrs.get("class") or "").split()

    def text(self):
        return " ".join("".join(self.chunks).split()) + "".join(" " + child.text() for child in self.children).rstrip()

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()

    def find_all(self, tag=None, cls=None, **attrs):
        return [
            node
            for node in self.walk()
            if (tag is None or node.tag == tag)
            and (cls is None or cls in node.classes)
            and all(node.attrs.get(k.replace("_", "-")) == v for k, v in attrs.items())
        ]


VOID = {"input", "br", "hr", "img", "meta", "link"}


class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root", [], None)
        self.cursor: Node = self.root

    def handle_starttag(self, tag, attrs):
        node = Node(tag, [(k, v if v is not None else "") for k, v in attrs], self.cursor)
        self.cursor.children.append(node)
        if tag not in VOID:
            self.cursor = node

    def handle_endtag(self, tag):
        node = self.cursor
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self.cursor = node.parent

    def handle_data(self, data):
        self.cursor.chunks.append(data)


def parse(html):
    tree = Tree()
    tree.feed(html)
    return tree.root


def row_of(root, certificate_id):
    return next(row for row in root.find_all("tr", "certificate-row") if row.attrs["data-certificate-id"] == certificate_id)


# ---------------------------------------------------------------------------------------------------- C1


def test_the_table_has_separate_plugin_and_issuer_columns():
    root = parse(render())
    table = root.find_all("table", "certificates-table")[0]
    columns = [th.attrs.get("data-col", "") for th in table.find_all("th")]
    assert columns == ["expand", "select", "name", "common_name", "plugin", "issuer", "algorithm", "expires", "status", "services", "actions"]
    labels = {th.attrs.get("data-col"): th.text() for th in table.find_all("th")}
    assert labels["plugin"] == english("certificates.plugin_label")
    assert labels["issuer"] == english("certificates.issuer")


def test_every_row_and_detail_row_spans_the_same_columns():
    root = parse(render())
    table = root.find_all("table", "certificates-table")[0]
    for row in table.find_all("tr", "certificate-row"):
        assert len([cell for cell in row.children if cell.tag == "td"]) == 11
    for detail in table.find_all("tr", "certificate-details"):
        assert detail.children[0].attrs["colspan"] == "11"


@pytest.mark.parametrize("identifier,source,issuer", [("c-le", "letsencrypt", "Let's Encrypt R10"), ("c-self", "selfsigned", "selfsigned.example.com")])
def test_plugin_cell_names_the_source_and_explains_it(identifier, source, issuer):
    cells = [cell for cell in row_of(parse(render()), identifier).children if cell.tag == "td"]
    plugin, ca = cells[4], cells[5]
    assert unescape(english(f"certificates.source.{source}")) in plugin.text()
    chip = plugin.find_all(cls="certificate-plugin")[0]
    assert chip.attrs["data-bs-original-title"] == english(f"certificates.source_help.{source}")
    assert chip.attrs["tabindex"] == "0"
    assert ca.text() == issuer


def test_the_source_badge_left_the_name_cell():
    row = row_of(parse(render()), "c-le")
    name = [cell for cell in row.children if cell.tag == "td"][2]
    assert "badge" not in " ".join(" ".join(node.classes) for node in name.walk() if node is not name and "certificate-plugin" in node.classes)
    assert not name.find_all(cls="certificate-plugin")


def test_the_custom_source_keeps_its_own_help_and_a_declared_plugin_its_label_and_description():
    html = render(certificates=[*THREE, certificate("c-vault", "vault", "Corporate Vault CA")])
    cells = [cell for cell in row_of(parse(html), "c-vault").children if cell.tag == "td"]
    chip = cells[4].find_all(cls="certificate-plugin")[0]
    assert "Vault PKI" in cells[4].text()
    assert chip.attrs["data-bs-original-title"] == "Issued by the corporate Vault."
    assert "certificates.source.vault" not in html and "certificates.source_help.vault" not in html


# ---------------------------------------------------------------------------------------------------- C2


def actions_of(root, identifier):
    cell = [cell for cell in row_of(root, identifier).children if cell.tag == "td"][-1]
    group = cell.find_all(cls="row-actions")[0]
    visible = [node for node in group.children if node.tag == "button" or node.tag == "a"]
    menu = group.find_all(cls="bw-ra-menu")
    items = [item for item in (menu[0].walk() if menu else []) if "dropdown-item" in item.classes]
    return group, visible, items


def kind(node):
    return next(
        name for name in ("certificate-renew", "certificate-edit", "certificate-attach", "certificate-download", "certificate-delete") if name in node.classes
    )


def test_a_self_signed_row_shows_two_actions_and_groups_the_rest():
    group, visible, items = actions_of(parse(render()), "c-self")
    assert [kind(node) for node in visible if "row-more" not in node.classes] == ["certificate-renew", "certificate-edit"]
    assert [kind(item) for item in items] == ["certificate-attach", "certificate-download", "certificate-delete"]
    assert "text-danger" in items[-1].classes  # destructive last
    more = group.find_all(cls="row-more")[0]
    assert more.attrs["data-bs-toggle"] == "dropdown" and more.attrs["aria-haspopup"] == "menu" and more.attrs["aria-expanded"] == "false"
    assert more.attrs["aria-label"] == english("certificates.action.more", name="selfsigned-name")


def test_a_custom_row_shows_edit_and_assign_and_groups_download_and_delete():
    _, visible, items = actions_of(parse(render()), "c-custom")
    assert [kind(node) for node in visible] == ["certificate-edit", "certificate-attach"]
    assert [kind(item) for item in items] == ["certificate-download", "certificate-delete"]


def test_a_menu_with_one_item_is_not_a_menu():
    """Let's Encrypt rows are never deleted by hand, so only the download would be left to group."""
    root = parse(render(certificates=[certificate("c-le", "letsencrypt", "R10")]))
    group, visible, items = actions_of(root, "c-le")
    assert [kind(node) for node in visible] == ["certificate-edit", "certificate-attach", "certificate-download"]
    assert not items and not group.find_all(cls="row-more")


def test_a_menu_item_keeps_the_handler_class_and_an_attached_certificate_explains_why_delete_is_off():
    _, _, items = actions_of(parse(render()), "c-custom")
    delete = items[-1]
    assert kind(delete) == "certificate-delete"
    assert "disabled" in delete.attrs and delete.attrs["aria-disabled"] == "true"
    assert english("resources.delete_attached_tip") in delete.parent.text()


def test_read_only_turns_every_mutating_control_off_but_not_the_download():
    root = parse(render(readonly=True))
    for identifier in ("c-self", "c-custom"):
        group, visible, items = actions_of(root, identifier)
        for node in [*visible, *items]:
            if kind(node) != "certificate-download":
                assert "disabled" in node.attrs, (identifier, kind(node))
            else:
                assert "disabled" not in node.attrs
        assert "disabled" not in group.find_all(cls="row-more")[0].attrs  # the menu still opens: it holds the download


def test_the_download_action_is_a_link_to_the_chain():
    _, _, items = actions_of(parse(render()), "c-custom")
    link = items[0]
    assert link.tag == "a" and link.attrs["href"] == "/certificates/c-custom/download/chain"


# ---------------------------------------------------------------------------------------------------- C3


def acme_entry(root):
    return next(node for node in root.walk() if node.attrs.get("data-bs-target") == "#certificate-acme-modal")


def acme_modal(root):
    return next(node for node in root.walk() if node.attrs.get("id") == "certificate-acme-modal")


def test_community_sees_schedule_acme_greyed_with_a_pro_tag_and_the_reason():
    root = parse(render(pro=False))
    entry = acme_entry(root)
    assert "is-pro-preview" in entry.classes
    assert entry.attrs["title"] == unescape(english("tooltip.pro_feature"))
    assert entry.find_all(cls="cert-pro-tag") and english("plan.pro") in entry.text()
    modal = acme_modal(root)
    assert unescape(english("certificates.acme_pro_note")) in modal.text()
    form = modal.find_all("form")[0]
    select = form.find_all("select")[0]
    assert "disabled" in select.attrs
    submit = [node for node in form.find_all("button") if node.attrs.get("type") == "submit"][0]
    assert "disabled" in submit.attrs and submit.attrs["aria-disabled"] == "true"


def test_the_acme_preview_is_still_reachable_by_keyboard():
    entry = acme_entry(parse(render(pro=False)))
    assert entry.tag == "button" and "disabled" not in entry.attrs and entry.attrs.get("aria-disabled") is None


def test_pro_sees_schedule_acme_as_before():
    root = parse(render(pro=True))
    entry = acme_entry(root)
    assert "is-pro-preview" not in entry.classes and not entry.find_all(cls="cert-pro-tag")
    modal = acme_modal(root)
    assert unescape(english("certificates.acme_pro_note")) not in modal.text()
    form = modal.find_all("form")[0]
    assert "disabled" not in form.find_all("select")[0].attrs
    assert not [node for node in form.find_all("button") if node.attrs.get("type") == "submit" and "disabled" in node.attrs]


def test_the_acme_post_is_never_refused_by_the_route():
    """The preview is greyed in the page; the route keeps accepting the post (no paywall at submit)."""
    source = (UI / "routes/certificates.py").read_text(encoding="utf-8")
    start = source.index("def certificates_create")
    body = source[start : source.index("\n@certificates.route", start)]
    assert "is_pro" not in body and "pro_status" not in body


def test_the_other_two_creation_entries_are_untouched():
    root = parse(render(pro=False))
    for target in ("#certificate-selfsigned-modal", "#certificate-upload-modal"):
        entry = next(node for node in root.walk() if node.attrs.get("data-bs-target") == target)
        assert "is-pro-preview" not in entry.classes and not entry.find_all(cls="cert-pro-tag")


# ---------------------------------------------------------------------------------------------------- the page script

DRIVER = r"""
const fs = require("fs");
const [dominoPath, specJson] = process.argv.slice(1);
const spec = JSON.parse(specJson);
const win = require(dominoPath).createWindow(spec.html);
const doc = win.document;
const proto = win.Element.prototype;
// domino predates ParentNode.append / replaceChildren, which the page script uses
if (!proto.append) proto.append = function (...nodes) { nodes.forEach((n) => this.appendChild(typeof n === "string" ? doc.createTextNode(n) : n)); };
if (!proto.replaceChildren) proto.replaceChildren = function (...nodes) { while (this.firstChild) this.removeChild(this.firstChild); this.append(...nodes); };
// ... and has no dataset either
if (!("dataset" in proto)) {
  const kebab = (name) => "data-" + name.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase());
  Object.defineProperty(proto, "dataset", { get() {
    const el = this;
    return new Proxy({}, { get: (_, name) => (el.hasAttribute(kebab(String(name))) ? el.getAttribute(kebab(String(name))) : undefined), set: (_, name, value) => { el.setAttribute(kebab(String(name)), value); return true; } });
  } });
}
const source = fs.readFileSync(spec.script, "utf8");
const open = source.indexOf('document.addEventListener("DOMContentLoaded", () => {');
const close = source.lastIndexOf("});");
const body = source.slice(open + 'document.addEventListener("DOMContentLoaded", () => {'.length, close);
const calls = { dropdown: [], clipboard: [] };
const stub = (name) => ({ getOrCreateInstance: (el, opts) => { (calls[name] = calls[name] || []).push({ id: el.id || el.className, opts: opts ? Object.keys(opts) : [], popper: opts && opts.popperConfig ? opts.popperConfig({ placement: "x" }) : null }); return { show() {}, enable() {}, disable() {} }; } });
const bootstrap = { Modal: stub("modal"), Tooltip: stub("tooltip"), Dropdown: stub("dropdown") };
const store = {};
const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
win.navigator.clipboard = { writeText: async (text) => { calls.clipboard.push(text); } };
Object.defineProperty(win, "navigator", { value: { clipboard: { writeText: async (text) => { calls.clipboard.push(text); } } }, configurable: true });
const i18next = { t: (key, o) => (o && o.defaultValue) || key };
(async () => {
  let error = null, out = null;
  try {
    const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
    const fn = new AsyncFunction("document", "window", "bootstrap", "localStorage", "i18next", "navigator", "Intl", "$", "BWTopTable", `${body}\n${spec.call || ""}`);
    out = await fn(doc, win, bootstrap, localStorage, i18next, win.navigator, Intl, undefined, undefined);
  } catch (e) { error = String((e && e.stack) || e); }
  process.stdout.write(JSON.stringify({ error, out, calls, store }));
})();
"""


def run_page(html, call=""):
    spec = {"html": f'<!doctype html><html lang="en"><body>{html}</body></html>', "script": str(UI / "static/js/pages/certificates.js"), "call": call}
    done = run(["node", "-e", DRIVER, str(DOMINO), json.dumps(spec)], capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)
    assert result["error"] is None, result["error"]
    return result


def body_of(html):
    return html[html.index('<textarea id="certificates-data"') :]


@needs_dom
def test_the_copy_export_carries_plugin_and_issuer_and_resolves_services_by_name():
    html = body_of(render())
    result = run_page(
        html,
        call='document.getElementById("certificates-columns-all").click();'
        'document.getElementById("certificates-export-copy").click();'
        "await new Promise((resolve) => setTimeout(resolve, 20));",
    )
    lines = [line.split("\t") for line in result["calls"]["clipboard"][0].split("\n")]
    header = lines[0]
    assert header[:3] == ["Name", "Common name", "Plugin"] or header[1:3] == ["Common name", "Plugin"], header
    assert "Issuer" in header
    index = {name: header.index(name) for name in header}
    custom = next(line for line in lines[1:] if line[index["Common name"]] == "customcert.example.com")
    assert custom[index["Plugin"]] == "Custom"
    assert custom[index["Issuer"]].startswith("DigiCert")
    assert custom[index["Service"]] == "app.example"


@needs_dom
def test_name_stays_hidden_by_default_and_the_choice_is_stored_under_a_new_key():
    result = run_page(
        body_of(render()), call='document.getElementById("certificates-export-copy").click();await new Promise((resolve) => setTimeout(resolve, 20));'
    )
    header = result["calls"]["clipboard"][0].split("\n")[0].split("\t")
    assert "Name" not in header and "Plugin" in header
    assert list(result["store"]) == ["bw-certificates-columns-v2"]  # the old key holds indexes of the old layout


@needs_dom
def test_each_row_menu_opens_with_fixed_positioning_so_the_scroll_box_cannot_clip_it():
    result = run_page(body_of(render()))
    toggles = [entry for entry in result["calls"]["dropdown"] if "row-more" in entry["id"]]
    assert len(toggles) == 2  # c-custom and c-self carry a menu, c-le has too few actions for one... see the row tests
    assert all(entry["popper"]["strategy"] == "fixed" for entry in toggles)


def test_script_resolves_columns_by_data_col_not_by_position():
    assert "index === 8" not in SCRIPT and "index === 2" not in SCRIPT
    assert "DEFAULT_HIDDEN_COLUMNS = [2]" not in SCRIPT


@needs_dom
def test_search_reads_the_cells_not_the_labels_of_the_row_menu():
    """The menu items carry words ("Delete certificate", "Download public chain"); a search for them must not match every row."""
    result = run_page(
        body_of(render()),
        call='const box = document.getElementById("certificates-search"); box.value = "delete";'
        'box.dispatchEvent(new window.Event("input", { bubbles: true }));'
        'const shown = [...document.querySelectorAll(".certificate-row")].filter((row) => !row.hidden).length;'
        'box.value = "digicert"; box.dispatchEvent(new window.Event("input", { bubbles: true }));'
        'const issuer = [...document.querySelectorAll(".certificate-row")].filter((row) => !row.hidden).map((row) => row.dataset.certificateId);'
        'box.value = "vault"; box.dispatchEvent(new window.Event("input", { bubbles: true }));'
        "return { shown, issuer };",
    )
    assert result["out"] == {"shown": 0, "issuer": ["c-custom"]}
