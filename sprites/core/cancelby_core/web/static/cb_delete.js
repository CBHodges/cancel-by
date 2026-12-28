// Cancel-By owner contract deletion: confirm, DELETE /api/items/{id} with the CSRF header, then reload or go home.
// Errors are shown with textContent in the button's status line; nothing is deleted unless the owner confirms.
"use strict";

async function deleteContract(button) {
  const name = button.dataset.deleteName || button.dataset.deleteItem;
  if (!window.confirm("Are you sure you want to delete " + name + "? This cannot be undone.")) { return; }
  const status = button.dataset.deleteStatus || "owner-status";
  button.disabled = true;
  say(status, "Deleting " + name + "…");
  try {
    await send("DELETE", "/api/items/" + encodeURIComponent(button.dataset.deleteItem));
    if (button.dataset.deleteAfter === "home") { window.location.assign("/"); }
    else { window.location.reload(); }
  } catch (err) {
    say(status, "Could not delete " + name + ": " + err.message);
    button.disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-delete-item]").forEach((b) => b.addEventListener("click", () => deleteContract(b)));
});
