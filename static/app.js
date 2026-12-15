"use strict";

const form = document.querySelector("#search-form");
const results = document.querySelector("#results");
const count = document.querySelector("#result-count");
const announcement = document.querySelector("#announcement");
const notice = document.querySelector("#notice");
const coverage = document.querySelector("#coverage");
const submit = document.querySelector("#submit");
const catalog = document.querySelector("#catalog");
const aiStatus = document.querySelector("#ai-status");
const fields = ["modality", "task", "license", "access"];
const resultActions = document.querySelector("#result-actions");
const comparison = document.querySelector("#comparison");
const comparisonStatus = document.querySelector("#comparison-status");
const exportButton = document.querySelector("#export-results");
const selected = new Map();
let completedSearch;

const examples = {
  vision: {
    brief: "I want to classify grayscale clothing and footwear images with a predefined training and test split.",
    modality: "Image", task: "Classification", minimum: "50000", license: "Documented", access: "Public download",
  },
  spam: {
    brief: "I need labeled SMS text messages to train a binary spam detector.",
    modality: "Text", task: "Classification", minimum: "5000", license: "CC BY 4.0", access: "Public download",
  },
  forecast: {
    brief: "I want to forecast hourly bicycle rental demand using weather and season variables.",
    modality: "Time series", task: "Forecasting", minimum: "10000", license: "Documented", access: "Public download",
  },
};

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function sourceLink(text, href) {
  const link = element("a", text);
  link.href = href;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function emptyState(title, description) {
  const box = element("div", "", "empty");
  const mark = element("span", "⌕", "empty-mark");
  mark.setAttribute("aria-hidden", "true");
  box.append(mark, element("h3", title), element("p", description));
  results.replaceChildren(box);
}

function evidenceList(title) {
  const section = element("details");
  const list = element("ul", "", "evidence-list");
  section.append(element("summary", title), list);
  return { section, list };
}

function addEvidence(list, status, title, detail, sources) {
  const line = element("li");
  const labels = {
    pass: "Met", fail: "Unmet", unknown: "Unknown", supported: "Supported", conflict: "Conflict",
  };
  if (status) line.append(element("span", labels[status], "badge " + status));
  line.append(element("strong", title));
  if (detail) line.append(element("p", detail));
  for (const [index, source] of sources.entries()) {
    if (index) line.append(" · ");
    line.append(sourceLink(source.title, source.url));
  }
  list.append(line);
}

function filterOnly(item, hasBrief) {
  return hasBrief && !item.repositories && item.keyword_hits.length === 0;
}

function datasetCard(item, hasBrief) {
  const card = element("article", "", "card");
  const head = element("div", "", "card-head");
  const titleGroup = element("div");
  const title = element("h3");
  title.append(sourceLink(item.name, item.url));
  titleGroup.append(title, element("p", item.publisher, "publisher"));
  const fitLabels = { match: "Meets filters", miss: "Filter conflict", unknown: "Filter unverified", candidate: "Candidate" };
  const fitLabel = item.fit === "match" && filterOnly(item, hasBrief) ? "Filter-only match" : fitLabels[item.fit];
  head.append(titleGroup, element("span", fitLabel, "badge " + item.fit));
  card.append(head, element("p", item.summary || item.evidence.overview.text, "overview"));
  if (item.repositories?.length > 1) {
    const mirrors = element("p", "Also indexed on ", "metadata");
    item.repositories.slice(1).forEach(({ name, url }, index) => {
      if (index) mirrors.append(" · ");
      mirrors.append(sourceLink(name, url));
    });
    card.append(mirrors);
  }
  const size = item.samples === null ? "Size unverified" : item.samples.toLocaleString("en-US") + " examples";
  card.append(element("p", [item.modality || "Modality unverified", size, item.license || "License unverified",
    item.access || "Access unverified"].join(" · "), "metadata"));
  if (item.keyword_hits.length) {
    card.append(element("p", "Brief keywords · " + item.keyword_hits.join(", "), "metadata"));
  } else if (hasBrief && !item.summary) {
    card.append(element("p", "Retrieved by filters · No brief keywords matched", "metadata"));
  }
  if (item.checks.length) {
    const checks = evidenceList("Filter checks · " + item.checks.length);
    checks.section.open = Boolean(item.repositories);
    for (const check of item.checks) {
      const keys = check.evidence_ids || (check.status === "unknown" ? [] : [check.evidence]);
      addEvidence(checks.list, check.status, check.label, check.observed || "No verified value was found.",
        keys.map(key => item.evidence[key]).filter(Boolean));
    }
    card.append(checks.section);
  }
  if (item.review.length) {
    const review = evidenceList("AI brief review · " + item.review.length);
    review.section.open = true;
    for (const criterion of item.review) {
      addEvidence(review.list, criterion.status, criterion.requirement, criterion.reason,
        criterion.evidence_ids.map(key => item.evidence[key]));
    }
    card.append(review.section);
  }
  const sources = evidenceList("Source evidence");
  for (const evidence of Object.values(item.evidence)) {
    addEvidence(sources.list, null, evidence.title, evidence.text, [evidence]);
  }
  if (sources.list.childElementCount) card.append(sources.section);
  const label = element("label", "", "compare-choice");
  const checkbox = element("input");
  checkbox.type = "checkbox";
  checkbox.dataset.candidateId = item.id;
  checkbox.setAttribute("aria-label", "Compare " + item.name);
  checkbox.addEventListener("change", () => {
    if (checkbox.checked) selected.set(item.id, item);
    else selected.delete(item.id);
    renderComparison();
  });
  label.append(checkbox, "Compare");
  card.append(label);
  return card;
}

function renderComparison() {
  const items = [...selected.values()];
  comparisonStatus.textContent = items.length + " of 3 datasets selected for comparison";
  exportButton.textContent = items.length ? "Export selected as JSON" : "Export results as JSON";
  results.querySelectorAll("[data-candidate-id]").forEach(checkbox => {
    checkbox.disabled = items.length >= 3 && !checkbox.checked;
  });
  comparison.hidden = items.length < 2;
  comparison.replaceChildren();
  if (comparison.hidden) return;

  const table = element("table");
  table.append(element("caption", "Dataset comparison"));
  const columns = table.createTHead().insertRow();
  const field = element("th", "Field");
  field.scope = "col";
  columns.append(field);
  for (const item of items) {
    const cell = element("th");
    cell.scope = "col";
    cell.append(sourceLink(item.name, item.url));
    columns.append(cell);
  }
  const body = table.createTBody();
  const rows = [
    ["Modality", item => item.modality],
    ["Examples", item => item.samples?.toLocaleString("en-US")],
    ["License", item => item.license],
    ["Access", item => item.access],
  ];
  for (const check of items[0].checks) {
    rows.push([check.label, item => {
      const value = item.checks.find(other => other.field === check.field);
      if (!value) return null;
      const cell = element("div");
      const labels = { pass: "Met", fail: "Unmet", unknown: "Unverified" };
      cell.append(element("span", labels[value.status], "badge " + value.status));
      if (value.observed) cell.append(element("p", value.observed));
      const ids = value.evidence_ids || (value.status === "unknown" ? [] : [value.evidence]);
      for (const id of ids) {
        const evidence = item.evidence[id];
        if (evidence) {
          const paragraph = element("p");
          paragraph.append(sourceLink(evidence.title, evidence.url));
          cell.append(paragraph);
        }
      }
      return cell;
    }]);
  }
  for (const [name, valueFor] of rows) {
    const row = body.insertRow();
    const label = element("th", name);
    label.scope = "row";
    row.append(label);
    for (const item of items) {
      row.insertCell().append(valueFor(item) ?? "Unverified");
    }
  }
  comparison.append(table);
}

function clearComparison() {
  selected.clear();
  completedSearch = null;
  resultActions.hidden = true;
  comparison.hidden = true;
  comparison.replaceChildren();
}

exportButton.addEventListener("click", () => {
  if (!completedSearch) return;
  const candidates = selected.size ? [...selected.values()] : completedSearch.results;
  const { query, sources, warning } = completedSearch;
  const data = {
    query, sources, warning,
    datasets: candidates.map(({ observations, ...dataset }) => dataset),
  };
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2) + "\n"], {
    type: "application/json",
  }));
  const link = element("a");
  link.href = url;
  link.download = "dataset-scout-shortlist.json";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
});

