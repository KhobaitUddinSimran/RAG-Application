"""Bounded public dataset discovery across Hugging Face and Zenodo."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from html.parser import HTMLParser
import json
import re
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from selector import requirement_checks


HOST = "huggingface.co"
BASE = f"https://{HOST}"
ZENODO = "https://zenodo.org"
TIMEOUT = 4
MAX_BYTES = 256 * 1024
REPO_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*(?:/[A-Za-z0-9][A-Za-z0-9_.-]*)?")
REVISION = re.compile(r"[0-9a-f]{40}")


class ProviderRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if target.scheme != "https" or target.netloc != urlsplit(req.full_url).netloc:
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@lru_cache(maxsize=128)
def fetch_cached(url, cache_window):
    request = Request(url, headers={"User-Agent": "DatasetScout/0.1"})
    with build_opener(ProviderRedirect()).open(request, timeout=TIMEOUT) as response:
        body = response.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("Provider response exceeded the size limit.")
    return body.decode("utf-8")


def fetch(url):
    return fetch_cached(url, int(monotonic() // 60))


def failure_status(error):
    if isinstance(error, HTTPError) and error.code == 429:
        return "rate_limited"
    if isinstance(error, URLError):
        error = error.reason
    return "timeout" if isinstance(error, TimeoutError) else "unavailable"


def normalize_doi(value):
    if not isinstance(value, str):
        return None
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", unquote(value.strip()), flags=re.I)
    return doi.lower() if re.fullmatch(r"10\.\d{4,9}/[^\s]+", doi) else None


def make_candidate(identifier, name, publisher, url, doi, excerpt, evidence_title,
                   evidence_url, filters, fallback):
    candidate = {
        "id": identifier, "name": name, "publisher": publisher, "url": url, "doi": doi,
        "modality": None, "tasks": None, "samples": None, "access": None, "license": None,
        "evidence": {}, "keyword_hits": [], "review": [], "summary": excerpt or fallback,
        "repositories": [{"name": publisher, "url": url, "id": identifier}],
    }
    candidate["checks"] = requirement_checks(candidate, filters)
    candidate["fit"] = "unknown" if candidate["checks"] else "candidate"
    if excerpt:
        candidate["evidence"]["overview"] = {"title": evidence_title, "text": excerpt, "url": evidence_url}
    return candidate


def card_excerpt(card):
    # Skip YAML front matter and show a bounded, literal Markdown excerpt.
    body = re.sub(r"\A---[^\S\n]*\n.*?\n---[^\S\n]*(?:\n|$)", "", card, count=1, flags=re.S)
    lines = (line.strip() for line in body.splitlines())
    excerpt = " ".join(line for line in lines if line and not line.startswith(("#", "<", "![", "[![")))
    return excerpt if len(excerpt) <= 650 else excerpt[:647].rstrip() + "…"


def discover(brief, filters, get=fetch):
    """Return one discovered candidate and the independent source outcome."""
    source = {"name": "Hugging Face", "status": "unavailable", "found": 0, "cards_read": 0}
    if not brief:
        return [], {**source, "status": "skipped"}
    query = urlencode({"search": brief, "limit": 5})
    try:
        rows = json.loads(get(f"{BASE}/api/datasets?{query}"))
        if not isinstance(rows, list):
            return [], source
    except (OSError, ValueError, RecursionError) as error:
        return [], {**source, "status": failure_status(error)}

    candidates = {}
    for row in rows[:5]:
        if not isinstance(row, dict) or row.get("private") or row.get("disabled"):
            continue
        repo = row.get("id")
        if isinstance(repo, str) and REPO_ID.fullmatch(repo):
            candidates.setdefault(repo, row)
    if not candidates:
        return [], {**source, "status": "empty"}

    repo, row = next(iter(candidates.items()))
    page = f"{BASE}/datasets/{repo}"
    sha = row.get("sha", "")
    revision = sha if isinstance(sha, str) and REVISION.fullmatch(sha) else "main"
    card_url = f"{page}/blob/{revision}/README.md"
    try:
        excerpt = card_excerpt(get(f"{page}/raw/{revision}/README.md"))
    except (OSError, ValueError):
        excerpt = ""

    tags = row.get("tags")
    tagged_dois = {doi for tag in tags if isinstance(tag, str) and tag.lower().startswith("doi:")
                   if (doi := normalize_doi(tag))} if isinstance(tags, list) else set()
    doi = normalize_doi(row.get("doi"))
    if not doi and len(tagged_dois) == 1:
        doi = tagged_dois.pop()
    entry = make_candidate(f"huggingface:{repo}", repo, "Hugging Face", page, doi, excerpt,
                           "Dataset card", card_url, filters, "A dataset card excerpt was unavailable.")
    return [entry], {**source, "status": "ok" if excerpt else "partial",
                     "found": len(candidates), "cards_read": int(bool(excerpt))}


class DescriptionText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def discover_zenodo(brief, filters, get=fetch):
    source = {"name": "Zenodo", "status": "unavailable", "found": 0}
    if not brief:
        return [], {**source, "status": "skipped"}
    # The provider interprets q as query syntax. Send the brief as literal text.
    terms = re.findall(r"[^\W_]+", brief, flags=re.UNICODE)
    if not terms:
        return [], {**source, "status": "empty"}
    query = urlencode({"q": " ".join('"' + term + '"' for term in terms[:20]),
                       "type": "dataset", "size": 5})
    try:
        body = json.loads(get(f"{ZENODO}/api/records?{query}"))
        rows = body["hits"]["hits"]
        if not isinstance(rows, list):
            return [], source
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
        return [], {**source, "status": failure_status(error)}

    candidates = []
    for row in rows[:5]:
        if not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] < 1:
            continue
        metadata = row.get("metadata")
        if not isinstance(metadata, dict):
            continue
        resource = metadata.get("resource_type")
        title = metadata.get("title")
        if not isinstance(resource, dict) or resource.get("type") != "dataset" or not isinstance(title, str) or not title.strip():
            continue
        page = f'{ZENODO}/records/{row["id"]}'
        parser = DescriptionText()
        description = metadata.get("description")
        if isinstance(description, str):
            parser.feed(description)
            parser.close()
        excerpt = " ".join(" ".join(parser.parts).split())
        if len(excerpt) > 650:
            excerpt = excerpt[:647].rstrip() + "…"
        # A concept DOI identifies a family and is intentionally excluded here.
        doi = normalize_doi(row.get("doi") or metadata.get("doi"))
        candidates.append(make_candidate(f'zenodo:{row["id"]}', title.strip(), "Zenodo", page, doi,
                                         excerpt, "Zenodo record description", page, filters,
                                         "The Zenodo record has no description excerpt."))
    return candidates[:3], {**source, "status": "ok" if candidates else "empty", "found": len(candidates)}


def merge_duplicates(candidates):
    unique = {}
    for candidate in candidates:
        key = candidate["doi"] or candidate["id"]
        if key not in unique:
            unique[key] = candidate
            continue
        first = unique[key]
        first["repositories"].extend(source for source in candidate["repositories"]
                                     if source not in first["repositories"])
        evidence = candidate["evidence"].get("overview")
        if evidence and evidence not in first["evidence"].values():
            if "overview" not in first["evidence"]:
                first["summary"] = candidate["summary"]
                first["evidence"]["overview"] = evidence
            else:
                first["evidence"].setdefault("alternate", evidence)
    return list(unique.values())


def search_online(brief, filters):
    def run(provider):
        start = monotonic()
        rows, status = provider(brief, filters)
        return rows, {**status, "elapsed_ms": round((monotonic() - start) * 1000)}

    with ThreadPoolExecutor(max_workers=2) as pool:
        (hub_rows, hub), (zenodo_rows, zenodo) = pool.map(run, (discover, discover_zenodo))
    return merge_duplicates(hub_rows + zenodo_rows), [hub, zenodo]
