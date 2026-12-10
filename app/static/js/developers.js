"use strict";
/* API Docs page: a small request client for this app's own API. Uses $, $$ and toast. */

const tabBar = $(".wb-tabs");
const opened = [];        // IDs of the open request tabs
const results = {};       // page ID -> last response, as { body, head }
let language = "curl";

const pageFor = (id) => $$("[data-page]").find((p) => p.dataset.page === id);

/* ---- the request that a page describes ---- */

function describe(page) {
  let path = page.dataset.path;
  const query = new URLSearchParams();
  $$("[data-in]", page).forEach((field) => {
    const value = field.value.trim();
    if (field.dataset.in === "path") {
      path = path.replace(`{${field.name}}`, value ? encodeURIComponent(value) : `{${field.name}}`);
    } else if (value) {
      query.set(field.name, value);
    }
  });
  const headers = {};
  $$(".extra-header", page).forEach((row) => {
    const [name, value] = $$("input", row).map((input) => input.value.trim());
    if (name) headers[name] = value;
  });
  const area = $("textarea.body", page);
  if (area) headers["Content-Type"] = "application/json";
  const search = query.toString();
  return {
    method: page.dataset.method,
    url: `${location.origin}/api/v1${path}${search ? `?${search}` : ""}`,
    headers,
    body: area ? area.value.trim() : "",
  };
}

// Samples show a placeholder, so a real key is never copied into code by accident.
function sample({ method, url, headers, body }) {
  const all = { "X-API-Key": "YOUR_API_KEY", ...headers };
  const shell = (text) => `'${text.replaceAll("'", "'\\''")}'`;
  const php = (text) => `'${text.replaceAll("\\", "\\\\").replaceAll("'", "\\'")}'`;
  const object = JSON.stringify(all, null, 2).replaceAll("\n", "\n    ");
  if (language === "curl") {
    return [`curl -X ${method} ${shell(url)}`,
      ...Object.entries(all).map(([k, v]) => `  -H ${shell(`${k}: ${v}`)}`),
      ...(body ? [`  -d ${shell(body)}`] : [])].join(" \\\n");
  }
  if (language === "python") {
    return `import requests

response = requests.request(
    "${method}",
    ${JSON.stringify(url)},
    headers=${object},${body ? `\n    data=${JSON.stringify(body)}.encode(),` : ""}
    timeout=10,
)
print(response.status_code, response.text)`;
  }
  if (language === "js") {
    return `// Run on your server (Node 18 or later), not in the visitor's browser.
const response = await fetch(${JSON.stringify(url)}, {
  method: "${method}",
  headers: ${JSON.stringify(all, null, 2).replaceAll("\n", "\n  ")},${body ? `\n  body: ${JSON.stringify(body)},` : ""}
});
console.log(response.status, await response.text());`;
  }
  return `<?php
$context = stream_context_create(['http' => [
    'method'        => '${method}',
    'header'        => [${Object.entries(all).map(([k, v]) => php(`${k}: ${v}`)).join(", ")}],${body ? `\n    'content'       => ${php(body)},` : ""}
    'ignore_errors' => true,
]]);
echo file_get_contents(${php(url)}, false, $context);`;
}

function refresh(page) {
  if (!page.classList.contains("wb-request")) return;
  const request = describe(page);
  $(".url", page).value = request.url;
  $(".snippet", page).textContent = sample(request);
  $$("[data-lang]", page).forEach((b) => b.classList.toggle("active", b.dataset.lang === language));
}

/* ---- tabs ---- */

function showPane(page, name) {
  $$("[data-pane]", page).forEach((b) => b.setAttribute("aria-selected", String(b.dataset.pane === name)));
  $$("[data-panel-name]", page).forEach((p) => { p.hidden = p.dataset.panelName !== name; });
  refresh(page);
}

function drawTabs(current) {
  tabBar.replaceChildren(...opened.map((id) => {
    const item = $$("[data-open]").find((b) => b.dataset.open === id);
    const tab = document.createElement("div");
    tab.className = "wb-tab" + (id === current ? " active" : "");
    const open = document.createElement("button");
    open.type = "button";
    open.dataset.open = id;
    if (item.dataset.method) {
      const verb = document.createElement("b");
      verb.className = `verb ${item.dataset.method.toLowerCase()}`;
      verb.textContent = item.dataset.method === "DELETE" ? "DEL" : item.dataset.method;
      open.append(verb);
    }
    open.append(item.dataset.label);
    const close = document.createElement("button");
    close.type = "button";
    close.dataset.close = id;
    close.setAttribute("aria-label", `Close ${item.dataset.label}`);
    close.textContent = "×";
    tab.append(open, close);
    return tab;
  }));
}

function openPage(id) {
  const page = pageFor(id) || pageFor("overview");
  const current = page.dataset.page;
  if (!opened.includes(current)) opened.push(current);
  $$("[data-page]").forEach((p) => { p.hidden = p !== page; });
  $$(".wb-item").forEach((b) => b.classList.toggle("active", b.dataset.open === current));
  drawTabs(current);
  refresh(page);
  history.replaceState(null, "", `#${current}`);
}

function closeTab(id) {
  const index = opened.indexOf(id);
  const wasShown = !pageFor(id).hidden;
  opened.splice(index, 1);
  const shown = $$("[data-page]").find((p) => !p.hidden);
  if (wasShown) openPage(opened[Math.max(0, index - 1)] || "overview");
  else drawTabs(shown.dataset.page);
}

/* ---- response ---- */

const localTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "medium" });

