"use strict";

const form = document.querySelector("#search-form");
const results = document.querySelector("#results");
const count = document.querySelector("#result-count");
const announcement = document.querySelector("#announcement");
const notice = document.querySelector("#notice");
const recommendation = document.querySelector("#recommendation");
const coverage = document.querySelector("#coverage");
const searchQueries = document.querySelector("#search-queries");
const sourceQueries = document.querySelector("#source-queries");
const submit = document.querySelector("#submit");
const cancelButton = document.querySelector("#cancel-search");
const loadMoreButton = document.querySelector("#load-more");
const sourcePicker = document.querySelector("#source-picker");
const onlineSources = document.querySelector("#online-sources");
const catalog = document.querySelector("#catalog");
const aiStatus = document.querySelector("#ai-status");
const fields = ["modality", "task", "license", "access"];
const resultActions = document.querySelector("#result-actions");
const comparison = document.querySelector("#comparison");
const comparisonStatus = document.querySelector("#comparison-status");
const exportButton = document.querySelector("#export-results");
const exportFormat = document.querySelector("#export-format");
const exportSampleNote = document.querySelector("#export-sample-note");
const selected = new Map();
const qualityDialog = document.querySelector("#sample-quality");
const qualityFile = document.querySelector("#quality-file");
const qualityStatus = document.querySelector("#quality-status");
const qualityReport = document.querySelector("#quality-report");
const qualityMessage = document.querySelector("#quality-message");
const removeQuality = document.querySelector("#remove-quality");
const sampleReports = new Map();
let qualityCandidateId;
let currentQualityRead;
let completedSearch;
const PAGE_SIZE = 8;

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
  if (sources.length) {
    const links = element("div", "", "evidence-source-links");
    for (const source of sources) links.append(sourceLink(source.title, source.url));
    line.append(links);
  }
  list.append(line);
}

function filterOnly(item, hasBrief) {
  return hasBrief && !item.repositories && item.keyword_hits.length === 0;
}

