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

from selector import requirement_checks, tokens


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
        "observations": {},
        "repositories": [{"name": publisher, "url": url, "id": identifier}],
    }
    candidate["checks"] = requirement_checks(candidate, filters)
    candidate["fit"] = "unknown" if candidate["checks"] else "candidate"
    if excerpt:
        candidate["evidence"]["overview"] = {"title": evidence_title, "text": excerpt, "url": evidence_url}
    return candidate


def declared_license(value):
    if isinstance(value, list) and len(value) == 1:
        value = value[0]
    if not isinstance(value, str):
        return None
    code = value.strip().lower()
    known = {"mit": "MIT", "apache-2.0": "Apache-2.0", "cc0-1.0": "CC0 1.0"}
    if re.fullmatch(r"cc-by(?:-(?:nc|nd|sa|nc-sa|nc-nd))?-[1-4]\.0", code):
        return code[:-4].replace("-", " ").upper() + " " + code[-3:]
    return known.get(code)


def observe(candidate, field, value, title, text, url):
    observations = candidate["observations"].setdefault(field, [])
    key = f"{field}_{len(observations) + 1}"
    candidate["evidence"][key] = {"title": title, "text": text, "url": url}
    observations.append((value, key))


def refresh_checks(candidate, filters):
    candidate["splits"] = {}
    candidate["samples"] = None
    for field, observations in candidate["observations"].items():
        values = {value for value, _ in observations}
        value = next(iter(values)) if len(values) == 1 else None
        if field in ("access", "license", "samples", "modality", "tasks"):
            candidate[field] = value
        elif field.startswith("samples_") and value is not None:
            candidate["splits"][field.removeprefix("samples_")] = value
    checks = requirement_checks(candidate, filters)
    for check in checks:
        field = check["field"]
        if field == "minimum":
            scope = filters.get("sample_scope", "total")
            field = "samples" if scope == "total" else f"samples_{scope}"
        elif field == "task":
            field = "tasks"
        observations = candidate["observations"].get(field, [])
        check["evidence_ids"] = [key for _, key in observations]
        if len({value for value, _ in observations}) > 1:
            check["observed"] = "Source declarations disagree."
        elif field == "tasks" and check["status"] == "fail":
            check["status"] = "unknown"
            check["observed"] = f"Publisher lists {check['observed']}. The requested task is unverified."
    candidate["checks"] = checks
    states = {check["status"] for check in checks}
    candidate["fit"] = ("miss" if "fail" in states else "unknown" if "unknown" in states
                        else "match" if checks else "candidate")