// Colour JSON by building text nodes, so nothing from a response is read as HTML.
function colour(element, text) {
  const pattern = /("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d+)?/g;
  const parts = [];
  let last = 0;
  for (const match of text.matchAll(pattern)) {
    parts.push(text.slice(last, match.index));
    const span = document.createElement("span");
    span.className = match[1] ? (match[2] ? "j-key" : "j-text") : match[3] ? "j-word" : "j-number";
    span.textContent = match[1] || match[0];
    // Times arrive in UTC. The local time is drawn by CSS, so Copy still gives the raw answer.
    const time = match[1] && match[1].match(/^"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)"$/);
    if (time) span.dataset.local = `${localTime.format(new Date(time[1]))} your time`;
    parts.push(span, match[2] || "");
    last = match.index + match[0].length;
  }
  parts.push(text.slice(last));
  element.replaceChildren(...parts);
}

function showResponse(page, view) {
  const result = results[page.dataset.page];
  const code = $(".live", page);
  if (view === "head") code.textContent = result.head;
  else colour(code, result.body);
  $$("[data-view-response]", page).forEach((b) => b.classList.toggle("active", b.dataset.viewResponse === view));
}

async function send(page) {
  const missing = $$("[data-in][required]", page).find((field) => !field.value.trim());
  if (missing) { showPane(page, "params"); missing.focus(); return toast(`Fill in ${missing.name}.`, true); }
  const { method, url, headers, body } = describe(page);
  if (body) {
    try { JSON.parse(body); } catch { showPane(page, "body"); return toast("The body is not valid JSON.", true); }
  }
  const runAs = $("#run-as");
  if (method === "DELETE") {
    const warning = runAs.value ? `This really removes the channel from ${runAs.selectedOptions[0].text}.`
      : "This really deletes the channel, for you and for every client.";
    if (!confirm(`${warning} Continue?`)) return;
  }
  // The owner's copy of the API needs no key; the address shown is what clients call.
  const target = url.replace("/api/v1/", "/api/try/");
  const auth = runAs.value ? { "X-Test-Client": runAs.value } : {};

  const button = $(".url-bar button", page);
  button.disabled = true;
  button.textContent = "Sending…";
  const status = $(".status-code", page);
  const started = performance.now();
  let text = "";
  let head = "";
  try {
    const response = await fetch(target, { method, headers: { ...headers, ...auth }, body: body || null });
    text = await response.text();
    head = [...response.headers].map(([k, v]) => `${k}: ${v}`).join("\n");
    status.textContent = `${response.status} ${response.statusText}`;
    status.className = `status-code ${response.ok ? "ok" : "fail"}`;
  } catch (error) {
    text = `Request failed: ${error.message}`;
    status.textContent = "Failed";
    status.className = "status-code fail";
  }
  const bytes = new TextEncoder().encode(text).length;
  $(".took", page).textContent = `${Math.round(performance.now() - started)} ms`;
  $(".size", page).textContent = bytes < 1024 ? `${bytes} B` : `${(bytes / 1024).toFixed(1)} KB`;
  try { text = JSON.stringify(JSON.parse(text), null, 2); } catch { /* not JSON */ }
  results[page.dataset.page] = { body: text || "(no content)", head };
  $(".response-empty", page).hidden = true;
  $(".response pre", page).hidden = false;
  $(".response-head .chips-tabs", page).hidden = false;
  showResponse(page, "body");
  button.disabled = false;
  button.textContent = "Send";
}

/* ---- events ---- */

function addHeader(page) {
  const row = document.createElement("tr");
  row.className = "extra-header";
  for (const label of ["Header name", "Header value"]) {
    const input = document.createElement("input");
    input.type = "text";
    input.placeholder = label;
    input.setAttribute("aria-label", label);
    const cell = document.createElement("td");
    cell.append(input);
    row.append(cell);
  }
  const cell = document.createElement("td");
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "link-btn";
  remove.textContent = "Remove";
  remove.addEventListener("click", () => { row.remove(); refresh(page); });
  cell.append(remove);
  row.append(cell);
  $(".header-rows", page).append(row);
}

document.addEventListener("click", async (event) => {
  const close = event.target.closest("[data-close]");
  if (close) return closeTab(close.dataset.close);
  const open = event.target.closest("[data-open]");
  if (open) return openPage(open.dataset.open);
  const page = event.target.closest("[data-page]");
  if (!page) return;
  const pane = event.target.closest("[data-pane]");
  if (pane) showPane(page, pane.dataset.pane);
  const lang = event.target.closest("[data-lang]");
  if (lang) { language = lang.dataset.lang; refresh(page); }
  const view = event.target.closest("[data-view-response]");
  if (view) showResponse(page, view.dataset.viewResponse);
  if (event.target.closest("[data-add-header]")) addHeader(page);
  const copy = event.target.closest("[data-copy]");
  if (copy) {
    try {
      await navigator.clipboard.writeText($(`.${copy.dataset.copy}`, page).textContent);
      toast("Copied.");
    } catch {
      toast("Select the text and copy it.", true);  // clipboard needs https or localhost
    }
  }
});
document.addEventListener("input", (event) => {
  if (event.target.id === "endpoint-search") {
    const term = event.target.value.trim().toLowerCase();
    $$(".wb-item[data-search]").forEach((b) => { b.hidden = !b.dataset.search.includes(term); });
    return;
  }
  const page = event.target.closest(".wb-request");
  if (page) refresh(page);
});
document.addEventListener("submit", (event) => {
  event.preventDefault();
  send(event.target.closest("[data-page]"));
});

$$("[data-base]").forEach((el) => { el.textContent = `${location.origin}/api/v1`; });
$$(".wb-request").forEach((page) => {
  // Start on the tab that needs filling in.
  showPane(page, $("textarea.body", page) ? "body" : "params");
});
openPage(location.hash.slice(1) || "overview");