function datasetCard(item, hasBrief, provisional = false) {
  const card = element("article", "", "card");
  const head = element("div", "", "card-head");
  const titleGroup = element("div");
  const title = element("h3");
  title.append(sourceLink(item.name, item.url));
  titleGroup.append(title, element("p", item.publisher, "publisher"));
  const fitLabels = { match: "Meets filters", miss: "Filter conflict", unknown: "Filter unverified", candidate: "Candidate" };
  const fitLabel = item.discovery_lead ? "Unverified web lead" :
    item.fit === "match" && filterOnly(item, hasBrief) ? "Filter-only match" : fitLabels[item.fit];
  head.append(titleGroup, element("span", fitLabel, "badge " + item.fit));
  card.append(head, element("p", item.summary || item.evidence.overview?.text || "No description was provided.", "overview"));
  if (item.semantic_relevance) {
    const { rating, evidence_id } = item.semantic_relevance;
    const evidence = item.evidence[evidence_id];
    const relevance = element("p", "AI topical assessment: " + rating + " · ", "metadata");
    if (evidence) relevance.append(sourceLink(evidence.title, evidence.url));
    card.append(relevance);
  }
  if (item.weak_topic_match) {
    card.append(element("p", "Topic match unverified · Check whether this result actually addresses your brief.", "metadata"));
  }
  if (item.repositories?.length > 1) {
    const mirrors = element("p", "Also indexed on ", "metadata");
    item.repositories.slice(1).forEach(({ name, url }, index) => {
      if (index) mirrors.append(" · ");
      mirrors.append(sourceLink(name, url));
    });
    card.append(mirrors);
  }
  const size = item.samples === null ? "Unverified" : item.samples.toLocaleString("en-US");
  const facts = element("dl", "", "result-facts");
  for (const [label, value] of [["Modality", item.modality], ["Examples", size],
    ["License", item.license], ["Access", item.access]]) {
    const pair = element("div");
    pair.append(element("dt", label), element("dd", value || "Unverified"));
    facts.append(pair);
  }
  card.append(facts);
  if (item.publisher_records?.length) {
    const records = element("details");
    records.append(element("summary", "Publisher files and versions"));
    for (const record of item.publisher_records) {
      const heading = element("p");
      heading.append(sourceLink(record.publisher + " record", record.url));
      records.append(heading, element("p", "Version: " + (record.version || "Not declared") +
        " · " + record.access, "metadata"));
      if (record.collection) records.append(element("p", "Indexed collection: " + record.collection, "metadata"));
      records.append(element("p", record.file_count === null
        ? "File listing unavailable"
        : record.files.length === 0 && record.file_count > 0
          ? record.file_count + " files reported; names not retrieved"
          : "Showing " + record.files.length + " of " + record.file_count + " named files", "metadata"));
      if (record.observed_at) records.append(element("p", "Metadata observed: " +
        new Date(record.observed_at).toLocaleString(), "metadata"));
      if (record.files.length) {
        const files = element("ul", "", "evidence-list");
        for (const file of record.files) {
          addEvidence(files, null, file.name, file.bytes === null ? "Size not declared" :
            file.bytes.toLocaleString("en-US") + " bytes", []);
          if (file.access) files.lastElementChild.append(element("p", file.access, "metadata"));
          if (!provisional && (record.publisher === "Zenodo" ||
              (record.publisher === "Hugging Face" && /^[a-f0-9]{40}$/.test(record.version || "")))) {
            const row = files.lastElementChild;
            const button = element("button", "Check file endpoint", "text-button");
            button.type = "button";
            const status = element("p", file.link_check?.status || "", "metadata");
            button.addEventListener("click", async () => {
              button.disabled = true;
              status.textContent = "Checking…";
              try {
                const response = await fetch("/api/file-check", {method: "POST",
                  headers: {"Content-Type": "application/json"},
                  body: JSON.stringify({record_url: record.url, version: record.version, filename: file.name})});
                const data = await response.json();
                if (!response.ok) throw new Error(data.error || "Check unavailable.");
                file.link_check = data;
                status.textContent = data.status;
              } catch (error) {
                status.textContent = error.message;
              } finally {
                button.disabled = false;
              }
            });
            row.append(button, status);
          }
        }
        records.append(files);
      }
    }
    records.append(element("p", "Publisher metadata only. Optional endpoint checks request headers, not file contents.", "metadata"));
    card.append(records);
  }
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
  if (item.review?.length) {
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
  if (provisional) return card;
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
  const actions = element("div", "", "card-actions");
  const inspect = element("button", "Check CSV sample", "text-button");
  inspect.type = "button";
  inspect.dataset.sampleCandidateId = item.id;
  inspect.addEventListener("click", () => {
    currentQualityRead = null;
    qualityCandidateId = item.id;
    document.querySelector("#quality-dataset").textContent = item.name;
    qualityFile.value = "";
    qualityMessage.textContent = "";
    renderCsvReport();
    qualityDialog.showModal();
  });
  actions.append(label, inspect);
  card.append(actions);
  return card;
}

qualityDialog.addEventListener("close", () => {
  currentQualityRead = null;
  qualityCandidateId = null;
  qualityFile.value = "";
});
removeQuality.addEventListener("click", () => {
  currentQualityRead = null;
  sampleReports.delete(qualityCandidateId);
  qualityFile.value = "";
  qualityMessage.textContent = "Sample report removed.";
  renderCsvReport();
  renderComparison();
  qualityFile.focus();
});
qualityFile.addEventListener("change", async () => {
  const file = qualityFile.files[0];
  const candidateId = qualityCandidateId;
  const read = {};
  currentQualityRead = read;
  qualityMessage.textContent = "";
  if (!file) return;
  qualityFile.value = "";
  const failurePrefix = sampleReports.has(candidateId) ? "Previous report kept. " : "Not assessed. ";
  if (file.size > MAX_SAMPLE_BYTES) {
    qualityMessage.textContent = failurePrefix + "Choose a file up to 2 MiB.";
    return;
  }
  qualityMessage.textContent = "Reading sample…";
  try {
    const data = await file.arrayBuffer();
    if (currentQualityRead !== read || !qualityDialog.open) return;
    const text = new TextDecoder("utf-8", { fatal: true }).decode(data);
    const report = profileCsv(text);
    sampleReports.set(candidateId, { fileName: file.name, checkedAt: new Date().toISOString(), report, file });
    qualityMessage.textContent = "";
    renderCsvReport();
    renderComparison();
  } catch (error) {
    if (currentQualityRead === read && qualityDialog.open) {
      qualityMessage.textContent = failurePrefix +
        (error instanceof TypeError ? "Choose a UTF-8 CSV." : error.message);
    }
  }
});

const sampleMetrics = [
  ["Rows with the wrong column count", report => [report.wrongWidth, report.inspectedRows]],
  ["Exact duplicate rows beyond the first copy", report => [report.duplicates, report.validRows]],
  ["Blank cells in correctly shaped rows", report => [report.blankCells, report.validRows * report.columns.length]],
  ["Blank header names", report => [report.missingHeaders, report.columns.length]],
  ["Repeated header names beyond the first", report => [report.duplicateHeaders, report.columns.length]],
];

function sampleVerdict(report) {
  if (!report) return "Not assessed";
  return report.hasIssues ? "Issues found in this sample" : "No issues found in this sample";
}

function sampleScope(report) {
  return report.inspectedRows.toLocaleString() + " rows inspected" + (report.capped ? " (row limit reached)" : "");
}

function renderCsvReport() {
  const sample = sampleReports.get(qualityCandidateId);
  qualityStatus.textContent = sampleVerdict(sample?.report);
  removeQuality.hidden = !sample;
  qualityReport.replaceChildren();
  if (!sample) return;
  const { fileName, checkedAt, report } = sample;
  const summary = element("p", sampleScope(report) + " · " + report.validRows.toLocaleString() +
    " rows with the expected column count", "metadata");
  const checks = element("ul", "", "evidence-list");
  for (const [label, countsFor] of sampleMetrics) {
    addEvidence(checks, null, label, formatSampleCount(countsFor(report)), []);
  }
  qualityReport.append(element("p", fileName + " · Checked " + new Date(checkedAt).toLocaleString(), "metadata"),
    summary, checks);
  const labelPicker = element("label", "Inspect classification labels", "quality-picker");
  const labelSelect = element("select");
  labelSelect.append(new Option("Choose a column", ""));
  report.columns.forEach((column, index) => {
    labelSelect.append(new Option((index + 1) + ". " + column.name, String(index)));
  });
  const labelOutput = element("div");
  labelPicker.append(labelSelect);
  let labelRead;
  labelSelect.addEventListener("change", async () => {
    const read = {};
    labelRead = read;
    labelOutput.replaceChildren();
    if (labelSelect.value === "") return;
    const column = Number(labelSelect.value);
    let labels;
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(await sample.file.arrayBuffer());
      if (labelRead !== read || !qualityDialog.open || !labelOutput.isConnected) return;
      labels = profileLabels(text, column);
    } catch {
      if (labelRead === read && labelOutput.isConnected) {
        labelOutput.append(element("p", "The sample could not be read again. Choose the CSV again.", "metadata"));
      }
      return;
    }
    const labeledRows = labels.validRows - labels.missing;
    labelOutput.append(element("p", labels.classes.length + " distinct labels · " +
      labels.missing + " of " + labels.validRows + " correctly shaped rows missing a label", "metadata"));
    if (!labeledRows) return;
    const list = element("ul", "", "evidence-list");
    for (const [label, count] of labels.classes.slice(0, 20)) {
      addEvidence(list, null, label, count + " of " + labeledRows + " labeled rows (" +
        (100 * count / labeledRows).toFixed(1) + "%)", []);
    }
    labelOutput.append(list);
    if (labels.classes.length > 20) {
      labelOutput.append(element("p", "Showing the 20 most frequent labels only.", "metadata"));
    }
    if (labels.classes.length > 1) {
      const ratio = labels.classes[0][1] / labels.classes.at(-1)[1];
      labelOutput.append(element("p", "Largest to smallest observed class: " +
        ratio.toFixed(1) + "×. Check whether this balance suits your task; these are sample counts.", "metadata"));
    }
  });
  qualityReport.append(labelPicker, labelOutput);
  const blankColumns = report.columns.filter(column => column.blanks);
  if (blankColumns.length) {
    const columns = evidenceList("Columns with blank values");
    for (const column of blankColumns) {
      addEvidence(columns.list, null, column.name, column.blanks.toLocaleString() + " of " +
        report.validRows.toLocaleString() + " correctly shaped rows blank", []);
    }
    qualityReport.append(columns.section);
  }
  const next = [];
  if (report.wrongWidth) next.push("Inspect rows with missing or extra columns.");
  if (report.duplicates) next.push("Check whether repeated rows are expected.");
  if (report.blankCells) next.push("Decide how to handle missing values in the affected columns.");
  if (report.missingHeaders || report.duplicateHeaders) next.push("Check or rename incomplete or repeated headers.");
  if (next.length) {
    const steps = element("ul");
    steps.append(...next.map(step => element("li", step)));
    qualityReport.append(element("h3", "Preparation checklist"), steps);
  }
}