function showNotice(message) {
  notice.textContent = message || "";
  notice.hidden = !message;
}

function showCoverage(sources = []) {
  const labels = {
    ok: "searched", empty: "no results", unavailable: "unavailable",
    rate_limited: "rate limited", skipped: "add a brief to search", partial: "partial results",
    timeout: "timed out", auth_required: "credentials needed", limited: "search limit reached",
  };
  coverage.textContent = sources.map(source => {
    const found = source.found > 0 ? " (" + source.found + " found)" : "";
    return source.name + " · " + labels[source.status] + found;
  }).join(" / ");
  coverage.hidden = !sources.length;
}

function resetResults() {
  clearComparison();
  showCoverage();
  count.textContent = "";
  announcement.textContent = "";
  showNotice(null);
  emptyState("Your shortlist starts here", "Enter a brief or try an example to see dataset candidates and their evidence.");
}

let activeRequest;
let suggestionRequest;
const requirementEditor = document.querySelector("#ai-requirements");
const suggestButton = document.querySelector("#suggest-requirements");
const suggestionStatus = document.querySelector("#suggestion-status");

form.elements.use_ai.addEventListener("change", () => {
  requirementEditor.hidden = !form.elements.use_ai.checked;
});

suggestButton.addEventListener("click", async () => {
  const brief = form.elements.brief.value.trim();
  if (!brief) {
    suggestionStatus.textContent = "Add a project brief first.";
    return;
  }
  const controller = new AbortController();
  suggestionRequest = controller;
  suggestButton.disabled = true;
  suggestionStatus.textContent = "Reading your brief…";
  const original = form.elements.requirements.value;
  try {
    const response = await fetch("/api/requirements", {
      method: "POST", headers: { "Content-Type": "application/json" }, signal: controller.signal,
      body: JSON.stringify({ brief }),
    });
    const data = await response.json();
    if (controller.signal.aborted) return;
    if (!response.ok) {
      suggestionStatus.textContent = data.error || "Suggestions are unavailable.";
      return;
    }
    if (form.elements.brief.value.trim() !== brief || form.elements.requirements.value !== original) {
      suggestionStatus.textContent = "The brief or requirements changed. Try again to refresh suggestions.";
      return;
    }
    form.elements.requirements.value = data.requirements.join("\n");
    suggestionStatus.textContent = data.requirements.length
      ? "Edit these requirements before searching." : "No explicit requirements found.";
  } catch {
    if (!controller.signal.aborted) suggestionStatus.textContent = "Suggestions are unavailable. You can type requirements.";
  } finally {
    if (suggestionRequest === controller) {
      suggestionRequest = null;
      suggestButton.disabled = false;
    }
  }
});

