// Cancel-By owner pages: timeline refresh, decisions, OCR review, uploads, Box/inbox sync, calendar feed and login.
"use strict";

async function loadOwnerTimeline(list) {
  const res = await fetch(list.dataset.source, { credentials: "same-origin" });
  if (!res.ok) { return; }
  const data = await res.json();
  list.textContent = "";
  data.events.forEach((ev) => renderEvent(list, ev));
}

async function itemAction(target) {
  if (target.dataset.decision) {
    const group = target.parentElement;
    return post("/api/items/" + group.dataset.item + "/decision",
                { decision: target.dataset.decision, expected_version: Number(group.dataset.version) });
  }
  if (target.dataset.review) {
    return post("/api/items/" + target.dataset.item + "/review",
                { artifact_sha256: target.dataset.sha, confirm: target.dataset.review === "confirm" });
  }
  return post("/api/items/" + target.dataset.item + "/user-values",
              { field: document.getElementById("uv-field").value, value: document.getElementById("uv-value").value });
}

async function copyFeed() {
  const box = document.getElementById("feed-url");
  if (!box) { return; }
  try { await navigator.clipboard.writeText(box.value); }
  catch (err) { box.focus(); box.select(); document.execCommand("copy"); }
  say("calendar-status", "Copied. In Google Calendar choose Other calendars, +, From URL, and paste it.");
}

async function rotateFeed() {
  if (!window.confirm("Reset the calendar link? Calendars subscribed with the old link stop updating.")) { return; }
  const data = await post("/api/calendar/rotate");
  document.getElementById("feed-url").value = data.feed_url;
  say("calendar-status", "New link created. Subscribe again with this URL.");
}

// Returns true when the page should reload to show new items.
async function inboxSync() {
  say("owner-status", "Checking the AgentMail inbox…");
  const data = await post("/api/inbox/sync");
  if (data.status !== "ok") { say("owner-status", data.message || ("Inbox sync " + data.status)); return false; }
  say("owner-status", "Inbox synced: " + data.messages + " new message(s).");
  return data.messages > 0;
}

async function ownerAction(target) {
  const action = target.dataset.action;
  try {
    if (action === "copy-feed") { await copyFeed(); return; }
    if (action === "rotate-feed") { await rotateFeed(); return; }
    if (action === "inbox-sync") { if (await inboxSync()) { window.location.reload(); } return; }
    if (target.dataset.decision || target.dataset.review || action === "user-value") {
      await itemAction(target);
    } else if (action === "box-sync") {
      say("owner-status", "Agent running…"); await post("/api/box/sync");
    } else if (action === "upload") {
      const file = document.getElementById("upload-file").files[0];
      if (!file) { say("owner-status", "Choose a file first."); return; }
      await post("/api/uploads", await file.arrayBuffer(), { "X-Filename": file.name });
    } else if (action === "logout") {
      await post("/api/logout"); window.location.assign("/login"); return;
    } else { return; }
    window.location.reload();
  } catch (err) { say("owner-status", err.message); }
}

async function login(event) {
  event.preventDefault();
  try {
    await post("/api/login", { password: document.getElementById("password").value });
    window.location.assign("/");
  } catch (err) { say("login-status", err.message); }
}