def hub_observations(candidate, details, card_url):
    card = details.get("cardData")
    card = card if isinstance(card, dict) else {}
    license_name = declared_license(card.get("license"))
    if license_name:
        observe(candidate, "license", license_name, "Dataset card license",
                f"The dataset card declares {license_name}.", card_url)
    categories = card.get("task_categories")
    category_map = {
        "image-classification": ("Image", "Classification"),
        "text-classification": ("Text", "Classification"),
        "tabular-classification": ("Tabular", "Classification"),
        "tabular-regression": ("Tabular", "Regression"),
        "time-series-forecasting": ("Time series", "Forecasting"),
    }
    if isinstance(categories, list) and categories and all(
        isinstance(category, str) and category in category_map for category in categories
    ):
        modalities, tasks = zip(*(category_map[category] for category in categories))
        text = "The dataset card lists " + ", ".join(categories) + "."
        observe(candidate, "tasks", tuple(sorted(set(tasks))), "Dataset card task categories", text, card_url)
        if len(set(modalities)) == 1:
            observe(candidate, "modality", modalities[0], "Dataset card task categories", text, card_url)
    gated = details.get("gated")
    if gated is True or gated in ("auto", "manual"):
        observe(candidate, "access", "Gated access", "Hub access metadata",
                "The repository requires a dataset access request.", candidate["url"])
    files = details.get("siblings")
    if gated is False and details.get("private") is False and isinstance(files, list) and any(
        isinstance(file, dict) and isinstance(file.get("rfilename"), str)
        and file["rfilename"].lower().endswith((".parquet", ".csv", ".jsonl", ".arrow", ".tar", ".zip"))
        for file in files
    ):
        observe(candidate, "access", "Public download", "Hub access metadata",
                "The repository is public and ungated and lists data files.", candidate["url"])
    info = card.get("dataset_info")
    if isinstance(info, list) and len(info) == 1:
        info = info[0]
    configs = card.get("configs")
    if not isinstance(info, dict) or (isinstance(configs, list) and len(configs) > 1):
        return
    splits = info.get("splits")
    if not isinstance(splits, list) or not splits:
        return
    counts = {}
    for split in splits:
        if not isinstance(split, dict):
            return
        name, count = split.get("name"), split.get("num_examples")
        if not isinstance(name, str) or name in counts or type(count) is not int or count < 0:
            return
        counts[name] = count
    config = info.get("config_name")
    detail = f" for configuration {config}" if isinstance(config, str) and config else ""
    for name in ("train", "validation", "test"):
        if name in counts:
            observe(candidate, f"samples_{name}", counts[name], f"Dataset card {name} count",
                    f"The card declares {counts[name]:,} {name} examples{detail}.", card_url)
    if set(counts) <= {"train", "validation", "test"} and "train" in counts:
        total = sum(counts.values())
        observe(candidate, "samples", total, "Dataset card split counts",
                f"The documented splits sum to {total:,} examples{detail}.", card_url)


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
    exact = brief.strip()
    exact_lookup = "/" in exact and REPO_ID.fullmatch(exact) is not None
    query = urlencode({"search": brief, "limit": 5})
    details = None
    try:
        if exact_lookup:
            details = json.loads(get(f"{BASE}/api/datasets/{exact}/revision/main"))
            if not isinstance(details, dict) or not isinstance(details.get("id"), str):
                return [], source
            rows = [details] if details["id"].casefold() == exact.casefold() else []
        else:
            rows = json.loads(get(f"{BASE}/api/datasets?{query}"))
            if not isinstance(rows, list):
                return [], source
    except HTTPError as error:
        status = "empty" if exact_lookup and error.code == 404 else failure_status(error)
        return [], {**source, "status": status}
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
    try:
        if details is None:
            details = json.loads(get(f"{BASE}/api/datasets/{repo}/revision/{revision}"))
        if isinstance(details, dict):
            hub_observations(entry, details, card_url)
    except (OSError, ValueError, RecursionError):
        pass
    refresh_checks(entry, filters)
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
        candidate = make_candidate(f'zenodo:{row["id"]}', title.strip(), "Zenodo", page, doi,
                                   excerpt, "Zenodo record description", page, filters,
                                   "The Zenodo record has no description excerpt.")
        license_data = metadata.get("license")
        license_name = declared_license(license_data.get("id")) if isinstance(license_data, dict) else None
        if license_name:
            observe(candidate, "license", license_name, "Zenodo declared record license",
                    f"The record declares {license_name}.", page)
        access = metadata.get("access_right")
        if access in ("restricted", "closed", "embargoed"):
            observe(candidate, "access", f"{access.capitalize()} access", "Zenodo access metadata",
                    f"The record declares {access} access.", page)
        files = row.get("files")
        if access == "open" and isinstance(files, list) and files:
            observe(candidate, "access", "Public download", "Zenodo access metadata",
                    "The record declares open access and lists attached files.", page)
        refresh_checks(candidate, filters)
        candidates.append(candidate)
    return candidates[:3], {**source, "status": "ok" if candidates else "empty", "found": len(candidates)}


def merge_duplicates(candidates, filters=None):
    unique = {}
    for candidate in candidates:
        key = candidate["doi"] or candidate["id"]
        if key not in unique:
            unique[key] = candidate
            continue
        first = unique[key]
        first["repositories"].extend(source for source in candidate["repositories"]
                                     if source not in first["repositories"])
        for field, observations in candidate["observations"].items():
            for value, evidence_id in observations:
                record = candidate["evidence"][evidence_id]
                observe(first, field, value, record["title"], record["text"], record["url"])
        evidence = candidate["evidence"].get("overview")
        if evidence and evidence not in first["evidence"].values():
            if "overview" not in first["evidence"]:
                first["summary"] = candidate["summary"]
                first["evidence"]["overview"] = evidence
            else:
                first["evidence"].setdefault("alternate", evidence)
    for item in unique.values():
        refresh_checks(item, filters or {})
    return list(unique.values())


def search_online(brief, filters):
    def run(provider):
        start = monotonic()
        rows, status = provider(brief, filters)
        return rows, {**status, "elapsed_ms": round((monotonic() - start) * 1000)}

    with ThreadPoolExecutor(max_workers=2) as pool:
        (hub_rows, hub), (zenodo_rows, zenodo) = pool.map(run, (discover, discover_zenodo))
    return merge_duplicates(hub_rows + zenodo_rows, filters), [hub, zenodo]


def rank_shortlist(candidates, brief=""):
    """Apply filter fit within exact, topical, provider, and filter-only tiers."""
    order = {"match": 0, "candidate": 1, "unknown": 2, "miss": 3}
    query = set(tokens(brief))
    exact = f"huggingface:{brief.strip().casefold()}"

    def key(item):
        repo_ids = [repo["id"] for repo in item.get("repositories", [])]
        identifiers = [item["id"], *repo_ids]
        if any(identifier.casefold() == exact for identifier in identifiers):
            tier = 0
        elif not query:
            tier = 1
        elif item.get("keyword_hits") or any(
            query.intersection(tokens(identifier.removeprefix("huggingface:").rsplit("/", 1)[-1]))
            for identifier in identifiers
        ):
            tier = 1
        else:
            tier = 2 if repo_ids else 3
        return tier, order[item["fit"]]

    return sorted(candidates, key=key)
