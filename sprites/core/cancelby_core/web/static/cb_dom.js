// Cancel-By shared DOM and request helpers.
// All rendering uses textContent (never an HTML-parsing sink) so document text cannot inject markup.
"use strict";

function csrf() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.content : "";
}

function say(id, text) {
  const node = document.getElementById(id);
  if (node) { node.textContent = text; }
}

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) { node.className = cls; }
  if (text !== undefined) { node.textContent = text; }
  return node;
}

async function post(url, body, headers) {
  return send("POST", url, body, headers);
}

async function send(method, url, body, headers) {
  const init = { method: method, credentials: "same-origin",
                 headers: Object.assign({ "X-CSRF-Token": csrf() }, headers || {}) };
  if (body instanceof ArrayBuffer) { init.body = body; }
  else if (body !== undefined) { init.body = JSON.stringify(body); init.headers["Content-Type"] = "application/json"; }
  const res = await fetch(url, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) { throw new Error(data.detail || ("HTTP " + res.status)); }
  return data;
}
