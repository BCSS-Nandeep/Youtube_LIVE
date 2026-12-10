"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const POLL_MS = 30000;
const WATCH_MS = 20000;

function toast(message, isError = false) {
  const el = document.createElement("div");
  el.className = "toast" + (isError ? " error" : "");
  el.textContent = message;
  $("#toasts").append(el);
  setTimeout(() => el.remove(), 6000);
}

async function api(url, options = {}) {
  const response = await fetch(url, options);
  const body = response.status === 204 ? null : await response.json().catch(() => null);
  return { ok: response.ok, status: response.status, body };
}

function errorText(result) {
  const detail = result.body && result.body.detail;
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join("; ");
  return detail || `Request failed (HTTP ${result.status}).`;
}

function elapsed(iso) {
  const minutes = Math.max(0, Math.floor((Date.now() - new Date(iso)) / 60000));
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
  const days = Math.floor(minutes / 1440);
  return `${days.toLocaleString("en-US")} day${days === 1 ? "" : "s"}`;
}

function showElapsed(root = document) {
  $$("time[data-ago]", root).forEach((el) => {
    el.textContent = elapsed(el.dateTime);
    el.title = new Date(el.dateTime).toLocaleString();
  });
}

function localiseTimes(root = document) {
  showElapsed(root);
  const format = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
  $$("time[data-local]", root).forEach((el) => {
    el.textContent = format.format(new Date(el.dateTime));
  });
}

/* ---- tabs, search, channel filter ---- */

function applyFilters() {
  const search = $("#search");
  if (!search) return;
  const term = search.value.trim().toLowerCase();
  const channel = $("#channel-filter").value;
  const tabbed = Boolean($("[data-tab]"));
  const tab = (tabbed && location.hash.slice(1)) || "live";
  const labels = { live: "Live Now", upcoming: "Upcoming", ended: "Ended", unknown: "Unknown" };

  $$("[data-panel]").forEach((panel) => {
    let visible = 0;
    $$(".card", panel).forEach((card) => {
      const show = card.dataset.search.includes(term) && (!channel || card.dataset.channel === channel);
      card.hidden = !show;
      if (show) visible += 1;
    });
    const empty = $(".empty", panel);
    empty.hidden = visible > 0;
    if (Number(panel.dataset.count) > 0) empty.textContent = "No streams match your filters.";
    panel.hidden = panel.dataset.panel !== tab;
    const button = $(`[data-tab="${panel.dataset.panel}"]`);
    if (!button) return;
    button.hidden = panel.dataset.panel === "unknown" && panel.dataset.count === "0" && tab !== "unknown";
    button.textContent = `${labels[panel.dataset.panel]} (${visible})`;
    button.setAttribute("aria-selected", String(panel.dataset.panel === tab));
  });
}

/* ---- re-fetch the server-rendered page and swap the live regions ---- */

async function reloadRegions() {
  const response = await fetch(location.pathname, { headers: { Accept: "text/html" } });
  if (!response.ok) return;
  const doc = new DOMParser().parseFromString(await response.text(), "text/html");
  $$("[data-region]").forEach((region) => {
    const fresh = doc.getElementById(region.id);
    if (!fresh) return;
    const scrolls = $$(".stream-list", region).map((el) => el.scrollTop);
    region.replaceChildren(...fresh.childNodes);
    localiseTimes(region);
    applyFilters();
    $$(".stream-list", region).forEach((el, i) => { el.scrollTop = scrolls[i] || 0; });
  });
  const select = $("#channel-filter");
  const freshSelect = doc.getElementById("channel-filter");
  if (select && freshSelect) {
    const chosen = select.value;
    select.replaceChildren(...freshSelect.childNodes);
    select.value = [...select.options].some((o) => o.value === chosen) ? chosen : "";
    applyFilters();
  }
}

/* ---- actions ---- */

async function refreshChannel(id) {
  const result = await api(`/api/channels/${id}/refresh`, { method: "POST" });
  if (result.status === 429) return { skipped: true, message: errorText(result) };
  if (!result.ok) return { failed: true, message: errorText(result) };
  return { failed: result.body.status === "error", message: result.body.message };
}

