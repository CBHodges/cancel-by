// Cancel-By judge demo sample contracts: filter the server-rendered rows and simulate Keep / Plan to cancel.
// Choices live only in this browser (localStorage); nothing is sent to the server. Text only, no HTML sinks.
"use strict";

const SAMPLE_STORE = "cancelby.demo.sampleChoices.v1";

function loadSampleChoices() {
  try { return JSON.parse(window.localStorage.getItem(SAMPLE_STORE) || "{}") || {}; }
  catch (err) { return {}; }
}

function saveSampleChoices(choices) {
  try { window.localStorage.setItem(SAMPLE_STORE, JSON.stringify(choices)); }
  catch (err) { /* storage unavailable: choices still apply for this page view */ }
}

function sampleNote(row, choice) {
  const date = row.dataset.cancelBy;
  if (choice === "keep") { return "Kept (simulated) · reminders for this contract are suppressed"; }
  if (choice === "cancel") {
    return date ? "Plan to cancel (simulated) · send notice before " + date
                : "Plan to cancel (simulated) · no proven deadline, check the terms first";
  }
  return "Not decided";
}

function applySampleChoice(row, choice) {
  if (choice) { row.dataset.local = choice; } else { delete row.dataset.local; }
  const note = row.querySelector(".sample-note");
  if (note) { note.textContent = sampleNote(row, choice); }
  row.querySelectorAll("[data-sample-choice]").forEach((b) => {
    const isUndo = b.dataset.sampleChoice === "undo";
    b.hidden = isUndo ? !choice : Boolean(choice);
  });
}

function sampleMatches(row, filter) {
  if (filter === "upcoming") { return row.dataset.upcoming === "1"; }
  if (filter === "review") { return row.dataset.review === "1"; }
  if (filter === "decided") { return Boolean(row.dataset.local); }
  return true;
}

function filterSamples(filter) {
  const rows = Array.from(document.querySelectorAll("[data-sample]"));
  let shown = 0;
  rows.forEach((row) => { row.hidden = !sampleMatches(row, filter); shown += row.hidden ? 0 : 1; });
  document.querySelectorAll("[data-sample-filter]").forEach((b) => {
    b.setAttribute("aria-pressed", b.dataset.sampleFilter === filter ? "true" : "false");
  });
  say("samples-status", filter === "all" ? "" : "Showing " + shown + " of " + rows.length + " sample contracts.");
}

function currentSampleFilter() {
  const pressed = document.querySelector('[data-sample-filter][aria-pressed="true"]');
  return pressed ? pressed.dataset.sampleFilter : "all";
}

function chooseSample(button) {
  const row = button.closest("[data-sample]");
  const choices = loadSampleChoices();
  const choice = button.dataset.sampleChoice === "undo" ? null : button.dataset.sampleChoice;
  if (choice) { choices[row.dataset.sample] = choice; } else { delete choices[row.dataset.sample]; }
  saveSampleChoices(choices);
  applySampleChoice(row, choice);
  filterSamples(currentSampleFilter());
  recomputeSampleSpend();
}

function resetSamples() {
  saveSampleChoices({});
  document.querySelectorAll("[data-sample]").forEach((row) => applySampleChoice(row, null));
  filterSamples(currentSampleFilter());
  recomputeSampleSpend();
}

function initSamples() {
  const choices = loadSampleChoices();
  document.querySelectorAll("[data-sample]").forEach((row) => {
    const saved = choices[row.dataset.sample];
    if (saved === "keep" || saved === "cancel") { applySampleChoice(row, saved); }
  });
  recomputeSampleSpend();
  document.querySelectorAll("[data-sample-filter]").forEach((b) => {
    b.addEventListener("click", () => filterSamples(b.dataset.sampleFilter));
  });
  document.querySelectorAll("[data-sample-choice]").forEach((b) => b.addEventListener("click", () => chooseSample(b)));
  document.querySelectorAll("[data-sample-reset]").forEach((b) => b.addEventListener("click", resetSamples));
}
