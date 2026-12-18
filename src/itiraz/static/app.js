import { TEXTS } from "./texts.js";

const $ = (id) => document.getElementById(id);
const state = { token: null, officer: null, policies: {}, names: {}, seen: -1, busy: false, trace: [], brain: "offline", audit: null };


// The saved choice, otherwise the browser's language. `t` holds the texts of the current one.
let lang = localStorage.getItem("lang") ?? (navigator.language.startsWith("tr") ? "tr" : "en");
let t = TEXTS[lang];
const locale = () => (lang === "tr" ? "tr-TR" : "en-GB");
const dateTime = (value) => new Date(value).toLocaleString(locale(), { dateStyle: lang === "tr" ? "short" : "medium", timeStyle: "short" });
const country = (code) => new Intl.DisplayNames(lang, { type: "region" }).of(code);

/** Build an element. Text always goes through textContent, so nothing from the server is parsed as HTML. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node[key] = value;
    else if (key === "class") node.className = value ?? "";
    else if (value !== undefined && value !== false) node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
}

async function api(path, { body, token } = {}) {
  const response = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: { "Accept-Language": lang, ...(body && { "Content-Type": "application/json" }), ...(token && { Authorization: `Bearer ${token}` }) },
    body: body && JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : t.failed);
  return data;
}

let toastTimer;
function toast(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, 5000);
}

/** "MVZ-5464.15" is an article of the law, "PRS-02.1" a clause of the bank's own procedure. */
function sourceName(id) {
  const [kind, rest] = [id.slice(0, 3), id.slice(4)];
  return kind === "MVZ" ? t.law(...rest.split(".")) : t.procedure(rest);
}

function sources(ids, label = t.source) {
  if (!ids?.length) return null;
  const links = ids.map((id) => el("button", { type: "button", class: "cite", onclick: () => showClause(id) }, sourceName(id)));
  return el("p", { class: "sources" }, label, ...links.flatMap((link, i) => (i ? [", ", link] : [link])));
}

function showClause(id) {
  const clause = state.policies[id];
  if (!clause) return;
  $("clause-id").textContent = `${clause.document}, ${id}`;
  $("clause-title").textContent = clause.title;
  $("clause-text").textContent = clause.text;
  $("clause").showModal();
}

// -- customer ---------------------------------------------------------------------------------------

function choice(option) {
  const pick = () => send({ selection: { kind: option.kind, id: option.id } }, option.label);
  const parts = option.kind === "transaction" ? option.label.split(", ") : [];
  if (parts.length < 3) return el("button", { type: "button", onclick: pick }, el("b", {}, option.label));
  const when = parts.pop(), sum = parts.pop();
  return el("button", { type: "button", onclick: pick }, el("b", {}, parts.join(", ")), el("span", {}, sum), el("span", { class: "sub" }, when));
}

function choices(options) {
  if (options[0].kind !== "confirm") return el("div", { class: "options" }, ...options.map(choice));
  return el("div", { class: "confirm" }, ...options.map((o, i) =>
    el("button", { type: "button", class: i ? "secondary" : "primary", onclick: () => send({ selection: { kind: o.kind, id: o.id } }, o.label) }, o.label)));
}

const ownMessage = (text) => el("div", { class: "msg" }, el("strong", {}, $("customer").selectedOptions[0].textContent), text);

function message(entry, latest) {
  if (entry.role === "customer") return ownMessage(entry.text);
  return el("div", { class: entry.notice ? "msg notice" : "msg" },
    el("strong", {}, entry.notice ? t.decisionNotice : t.assistant),
    entry.text, sources(entry.citations), latest && entry.options?.length ? choices(entry.options) : null);
}

function drawChat(history) {
  const chat = $("chat");
  if (history.length) {
    chat.replaceChildren(...history.map((entry, i) => message(entry, i === history.length - 1)));
  } else {
    chat.replaceChildren(el("div", { class: "welcome" },
      el("p", {}, t.welcome),
      el("h3", {}, t.examplesHead),
      el("div", { class: "options" }, ...t.examples.map((text) => el("button", { type: "button", onclick: () => send({ message: text }, text) }, text)))));
  }
  chat.scrollTop = chat.scrollHeight;
  state.seen = history.length;
}