function formatSampleCount([value, denominator]) {
  if (!denominator) return "Not measurable (no correctly shaped rows)";
  return value.toLocaleString() + " of " + denominator.toLocaleString();
}

function renderComparison() {
  const items = [...selected.values()];
  comparisonStatus.textContent = items.length + " of 3 datasets selected for comparison";
  exportButton.textContent = items.length ? "Export selected" : "Export all results";
  results.querySelectorAll("[data-candidate-id]").forEach(checkbox => {
    checkbox.disabled = items.length >= 3 && !checkbox.checked;
  });
  results.querySelectorAll("[data-sample-candidate-id]").forEach(button => {
    button.textContent = sampleReports.has(button.dataset.sampleCandidateId) ? "View CSV report" : "Check CSV sample";
  });
  const exportItems = items.length ? items : completedSearch.results;
  exportSampleNote.hidden = !exportItems.some(item => sampleReports.has(item.id));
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
  rows.push(["CSV sample quality", item => sampleVerdict(sampleReports.get(item.id)?.report)]);
  if (items.some(item => sampleReports.has(item.id))) {
    rows.push(["Sample scope", item => {
      const sample = sampleReports.get(item.id);
      return sample ? sampleScope(sample.report) : "—";
    }]);
    for (const [label, countsFor] of sampleMetrics) {
      rows.push([label, item => {
        const sample = sampleReports.get(item.id);
        return sample ? formatSampleCount(countsFor(sample.report)) : "—";
      }]);
    }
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
  sampleReports.clear();
  currentQualityRead = null;
  if (qualityDialog.open) qualityDialog.close();
  completedSearch = null;
  resultActions.hidden = true;
  loadMoreButton.hidden = true;
  comparison.hidden = true;
  comparison.replaceChildren();
  renderRecommendation(null);
}

function renderRecommendation(data) {
  recommendation.replaceChildren();
  recommendation.hidden = !data;
  if (!data) return;
  const headings = {
    top_choice: "Top choice for your requirements", most_relevant: "Most relevant result",
    no_verified_match: "No verified match",
  };
  recommendation.append(element("h3", headings[data.status]));
  if (!data.choice) {
    recommendation.append(element("p", data.alternative
      ? "The closest candidate has a requirement that failed or could not be verified."
      : "There was not enough evidence to recommend a relevant dataset."));
  }
  const options = element("div", "", "recommendation-options");
  for (const [heading, candidate] of [["Why this dataset?", data.choice],
    [data.choice ? "Alternative" : "Closest candidate", data.alternative]]) {
    if (!candidate) continue;
    const title = element("h4", heading + " · ");
    title.append(sourceLink(candidate.name, candidate.url));
    const reasons = element("ul", "", "evidence-list");
    for (const reason of candidate.reasons) {
      addEvidence(reasons, null, reason.text, null, reason.sources);
    }
    addEvidence(reasons, null, "What to check", candidate.trade_off.text, candidate.trade_off.sources);
    const option = element("section", "", "recommendation-option");
    option.append(title, reasons);
    options.append(option);
  }
  if (options.childElementCount) recommendation.append(options);
}

function showNextPage() {
  const { results: candidates, query } = completedSearch;
  const start = results.childElementCount;
  const page = candidates.slice(start, start + PAGE_SIZE);
  const hasBrief = Boolean(query.brief.trim());
  results.append(...page.map(item => datasetCard(item, hasBrief)));
  const shown = start + page.length;
  loadMoreButton.hidden = shown >= candidates.length;
  count.textContent = shown < candidates.length ? shown + " of " + candidates.length + " candidates"
    : candidates.length + (candidates.length === 1 ? " candidate" : " candidates");
  const message = shown + " of " + candidates.length + " candidates shown.";
  announcement.textContent = message;
  renderComparison();
}

loadMoreButton.addEventListener("click", () => {
  if (!completedSearch) return;
  const offset = results.childElementCount;
  showNextPage();
  results.children[offset]?.querySelector("h3 a")?.focus();
});

function currentShortlist() {
  if (!completedSearch) return;
  const candidates = selected.size ? [...selected.values()] : completedSearch.results;
  const { query, sources, warning, recommendation, search_plan } = completedSearch;
  return {
    query, sources, warning, recommendation, search_plan, saved_at: new Date().toISOString(),
    datasets: candidates.map(({ observations, ...dataset }) => {
      const sample = sampleReports.get(dataset.id);
      if (!sample) return dataset;
      const { columns, ...counts } = sample.report;
      return { ...dataset, sample_quality: {
        scope: "user-provided CSV sample; not the full dataset",
        checked_at: sample.checkedAt,
        columnCount: columns.length,
        ...counts,
      } };
    }),
  };
}

function citationDraft(item, format, index) {
  const metadata = item.citation || {};
  const authors = Array.isArray(metadata.creators) ? metadata.creators.filter(name => typeof name === "string") : [];
  const year = Number.isInteger(metadata.year) ? String(metadata.year) : "";
  const records = Array.isArray(item.publisher_records) ? item.publisher_records : [];
  const version = item.version || records.find(record => record?.version)?.version;
  if (format === "apa") {
    const date = year ? "(" + year + ")." : "(n.d.).";
    const heading = authors.length ? [authors.join("; ") + ".", date, item.name + "."] : [item.name + ".", date];
    return [...heading, version ? "(Version " + version + ")" : "", "[Data set].",
      item.publisher ? item.publisher + "." : "", item.url].filter(Boolean).join(" ");
  }
  const escape = value => String(value).replace(/[\\{}%&#_$^~]/g, char => "\\" + char).replace(/[\r\n]+/g, " ");
  const fields = {title: item.name, author: authors.join(" and "), year, doi: item.doi, url: item.url,
    note: version ? "Dataset version " + version : ""};
  return "@misc{dataset" + (index + 1) + ",\n" + Object.entries(fields)
    .filter(([, value]) => value).map(([key, value]) => "  " + key + " = {" + escape(value) + "}").join(",\n") + "\n}";
}

function researchReport(data) {
  const lines = ["DATASET SCOUT — RESEARCH SHORTLIST", "Brief: " + data.query.brief,
    "Saved: " + (data.saved_at || "Not recorded"), "Warning: " + (data.warning || "None recorded"),
    "", "Sources: " + (Array.isArray(data.sources) ? data.sources.filter(Boolean).map(s => s.name + ": " + s.status).join("; ") : "Not recorded"),
    "", "DATASETS"];
  if (data.recommendation?.choice) {
    lines.splice(lines.length - 2, 0, "Recommendation: " + data.recommendation.choice.name);
  }
  for (const [index, item] of data.datasets.entries()) {
    lines.push("", (index + 1) + ". " + item.name, item.url, "Decision: " + (item.decision || "Needs review"),
      "License: " + (item.license || "Unverified"), "Access: " + (item.access || "Unverified"));
    if (item.notes) lines.push("Notes: " + item.notes);
    if (item.sample_quality) {
      const sample = item.sample_quality;
      lines.push("Sample quality (local CSV only): " + (sample.hasIssues ? "Issues found" : "No issues found"),
        "Rows inspected: " + sample.inspectedRows + "; duplicates: " + sample.duplicates +
        "; blank cells: " + sample.blankCells + "; wrong-width rows: " + sample.wrongWidth);
    }
    if (Array.isArray(item.publisher_records)) {
      for (const record of item.publisher_records.filter(Boolean)) {
        lines.push("Publisher record: " + record.url + " · Version: " + (record.version || "Unverified"));
        if (Array.isArray(record.files)) {
          for (const file of record.files) {
            if (file?.link_check) lines.push("File endpoint: " + file.name + " — " + file.link_check.status);
          }
        }
      }
    }
    if (Array.isArray(item.checks)) {
      for (const check of item.checks.filter(Boolean)) lines.push("Requirement: " + check.label + " — " + check.status);
    }
    for (const evidence of Object.values(item.evidence || {})) {
      if (evidence && typeof evidence.url === "string") {
        lines.push("Evidence: " + evidence.title + " — " + evidence.text, "Source: " + evidence.url);
      }
    }
  }
  return lines.join("\n") + "\n";
}

function downloadShortlist(data, format = "json") {
  let content = JSON.stringify(data, null, 2) + "\n";
  let extension = "json";
  if (format === "report") {
    content = researchReport(data);
    extension = "txt";
  } else if (format === "bib" || format === "apa") {
    content = data.datasets.filter(item => !item.discovery_lead)
      .map((item, index) => citationDraft(item, format, index)).join("\n\n") + "\n";
    if (format === "apa") content = "Citation drafts — confirm missing fields with the publisher.\n\n" + content;
    extension = format === "bib" ? "bib" : "txt";
  }
  const url = URL.createObjectURL(new Blob([content], {
    type: format === "json" ? "application/json" : "text/plain;charset=utf-8",
  }));
  const link = element("a");
  link.href = url;
  link.download = "dataset-scout-shortlist." + extension;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
exportButton.addEventListener("click", () => {
  const data = currentShortlist();
  if (data) downloadShortlist(data, exportFormat.value);
});

const savedDialog = document.querySelector("#saved-shortlist");
const savedStatus = document.querySelector("#saved-status");
const savedItems = document.querySelector("#saved-items");
const saveLocal = document.querySelector("#persist-shortlist");
const exportSaved = document.querySelector("#export-saved");
const savedExportOptions = document.querySelector("#saved-export-options");
const deleteSaved = document.querySelector("#delete-saved");
const STORAGE_KEY = "dataset-scout-shortlist-v1";
let savedSnapshot;

function validateShortlist(data) {
  if (!data || typeof data.query?.brief !== "string" || !Array.isArray(data.datasets) ||
      data.datasets.length > 200 || !data.datasets.every(item =>
        typeof item?.id === "string" && typeof item.name === "string" && typeof item.url === "string")) {
    throw new Error("Select a Dataset Scout shortlist JSON file.");
  }
  return data;
}

function renderSaved(snapshot) {
  savedSnapshot = snapshot;
  savedItems.replaceChildren();
  saveLocal.hidden = exportSaved.hidden = !snapshot;
  savedExportOptions.hidden = !snapshot;
  if (!snapshot) return;
  savedItems.append(element("p", snapshot.query.brief, "overview"));
  for (const item of snapshot.datasets) {
    const card = element("div", "", "catalog-item");
    const title = element("strong");
    try {
      const url = new URL(item.url);
      if (!["https:", "http:"].includes(url.protocol)) throw new Error("Invalid link");
      title.append(sourceLink(item.name, item.url));
    } catch {
      title.textContent = item.name;
    }
    const decision = element("label", "Decision", "quality-picker");
    const select = element("select");
    for (const value of ["Needs review", "Keep", "Exclude"]) select.append(new Option(value, value));
    if (["Keep", "Exclude"].includes(item.decision)) select.value = item.decision;
    select.addEventListener("change", () => { item.decision = select.value; });
    decision.append(select);
    const notes = element("label", "Research notes", "quality-picker");
    const input = element("textarea");
    input.rows = 2;
    input.maxLength = 500;
    input.value = typeof item.notes === "string" ? item.notes.slice(0, 500) : "";
    input.addEventListener("input", () => { item.notes = input.value; });
    notes.append(input);
    card.append(title, decision, notes);
    savedItems.append(card);
  }
}

document.querySelector("#open-saved").addEventListener("click", () => {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    deleteSaved.hidden = !raw;
    renderSaved(raw ? validateShortlist(JSON.parse(raw)) : null);
    savedStatus.textContent = raw ? "Stored in this browser." : "No locally saved shortlist yet.";
  } catch {
    deleteSaved.hidden = false;
    renderSaved(null);
    savedStatus.textContent = "The saved shortlist could not be opened.";
  }
  savedDialog.showModal();
});
document.querySelector("#save-shortlist").addEventListener("click", () => {
  renderSaved(currentShortlist());
  savedStatus.textContent = "Review and choose Save locally to replace any previous local shortlist.";
  deleteSaved.hidden = true;
  savedDialog.showModal();
});
saveLocal.addEventListener("click", () => {
  if (!savedSnapshot) return;
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(savedSnapshot));
    savedStatus.textContent = "Shortlist saved in this browser.";
    deleteSaved.hidden = false;
  } catch {
    savedStatus.textContent = "Local storage unavailable or full. Export the shortlist instead.";
  }
});
exportSaved.addEventListener("click", () => {
  if (savedSnapshot) downloadShortlist(savedSnapshot, document.querySelector("#saved-export-format").value);
});
deleteSaved.addEventListener("click", () => {
  try {
    localStorage.removeItem(STORAGE_KEY);
    deleteSaved.hidden = true;
    renderSaved(null);
    savedStatus.textContent = "Local shortlist cleared.";
  } catch {
    savedStatus.textContent = "Local storage could not be cleared.";
  }
});
document.querySelector("#import-shortlist").addEventListener("change", async event => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  try {
    if (file.size > 2 * 1024 * 1024) throw new Error("Choose a shortlist under 2 MiB.");
    const snapshot = validateShortlist(JSON.parse(await file.text()));
    if (!savedDialog.open) return;
    renderSaved(snapshot);
    savedStatus.textContent = "Shortlist opened. Choose Save locally to keep it in this browser.";
  } catch (error) {
    if (savedDialog.open) savedStatus.textContent = error.message;
  }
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
    searching: "searching", not_dataset: "record is not a dataset",
    no_related_datasets: "no linked dataset records found",
  };
  coverage.textContent = sources.map(source => {
    const found = source.found > 0 ? " (" + source.found + " found)" : "";
    return source.name + " · " + labels[source.status] + found;
  }).join(" / ");
  coverage.hidden = !sources.length;
  sourceQueries.replaceChildren();
  for (const source of sources) {
    if (!source.queries?.length) continue;
    const pages = source.pages?.length ? " · Pages attempted: " + source.pages.join(", ") : "";
    addEvidence(sourceQueries, null, source.name, source.queries.join(" → ") + pages, []);
  }
  searchQueries.hidden = !sourceQueries.childElementCount;
  if (!sources.length) searchQueries.open = false;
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
let quickSources = [];
const requirementEditor = document.querySelector("#ai-requirements");
const suggestButton = document.querySelector("#suggest-requirements");
const suggestionStatus = document.querySelector("#suggestion-status");

async function readSearchUpdates(response, onPreview) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) throw new Error("The search ended before results were finalized.");
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line) continue;
        const update = JSON.parse(line);
        if (update.stage === "complete") return update;
        onPreview(update);
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

