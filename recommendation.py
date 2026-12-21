"""Explain shortlist decisions using only search results and their evidence."""
from selector import tokens
from discovery import canonical_topic, normalize_doi, zenodo_record_id


def evidence_reason(item, text, keys):
    links = [item["evidence"][key] for key in keys if key in item["evidence"]]
    return {"text": text, "sources": [{"title": link["title"], "url": link["url"]} for link in links]}


def topic_reason(item, brief):
    if not brief:
        return None
    identifiers = [item["id"], *(repo["id"] for repo in item.get("repositories", []))]
    exact = canonical_topic(brief).casefold()
    doi = normalize_doi(exact)
    zenodo = zenodo_record_id(exact)
    if ((doi and item.get("doi") == doi) or (zenodo and f"zenodo:{zenodo}" in identifiers)
            or any(identifier.split(":", 1)[-1].casefold() == exact for identifier in identifiers)):
        return {"text": "Matches the requested dataset identifier.",
                "sources": [{"title": "Dataset record", "url": item["url"]}]}
    if doi and item.get("related_doi") == doi and "doi_relationship" in item["evidence"]:
        return evidence_reason(item, "The dataset declares a relationship to the requested DOI.",
                               ["doi_relationship"])
    semantic = item.get("semantic_relevance") or {}
    if semantic.get("rating") == "unrelated":
        return None
    evidence_id = semantic.get("evidence_id")
    if semantic.get("rating") == "direct" and evidence_id in ("overview", "alternate") and evidence_id in item["evidence"]:
        return evidence_reason(item, "AI topical assessment identified a direct match in retrieved documentation.",
                               [evidence_id])
    terms = set(tokens(brief))
    title_hits = terms.intersection(tokens(item["name"]))
    if title_hits:
        return {"text": "The dataset title matches: " + ", ".join(sorted(title_hits)[:4]) + ".",
                "sources": [{"title": "Dataset record", "url": item["url"]}]}
    overview = item["evidence"].get("overview")
    hits = terms.intersection(tokens(overview["text"])) if overview else set()
    if hits:
        return evidence_reason(item, "The dataset description mentions: " +
                               ", ".join(sorted(hits)[:4]) + ".", ["overview"])
    return None


def assessments(item, requirements):
    decisions = []
    for check in item["checks"]:
        keys = check.get("evidence_ids", [check["evidence"]] if check["status"] != "unknown" else [])
        decisions.append((check["label"], check["status"], check["observed"], keys))
    reviewed = {entry["requirement"]: entry for entry in item.get("review", [])}
    for requirement in requirements:
        entry = reviewed.get(requirement, {})
        status = {"supported": "pass", "conflict": "fail"}.get(entry.get("status"), "unknown")
        decisions.append((requirement, status, entry.get("reason"), entry.get("evidence_ids", [])))
    return decisions


def blocker(item, decisions):
    for state, title in (("fail", "Does not meet"), ("unknown", "Unverified")):
        for label, status, observed, keys in decisions:
            if status == state or (state == "unknown" and status == "pass"
                                   and not any(key in item["evidence"] for key in keys)):
                detail = f"{title}: {label}."
                if observed:
                    detail += f" {observed}"
                return evidence_reason(item, detail, keys)
    return None


def trade_off(item):
    if item["access"] in ("Gated access", "Restricted access", "Closed access", "Embargoed access"):
        return {"text": f"The publisher lists {item['access'].lower()}. Check how to request the files.",
                "sources": [{"title": "Dataset record", "url": item["url"]}]}
    if item["license"] is None:
        return {"text": "Reuse terms are unverified. Check the publisher’s license before using the data.",
                "sources": [{"title": "Dataset record", "url": item["url"]}]}
    if item["access"] is None:
        return {"text": "File access is unverified. Check how to obtain the data.",
                "sources": [{"title": "Dataset record", "url": item["url"]}]}
    return {"text": "Check the publisher’s documentation for any requirements you did not enter.",
            "sources": [{"title": "Dataset record", "url": item["url"]}]}


def describe(item, why, decisions, limitation):
    reasons = [why] if why else []
    for label, status, observed, keys in decisions:
        if status == "pass" and any(key in item["evidence"] for key in keys):
            detail = f"Meets: {label}."
            if observed:
                detail += f" {observed}"
            reasons.append(evidence_reason(item, detail, keys))
    return {"id": item["id"], "name": item["name"], "url": item["url"],
            "reasons": reasons[:3], "trade_off": limitation or trade_off(item)}


def recommend(brief, filters, requirements, results):
    mandatory = bool(filters or requirements)
    eligible = []
    near = []
    for item in results:
        if item.get("discovery_lead"):
            continue
        why = topic_reason(item, brief)
        decisions = assessments(item, requirements)
        limitation = blocker(item, decisions)
        if brief and why is None:
            continue
        detail = describe(item, why, decisions, limitation)
        (near if limitation else eligible).append(detail)

    if eligible:
        status = "top_choice" if mandatory else "most_relevant"
        alternatives = eligible[1:] + near
        return {"status": status, "choice": eligible[0],
                "alternative": alternatives[0] if alternatives else None}
    if mandatory or results:
        return {"status": "no_verified_match", "choice": None, "alternative": near[0] if near else None}
    return None