async function refreshChat(force = false) {
  const token = state.token;
  const history = await api("/api/conversation", { token });
  if (token === state.token && !state.busy && (force || history.length !== state.seen)) drawChat(history);
}

async function send(body, shown) {
  if (state.busy) return;
  state.busy = true;
  $("send").disabled = true;
  const chat = $("chat");
  chat.querySelector(".welcome")?.remove();
  chat.querySelectorAll(".options, .confirm").forEach((c) => c.remove());
  const pending = el("div", { class: "msg thinking" }, el("strong", {}, t.assistant), t.thinking);
  chat.append(ownMessage(shown), pending);
  chat.scrollTop = chat.scrollHeight;
  try {
    const turn = await api("/api/chat", { body, token: state.token });
    state.trace = turn.trace;
    drawTrace();
  } catch (error) {
    toast(error.message);
    if (body.message && !$("message").value) $("message").value = body.message;
  } finally {
    state.busy = false;
    $("send").disabled = false;
    await refreshChat(true).catch(() => pending.remove());
    refreshOfficer();
  }
}

// -- officer ----------------------------------------------------------------------------------------

const cases = { key: null, list: [], picked: null, known: new Set(), notes: new Map() };

const facts = (rows) => el("dl", { class: "facts" }, ...rows.filter(Boolean).flatMap(([label, value, tone]) =>
  [el("dt", {}, label), el("dd", { class: tone }, value)]));

function decision(c) {
  if (c.status !== "pending") {
    return el("section", { class: "decision" },
      el("h4", { class: c.status }, t.status[c.status]),
      facts([
        [t.decided.date, dateTime(c.decided_at)],
        [t.decided.by, c.officer.split(":").pop()],
        c.dispute_id && [t.decided.record, c.dispute_id],
        c.status === "approved" && c.decision.block_card && [t.decided.card, t.cardClosed(c.transaction.card_last4)],
        c.officer_note && [t.decided.note, c.officer_note],
      ]));
  }
  const id = `note-${c.case_id}`;
  const note = el("input", { type: "text", id, maxlength: "500" });
  note.value = cases.notes.get(c.case_id) ?? "";
  note.oninput = () => cases.notes.set(c.case_id, note.value);
  const decide = (approve) => async () => {
    part.querySelectorAll("button, input").forEach((n) => { n.disabled = true; });
    try {
      const result = await api(`/api/ops/cases/${encodeURIComponent(c.case_id)}/decision`, { token: state.officer, body: { approve, note: note.value } });
      if (result.status === "failed") toast(t.couldNot(c.case_id, result.error));
      cases.notes.delete(c.case_id);
    } catch (error) { toast(error.message); }
    cases.key = null;
    await Promise.all([refreshOfficer(), refreshChat()]);
  };
  const part = el("section", { class: "decision" },
    el("label", { for: id }, t.note),
    el("div", { class: "line" }, note,
      el("button", { type: "button", class: "primary", onclick: decide(true) }, t.approve),
      el("button", { type: "button", class: "secondary", onclick: decide(false) }, t.reject)),
    c.decision.block_card ? el("p", { class: "note" }, t.willBlock(c.transaction.card_last4)) : null);
  return part;
}

function file(c) {
  const tx = c.transaction;
  const channel = t.channel[tx.channel] ?? tx.channel;
  const unverified = tx.auth_method === "none" && tx.channel === "ecommerce";
  return el("article", { class: "file", "aria-label": `${c.case_id} ${tx.merchant}` },
    el("div", { class: "file-head" }, el("h3", {}, tx.merchant), el("span", { class: "sum" }, tx.amount[lang])),
    el("div", { class: "columns" },
      facts([
        [t.facts.date, dateTime(tx.occurred_at)],
        [t.facts.card, `•••• ${tx.card_last4}`],
        [t.facts.channel, tx.country === "TR" ? channel : `${channel}, ${country(tx.country)}`],
        [t.facts.auth, t.auth[tx.auth_method] ?? tx.auth_method, unverified ? "flag" : undefined],
        [t.facts.customer, `${c.customer.name}, ${c.customer.id}`],
      ]),
      facts([
        [t.facts.reason, t.reasons[c.reason] ?? c.reason],
        c.customer_note && [t.facts.statement, c.customer_note],
        [t.facts.assessment, c.decision.explanation[lang]],
        [t.facts.source, sources(c.decision.citations, "")],
        [t.facts.rule, c.decision.rule.split("-")[0]],
      ])),
    decision(c));
}