function showSearchPreview(update, hasBrief) {
  showCoverage(update.sources);
  const pending = update.sources.filter(source => source.status === "searching").length;
  const label = update.stage === "planning" ? "Planning search terms with AI…" :
    update.stage === "reranking" ? "Checking topical relevance with AI…" :
    update.stage === "reviewing" ? "Reviewing results with AI…" :
    pending ? pending + (pending === 1 ? " source still searching…" : " sources still searching…") : "Finalizing results…";
  count.textContent = label;
  announcement.textContent = label;
  const preview = update.results.slice(0, PAGE_SIZE);
  if (preview.length) {
    results.replaceChildren(...preview.map(item => datasetCard(item, hasBrief, true)));
  }
}

cancelButton.addEventListener("click", () => {
  activeRequest?.abort();
  activeRequest = null;
  submit.disabled = false;
  cancelButton.hidden = true;
  resetResults();
  emptyState("Search canceled", "Change the brief or search again.");
  announcement.textContent = "Search canceled.";
});

form.elements.use_ai.addEventListener("change", () => {
  requirementEditor.hidden = !form.elements.use_ai.checked;
});
form.elements.search_online.addEventListener("change", () => {
  sourcePicker.hidden = !form.elements.search_online.checked || !onlineSources.childElementCount;
  document.querySelector("#search-scope-status").textContent = form.elements.search_online.checked
    ? "Local catalog and selected online sources." : "Local catalog only.";
  if (!sourcePicker.hidden) sourcePicker.open = true;
});
form.elements.depth.addEventListener("change", () => {
  for (const checkbox of onlineSources.querySelectorAll("input")) {
    if (checkbox.value !== "Web search") {
      checkbox.checked = form.elements.depth.value === "deep" || quickSources.includes(checkbox.value);
    }
  }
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
  const online = values.has("search_online");
  const sources = values.getAll("online_source");
  const searchTopic = values.get("search_topic").trim();
  if (online && onlineSources.childElementCount && !sources.length) {
    showNotice("Select at least one online source.");
    announcement.textContent = "Select at least one online source.";
    sourcePicker.open = true;
    onlineSources.querySelector("input").focus();
    return;
  }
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
  cancelButton.hidden = !online;
  const loading = values.has("use_ai") ? "Retrieving sources and reviewing your brief…"
    : online ? "Searching dataset sources…" : "Searching the catalog…";
  announcement.textContent = loading;
  emptyState("Finding datasets", loading);
  if (window.matchMedia("(max-width: 740px)").matches) {
    document.querySelector(".back-to-brief").scrollIntoView({block: "start"});
  }

  try {
    const query = { brief: values.get("brief"), filters, use_ai: useAI, requirements, mode: online ? "online" : "catalog" };
    if (online && sources.length) query.sources = sources;
    if (online && searchTopic) query.search_topic = searchTopic;
    if (online) {
      query.depth = values.get("depth");
      query.ai_search = values.has("ai_search");
    }
    const response = await fetch(online ? "/api/search/stream" : "/api/search", {
      method: "POST", headers: { "Content-Type": "application/json" }, signal: controller.signal,
      body: JSON.stringify(query),
    });
    if (!response.ok) {
      const failure = await response.json();
      if (activeRequest !== controller) return;
      showNotice(failure.error || "Search failed.");
      announcement.textContent = notice.textContent;
      emptyState("Check your search", "Add a brief or adjust the selected filters.");
      return;
    }
    const hasBrief = Boolean(query.brief.trim());
    const data = online ? await readSearchUpdates(response, update => {
      if (activeRequest === controller) showSearchPreview(update, hasBrief);
    }) : await response.json();
    if (activeRequest !== controller) return;
    const messages = data.warning || "";
    showNotice(messages);
    renderRecommendation(data.recommendation);
    if (online) showCoverage(data.sources);
    const total = data.results.length;
    count.textContent = total + (total === 1 ? " candidate" : " candidates");
    announcement.textContent = count.textContent + " shown." + (messages ? " " + messages : "");
    if (total) {
      results.replaceChildren();
      completedSearch = { ...data, query };
      resultActions.hidden = false;
      showNextPage();
      if (messages) announcement.textContent += " " + messages;
    }
    else {
      const incomplete = online && data.sources.some(source =>
        ["timeout", "unavailable", "rate_limited", "auth_required", "limited"].includes(source.status));
      emptyState("No candidates found", incomplete
        ? "Some sources did not complete the search. Try again or use a shorter dataset topic."
        : "Try a dataset name, a shorter topic, or broader filters.");
      if (!online && hasBrief) {
        const searchOnline = element("button", "Search public sources", "text-button");
        searchOnline.type = "button";
        searchOnline.addEventListener("click", () => {
          form.elements.search_online.checked = true;
          form.elements.search_online.dispatchEvent(new Event("change"));
          form.requestSubmit();
        });
        results.firstElementChild.append(searchOnline);
      }
    }
    if (window.matchMedia("(max-width: 740px)").matches) {
      document.querySelector(".back-to-brief").scrollIntoView({block: "start"});
    }
  } catch (error) {
    if (controller.signal.aborted) return;
    console.error("Dataset search failed", error);
    count.textContent = "Search interrupted";
    showCoverage();
    announcement.textContent = "The search could not be completed.";
    emptyState("Search unavailable", "The search could not be completed. Try again.");
  } finally {
    if (activeRequest === controller) {
      activeRequest = null;
      submit.disabled = false;
      cancelButton.hidden = true;
    }
  }
});

