// The New service wizard (/services/new): Service, Templates, Certificate, Review.
//
// The page ships its choices as JSON (#sn-data) and every one is written with textContent, never as markup: a name that
// came from the database or from an API answer is data here. Creating is one POST to the page's create route, which runs the
// sequence documented in app/models/service_new.py (create the draft, attach, apply the layers) and answers with what
// happened step by step.

// The server-name check, free of the DOM so it can be tested on its own. `names` arrive lower-cased; each one must match the
// SERVER_NAME setting's own pattern. A name another service already uses is refused from `taken` and, for one created since,
// by the API. Returns the message to show, or "" when the names are fine.
window.bwServiceNameProblem = function (names, t, taken) {
  const pattern =
    /^(?:\b[^\s+\/:A-Z]{1,255}\b|(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4})$/;
  if (!names.length) {
    return t(
      "services.new.error_empty",
      "Enter the domain the service answers to.",
    );
  }
  const invalid = names.find(
    (name) => name.includes("..") || !pattern.test(name),
  );
  if (invalid) {
    return t(
      "services.new.error_invalid",
      "{{name}} is not a valid server name, for example app.example.com.",
      { name: invalid },
    );
  }
  const clash = taken && names.find((name) => taken.has(name));
  if (clash) {
    return t(
      "services.new.error_taken",
      "{{name}} is already a service. Pick another name.",
      { name: clash },
    );
  }
  return "";
};

