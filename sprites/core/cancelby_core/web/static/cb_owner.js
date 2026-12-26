// Cancel-By owner pages: timeline refresh, decisions, OCR review, uploads, Box sync and login.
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

async function ownerAction(target) {
  const action = target.dataset.action;
  try {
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