async function refreshAll(button) {
  button.disabled = true;
  button.classList.add("busy");
  const label = $("span", button);
  try {
    const list = await api("/api/channels");
    if (!list.ok) throw new Error(errorText(list));
    if (!list.body.length) return toast("Add a channel first.");
    let failed = 0;
    let skipped = 0;
    for (const [index, channel] of list.body.entries()) {
      label.textContent = `Refreshing ${index + 1}/${list.body.length}`;
      const outcome = await refreshChannel(channel.id);
      if (outcome.failed) { failed += 1; toast(`${channel.name}: ${outcome.message}`, true); }
      if (outcome.skipped) skipped += 1;
    }
    await reloadRegions();
    if (skipped === list.body.length) toast("Everything was checked moments ago.");
    else if (!failed) toast("Refresh complete.");
  } catch (error) {
    toast(error.message || "Refresh failed.", true);
  } finally {
    button.disabled = false;
    button.classList.remove("busy");
    label.textContent = "Refresh now";
  }
}

async function addChannels(form) {
  // Commas separate entries; spaces only separate URLs, so "Sky News" stays one name.
  const urls = $("#urls", form).value.split(/[,\n]+|\s+(?=https?:|@|www\.|youtube\.com)/)
    .map((v) => v.trim()).filter(Boolean);
  if (!urls.length) return;
  const button = $("button[type=submit]", form);
  const spinner = $(".spinner", form);
  const list = $("#add-results", form);
  button.disabled = true;
  spinner.hidden = false;
  list.replaceChildren();
  try {
    const result = await api("/api/channels", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ urls }),
    });
    if (!result.body || !result.body.results) throw new Error(errorText(result));
    for (const item of result.body.results) {
      const li = document.createElement("li");
      li.className = item.ok ? "ok" : "fail";
      li.textContent = item.ok
        ? `Added ${item.channel.name}. ${item.warning || ""}`.trim()
        : `${item.input}: ${item.error}`;
      list.append(li);
    }
    if (result.body.results.every((r) => r.ok)) form.reset();
    await reloadRegions();
    // The background task fills in exact times shortly after a channel is added.
    setTimeout(reloadRegions, 20000);
  } catch (error) {
    toast(error.message || "Could not add channels.", true);
  } finally {
    button.disabled = false;
    spinner.hidden = true;
  }
}

async function channelAction(button) {
  const row = button.closest(".channel");
  const { id, name } = row.dataset;
  if (button.dataset.action === "delete") {
    if (!confirm(`Remove ${name} and its stored streams?`)) return;
    button.disabled = true;
    const result = await api(`/api/channels/${id}`, { method: "DELETE" });
    if (!result.ok) { button.disabled = false; return toast(errorText(result), true); }
  } else {
    button.disabled = true;
    button.classList.add("busy");
    const outcome = await refreshChannel(id);
    button.disabled = false;
    button.classList.remove("busy");
    toast(outcome.message || `${name} refreshed.`, outcome.failed);
  }
  await reloadRegions();
}

/* ---- embedded player: autoplay, rewind, errors ---- */

let player = null;

// Browsers may refuse to start a video with sound. If so, start muted and offer to unmute.
function autoplay(target) {
  target.playVideo();
  setTimeout(() => {
    const state = target.getPlayerState();
    if (state === YT.PlayerState.PLAYING || state === YT.PlayerState.BUFFERING) return;
    target.mute();
    target.playVideo();
    $("#unmute").hidden = false;
  }, 1500);
}

function seek(value) {
  if (!player) return toast("The player is still loading.");
  const end = player.getDuration();
  const to = value === "live" ? end : Math.max(0, player.getCurrentTime() + Number(value));
  player.seekTo(Math.min(to, end), true);
  player.playVideo();
}

function watchPlayer() {
  const frame = $("#player");
  if (!frame) return;
  window.onYouTubeIframeAPIReady = () => {
    new YT.Player("player", {
      events: {
        onReady: (event) => { player = event.target; autoplay(player); },
        onError: (event) => {
          const blocked = event.data === 101 || event.data === 150;
          $("#player-error-text").textContent = blocked
            ? "The owner has disabled playback on other websites."
            : `The player reported error ${event.data}.`;
          $("#player-error").hidden = false;
        },
      },
    });
  };
  const script = document.createElement("script");
  script.src = "https://www.youtube.com/iframe_api";
  document.head.append(script);
}

/* ---- chat tabs: Top chat, Live chat, Split ---- */