function drawCases() {
  const { list, picked } = cases;
  const waiting = list.filter((c) => c.status === "pending").length;
  $("queue-note").textContent = waiting ? t.waiting(waiting) : "";
  $("count-tab").textContent = waiting ? ` (${waiting})` : "";
  const pick = (id) => () => { cases.picked = id; drawCases(); };
  $("cases").replaceChildren(...(list.length ? list.map((c) =>
    el("tr", { class: c.case_id === picked ? "row picked" : "row", onclick: pick(c.case_id) },
      el("td", {}, el("button", { type: "button", "aria-pressed": String(c.case_id === picked) }, c.case_id)),
      el("td", { class: "extra" }, c.customer.name), el("td", { class: "extra" }, c.transaction.merchant),
      el("td", { class: "num" }, c.transaction.amount[lang]), el("td", { class: c.status }, t.status[c.status])))
    : [el("tr", {}, el("td", { class: "none", colspan: "5" }, t.noCases))]));
  const current = list.find((c) => c.case_id === picked);
  $("detail").replaceChildren(...(current ? [file(current)] : []));
}

function updateCases(list) {
  const key = JSON.stringify(list.map((c) => [c.case_id, c.status]));
  if (key === cases.key) return;
  cases.key = key;
  // A new application is selected by itself, unless the officer is in the middle of writing a note.
  const fresh = list.find((c) => c.status === "pending" && !cases.known.has(c.case_id));
  if (fresh && !cases.notes.get(cases.picked)) cases.picked = fresh.case_id;
  if (!list.some((c) => c.case_id === cases.picked)) cases.picked = list[0]?.case_id ?? null;
  cases.known = new Set(list.map((c) => c.case_id));
  cases.list = list;
  drawCases();
}

function drawTrace() {
  $("trace").parentElement.hidden = !state.trace.length;
  $("trace").replaceChildren(...state.trace.map((step) => {
    const title = step.title[lang].replace(/^([^:]+: )(\w+)$/, (whole, lead, unit) => (t.units[unit] ? lead + t.units[unit] : whole));
    const detail = Object.entries(step.detail).map(([k, v]) => `${k}=${Array.isArray(v) ? v.join(",") : v}`).join("  ");
    return el("tr", {}, el("td", {}, t.units[step.agent] ?? step.agent),
      el("td", {}, title.replace(/^([^:]+: R\d+)-.*/, "$1"),
        detail ? el("span", { class: "call" }, detail) : null,
        ...step.tools.map((call) => el("span", { class: call.ok ? "call" : "call refused" },
          `MCP ${call.tool}(${Object.entries(call.arguments ?? {}).map(([k, v]) => `${k}=${v}`).join(", ")}) ${call.ok ? t.callOk : call.error}`))),
      el("td", { class: "num" }, `${step.ms.toLocaleString(locale())} ms`));
  }));
}

function drawAudit() {
  const { intact, broken_at, entries } = state.audit;
  $("chain").textContent = !entries.length ? t.noRecords : intact ? t.chainOk : t.chainBroken(broken_at);
  $("chain").classList.toggle("broken", !intact);
  $("audit").parentElement.hidden = !entries.length;
  $("audit").replaceChildren(...entries.map((e) => {
    const [role, id] = e.actor.split(":"), ok = e.result === "ok";
    return el("tr", {},
      el("td", {}, new Date(e.at).toLocaleTimeString(locale())),
      el("td", {}, role === "officer" ? t.byOfficer(id) : t.byAssistant(state.names[id] ?? id)),
      el("td", {}, t.actions[e.action] ?? e.action),
      el("td", { class: ok ? undefined : "flag" }, ok ? t.ok : t.refused(e.result)),
      el("td", { class: "extra", title: e.hash }, e.hash.slice(0, 12)));
  }));
}