document.querySelector("#clear").addEventListener("click", () => {
  activeRequest?.abort();
  suggestionRequest?.abort();
  suggestionStatus.textContent = "";
  activeRequest = null;
  submit.disabled = false;
  cancelButton.hidden = true;
  form.reset();
  document.querySelector("#search-scope-status").textContent = "Local catalog only.";
  requirementEditor.hidden = true;
  sourcePicker.hidden = true;
  sourcePicker.open = false;
  resetResults();
  form.elements.brief.focus();
});

for (const button of document.querySelectorAll("[data-example]")) {
  button.disabled = true;
  button.addEventListener("click", () => {
    const example = examples[button.dataset.example];
    form.elements.sample_scope.value = "total";
    form.elements.search_topic.value = "";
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
    form.elements.ai_search.disabled = !data.ai_available;
    quickSources = data.quick_sources || data.online_sources || [];
    aiStatus.textContent = data.ai_available ? "Sends your brief to Gemini when enabled" : "Available with a Gemini API key";
    for (const name of data.online_sources || []) {
      const label = element("label");
      const checkbox = element("input");
      checkbox.type = "checkbox";
      checkbox.name = "online_source";
      checkbox.value = name;
      checkbox.defaultChecked = quickSources.includes(name);
      label.append(checkbox, name);
      onlineSources.append(label);
    }
    sourcePicker.hidden = !form.elements.search_online.checked || !onlineSources.childElementCount;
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