function setView(view) {
  const monitor = $("[data-watch]");
  if (!monitor || !$("[data-view]")) return;
  monitor.classList.toggle("view-live", view === "live");
  monitor.classList.toggle("split", view === "split");
  $$("[data-view]").forEach((tab) => tab.setAttribute("aria-selected", String(tab.dataset.view === view)));
  // The second window is only loaded once needed. Hiding it later keeps its chosen mode.
  const live = $(".chat-box.live iframe");
  if (view !== "top" && !live.src) live.src = $(".chat-box.top iframe").src;
  try { localStorage.setItem("chat-view", view); } catch { /* private window */ }
}

/* ---- stream page: keep the figures current without reloading the player ---- */

async function copyLink(share) {
  try {
    await navigator.clipboard.writeText(share.dataset.url);
    toast("Link copied.");
  } catch {
    prompt("Copy this link:", share.dataset.url);  // clipboard needs https or localhost
  }
  share.open = false;
}

async function updateStream(monitor) {
  const result = await api(`/api/streams/${monitor.dataset.watch}`);
  if (!result.ok) return;
  const stream = result.body;
  // Went live, ended, and so on: the badge and chat need a fresh page.
  if (stream.status !== monitor.dataset.status) return location.reload();
  const count = (n) => (n === null ? "–" : n.toLocaleString("en-US"));
  const values = {
    viewer_text: stream.viewer_text ? stream.viewer_text.split(" ")[0] : "–",
    like_count: stream.like_count === null ? "Hidden" : count(stream.like_count),
    view_count: count(stream.view_count),
    subscriber_text: stream.subscriber_text ? `· ${stream.subscriber_text}` : "",
  };
  for (const [field, value] of Object.entries(values)) {
    const el = $(`[data-field="${field}"]`);
    if (el) el.textContent = value;
  }
  const updated = $('[data-field="last_updated"]');
  updated.dateTime = stream.last_updated;
  localiseTimes(updated.parentElement);
  const warning = $("#stream-warning");
  warning.textContent = stream.warning || "";
  warning.hidden = !stream.warning;
}

/* ---- start ---- */

document.addEventListener("click", (event) => {
  const tab = event.target.closest("[data-tab]");
  if (tab) { history.replaceState(null, "", `#${tab.dataset.tab}`); applyFilters(); }
  const refresh = event.target.closest("#refresh-all");
  if (refresh) refreshAll(refresh);
  const action = event.target.closest("[data-action]");
  if (action) channelAction(action);
  $$("details.popup[open]").forEach((popup) => { if (!popup.contains(event.target)) popup.open = false; });
  const view = event.target.closest("[data-view]");
  if (view) setView(view.dataset.view);
  const done = event.target.closest("[data-setup-done]");
  if (done) done.closest(".chat-box").classList.remove("needs-setup");
  const share = event.target.closest("[data-share]");
  if (share) copyLink(share.closest(".share"));
  const jump = event.target.closest("[data-seek]");
  if (jump) seek(jump.dataset.seek);
  if (event.target.closest("#unmute") && player) { player.unMute(); $("#unmute").hidden = true; }
  const back = event.target.closest("[data-back]");
  // Return to wherever you came from (keeping its tab and scroll); otherwise follow the link.
  if (back && document.referrer.startsWith(location.origin + "/")
      && !new URL(document.referrer).pathname.startsWith("/live/")) {
    event.preventDefault();
    history.back();
  }
});
document.addEventListener("input", (event) => {
  if (event.target.matches("#search, #channel-filter")) applyFilters();
});
document.addEventListener("submit", (event) => {
  if (event.target.id === "add-form") { event.preventDefault(); addChannels(event.target); }
});

try { setView(localStorage.getItem("chat-view") || "top"); } catch { /* private window */ }
localiseTimes();
setInterval(showElapsed, 30000);
const wanted = new URLSearchParams(location.search).get("channel");
if (wanted && $("#channel-filter")) $("#channel-filter").value = wanted;
applyFilters();
watchPlayer();
// Not on the stream page: reloading it would re-check the video on YouTube.
if ($("main [data-region]")) {
  setInterval(() => { if (!document.hidden) reloadRegions().catch(() => {}); }, POLL_MS);
}
const monitor = $("[data-watch]");
if (monitor) {
  const tick = () => { if (!document.hidden) updateStream(monitor).catch(() => {}); };
  setInterval(tick, WATCH_MS);
  document.addEventListener("visibilitychange", tick);
}
