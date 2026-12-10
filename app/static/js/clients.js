"use strict";
/* Clients page. Uses $, $$, api, errorText and toast from app.js. */

const keyDialog = $("#key-dialog");
const clientDialog = $("#client-dialog");
const clientForm = $("#client-form");
let editing = null;  // the client's ID while editing, null while creating

function send(url, method, data) {
  const options = { method };
  if (data) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(data);
  }
  return api(url, options);
}

// Run one change. Returns the result when it worked, otherwise says why not.
async function attempt(button, url, method, data) {
  button.disabled = true;
  try {
    const result = await send(url, method, data);
    if (result.ok) return result;
    toast(errorText(result), true);
  } catch {
    toast("Could not reach the server.", true);
  }
  button.disabled = false;
  return null;
}

async function change(button, url, method, data) {
  if (await attempt(button, url, method, data)) location.reload();
}

function showKey(result) {
  $("[data-key-name]").textContent = result.name;
  $("[data-key-value]").value = result.api_key;
  keyDialog.showModal();  // the page reloads when it closes
}

function openForm(card) {
  clientForm.reset();
  editing = card ? card.dataset.client : null;
  $("[data-form-title]").textContent = card ? "Edit client" : "Add client";
  $("[data-form-submit]").textContent = card ? "Save changes" : "Create client";
  $("[data-form-submit]").disabled = false;
  if (card) {
    clientForm.elements.name.value = card.dataset.name;
    clientForm.elements.max_channels.value = card.dataset.limit;
  }
  clientDialog.showModal();
}

// Which client's channels are open is kept in the address, so it survives the reload.
function openPanel(card, open) {
  $(".client-panel", card).hidden = !open;
  $("[data-client-action=channels]", card).setAttribute("aria-expanded", String(open));
  history.replaceState(null, "", open ? `#${card.id}` : location.pathname);
}

document.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  const button = $("button[type=submit]", form);
  const values = Object.fromEntries(new FormData(form));
  if (form.matches(".client-assign")) {
    const card = form.closest("[data-client]");
    return change(button, `/api/clients/${card.dataset.client}/channels`, "POST", values);
  }
  values.max_channels = Number(values.max_channels);  // an empty box gives 0: unlimited
  if (editing) return change(button, `/api/clients/${editing}`, "PATCH", values);
  const result = await attempt(button, "/api/clients", "POST", values);
  if (result) { clientDialog.close(); showKey(result.body); }
});

document.addEventListener("click", async (event) => {
  if (event.target.closest("[data-dialog-close]")) clientDialog.close();
  if (event.target.closest("[data-key-close]")) keyDialog.close();
  if (event.target.closest("[data-key-copy]")) {
    const field = $("[data-key-value]");
    try {
      await navigator.clipboard.writeText(field.value);
      $("[data-key-copy]").textContent = "Copied ✓";  // a toast would sit behind the dialog
    } catch {
      field.select();  // clipboard needs https or localhost
    }
  }
  const button = event.target.closest("[data-client-action]");
  if (!button) return;
  const action = button.dataset.clientAction;
  if (action === "new") return openForm(null);
  const card = button.closest("[data-client]");
  const { client, name, active } = card.dataset;
  const base = `/api/clients/${client}`;
  const menu = button.closest("details");
  if (menu) menu.open = false;

  if (action === "channels") {
    openPanel(card, $(".client-panel", card).hidden);
  } else if (action === "edit") {
    openForm(card);
  } else if (action === "toggle") {
    change(button, base, "PATCH", { active: active !== "true" });
  } else if (action === "key") {
    if (!confirm(`Give ${name} a new key? Their old key stops working at once.`)) return;
    const result = await attempt(button, `${base}/key`, "POST");
    if (result) showKey(result.body);
  } else if (action === "delete") {
    if (confirm(`Delete ${name}? Their key stops working and their channel list is removed.`)) {
      change(button, base, "DELETE");
    }
  } else if (action === "unassign") {
    if (confirm(`Remove ${button.dataset.channelName} from ${name}?`)) {
      change(button, `${base}/channels/${button.dataset.channel}`, "DELETE");
    }
  }
});

keyDialog.addEventListener("close", () => location.reload());

const opened = $$("[data-client]").find((card) => `#${card.id}` === location.hash);
if (opened) openPanel(opened, true);