form.addEventListener("submit", async event => {
  event.preventDefault();
  const values = new FormData(form);
  const useAI = values.has("use_ai");
  const requirements = useAI ? values.get("requirements").split(/\r?\n/).map(line => line.trim()).filter(Boolean) : [];
  const filters = Object.fromEntries(fields.map(name => [name, values.get(name)]));
  const minimum = values.get("minimum");
  if (minimum) {
    filters.minimum = Number(minimum);
    filters.sample_scope = values.get("sample_scope");
  }
  const controller = new AbortController();
  activeRequest?.abort();
  activeRequest = controller;
  submit.disabled = true;
  clearComparison();
  showNotice(null);
  count.textContent = "";
  showCoverage();
  const online = values.has("search_online");
  const loading = values.has("use_ai") ? "Retrieving sources and reviewing your brief…"
    : online ? "Searching dataset sources…" : "Searching the catalog…";
  announcement.textContent = loading;
  emptyState("Finding datasets", loading);

  try {
    const query = { brief: values.get("brief"), filters, use_ai: useAI, requirements, mode: online ? "online" : "catalog" };
    const response = await fetch("/api/search", {
      method: "POST", headers: { "Content-Type": "application/json" }, signal: controller.signal,
      body: JSON.stringify(query),
    });
    const data = await response.json();
    if (activeRequest !== controller) return;
    if (!response.ok) {
      showNotice(data.error || "Search failed.");
      announcement.textContent = notice.textContent;
      emptyState("Check your search", "Add a brief or adjust the selected filters.");
      return;
    }
    const hasFilters = Object.values(filters).some(Boolean);
    const hasBrief = Boolean(query.brief.trim());
    const noMatch = online && hasFilters && !data.results.some(item => item.fit === "match" && !filterOnly(item, hasBrief));
    const messages = [noMatch ? "No verified filter match among the results checked." : "", data.warning]
      .filter(Boolean).join(" ");
    showNotice(messages);
    if (online) showCoverage(data.sources);
    const total = data.results.length;
    count.textContent = total + (total === 1 ? " candidate" : " candidates");
    announcement.textContent = count.textContent + " shown." + (messages ? " " + messages : "");
    if (total) {
      results.replaceChildren(...data.results.map(item => datasetCard(item, hasBrief)));
      completedSearch = { ...data, query };
      resultActions.hidden = false;
      renderComparison();
    }
    else {
      const incomplete = online && data.sources.some(source =>
        ["timeout", "unavailable", "rate_limited", "auth_required", "limited"].includes(source.status));
      emptyState("No candidates found", incomplete
        ? "Some sources did not complete the search. Try again or use a shorter dataset topic."
        : "Try a dataset name, a shorter topic, or broader filters.");
    }
  } catch (error) {
    if (controller.signal.aborted) return;
    announcement.textContent = "The catalog server could not be reached.";
    emptyState("Search unavailable", "Check that the local server is running and try again.");
  } finally {
    if (activeRequest === controller) {
      activeRequest = null;
      submit.disabled = false;
    }
  }
});