// The wizard itself.
(function () {
  const root = document.getElementById("sn-root");
  const dataNode = document.getElementById("sn-data");
  if (!root || !dataNode) return;

  const STEPS = ["service", "templates", "certificate", "review"];
  const PEM_CERT =
    /-----BEGIN CERTIFICATE-----[\s\S]+-----END CERTIFICATE-----/;
  const PEM_KEY =
    /-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]+-----END [A-Z ]*PRIVATE KEY-----/;
  const LONG_LIST = 8; // a list longer than this gets a search box
  const UNUSABLE = ["expired", "revoked", "not_yet_valid"];

  const data = JSON.parse(dataNode.textContent || "{}");
  const taken = new Set(data.taken || []);
  const upstreams = data.upstreams || [];
  const redirects = data.redirects || [];
  const certificates = data.certificates || [];
  const templates = data.templates || [];
  const readonly = root.dataset.readonly === "yes";
  const byId = (list, id) => list.find((item) => item.id === id);

  // Messages go in with textContent, so the escaping t() applies to interpolated values is switched off.
  const t = (key, fallback, options) =>
    window.t(key, fallback, {
      ...(options || {}),
      interpolation: { escapeValue: false },
    });
  // The key of the singular or plural form of a counted message: t(plural(key, n), "{{count}} things", { count: n }).
  const plural = (key, count) => `${key}_${count === 1 ? "one" : "other"}`;

  const $ = (selector, scope = document) => scope.querySelector(selector);
  const $$ = (selector, scope = document) => [
    ...scope.querySelectorAll(selector),
  ];
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  };
  const chip = (text, extra) =>
    el("span", `tag-chip${extra ? ` ${extra}` : ""}`, text);
  const icon = (name) => {
    const node = el("i", `bx ${name}`);
    node.setAttribute("aria-hidden", "true");
    return node;
  };

  const state = {
    step: "service",
    max: 0,
    names: "",
    up: "",
    rd: [],
    layers: (data.start || []).filter((id) => byId(templates, id)),
    cert: {
      mode: "none",
      id: "",
      ca: "letsencrypt",
      staging: false,
      name: "",
      pem: "",
      key: "",
    },
    touched: {},
    busy: false,
    created: false,
  };

  const live = (message) => {
    const node = $("#sn-live");
    node.textContent = "";
    // A second tick so a repeated message is announced again.
    window.setTimeout(() => {
      node.textContent = message;
    }, 30);
  };

  // ---------------------------------------------------------------- helpers
  const nameList = () =>
    state.names.trim().toLowerCase().split(/\s+/).filter(Boolean);

  const nameProblem = () => window.bwServiceNameProblem(nameList(), t, taken);

  // Does a certificate's list of names cover a server name? `*.a.com` covers `x.a.com`, not `x.y.a.com`.
  const covers = (sans, name) =>
    sans.some(
      (san) =>
        san === name ||
        (san.startsWith("*.") &&
          name.endsWith(san.slice(1)) &&
          name.split(".").length === san.split(".").length),
    );

  const statusLabel = (status) =>
    t(`services.wizard.cert.status.${status}`, status);

  const layerNames = () =>
    state.layers.map((id) => (byId(templates, id) || { name: id }).name);

  const landsInEasy = () =>
    state.layers.some((id) => (byId(templates, id) || {}).steps > 0);

  const certProblems = () => {
    const c = state.cert;
    const problems = {};
    if (c.mode === "existing") {
      const picked = byId(certificates, c.id);
      if (!picked || UNUSABLE.includes(picked.status)) {
        problems.pick = t(
          "services.wizard.cert.err_pick",
          "Pick a certificate.",
        );
      }
    } else if (c.mode === "custom") {
      if (!c.name.trim()) {
        problems.name = t(
          "services.wizard.cert.err_name",
          "Name the certificate.",
        );
      }
      if (!PEM_CERT.test(c.pem)) {
        problems.pem = t(
          "services.wizard.cert.err_pem",
          "Paste a PEM certificate.",
        );
      }
      if (!PEM_KEY.test(c.key)) {
        problems.key = t(
          "services.wizard.cert.err_key",
          "Paste a PEM private key.",
        );
      }
    }
    return problems;
  };

  const stepProblem = (step) => {
    if (step === "service") return nameProblem();
    if (step === "certificate")
      return Object.keys(certProblems()).length ? "x" : "";
    return "";
  };

  // ---------------------------------------------------------------- Step 1: Service
  const optionRow = (kind, value, checked, name, desc, chips, onChange) => {
    const label = el("label", "sn-opt");
    const input = el("input", "form-check-input");
    input.type = kind;
    input.name = kind === "radio" ? "sn-up" : "sn-rd";
    input.value = value;
    input.checked = checked;
    input.addEventListener("change", onChange);
    const body = el("span", "sn-opt-body");
    body.append(el("span", "sn-opt-name", name));
    if (desc) body.append(el("span", "sn-opt-desc", desc));
    if (chips && chips.length) {
      const meta = el("span", "sn-opt-meta");
      chips.forEach((node) => meta.append(node));
      body.append(meta);
    }
    label.append(input, body);
    label.dataset.search = `${name} ${desc || ""} ${value}`.toLowerCase();
    return label;
  };

  const renderUpstreams = () => {
    const list = $("#sn-up-list");
    list.textContent = "";
    list.append(
      optionRow(
        "radio",
        "",
        !state.up,
        t("services.wizard.upstream.none", "No upstream"),
        t(
          "service.config.attach.empty.upstream",
          "Requests are served from the local files of the service.",
        ),
        [],
        () => {
          state.up = "";
          afterServiceChange();
        },
      ),
    );
    upstreams.forEach((up) => {
      const chips = [
        chip(up.ssl ? `${up.protocol}s` : up.protocol),
        chip(
          t(
            plural("services.wizard.upstream.servers", up.servers.length),
            "{{count}} servers",
            { count: up.servers.length },
          ),
        ),
        up.services
          ? chip(
              t(
                plural("services.wizard.upstream.services", up.services),
                "{{count}} services",
                { count: up.services },
              ),
            )
          : chip(t("services.wizard.upstream.unused", "Not attached")),
      ];
      list.append(
        optionRow(
          "radio",
          up.id,
          state.up === up.id,
          up.name,
          up.servers.slice(0, 3).join(" · ") +
            (up.servers.length > 3 ? " …" : ""),
          chips,
          () => {
            state.up = up.id;
            afterServiceChange();
          },
        ),
      );
    });
    $("#sn-up-find").hidden = upstreams.length <= LONG_LIST;
  };

  const renderRedirects = () => {
    const list = $("#sn-rd-list");
    list.textContent = "";
    if (!redirects.length) {
      list.append(
        el(
          "p",
          "sn-empty",
          t("services.wizard.redirect.empty", "No redirect exists yet."),
        ),
      );
    }
    redirects.forEach((redirect) => {
      const path = el("code", "", `${redirect.from} → ${redirect.to}`);
      const chips = [
        chip(String(redirect.code || ""), "sn-code"),
        chip(
          redirect.services
            ? t(
                plural("services.wizard.upstream.services", redirect.services),
                "{{count}} services",
                { count: redirect.services },
              )
            : t("services.wizard.upstream.unused", "Not attached"),
        ),
      ];
      const row = optionRow(
        "checkbox",
        redirect.id,
        state.rd.includes(redirect.id),
        redirect.name,
        "",
        chips,
        (event) => {
          state.rd = event.target.checked
            ? [...state.rd, redirect.id]
            : state.rd.filter((id) => id !== redirect.id);
          afterServiceChange();
        },
      );
      $(".sn-opt-body", row).insertBefore(path, $(".sn-opt-meta", row));
      row.dataset.search += ` ${redirect.from} ${redirect.to}`.toLowerCase();
      list.append(row);
    });
    $("#sn-rd-find").hidden = redirects.length <= LONG_LIST;
  };

  const filterOptions = (listSelector, query) => {
    const needle = query.trim().toLowerCase();
    $$(".sn-opt", $(listSelector)).forEach((row) => {
      row.hidden = Boolean(needle) && !row.dataset.search.includes(needle);
    });
  };

  const afterServiceChange = () => {
    $("#sn-local-hint").hidden = Boolean(state.up) || state.rd.length > 0;
    paintStepper();
  };

  const showNameProblem = () => {
    const input = $("#sn-names");
    const problem = state.touched.names ? nameProblem() : "";
    $("#sn-names-err").textContent = problem;
    input.classList.toggle("is-invalid", Boolean(problem));
    input.setAttribute("aria-invalid", problem ? "true" : "false");
  };

  // ---------------------------------------------------------------- Step 2: Templates
  const renderLayers = () => {
    const list = $("#sn-layers");
    list.textContent = "";
    state.layers.forEach((id, index) => {
      const tpl = byId(templates, id) || {
        name: id,
        desc: "",
        settings: 0,
        steps: 0,
      };
      const item = el("li", "sn-layer");
      item.dataset.id = id;
      const body = el("div", "sn-layer-body");
      const head = el("div", "sn-layer-head");
      head.append(
        el("span", "sn-layer-pos", String(index + 1)),
        el("strong", "", tpl.name),
      );
      if (state.layers.length > 1 && index === state.layers.length - 1) {
        const wins = el("span", "badge bg-label-primary");
        wins.append(
          icon("bx-trophy"),
          document.createTextNode(
            ` ${t("services.wizard.templates.wins", "Applied last")}`,
          ),
        );
        wins.title = t(
          "services.wizard.templates.wins_title",
          "Applied last: it wins where layers set the same setting.",
        );
        head.append(wins);
      }
      body.append(head);
      if (tpl.desc) body.append(el("span", "sn-opt-desc", tpl.desc));
      const meta = el("span", "sn-opt-meta");
      meta.append(
        chip(
          t(
            plural("services.wizard.templates.settings", tpl.settings),
            "{{count}} settings",
            { count: tpl.settings },
          ),
        ),
        chip(
          t(
            plural("services.wizard.templates.steps", tpl.steps),
            "{{count}} steps",
            { count: tpl.steps },
          ),
        ),
      );
      body.append(meta);
      const tools = el("div", "sn-layer-tools");
      const button = (name, label, disabled, action) => {
        const node = el("button", "btn btn-sm btn-light bw-icon-btn");
        node.type = "button";
        node.append(icon(name));
        node.setAttribute("aria-label", label);
        node.title = label;
        node.disabled = disabled;
        node.addEventListener("click", action);
        return node;
      };
      tools.append(
        button(
          "bx-up-arrow-alt",
          t(
            "services.wizard.templates.up",
            "Move {{name}} up (applied earlier)",
            { name: tpl.name },
          ),
          index === 0,
          () => moveLayer(index, -1),
        ),
        button(
          "bx-down-arrow-alt",
          t(
            "services.wizard.templates.down",
            "Move {{name}} down (applied later)",
            { name: tpl.name },
          ),
          index === state.layers.length - 1,
          () => moveLayer(index, 1),
        ),
        button(
          "bx-trash",
          t("services.wizard.templates.remove", "Remove {{name}}", {
            name: tpl.name,
          }),
          false,
          () => removeLayer(index),
        ),
      );
      item.append(body, tools);
      list.append(item);
    });
    $("#sn-layers-empty").hidden = state.layers.length > 0;
    $("#sn-layers").hidden = state.layers.length === 0;

    // One click starts from the Medium template, but only on an empty ladder and only if the administrator asks.
    const medium = byId(templates, "medium");
    const suggest = $("#sn-suggest");
    suggest.hidden = !(medium && state.layers.length === 0);
    if (medium) {
      $("#sn-suggest-use").textContent = t(
        "services.wizard.templates.use_one",
        "Use {{name}}",
        { name: medium.name },
      );
    }
    renderPick();
    paintStepper();
  };

  const renderPick = () => {
    const list = $("#sn-pick-list");
    list.textContent = "";
    const free = templates.filter((tpl) => !state.layers.includes(tpl.id));
    free.forEach((tpl) => {
      const item = el("li", "sn-pick-item");
      item.dataset.search = `${tpl.name} ${tpl.desc} ${tpl.id}`.toLowerCase();
      const body = el("span", "sn-layer-body");
      body.append(el("strong", "", tpl.name));
      if (tpl.desc) body.append(el("span", "sn-opt-desc", tpl.desc));
      const meta = el("span", "sn-opt-meta");
      meta.append(
        chip(
          t(
            plural("services.wizard.templates.settings", tpl.settings),
            "{{count}} settings",
            { count: tpl.settings },
          ),
        ),
        chip(
          t(
            plural("services.wizard.templates.steps", tpl.steps),
            "{{count}} steps",
            { count: tpl.steps },
          ),
        ),
      );
      body.append(meta);
      const add = el("button", "btn btn-light btn-sm");
      add.type = "button";
      add.append(
        icon("bx-plus"),
        document.createTextNode(
          ` ${t("services.wizard.templates.add_one", "Add")}`,
        ),
      );
      add.setAttribute(
        "aria-label",
        t("services.wizard.templates.add_named", "Add {{name}}", {
          name: tpl.name,
        }),
      );
      add.addEventListener("click", () => addLayer(tpl.id));
      item.append(body, add);
      list.append(item);
    });
    $("#sn-pick-empty").hidden = free.length > 0;
    $("#sn-pick-find").hidden = free.length <= LONG_LIST;
  };

  const addLayer = (id) => {
    if (state.layers.includes(id)) return;
    state.layers.push(id);
    renderLayers();
    const tpl = byId(templates, id);
    live(
      t(
        "services.wizard.templates.added",
        "{{name}} added as layer {{position}}",
        { name: tpl.name, position: state.layers.length },
      ),
    );
    // Keep the picker open for the next one; focus stays on the control that is still there.
    const next = $("#sn-pick-list button") || $("#sn-add-layer");
    next.focus();
  };

  const removeLayer = (index) => {
    const [id] = state.layers.splice(index, 1);
    renderLayers();
    live(
      t("services.wizard.templates.removed", "{{name}} removed", {
        name: (byId(templates, id) || { name: id }).name,
      }),
    );
    ($(".sn-layer .bw-icon-btn:last-child") || $("#sn-add-layer")).focus();
  };

  const moveLayer = (index, delta) => {
    const target = index + delta;
    [state.layers[index], state.layers[target]] = [
      state.layers[target],
      state.layers[index],
    ];
    renderLayers();
    const id = state.layers[target];
    live(
      t(
        "services.wizard.templates.moved",
        "{{name}} moved to position {{position}}",
        {
          name: (byId(templates, id) || { name: id }).name,
          position: target + 1,
        },
      ),
    );
    const moved = $(`.sn-layer[data-id="${CSS.escape(id)}"]`);
    const buttons = moved ? $$("button:not(:disabled)", moved) : [];
    (buttons[delta < 0 ? 0 : 1] || buttons[0] || $("#sn-add-layer")).focus();
  };

  // ---------------------------------------------------------------- Step 3: Certificate
  const renderCert = () => {
    const c = state.cert;
    $$('input[name="sn-cert-mode"]').forEach((input) => {
      input.checked = input.value === c.mode;
      input.closest(".sn-seg-opt").classList.toggle("on", input.checked);
    });
    $$("[data-sn-cert-panel]").forEach((panel) => {
      panel.hidden = panel.dataset.snCertPanel !== c.mode;
    });
    $("#sn-cert-desc").textContent = t(`services.wizard.cert.${c.mode}_desc`);
    const problems = state.touched.cert ? certProblems() : {};
    const flag = (id, errId, message) => {
      $(`#${errId}`).textContent = message || "";
      $(`#${id}`).classList.toggle("is-invalid", Boolean(message));
      $(`#${id}`).setAttribute("aria-invalid", message ? "true" : "false");
    };
    flag("sn-cert-pick", "sn-cert-err", problems.pick);
    flag("sn-cname", "sn-cname-err", problems.name);
    flag("sn-pem", "sn-pem-err", problems.pem);
    flag("sn-key", "sn-key-err", problems.key);

    if (c.mode === "existing") renderExisting();
    if (c.mode === "auto") {
      $("#sn-staging-row").hidden = c.ca !== "letsencrypt";
      $("#sn-staging").checked = c.staging && c.ca === "letsencrypt";
      const names = nameList();
      $("#sn-auto-note").textContent = t(
        "services.wizard.cert.auto_note",
        "Requested for {{names}} on the first request after the service is put online.",
        {
          names: names.length
            ? names.join(" ")
            : t("services.wizard.cert.the_names", "the server names"),
        },
      );
    }
    paintStepper();
  };

  const renderExisting = () => {
    const c = state.cert;
    const select = $("#sn-cert-pick");
    select.textContent = "";
    const blank = el(
      "option",
      "",
      t("services.wizard.cert.pick_placeholder", "Choose a certificate…"),
    );
    blank.value = "";
    select.append(blank);
    certificates.forEach((cert) => {
      const unusable = UNUSABLE.includes(cert.status);
      const option = el(
        "option",
        "",
        `${cert.name} · ${cert.issuer || cert.source} · ${t("services.wizard.cert.expires", "expires {{date}}", { date: cert.valid_to })}` +
          (cert.status !== "valid" ? ` · ${statusLabel(cert.status)}` : ""),
      );
      option.value = cert.id;
      option.disabled = unusable;
      select.append(option);
    });
    select.value = c.id;
    $("#sn-cert-none-exist").hidden =
      certificates.length > 0 &&
      !(data.unavailable || []).includes("certificates");
    if ((data.unavailable || []).includes("certificates")) {
      $("#sn-cert-none-exist").textContent = t(
        "services.wizard.list_unavailable",
        "This list could not be loaded. Create the service now and attach it from its page.",
      );
    }

    const names = nameList();
    const picked = byId(certificates, c.id);
    // The certificate that covers every server name (a wildcard, typically) is offered; the administrator still decides.
    const fit =
      !picked && names.length
        ? certificates.find(
            (cert) =>
              !UNUSABLE.includes(cert.status) &&
              names.every((name) => covers(cert.sans, name)),
          )
        : null;
    $("#sn-cert-suggest").hidden = !fit;
    if (fit) {
      $("#sn-cert-suggest-text").textContent = t(
        "services.wizard.cert.suggest",
        "{{name}} covers {{names}}.",
        { name: fit.name, names: names.join(" ") },
      );
      $("#sn-cert-suggest-use").dataset.id = fit.id;
    }

    const summary = $("#sn-cert-sum");
    summary.textContent = "";
    if (!picked) return;
    const missing = names.filter((name) => !covers(picked.sans, name));
    const line = el("p", missing.length ? "sn-cert-warn" : "sn-cert-ok");
    line.append(icon(missing.length ? "bx-error" : "bx-check-shield"));
    let text;
    if (!names.length) text = "";
    else if (missing.length === names.length)
      text = t(
        "services.wizard.cert.covers_none",
        "This certificate covers none of the server names.",
      );
    else if (missing.length)
      text = t(
        "services.wizard.cert.covers_some",
        "Not covered: {{names}}. Clients get a certificate error for them.",
        { names: missing.join(" ") },
      );
    else
      text = t(
        "services.wizard.cert.covers_all",
        "Covers every server name of this service.",
      );
    if (text) {
      line.append(document.createTextNode(` ${text}`));
      summary.append(line);
    }
    const facts = el("p", "sn-cert-facts");
    facts.textContent = [
      picked.sans.join(" "),
      `${picked.issuer || picked.source} · ${t("services.wizard.cert.expires", "expires {{date}}", { date: picked.valid_to })}`,
      statusLabel(picked.status),
      picked.services
        ? t(
            plural("services.wizard.upstream.services", picked.services),
            "{{count}} services",
            { count: picked.services },
          )
        : "",
    ]
      .filter(Boolean)
      .join(" — ");
    summary.append(facts);
  };

  // ---------------------------------------------------------------- Step 4: Review
  const renderReview = () => {
    const dl = $("#sn-review");
    dl.textContent = "";
    const row = (stepKey, label, nodes) => {
      const wrap = el("div", "sn-rv-row");
      const dt = el("dt", "", label);
      const dd = el("dd");
      nodes.forEach((node) => dd.append(node));
      const edit = el("button", "btn btn-link btn-sm sn-rv-edit");
      edit.type = "button";
      edit.dataset.snGo = stepKey;
      edit.append(
        icon("bx-edit"),
        document.createTextNode(` ${t("services.wizard.review.edit", "Edit")}`),
      );
      edit.setAttribute(
        "aria-label",
        t("services.wizard.review.edit_named", "Edit: {{name}}", {
          name: label,
        }),
      );
      wrap.append(dt, dd, edit);
      dl.append(wrap);
    };
    const code = (text) => el("code", "sn-rv-code", text);
    const none = () =>
      el("span", "sn-muted", t("services.wizard.review.none", "None"));
    const names = nameList();

    row(
      "service",
      t("services.wizard.review.names", "Server names"),
      names.map(code),
    );
    const up = byId(upstreams, state.up);
    row("service", t("services.wizard.upstream.legend", "Upstream"), [
      up ? code(up.name) : none(),
    ]);
    row(
      "service",
      t("services.wizard.redirect.legend", "Redirects"),
      state.rd.length
        ? state.rd.map((id) => code((byId(redirects, id) || { name: id }).name))
        : [none()],
    );
    if (!state.up && !state.rd.length) {
      row("service", t("services.wizard.review.destination", "Destination"), [
        el(
          "span",
          "sn-muted",
          t(
            "service.config.attach.empty.upstream",
            "Requests are served from the local files of the service.",
          ),
        ),
      ]);
    }
    if (state.layers.length) {
      const ol = el("ol", "sn-rv-layers");
      layerNames().forEach((name) => ol.append(el("li", "", name)));
      row(
        "templates",
        t(
          "services.wizard.review.layers",
          "Template layers, in the order they apply",
        ),
        [ol],
      );
    } else {
      row("templates", t("services.wizard.step.templates", "Templates"), [
        el(
          "span",
          "sn-muted",
          t(
            "services.wizard.templates.empty",
            "No template: the service starts from the global settings.",
          ),
        ),
      ]);
    }
    const c = state.cert;
    const authority = t(
      c.ca === "zerossl"
        ? "services.wizard.cert.ca_zerossl"
        : "services.wizard.cert.ca_letsencrypt",
    );
    const certText = {
      existing: () =>
        t("services.wizard.review.cert_existing", "Attach {{name}}", {
          name: (byId(certificates, c.id) || { name: c.id }).name,
        }),
      auto: () =>
        t(
          c.staging && c.ca === "letsencrypt"
            ? "services.wizard.review.cert_auto_staging"
            : "services.wizard.review.cert_auto",
          c.staging && c.ca === "letsencrypt"
            ? "{{authority}} (staging), requested once online"
            : "{{authority}}, requested once online",
          { authority },
        ),
      custom: () =>
        t("services.wizard.review.cert_custom", "Upload {{name}}", {
          name: c.name.trim(),
        }),
      none: () =>
        t(
          "services.wizard.review.cert_none",
          "None: HTTP only until a certificate is attached",
        ),
    }[c.mode]();
    row("certificate", t("services.wizard.step.certificate", "Certificate"), [
      el("span", "", certText),
    ]);

    const stateRow = el("div", "sn-rv-row");
    const badge = el("span", "badge rounded-pill bg-label-warning");
    badge.append(
      icon("bx-edit"),
      document.createTextNode(` ${t("status.draft", "Draft")}`),
    );
    const dd = el("dd");
    dd.append(
      badge,
      document.createTextNode(
        ` ${t("services.wizard.review.state_draft", "No traffic until you put it online")}`,
      ),
    );
    stateRow.append(
      el("dt", "", t("services.wizard.review.state", "State")),
      dd,
    );
    dl.append(stateRow);

    $("#sn-review-next span").textContent = landsInEasy()
      ? t(
          "services.wizard.review.opens_easy",
          "Once created, the draft opens in Easy mode on the steps of the templates you picked.",
        )
      : t(
          "services.wizard.review.opens_compose",
          "Once created, the draft opens in Compose.",
        );
  };

  // ---------------------------------------------------------------- Stepper and navigation
  const stepSub = (key) => {
    if (key === "service")
      return (
        nameList()[0] ||
        t("services.wizard.sub.service", "Name and destination")
      );
    if (key === "templates")
      return state.layers.length
        ? t(
            plural("services.wizard.sub.layer", state.layers.length),
            "{{count}} layers",
            { count: state.layers.length },
          )
        : t("services.wizard.sub.templates", "No template");
    if (key === "certificate")
      return t(`services.wizard.cert.${state.cert.mode}`, state.cert.mode);
    return t("services.wizard.sub.review", "Check and create");
  };

  const paintStepper = () => {
    const current = STEPS.indexOf(state.step);
    STEPS.forEach((key, index) => {
      const button = $(`#sn-step-${key}`);
      const bad =
        index <= state.max && index !== current && Boolean(stepProblem(key));
      button.classList.toggle("active", index === current);
      button.classList.toggle("done", index < current && !bad);
      button.classList.toggle("is-err", bad);
      if (index === current) button.setAttribute("aria-current", "step");
      else button.removeAttribute("aria-current");
      $(".sn-step-err", button).hidden = !bad;
      $(`[data-sn-sub="${key}"]`).textContent = stepSub(key);
    });
    $("#sn-prev").hidden = current === 0;
    $("#sn-next").hidden = current === STEPS.length - 1;
    $("#sn-create").hidden = current !== STEPS.length - 1;
  };

  const show = (key, announce) => {
    state.step = key;
    state.max = Math.max(state.max, STEPS.indexOf(key));
    $$("[data-sn-panel]").forEach((panel) => {
      panel.hidden = panel.dataset.snPanel !== key;
    });
    if (key === "certificate") renderCert();
    if (key === "review") renderReview();
    paintStepper();
    if (announce) {
      const heading = $(`#sn-h-${key}`);
      heading.tabIndex = -1;
      heading.focus({ preventScroll: false });
      live(
        t(
          "services.wizard.step_of",
          "Step {{current}} of {{total}}: {{name}}",
          {
            current: STEPS.indexOf(key) + 1,
            total: STEPS.length,
            name: heading.textContent,
          },
        ),
      );
    }
  };

  const focusProblem = (key) => {
    const target = {
      service: "#sn-names",
      certificate:
        state.cert.mode === "existing"
          ? "#sn-cert-pick"
          : !state.cert.name.trim()
            ? "#sn-cname"
            : !PEM_CERT.test(state.cert.pem)
              ? "#sn-pem"
              : "#sn-key",
    }[key];
    if (target) $(target).focus();
  };

  // Forward: every step on the way must be free of problems, the first one that is not opens. Back: always.
  const go = (key) => {
    const to = STEPS.indexOf(key);
    const from = STEPS.indexOf(state.step);
    for (let index = from; index < to; index += 1) {
      const step = STEPS[index];
      if (stepProblem(step)) {
        state.touched[step === "service" ? "names" : "cert"] = true;
        show(step, false);
        if (step === "service") showNameProblem();
        else renderCert();
        focusProblem(step);
        return false;
      }
    }
    show(key, true);
    return true;
  };

  // ---------------------------------------------------------------- Create
  const resultBox = () => $("#sn-result");

  const showResult = (variant, build) => {
    const box = resultBox();
    box.textContent = "";
    box.className = `sn-result alert alert-${variant}`;
    box.setAttribute("role", "alert");
    build(box);
    box.hidden = false;
    box.focus();
  };

  const targetName = (step, target) => {
    if (step === "upstream")
      return (byId(upstreams, target) || { name: target }).name;
    if (step === "redirect")
      return (byId(redirects, target) || { name: target }).name;
    if (step === "certificate")
      return (byId(certificates, target) || { name: target }).name;
    if (step === "templates")
      return target
        .split(" ")
        .map((id) => (byId(templates, id) || { name: id }).name)
        .join(" → ");
    return target;
  };

  const stepLine = (entry) => {
    const what = {
      service: () =>
        t(
          "services.wizard.result.what.service",
          "Create the draft {{target}}",
          { target: entry.target },
        ),
      upstream: () =>
        t(
          "services.wizard.result.what.upstream",
          "Attach the upstream {{target}}",
          { target: targetName("upstream", entry.target) },
        ),
      redirect: () =>
        t(
          "services.wizard.result.what.redirect",
          "Attach the redirect {{target}}",
          { target: targetName("redirect", entry.target) },
        ),
      certificate: () =>
        t(
          "services.wizard.result.what.certificate",
          "Attach the certificate {{target}}",
          { target: targetName("certificate", entry.target) },
        ),
      templates: () =>
        t(
          "services.wizard.result.what.templates",
          "Apply the template layers {{target}}",
          { target: targetName("templates", entry.target) },
        ),
    }[entry.step]();
    const mark = { done: "bx-check", failed: "bx-x", skipped: "bx-minus" }[
      entry.state
    ];
    const item = el("li", `sn-res-${entry.state}`);
    item.append(
      icon(mark),
      document.createTextNode(
        ` ${what}: ${t(`services.wizard.result.state.${entry.state}`, entry.state)}`,
      ),
    );
    if (entry.state === "failed" && entry.message)
      item.append(el("span", "sn-res-why", entry.message));
    return item;
  };

  const showPartial = (body) => {
    $("#sn-form").hidden = true;
    $("#sn-steps").hidden = true;
    state.created = true;
    showResult("warning", (box) => {
      box.append(
        el(
          "h2",
          "h5",
          t(
            "services.wizard.result.partial_title",
            "{{name}} was created as a draft, but part of its setup is missing",
            { name: body.service },
          ),
        ),
        el(
          "p",
          "",
          t(
            "services.wizard.result.partial_lead",
            "The draft exists and receives no traffic. Finish the setup from its page.",
          ),
        ),
      );
      const list = el("ul", "sn-res-list");
      body.steps.forEach((entry) => list.append(stepLine(entry)));
      box.append(list);
      const todo = (body.todo || []).map((pair) => pair[0]);
      const tab =
        todo.some((step) => step === "templates") &&
        !todo.some((step) => step !== "templates")
          ? "template"
          : "attachments";
      box.append(
        el(
          "p",
          "sn-res-finish",
          t(
            `services.wizard.result.finish_${tab}`,
            tab === "template"
              ? "Finish in the Template tab of the service."
              : "Finish in the Attachments tab of the service.",
          ),
        ),
      );
      const actions = el("div", "sn-res-actions");
      const open = el(
        "a",
        "btn btn-primary",
        t("services.wizard.result.open", "Open {{name}}", {
          name: body.service,
        }),
      );
      open.href = body.next;
      const back = el(
        "a",
        "btn btn-outline-secondary",
        t("services.wizard.result.back", "Back to the services"),
      );
      back.href = root.dataset.servicesUrl;
      actions.append(open, back);
      box.append(actions);
    });
    live(
      t(
        "services.wizard.result.partial_title",
        "{{name}} was created as a draft, but part of its setup is missing",
        { name: body.service },
      ),
    );
  };

  const showRefusal = (body, status) => {
    const reason = body && body.refusal;
    let text;
    if (reason === "stale") {
      text = t(
        "services.wizard.result.stale",
        "The configuration changed while you were filling this page. Nothing was created. Check the page and create the service again.",
      );
    } else if (reason === "unavailable") {
      text = t(
        "services.wizard.result.unavailable",
        "The API did not answer. Nothing was created. Try again.",
      );
    } else {
      text = t(
        "services.wizard.result.refused",
        "The service was not created: {{message}}",
        {
          message:
            (body && body.message) ||
            t("services.wizard.result.http", "The server answered {{code}}.", {
              code: status,
            }),
        },
      );
    }
    showResult("danger", (box) => box.append(el("p", "mb-0", text)));
  };

  const payload = () => {
    const c = state.cert;
    const certificate = { mode: c.mode };
    if (c.mode === "existing") certificate.id = c.id;
    if (c.mode === "auto")
      Object.assign(certificate, {
        ca: c.ca,
        staging: c.staging && c.ca === "letsencrypt",
      });
    if (c.mode === "custom")
      Object.assign(certificate, {
        name: c.name.trim(),
        pem: c.pem,
        key: c.key,
      });
    return {
      server_name: nameList().join(" "),
      upstream: state.up,
      redirects: state.rd,
      templates: state.layers,
      certificate,
    };
  };

  const create = async () => {
    if (state.busy || state.created || readonly) return;
    for (const step of STEPS.slice(0, -1)) {
      if (stepProblem(step)) {
        go(step === "service" ? "service" : step);
        return;
      }
    }
    state.busy = true;
    const button = $("#sn-create");
    button.disabled = true;
    $("span", button).textContent = t(
      "services.wizard.actions.creating",
      "Creating…",
    );
    resultBox().hidden = true;
    let response;
    let body = null;
    try {
      response = await fetch(root.dataset.createUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-Requested-With": "XMLHttpRequest",
          "X-CSRFToken": $("#sn-csrf").value,
        },
        body: JSON.stringify(payload()),
      });
      body = await response.json().catch(() => null);
    } catch (error) {
      // The request never reached the server, or its answer did not come back: nothing is known, so nothing is claimed.
      showResult("danger", (box) =>
        box.append(
          el(
            "p",
            "mb-0",
            t(
              "services.wizard.result.network",
              "The request did not complete, so it is not known whether the service was created. Check the services list before trying again.",
            ),
          ),
        ),
      );
    }
    state.busy = false;
    button.disabled = false;
    $("span", button).textContent = t(
      "services.wizard.actions.create",
      "Create draft",
    );
    if (!response) return;
    if (response.ok && body && body.outcome === "complete") {
      state.created = true;
      window.location.assign(body.next);
      return;
    }
    if (response.ok && body && body.outcome === "partial") {
      showPartial(body);
      return;
    }
    showRefusal(body, response.status);
  };

  // ---------------------------------------------------------------- Wiring
  const names = $("#sn-names");
  names.addEventListener("input", () => {
    state.names = names.value;
    if (state.touched.names) showNameProblem();
    paintStepper();
  });
  names.addEventListener("blur", () => {
    if (!state.names.trim()) return;
    state.touched.names = true;
    showNameProblem();
    paintStepper();
  });

  $("#sn-up-search").addEventListener("input", (event) =>
    filterOptions("#sn-up-list", event.target.value),
  );
  $("#sn-rd-search").addEventListener("input", (event) =>
    filterOptions("#sn-rd-list", event.target.value),
  );
  $("#sn-pick-search").addEventListener("input", (event) => {
    const needle = event.target.value.trim().toLowerCase();
    $$(".sn-pick-item").forEach((item) => {
      item.hidden = Boolean(needle) && !item.dataset.search.includes(needle);
    });
  });

  $("#sn-add-layer").addEventListener("click", (event) => {
    const picker = $("#sn-pick");
    picker.hidden = !picker.hidden;
    event.currentTarget.setAttribute("aria-expanded", String(!picker.hidden));
  });
  $("#sn-suggest-use").addEventListener("click", () => addLayer("medium"));

  $$('input[name="sn-cert-mode"]').forEach((input) =>
    input.addEventListener("change", () => {
      state.cert.mode = input.value;
      state.touched.cert = false;
      renderCert();
    }),
  );
  $$('input[name="sn-ca"]').forEach((input) =>
    input.addEventListener("change", () => {
      state.cert.ca = input.value;
      renderCert();
    }),
  );
  $("#sn-staging").addEventListener("change", (event) => {
    state.cert.staging = event.target.checked;
  });
  $("#sn-cert-pick").addEventListener("change", (event) => {
    state.cert.id = event.target.value;
    renderCert();
  });
  $("#sn-cert-suggest-use").addEventListener("click", (event) => {
    state.cert.id = event.currentTarget.dataset.id;
    renderCert();
    $("#sn-cert-pick").focus();
  });
  [
    ["sn-cname", "name"],
    ["sn-pem", "pem"],
    ["sn-key", "key"],
  ].forEach(([id, field]) =>
    $(`#${id}`).addEventListener("input", (event) => {
      state.cert[field] = event.target.value;
      if (state.touched.cert) renderCert();
      else paintStepper();
    }),
  );
  $$("[data-sn-file]").forEach((input) =>
    input.addEventListener("change", () => {
      const file = input.files && input.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        const target = $(`#${input.dataset.snFile}`);
        target.value = String(reader.result || "");
        target.dispatchEvent(new Event("input", { bubbles: true }));
        input.value = "";
      };
      reader.readAsText(file);
    }),
  );

  root.addEventListener("click", (event) => {
    const button = event.target.closest("[data-sn-go]");
    if (button && root.contains(button)) go(button.dataset.snGo);
  });
  $("#sn-prev").addEventListener("click", () =>
    go(STEPS[Math.max(0, STEPS.indexOf(state.step) - 1)]),
  );
  $("#sn-next").addEventListener("click", () =>
    go(STEPS[Math.min(STEPS.length - 1, STEPS.indexOf(state.step) + 1)]),
  );
  $("#sn-form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (state.step === "review") create();
    else $("#sn-next").click();
  });

  renderUpstreams();
  renderRedirects();
  renderLayers();
  afterServiceChange();
  (data.unavailable || []).forEach((family) => {
    const id = {
      upstreams: "sn-up-unavailable",
      redirects: "sn-rd-unavailable",
      templates: "sn-tpl-unavailable",
    }[family];
    if (id) $(`#${id}`).hidden = false;
  });
  show("service", false);
  if (!readonly) names.focus();
})();
