"use strict";

const SAMPLE_ROWS = 5000;
const MAX_SAMPLE_BYTES = 2 * 1024 * 1024;

function csvRows(text, limit) {
  const rows = [];
  let row = [];
  let field = "";
  let quoted = false;
  let closed = false;
  let started = false;
  function finishField() {
    row.push(field);
    if (row.length > 250) throw new Error("This checker supports up to 250 columns.");
    field = "";
    closed = false;
    started = false;
  }

  for (let i = text.charCodeAt(0) === 0xfeff ? 1 : 0; i < text.length; i++) {
    const char = text[i];
    if (quoted) {
      if (char === '"' && text[i + 1] === '"') {
        field += '"';
        i++;
      } else if (char === '"') {
        quoted = false;
        closed = true;
      } else {
        field += char;
      }
      continue;
    }
    if (char === ",") {
      finishField();
    } else if (char === "\n" || char === "\r") {
      if (char === "\r" && text[i + 1] === "\n") i++;
      finishField();
      rows.push(row);
      row = [];
      if (rows.length === limit) return rows;
    } else if (char === '"' && !started) {
      quoted = true;
      started = true;
    } else {
      if (closed || char === '"') throw new Error("A CSV field contains misplaced quotation marks.");
      field += char;
      started = true;
    }
  }
  if (quoted) throw new Error("A quoted CSV field is unfinished.");
  if (row.length || started) {
    finishField();
    rows.push(row);
  }
  return rows;
}

function profileCsv(text) {
  if (text.includes("\0")) throw new Error("Choose a UTF-8 CSV text file.");
  const [header, ...records] = csvRows(text, SAMPLE_ROWS + 2);
  if (!header || !records.length) throw new Error("Include a header and at least one data row.");
  const sample = records.slice(0, SAMPLE_ROWS);
  const names = header.map(value => value.trim());
  const columns = names.map((name, index) => ({ name: name || "Unnamed column " + (index + 1), blanks: 0 }));
  const seen = new Set();
  let wrongWidth = 0;
  let duplicates = 0;
  let validRows = 0;
  for (const row of sample) {
    if (row.length !== header.length) {
      wrongWidth++;
      continue;
    }
    validRows++;
    const key = JSON.stringify(row);
    if (seen.has(key)) duplicates++;
    else seen.add(key);
    row.forEach((value, index) => {
      if (!value.trim()) columns[index].blanks++;
    });
  }
  const blankCells = columns.reduce((sum, column) => sum + column.blanks, 0);
  const missingHeaders = names.filter(name => !name).length;
  const namedHeaders = names.filter(Boolean);
  const duplicateHeaders = namedHeaders.length - new Set(namedHeaders).size;
  return {
    inspectedRows: sample.length, validRows, wrongWidth, duplicates, blankCells, columns,
    missingHeaders, duplicateHeaders, capped: records.length > SAMPLE_ROWS,
    hasIssues: Boolean(wrongWidth || duplicates || blankCells || missingHeaders || duplicateHeaders),
  };
}

function profileLabels(text, columnIndex) {
  const [header, ...records] = csvRows(text, SAMPLE_ROWS + 2);
  if (!header || !Number.isInteger(columnIndex) || columnIndex < 0 || columnIndex >= header.length) {
    throw new Error("Choose a valid label column.");
  }
  const counts = new Map();
  let missing = 0;
  let validRows = 0;
  for (const row of records.slice(0, SAMPLE_ROWS)) {
    if (row.length !== header.length) continue;
    validRows++;
    const label = row[columnIndex].trim();
    if (!label) missing++;
    else counts.set(label, (counts.get(label) || 0) + 1);
  }
  const classes = [...counts].sort((a, b) => b[1] - a[1]);
  return {validRows, missing, classes};
}