document.querySelector("#clear").addEventListener("click", () => {
  activeRequest?.abort();
  suggestionRequest?.abort();
  suggestionStatus.textContent = "";
  activeRequest = null;
  submit.disabled = false;
  form.reset();
  requirementEditor.hidden = true;
  resetResults();
  form.elements.brief.focus();
});

for (const button of document.querySelectorAll("[data-example]")) {
  button.disabled = true;
  button.addEventListener("click", () => {
    const example = examples[button.dataset.example];
    form.elements.sample_scope.value = "total";
    for (const [field, value] of Object.entries(example)) form.elements[field].value = value;
    submit.disabled = false;
    form.requestSubmit();
  });
}

document.querySelector("#open-catalog").addEventListener("click", () => catalog.showModal());

async function loadCatalog() {
  try {
    const response = await fetch("/api/catalog");
    if (!response.ok) throw new Error("Catalog request failed");
    const data = await response.json();
    for (const name of fields) {
      for (const value of data.options[name]) form.elements[name].append(new Option(value, value));
    }
    form.elements.use_ai.disabled = !data.ai_available;
    aiStatus.textContent = data.ai_available ? "Sends your brief to Gemini when enabled" : "Available with a Gemini API key";
    document.querySelector("#catalog-count").textContent = data.count + " cataloged datasets";
    const items = data.datasets.map(item => {
      const row = element("div", "", "catalog-item");
      row.append(sourceLink(item.name, item.url),
        element("p", [item.modality, item.publisher, item.license || "License unverified"].join(" · "), "metadata"));
      return row;
    });
    document.querySelector("#catalog-items").replaceChildren(...items);
    document.querySelector("#open-catalog").disabled = false;
    for (const button of document.querySelectorAll("[data-example]")) button.disabled = false;
  } catch {
    aiStatus.textContent = "Catalog unavailable";
    showNotice("The catalog could not be loaded. Reload after checking the local server.");
  }
}

loadCatalog();