async function refreshOfficer() {
  try {
    const [list, audit] = await Promise.all([api("/api/ops/cases", { token: state.officer }), api("/api/ops/audit", { token: state.officer })]);
    updateCases(list);
    state.audit = audit;
    drawAudit();
  } catch { /* the next poll tries again */ }
}

// -- start ------------------------------------------------------------------------------------------

async function signIn(customerId) {
  state.token = (await api("/api/demo/session", { body: { customer_id: customerId } })).token;
  state.trace = [];
  drawTrace();
  await refreshChat(true);
}

/** Switch the page. Messages already written stay in the language they were written in. */
async function speak(next) {
  lang = next;
  t = TEXTS[lang];
  document.documentElement.lang = lang;
  document.title = t.title;
  document.querySelectorAll("[data-t]").forEach((n) => { n.textContent = t[n.dataset.t]; });
  document.querySelectorAll("[data-label]").forEach((n) => n.setAttribute("aria-label", t[n.dataset.label]));
  document.querySelectorAll("[data-placeholder]").forEach((n) => { n.placeholder = t[n.dataset.placeholder]; });
  document.querySelectorAll(".languages button").forEach((b) => b.setAttribute("aria-pressed", String(b.lang === lang)));
  $("model").textContent = state.brain === "offline" ? t.modelOff : t.modelOn(state.brain);
  drawCases();
  drawTrace();
  if (state.audit) drawAudit();
  state.policies = await api("/api/policies");
  if (state.token) await refreshChat(true);
}

async function start() {
  const [health, customers, officer] = await Promise.all([
    api("/health"), api("/api/demo/customers"), api("/api/demo/officer", { body: {} })]);
  state.brain = health.brain;
  state.officer = officer.token;
  state.names = Object.fromEntries(customers.map((c) => [c.id, c.name]));
  $("customer").replaceChildren(...customers.map((c) => el("option", { value: c.id }, c.name)));
  await speak(lang);
  await signIn(customers[0].id);
  await refreshOfficer();
  setInterval(() => { refreshChat().catch(() => {}); refreshOfficer(); }, 4000);
}

$("customer").onchange = (event) => signIn(event.target.value).catch((error) => toast(error.message));
$("composer").onsubmit = (event) => {
  event.preventDefault();
  const text = $("message").value.trim();
  if (!text || state.busy) return;
  $("message").value = "";
  $("message").style.height = "";
  send({ message: text }, text);
};
$("message").onkeydown = (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); $("composer").requestSubmit(); }
};
$("message").oninput = (event) => { event.target.style.height = "auto"; event.target.style.height = `${event.target.scrollHeight + 2}px`; };
$("reset").onclick = async () => {
  try {
    await api("/api/demo/reset", { token: state.officer, body: {} });
    Object.assign(cases, { key: null, list: [], picked: null, known: new Set(), notes: new Map() });
    await signIn($("customer").value);
    await refreshOfficer();
    toast(t.resetDone);
  } catch (error) { toast(error.message); }
};
document.querySelectorAll(".languages button").forEach((button) => {
  button.onclick = () => {
    localStorage.setItem("lang", button.lang);
    speak(button.lang).catch((error) => toast(error.message));
  };
});
document.querySelectorAll("[data-go]").forEach((button) => {
  button.onclick = () => {
    document.body.dataset.view = button.dataset.go;
    document.querySelectorAll("[data-go]").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
  };
});
const tabs = [...document.querySelectorAll("[role=tab]")];
function openTab(tab) {
  tabs.forEach((t) => {
    t.setAttribute("aria-selected", String(t === tab));
    t.tabIndex = t === tab ? 0 : -1;
    $(t.getAttribute("aria-controls")).hidden = t !== tab;
  });
}
tabs.forEach((tab, i) => {
  tab.onclick = () => openTab(tab);
  tab.onkeydown = (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    const next = tabs[(i + 1) % tabs.length];
    openTab(next);
    next.focus();
  };
});

start().catch((error) => toast(error.message));
