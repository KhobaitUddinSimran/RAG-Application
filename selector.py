"""Retrieve catalog evidence and evaluate explicit dataset requirements."""
from collections import Counter
import json
import math
from pathlib import Path
import re


CATALOG = json.loads((Path(__file__).parent / "data/catalog.json").read_text(encoding="utf-8"))
OPTIONS = {
    "modality": ("Image", "Text", "Tabular", "Time series"),
    "task": ("Classification", "Regression", "Forecasting"),
    "access": ("Public download",),
    "license": ("Documented", "CC BY 4.0", "CC BY-SA 4.0", "MIT"),
}
STOPWORDS = set("""
a about an and are as at be Build by can classify classification data dataset datasets do for
from have i in is it learning machine model need of on or project research should that the to
train use want which will with for labeled labelled public download available documented examples records
find looking please search me my you publicly measurement measurements
""".lower().split())
SYNONYMS = {
    "bike": "bicycle", "bikes": "bicycle", "bicycles": "bicycle",
    "clothes": "clothing", "apparel": "clothing", "fashion": "clothing",
    "messages": "message", "reviews": "review", "images": "image",
    "photos": "image", "characters": "character", "rentals": "rental",
    "forecast": "forecasting", "texting": "sms", "grey": "grayscale",
    "colour": "color",
}


def tokens(text):
    return [
        SYNONYMS.get(word, word)
        for word in re.findall(r"[^\W_]+", text.casefold())
        if word not in STOPWORDS and not word.isdecimal()
    ]


DOCUMENTS = {
    entry["id"]: Counter(tokens(f'{entry["name"]} {entry["overview"]}'))
    for entry in CATALOG
}
AVG_LENGTH = sum(map(Counter.total, DOCUMENTS.values())) / len(DOCUMENTS)
DOCUMENT_FREQUENCY = Counter(token for doc in DOCUMENTS.values() for token in doc)


def relevance(query, document):
    """BM25 over dataset titles and overview passages."""
    length_factor = 1.2 * (0.25 + 0.75 * document.total() / AVG_LENGTH)
    return sum(
        math.log1p((len(DOCUMENTS) - DOCUMENT_FREQUENCY[word] + 0.5) /
                   (DOCUMENT_FREQUENCY[word] + 0.5)) *
        (document[word] * 2.2 / (document[word] + length_factor))
        for word in query if word in document
    )


def validate_request(payload):
    if not isinstance(payload, dict):
        raise ValueError("Send a search object.")
    brief = payload.get("brief", "")
    if not isinstance(brief, str) or len(brief) > 1200:
        raise ValueError("Keep the project brief within 1,200 characters.")
    filters = payload.get("filters", {})
    if not isinstance(filters, dict):
        raise ValueError("Send filters as an object.")
    cleaned = {}
    for key, choices in OPTIONS.items():
        value = filters.get(key, "")
        if value not in ("", *choices):
            raise ValueError(f"Choose a listed option for {key}.")
        if value:
            cleaned[key] = value
    minimum = filters.get("minimum")
    scope = filters.get("sample_scope", "total")
    if scope not in ("total", "train", "validation", "test"):
        raise ValueError("Choose a listed example count scope.")
    if minimum is not None:
        if type(minimum) is not int or not 1 <= minimum <= 1_000_000_000:
            raise ValueError("Minimum examples must be a whole number between 1 and 1 billion.")
        cleaned["minimum"] = minimum
        if scope != "total":
            cleaned["sample_scope"] = scope
    use_ai = payload.get("use_ai", False)
    if type(use_ai) is not bool:
        raise ValueError("The AI review setting must be true or false.")
    if not brief.strip() and not cleaned:
        raise ValueError("Enter a project brief or choose a filter.")
    return brief.strip(), cleaned, use_ai


def evidence_for(entry):
    return {
        "overview": {"title": "Dataset overview", "text": entry["overview"], "url": entry["url"]},
        "access": {"title": "Download documentation", "text": entry["access_note"], "url": entry["url"]},
        "license": {"title": "License documentation", "text": entry["license_note"],
                    "url": entry.get("license_url", entry["url"])},
    }


def requirement_checks(entry, filters):
    checks = []
    for field, required in filters.items():
        if field == "sample_scope":
            continue
        if field == "minimum":
            label = f"At least {required:,} examples"
            scope = filters.get("sample_scope", "total")
            if scope != "total":
                label = f"At least {required:,} {scope} examples"
            value = entry["samples"] if scope == "total" else entry.get("splits", {}).get(scope)
            matches = value is not None and value >= required
            observed = f"{value:,} examples" if value is not None else None
        elif field == "task":
            label, value = required, entry["tasks"]
            matches = value is not None and required in value
            observed = ", ".join(value) if value is not None else None
        else:
            label = "Documented license" if required == "Documented" else required
            value = observed = entry[field]
            matches = value is not None and (value == required or required == "Documented")
        checks.append({
            "field": field,
            "label": label, "observed": observed,
            "status": "unknown" if value is None else "pass" if matches else "fail",
            "evidence": field if field in ("access", "license") else "overview",
        })
    return checks


def search(brief, filters):
    query = set(tokens(brief))
    ranked = []
    for entry in CATALOG:
        score = relevance(query, DOCUMENTS[entry["id"]])
        checks = requirement_checks(entry, filters)
        failures = sum(check["status"] == "fail" for check in checks)
        unknowns = sum(check["status"] == "unknown" for check in checks)
        if score <= 0 and (not checks or failures):
            continue
        fit = "miss" if failures else "unknown" if unknowns else "match" if checks else "candidate"
        result = {
            **{key: entry[key] for key in ("id", "name", "publisher", "url", "modality",
                                           "tasks", "samples", "access", "license")},
            "checks": checks, "fit": fit, "evidence": evidence_for(entry), "review": [],
            "keyword_hits": sorted(query.intersection(DOCUMENTS[entry["id"]])),
        }
        ranked.append(((score <= 0, failures > 0, unknowns > 0, -score, failures, entry["name"]), result))
    return [result for _, result in sorted(ranked, key=lambda item: item[0])][:6]
