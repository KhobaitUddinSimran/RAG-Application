"""Bounded public dataset discovery across research and data repositories."""
from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from functools import lru_cache
from html.parser import HTMLParser
import json
import logging
import os
import re
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from selector import STOPWORDS, requirement_checks, tokens


HOST = "huggingface.co"
BASE = f"https://{HOST}"
ZENODO = "https://zenodo.org"
DATACITE = "https://api.datacite.org"
DATAVERSE = "https://dataverse.harvard.edu"
EUROPA = "https://data.europa.eu"
KAGGLE = "https://www.kaggle.com"
GITHUB = "https://api.github.com"
BIGQUERY_PROJECT = "bigquery-public-data"
BIGQUERY_DATASETS = f"https://bigquery.googleapis.com/bigquery/v2/projects/{BIGQUERY_PROJECT}/datasets"
TIMEOUT = 4
DATACITE_TIMEOUT = 7
MAX_BYTES = 256 * 1024
REPO_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*(?:/[A-Za-z0-9][A-Za-z0-9_.-]*)?")
REVISION = re.compile(r"[0-9a-f]{40}")
SEARCH_WORD = re.compile(r"[^\W_]+(?:[.-][^\W_]+)*", re.UNICODE)
QUERY_FILLER = (STOPWORDS - {"classification", "classify", "labeled", "labelled",
                            "measurement", "measurements"}) | {
    "any", "could", "give", "help", "show", "suitable", "used", "using", "would",
}
QUERY_QUALIFIERS = {"annotated", "labeled", "labelled", "open", "raw"}


class ProviderRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if target.scheme != "https" or target.netloc != urlsplit(req.full_url).netloc:
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@lru_cache(maxsize=128)
def fetch_cached(url, cache_window):
    return read_response(url)


def read_response(url, headers=None):
    request = Request(url, headers={"User-Agent": "DatasetScout/0.1", "Accept": "application/json",
                                    **(headers or {})})
    timeout = DATACITE_TIMEOUT if urlsplit(url).netloc == "api.datacite.org" else TIMEOUT
    with build_opener(ProviderRedirect()).open(request, timeout=timeout) as response:
        body = response.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("Provider response exceeded the size limit.")
    return body.decode("utf-8")


def fetch(url):
    return fetch_cached(url, int(monotonic() // 60))


def failure_status(error):
    if isinstance(error, HTTPError) and error.code == 429:
        return "rate_limited"
    if isinstance(error, HTTPError) and error.code == 401:
        return "auth_required"
    if isinstance(error, URLError):
        error = error.reason
    return "timeout" if isinstance(error, TimeoutError) else "unavailable"


def normalize_doi(value):
    if not isinstance(value, str):
        return None
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", unquote(value.strip()), flags=re.I)
    return doi.lower() if re.fullmatch(r"10\.\d{4,9}/[^\s]+", doi) and not (
        {".", ".."} & set(doi.split("/"))
    ) else None


def canonical_topic(value):
    doi = normalize_doi(value)
    if doi:
        return doi
    dataverse = dataverse_record_doi(value)
    if dataverse:
        return dataverse
    try:
        parts = urlsplit(value.strip())
        if parts.scheme == "https" and parts.netloc == HOST and parts.path.startswith("/datasets/"):
            repo = parts.path.removeprefix("/datasets/").rstrip("/")
            if "/" in repo and REPO_ID.fullmatch(repo):
                return repo
    except ValueError:
        pass
    return value


def zenodo_record_id(value):
    match = re.fullmatch(r"https://zenodo\.org/records?/(\d{1,18})/?", value.strip())
    return int(match[1]) if match and int(match[1]) > 0 else None


def dataverse_record_doi(value):
    try:
        parts = urlsplit(value.strip())
        if parts.scheme == "https" and parts.netloc == "dataverse.harvard.edu" and parts.path == "/dataset.xhtml":
            return normalize_doi(parse_qs(parts.query).get("persistentId", [""])[0])
    except ValueError:
        pass
    return None


class NoFileRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def file_check_url(record_url, version, filename):
    if (not isinstance(record_url, str) or len(record_url) > 300
            or not isinstance(filename, str) or not 0 < len(filename) <= 512
            or any(part in ("", ".", "..") for part in filename.split("/"))
            or any(ord(char) < 32 or char in "\\%" for char in filename)):
        raise ValueError("Choose a supported publisher file.")
    zenodo = zenodo_record_id(record_url)
    if zenodo:
        return f"{ZENODO}/api/records/{zenodo}/files/{quote(filename, safe='')}/content"
    repo = canonical_topic(record_url)
    if record_url == f"{BASE}/datasets/{repo}" and "/" in repo and REPO_ID.fullmatch(repo):
        if not isinstance(version, str) or not REVISION.fullmatch(version):
            raise ValueError("A pinned Hugging Face revision is required.")
        return f"{record_url}/resolve/{version}/{quote(filename, safe='/')}"
    raise ValueError("File checking is limited to Zenodo and pinned Hugging Face records.")


def check_publisher_file(record_url, version, filename):
    url = file_check_url(record_url, version, filename)
    request = Request(url, method="HEAD", headers={"User-Agent": "DatasetScout/0.1"})
    code = None
    try:
        with build_opener(NoFileRedirect()).open(request, timeout=TIMEOUT) as response:
            code = response.status
    except HTTPError as error:
        code = error.code
        error.close()
    except OSError:
        pass
    if code is None:
        status = "Publisher unavailable or timed out"
    elif 200 <= code < 300:
        status = "File endpoint responded; contents not tested"
    elif 300 <= code < 400:
        status = "Publisher redirects; destination not checked"
    elif code in (401, 403):
        status = "Access denied or authentication required"
    elif code in (404, 410):
        status = "File not found or hidden"
    elif code in (405, 501):
        status = "Publisher does not support this check"
    else:
        status = f"Publisher returned HTTP {code}"
    return {"status": status, "http_status": code, "observed_at": datetime.now(timezone.utc).isoformat()}


def publisher_manifest(candidate, version, files, name_key, access):
    """Retain a bounded publisher listing; this does not test a download."""
    listed = {}
    if isinstance(files, list):
        for file in files:
            name = file.get(name_key) if isinstance(file, dict) else None
            if not isinstance(name, str) or not name.strip():
                continue
            size = file.get("size")
            entry = {"name": name, "bytes": size if type(size) is int and size >= 0 else None}
            if isinstance(file.get("access"), str):
                entry["access"] = file["access"]
            listed.setdefault(name, entry)
    candidate.setdefault("publisher_records", []).append({
        "publisher": candidate["publisher"], "url": candidate["url"],
        "version": version[:100] if isinstance(version, str) and version.strip() else None,
        "access": access, "observed_at": datetime.now(timezone.utc).isoformat(),
        "file_count": len(listed) if isinstance(files, list) else None,
        "files": list(listed.values())[:20],
    })


def citation_metadata(candidate, creators, year):
    names = [entry["name"].strip() for entry in creators[:30]
             if isinstance(entry, dict) and isinstance(entry.get("name"), str) and entry["name"].strip()] if isinstance(creators, list) else []
    candidate["citation"] = {"creators": names, "year": year if type(year) is int and 1000 <= year <= 9999 else None,
                             "source": candidate["url"]}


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
    revision = details.get("sha")
    if not isinstance(revision, str) or not REVISION.fullmatch(revision):
        revision = None
    access = ("Publisher approval needed" if gated is True or gated in ("auto", "manual")
              else "Public repository; file downloads not tested" if gated is False and details.get("private") is False
              else "Unverified")
    publisher_manifest(candidate, revision, files, "rfilename", access)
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


def dataset_search_terms(brief):
    # Preserve identifiers like PM2.5 and years instead of applying catalog synonyms.
    brief = re.sub(r"\b(?:i|we)['’](?:m|d|ll|ve|re)\b", "", brief.casefold())
    return list(dict.fromkeys(word for word in SEARCH_WORD.findall(brief) if word not in QUERY_FILLER))[:8]


def dataset_queries(brief):
    terms = dataset_search_terms(brief)
    if not terms:
        return []
    queries = [terms]
    if len(terms) > 2:
        topic_words = [word for word in terms if word not in QUERY_QUALIFIERS]
        queries.append((topic_words or terms)[:2])
    return queries


def search_listings(source, queries, list_rows):
    """Try shorter queries only after successful empty listings, never after an error."""
    source["queries"] = []
    for query in dict.fromkeys(queries):
        source["queries"].append(query)
        try:
            rows = list_rows(query)
            if not isinstance(rows, list):
                raise ValueError("Invalid provider search response.")
        except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
            source["status"] = failure_status(error)
            return []
        if rows:
            return rows
    source["status"] = "empty"
    return []


def hub_listings(get, brief, source, deep=False):
    queries = dataset_queries(brief)
    if not queries:
        source["status"] = "empty"
        return {}
    terms = queries[0]
    text = [" ".join(words) for words in queries]
    # Leave already concise queries intact, including punctuation understood by the Hub.
    if SEARCH_WORD.findall(brief.casefold()) == terms:
        text[0] = brief
    if len(terms) > 1:
        text.append(queries[-1][0])

    def list_rows(query):
        params = urlencode({"search": query, "limit": 10, "sort": "downloads", "direction": -1})
        return json.loads(get(f"{BASE}/api/datasets?{params}"))

    rows = search_listings(source, text, list_rows)
    extra = []
    if deep and len(terms) > 2 and (rows or source["status"] == "empty"):
        descriptive = {"english", "multilingual", "large", "small", "short", "images", "image",
                       "recordings", "transcripts", "classification", "annotations", "categories",
                       "dataset", "data", "examples", "labeled", "labelled", "annotated"}
        distinctive = [term for term in terms if term not in descriptive and not term.isdecimal()]
        if distinctive:
            keyword = distinctive[-1]
            if len(keyword) > 4 and keyword.endswith("s") and not keyword.endswith(("ss", "us", "is")):
                keyword = keyword[:-1]
            if keyword.casefold() not in [query.casefold() for query in source["queries"]]:
                source["queries"].append(keyword)
                try:
                    extra = list_rows(keyword)
                    if not isinstance(extra, list):
                        raise ValueError("Invalid provider response.")
                except (OSError, ValueError, TypeError, KeyError, RecursionError):
                    source["status"] = "partial" if rows else "unavailable"
                    extra = []
    candidates = {}
    for row in rows[:3 if deep and extra else 10] + extra[:3]:
        if not isinstance(row, dict) or row.get("private") or row.get("disabled"):
            continue
        repo = row.get("id")
        if isinstance(repo, str) and REPO_ID.fullmatch(repo):
            candidates.setdefault(repo, row)
    if rows and not candidates:
        source["status"] = "empty"
    return candidates


def discover(brief, filters, get=fetch, deep=False):
    """Return a bounded Hugging Face shortlist and source outcome."""
    source = {"name": "Hugging Face", "status": "unavailable", "found": 0, "cards_read": 0}
    if not brief:
        return [], {**source, "status": "skipped"}
    exact = brief.strip()
    exact_lookup = "/" in exact and REPO_ID.fullmatch(exact) is not None
    details = None
    try:
        if exact_lookup:
            source["queries"] = [exact]
            details = json.loads(get(f"{BASE}/api/datasets/{exact}/revision/main"))
            if not isinstance(details, dict) or not isinstance(details.get("id"), str):
                return [], source
            repo = details["id"]
            candidates = {repo: details} if (
                REPO_ID.fullmatch(repo) and repo.casefold() == exact.casefold()
                and not details.get("private") and not details.get("disabled")
            ) else {}
        else:
            candidates = hub_listings(get, brief, source, deep=deep)
    except HTTPError as error:
        status = "empty" if exact_lookup and error.code == 404 else failure_status(error)
        return [], {**source, "status": status}
    except (OSError, ValueError, RecursionError) as error:
        return [], {**source, "status": failure_status(error)}

    if not candidates:
        return [], {**source, "status": "empty" if exact_lookup else source["status"]}
    repo_rows = list(candidates.items())[:6 if deep else 3]
    with ThreadPoolExecutor(max_workers=len(repo_rows)) as pool:
        entries = list(pool.map(lambda item: hub_candidate(*item, filters, get, details), repo_rows))
    cards_read = sum("overview" in entry["evidence"] for entry in entries)
    return entries, {**source, "status": "ok" if cards_read == len(entries) and source["status"] != "partial" else "partial",
                     "found": len(candidates), "cards_read": cards_read}


def hub_candidate(repo, row, filters, get, details):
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
    return entry


class DescriptionText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def discover_zenodo(brief, filters, get=fetch, deep=False):
    source = {"name": "Zenodo", "status": "unavailable", "found": 0}
    if not brief:
        return [], {**source, "status": "skipped"}
    # Build provider syntax only from escaped literal words, never the raw brief.
    queries = [' '.join(f'"{term}"' for term in terms) for terms in dataset_queries(brief)]

    def list_rows(query, page=1):
        params = urlencode({"q": query, "type": "dataset", "size": 5, "page": page})
        return json.loads(get(f"{ZENODO}/api/records?{params}"))["hits"]["hits"]

    exact = zenodo_record_id(brief)
    if exact:
        source["queries"] = [brief]
        try:
            row = json.loads(get(f"{ZENODO}/api/records/{exact}"))
            if not isinstance(row, dict) or row.get("id") != exact:
                return [], source
            if row.get("metadata", {}).get("resource_type", {}).get("type") != "dataset":
                return [], {**source, "status": "not_dataset"}
            rows = [row]
        except (OSError, ValueError, TypeError, AttributeError, RecursionError) as error:
            status = "empty" if isinstance(error, HTTPError) and error.code == 404 else failure_status(error)
            return [], {**source, "status": status}
    else:
        rows = search_listings(source, queries, list_rows)
    if not rows:
        return [], source
    if deep and len(rows) == 5:
        rows = extend_page(rows, source, list_rows)

    candidates = []
    for row in rows[:10 if deep else 5]:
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
        published = metadata.get("publication_date")
        year = int(published[:4]) if isinstance(published, str) and re.fullmatch(r"[0-9]{4}", published[:4]) else None
        citation_metadata(candidate, metadata.get("creators"), year)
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
        if access == "open" and isinstance(files, list) and any(
            isinstance(file, dict) and isinstance(file.get("key"), str) and file["key"].strip()
            for file in files
        ):
            observe(candidate, "access", "Public download", "Zenodo access metadata",
                    "The record declares open access and lists attached files.", page)
        publisher_manifest(candidate, metadata.get("version"), files, "key",
                           {"open": "Open according to record; file downloads not tested",
                            "restricted": "Publisher approval needed", "closed": "Restricted",
                            "embargoed": "Embargoed"}.get(access, "Unverified"))
        refresh_checks(candidate, filters)
        candidates.append(candidate)
    return candidates[:8 if deep else 3], listing_status(source, candidates)


def extend_page(rows, source, list_rows):
    source["pages"] = [1, 2]
    try:
        extra = list_rows(source["queries"][-1], 2)
        if not isinstance(extra, list):
            raise ValueError("Invalid provider page.")
        return rows + extra
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        source["status"] = "partial"
        return rows


def listing_status(source, candidates):
    status = "partial" if source["status"] == "partial" else "ok" if candidates else "empty"
    return {**source, "status": status, "found": len(candidates)}


PAPER_RELATIONS = {"IsSupplementTo", "IsReferencedBy", "IsCitedBy", "IsDocumentedBy",
                   "References", "Cites", "IsRequiredBy"}


def related_paper_relations(metadata, doi):
    identifiers = metadata.get("relatedIdentifiers")
    if not isinstance(identifiers, list):
        return []
    return sorted({entry["relationType"] for entry in identifiers
                   if isinstance(entry, dict) and entry.get("relatedIdentifierType") == "DOI"
                   and normalize_doi(entry.get("relatedIdentifier")) == doi
                   and isinstance(entry.get("relationType"), str)
                   and entry["relationType"] in PAPER_RELATIONS})


def datasets_linked_to_doi(doi, source, get):
    # Verify each returned relationship locally; search-index matches alone are insufficient.
    escaped = doi.replace("\\", "\\\\").replace('"', '\\"')
    query = f'relatedIdentifiers.relatedIdentifier:"{escaped}"'
    source["queries"].append(query)
    params = urlencode({"query": query, "resource-type-id": "dataset", "page[size]": 8})
    rows = json.loads(get(f"{DATACITE}/dois?{params}"))["data"]
    if not isinstance(rows, list):
        raise ValueError("Invalid related DOI response.")
    return rows


def discover_datacite(brief, filters, get=fetch, deep=False):
    source = {"name": "DataCite", "status": "unavailable", "found": 0}
    if not brief:
        return [], {**source, "status": "skipped"}
    queries = [" AND ".join(f'"{term}"' for term in terms[:4]) for terms in dataset_queries(brief)]

    def list_rows(query, page=1):
        params = urlencode({"query": query, "resource-type-id": "dataset",
                            "sort": "relevance", "page[size]": 8, "page[number]": page})
        return json.loads(get(f"{DATACITE}/dois?{params}"))["data"]

    exact = normalize_doi(brief)
    related_lookup = False
    if exact:
        source["queries"] = [exact]
        try:
            record = json.loads(get(f"{DATACITE}/dois/{quote(exact, safe='/')}"))["data"]
            if not isinstance(record, dict):
                raise ValueError("Invalid DOI record.")
            if normalize_doi(record.get("attributes", {}).get("doi")) != exact:
                return [], {**source, "status": "empty"}
            related_lookup = record["attributes"].get("types", {}).get("resourceTypeGeneral") != "Dataset"
            rows = [] if related_lookup else [record]
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
            if isinstance(error, HTTPError) and error.code == 404:
                related_lookup = True
                rows = []
            else:
                return [], {**source, "status": failure_status(error)}
        if related_lookup:
            try:
                rows = datasets_linked_to_doi(exact, source, get)
            except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
                return [], {**source, "status": failure_status(error)}
            if not rows:
                return [], {**source, "status": "no_related_datasets"}
    else:
        rows = search_listings(source, queries, list_rows)
    if not rows:
        return [], source
    if deep and not exact and len(rows) == 8:
        rows = extend_page(rows, source, list_rows)

    candidates = []
    for row in rows[:16 if deep else 8]:
        metadata = row.get("attributes") if isinstance(row, dict) else None
        if not isinstance(metadata, dict):
            continue
        resource = metadata.get("types")
        doi = normalize_doi(metadata.get("doi") or row.get("id"))
        if not doi or not isinstance(resource, dict) or resource.get("resourceTypeGeneral") != "Dataset":
            continue
        relations = related_paper_relations(metadata, exact) if related_lookup else []
        if related_lookup and (not relations or doi == exact):
            continue
        titles = metadata.get("titles")
        title = next((entry["title"].strip() for entry in titles
                      if isinstance(entry, dict) and isinstance(entry.get("title"), str)
                      and entry["title"].strip()), "") if isinstance(titles, list) else ""
        if not title:
            continue
        descriptions = metadata.get("descriptions")
        description = next((entry["description"] for entry in descriptions
                            if isinstance(entry, dict) and entry.get("descriptionType") == "Abstract"
                            and isinstance(entry.get("description"), str)), "") if isinstance(descriptions, list) else ""
        parser = DescriptionText()
        parser.feed(description)
        parser.close()
        excerpt = " ".join(" ".join(parser.parts).split())
        if len(excerpt) > 650:
            excerpt = excerpt[:647].rstrip() + "…"
        page = "https://doi.org/" + quote(doi, safe="/")
        item = make_candidate(f"datacite:{doi}", title, "DataCite", page, doi, excerpt,
                              "DataCite abstract", page, filters, "No abstract was available in DataCite.")
        citation_metadata(item, metadata.get("creators"), metadata.get("publicationYear"))
        if relations:
            item["related_doi"] = exact
            item["evidence"]["doi_relationship"] = {
                "title": "DataCite declared DOI relationship",
                "text": f"Dataset metadata declares {', '.join(relations)} for DOI {exact}. "
                        "This establishes a declared link, not independent proof of paper usage.",
                "url": page,
            }
        version = metadata.get("version")
        if isinstance(version, str) and version.strip():
            item["version"] = version.strip()[:100]
            item["evidence"]["version"] = {"title": "DataCite version declaration",
                                           "text": "Version: " + item["version"], "url": page}
        publisher_manifest(item, version, None, "key", "Unverified")
        rights = metadata.get("rightsList")
        if isinstance(rights, list) and len(rights) == 1 and isinstance(rights[0], dict):
            license_name = declared_license(rights[0].get("rightsIdentifier"))
            if license_name:
                observe(item, "license", license_name, "DataCite rights declaration",
                        f"The DOI record declares {license_name}.", f"{DATACITE}/dois/" + quote(doi, safe="/"))
        refresh_checks(item, filters)
        candidates.append(item)
    if related_lookup and not candidates:
        return [], {**source, "status": "no_related_datasets"}
    return candidates[:12 if deep else 5], listing_status(source, candidates)


def dataset_result(source, candidates, limit):
    return candidates[:limit], {**source, "status": "ok" if candidates else "empty",
                                "found": len(candidates)}


def description_excerpt(value):
    if not isinstance(value, str):
        return ""
    parser = DescriptionText()
    parser.feed(value)
    parser.close()
    text = " ".join(" ".join(parser.parts).split())
    return text if len(text) <= 650 else text[:647].rstrip() + "…"


def dataverse_page(doi):
    return f"{DATAVERSE}/dataset.xhtml?" + urlencode({"persistentId": "doi:" + doi})


def dataverse_version(major, minor):
    return f"{major}.{minor}" if type(major) is int and major > 0 and type(minor) is int and minor >= 0 else None


def dataverse_details(doi, filters, get):
    params = urlencode({"persistentId": "doi:" + doi})
    data = json.loads(get(f"{DATAVERSE}/api/datasets/:persistentId/?{params}"))["data"]
    version = data["latestVersion"]
    if (normalize_doi(version.get("datasetPersistentId")) != doi or version.get("versionState") != "RELEASED"):
        raise ValueError("Dataverse did not return the requested published version.")
    citation = version["metadataBlocks"]["citation"]["fields"]
    fields = {field["typeName"]: field["value"] for field in citation if isinstance(field, dict)}
    title = fields.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("No published dataset title.")
    descriptions = fields.get("dsDescription", [])
    excerpt = description_excerpt(" ".join(
        entry.get("dsDescriptionValue", {}).get("value", "") for entry in descriptions
        if isinstance(entry, dict) and isinstance(entry.get("dsDescriptionValue", {}).get("value"), str)
    )) if isinstance(descriptions, list) else ""
    page = dataverse_page(doi)
    item = make_candidate(f"dataverse:{doi}", title, "Harvard Dataverse", page, doi, excerpt,
                          "Dataverse published description", page, filters, "No description was declared.")
    authors = fields.get("author", [])
    creators = [{"name": author.get("authorName", {}).get("value")} for author in authors
                if isinstance(author, dict)] if isinstance(authors, list) else []
    date = data.get("publicationDate")
    citation_metadata(item, creators, int(date[:4]) if isinstance(date, str) and re.fullmatch(r"[0-9]{4}", date[:4]) else None)
    license_data = version.get("license")
    license_name = declared_license(license_data.get("rightsIdentifier")) if isinstance(license_data, dict) else None
    if license_name:
        observe(item, "license", license_name, "Dataverse published license",
                f"The published dataset version declares {license_name}.", page)
    rows = version.get("files")
    files = []
    restrictions = []
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                continue
            filename = row.get("label")
            if not isinstance(filename, str) or not filename.strip():
                continue
            metadata = row.get("dataFile")
            directory = row.get("directoryLabel")
            name = f"{directory}/{filename}" if isinstance(directory, str) and directory else filename
            restriction = row.get("restricted")
            restrictions.append(restriction)
            files.append({"name": name, "size": metadata.get("filesize") if isinstance(metadata, dict) else None,
                          "access": "Restricted" if restriction is True else
                                    "Unrestricted (publisher declaration)" if restriction is False else "Unverified"})
    access = "Unverified"
    if restrictions and len(restrictions) == len(rows):
        if all(flag is False for flag in restrictions):
            access = "All listed files declared unrestricted; downloads not tested"
            observe(item, "access", "Public download", "Dataverse file access declarations",
                    "All listed file metadata declares unrestricted access; download success is untested.", page)
        elif all(flag is True for flag in restrictions):
            access = "Restricted files"
            observe(item, "access", "Restricted access", "Dataverse file access declarations",
                    "All listed files are marked restricted.", page)
        elif any(flag is True for flag in restrictions):
            access = "Contains restricted files; inspect individual access declarations"
    publisher_manifest(item, dataverse_version(version.get("versionNumber"), version.get("versionMinorNumber")),
                       files if isinstance(rows, list) else None, "name", access)
    refresh_checks(item, filters)
    return item


def discover_dataverse(brief, filters, get=fetch, deep=False):
    source = {"name": "Harvard Dataverse", "status": "unavailable", "found": 0}
    if not brief:
        return [], {**source, "status": "skipped"}
    exact = dataverse_record_doi(brief) or normalize_doi(brief)
    if exact:
        source["queries"] = [exact]
        try:
            return dataset_result(source, [dataverse_details(exact, filters, get)], 1)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
            status = "empty" if isinstance(error, HTTPError) and error.code == 404 else failure_status(error)
            return [], {**source, "status": status}
    queries = [" AND ".join(f'"{word}"' for word in terms[:4]) for terms in dataset_queries(brief)]

    def list_rows(query, page=1):
        params = urlencode({"q": query, "type": "dataset", "per_page": 5, "start": (page - 1) * 5})
        return json.loads(get(f"{DATAVERSE}/api/search?{params}"))["data"]["items"]

    rows = search_listings(source, queries, list_rows)
    if not rows:
        return [], source
    if deep and len(rows) == 5:
        rows = extend_page(rows, source, list_rows)
    items = []
    seen = set()
    for row in rows[:10 if deep else 5]:
        if not isinstance(row, dict) or row.get("type") != "dataset" or row.get("versionState") != "RELEASED":
            continue
        doi = normalize_doi(row.get("global_id"))
        title = row.get("name")
        if not doi or doi in seen or not isinstance(title, str) or not title.strip():
            continue
        seen.add(doi)
        # Harvard's index also includes harvested records hosted elsewhere.
        page = "https://doi.org/" + quote(doi, safe="/")
        item = make_candidate(f"dataverse:{doi}", title, source["name"], page, doi,
                              description_excerpt(row.get("description")), "Dataverse search listing", page,
                              filters, "No description was available.")
        publisher_manifest(item, dataverse_version(row.get("majorVersion"), row.get("minorVersion")),
                           None, "name", "Unverified")
        collection = row.get("name_of_dataverse")
        if isinstance(collection, str) and collection.strip():
            item["publisher_records"][0]["collection"] = collection[:200]
        authors = row.get("authors")
        if isinstance(authors, list):
            citation_metadata(item, [{"name": author} for author in authors if isinstance(author, str)], None)
        count = row.get("fileCount")
        if type(count) is int and count >= 0:
            item["publisher_records"][0]["file_count"] = count
        items.append(item)
    if deep:
        # Harvested rows do not advertise a local published version. Keep their DOI
        # links and do not request native file metadata from the indexing repository.
        local_indexes = [index for index, item in enumerate(items)
                         if item["publisher_records"][0]["version"]][:2]
        for index in local_indexes:
            item = items[index]
            try:
                items[index] = dataverse_details(item["doi"], filters, get)
            except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
                source["status"] = "partial"
    return items, listing_status(source, items)


def discover_europa(brief, filters, get=fetch):
    source = {"name": "Data.europa.eu", "status": "unavailable", "found": 0}
    if not brief:
        return [], {**source, "status": "skipped"}
    queries = [" ".join(terms) for terms in dataset_queries(brief)]

    def list_rows(query):
        params = urlencode({"q": query, "rows": 5})
        return json.loads(get(f"{EUROPA}/api/hub/search/ckan/package_search?{params}"))["result"]["results"]

    rows = search_listings(source, queries, list_rows)
    if not rows:
        return [], source
    candidates = []
    for row in rows[:5]:
        identifier = row.get("id") if isinstance(row, dict) else None
        if not isinstance(identifier, str) or not identifier.strip():
            continue
        translations = row.get("translation")
        translated = {}
        if isinstance(translations, dict):
            translated = translations.get("en") or next(
                (value for value in translations.values() if isinstance(value, dict) and value.get("title")), {}
            )
        if not isinstance(translated, dict):
            translated = {}
        title = row.get("title") or translated.get("title") or identifier
        if not isinstance(title, str):
            continue
        url = f"{EUROPA}/data/datasets/{quote(identifier, safe='')}?locale=en"
        doi = normalize_doi(row.get("doi"))
        excerpt = description_excerpt(row.get("notes") or translated.get("notes"))
        item = make_candidate(f"europa:{identifier}", title, source["name"], url, doi, excerpt,
                              "European portal dataset description", url, filters,
                              "The portal listing did not include a description.")
        # A catalogue license URL may identify a known SPDX/Creative Commons license.
        raw = row.get("license_id")
        license_name = declared_license(raw)
        if isinstance(raw, str):
            match = re.fullmatch(r"https?://(?:www\.)?creativecommons\.org/licenses/([a-z-]+)/([0-9.]+)/?", raw)
            if match:
                license_name = declared_license(f"cc-{match[1]}-{match[2]}")
        if license_name:
            observe(item, "license", license_name, "European portal license declaration",
                    f"The portal record declares {license_name}.", url)
        refresh_checks(item, filters)
        candidates.append(item)
    return dataset_result(source, candidates, 5)


def discover_kaggle(brief, filters, get=None):
    source = {"name": "Kaggle", "status": "unavailable", "found": 0}
    if not brief:
        return [], {**source, "status": "skipped"}
    token = os.getenv("KAGGLE_API_TOKEN", "").strip()
    if get is None:
        get = (lambda url: read_response(url, {"Authorization": f"Bearer {token}"})) if token else fetch
    queries = [" ".join(terms) for terms in dataset_queries(brief)]

    def list_rows(query):
        params = urlencode({"search": query, "page": 1})
        return json.loads(get(f"{KAGGLE}/api/v1/datasets/list?{params}"))

    rows = search_listings(source, queries, list_rows)
    if not rows:
        return [], source
    candidates = []
    for row in rows[:5]:
        slug = row.get("ref") if isinstance(row, dict) else None
        if not isinstance(slug, str) or "/" not in slug or not REPO_ID.fullmatch(slug) or row.get("isPrivate"):
            continue
        url = f"{KAGGLE}/datasets/{slug}"
        title = row.get("title") or row.get("titleNullable") or slug
        if not isinstance(title, str):
            continue
        excerpt = description_excerpt(row.get("subtitle") or row.get("subtitleNullable"))
        item = make_candidate(f"kaggle:{slug}", title.strip() or slug, "Kaggle", url, None, excerpt,
                              "Kaggle dataset listing", url, filters, "No description excerpt was available.")
        raw = row.get("licenseName") or row.get("licenseNameNullable")
        license_name = declared_license(raw.lower().replace(" ", "-")) if isinstance(raw, str) else None
        if license_name:
            observe(item, "license", license_name, "Kaggle license declaration",
                    f"The dataset listing declares {license_name}.", url)
        refresh_checks(item, filters)
        candidates.append(item)
    return dataset_result(source, candidates, 5)


def github_readme(row, get, filters):
    slug = row["full_name"]
    description = row.get("description") or ""
    if re.search(r"/awesome[-_]|/awsome[-_]|\b(?:curated list|directory of datasets)\b",
                 f"{slug} {description}", re.I):
        return None
    url = f"https://github.com/{slug}"
    try:
        document = json.loads(get(f"{GITHUB}/repos/{slug}/readme"))
        if document.get("encoding") != "base64":
            return None
        readme = b64decode(document["content"]).decode("utf-8")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None
    # A repo found by keyword alone may only contain code or link to someone else's data.
    data_evidence = re.compile(
        r"\b(?:dataset contents|data files|sample data|broadcast tracking data|"
        r"download the (?:data|dataset)|matches (?:available|included)|this repository contains (?:the |sample )?data)\b"
        r"|\([^\s)]+\.(?:csv|parquet|geojson|jsonl|zip)\)", re.I,
    )
    match = data_evidence.search(readme)
    if not match:
        return None
    start = readme.rfind("\n", 0, match.start()) + 1
    excerpt = card_excerpt(readme[start:start + 1600])
    return make_candidate(f"github:{slug.casefold()}", slug, "GitHub", url, None, excerpt,
                          "Repository README", f"{url}#readme", filters,
                          "The repository README describes dataset files.")


def discover_github(brief, filters, get=fetch):
    source = {"name": "GitHub", "status": "unavailable", "found": 0}
    if not brief:
        return [], {**source, "status": "skipped"}
    queries = [" ".join(terms[:4]) + " dataset in:name,description,readme" for terms in dataset_queries(brief)]

    def list_rows(query):
        params = urlencode({"q": query, "per_page": 10})
        return json.loads(get(f"{GITHUB}/search/repositories?{params}"))["items"]

    rows = search_listings(source, queries, list_rows)
    if not rows:
        return [], source
    repos = {}
    for row in rows[:10]:
        slug = row.get("full_name") if isinstance(row, dict) else None
        if isinstance(slug, str) and "/" in slug and REPO_ID.fullmatch(slug) and row.get("private") is False:
            repos.setdefault(slug.casefold(), row)
    if not repos:
        return dataset_result(source, [], 4)
    ranked = sorted(repos.values(), key=lambda row: not bool(re.search(
        r"open.?data|sample.?data|dataset", row["full_name"], re.I,
    )))[:6]
    with ThreadPoolExecutor(max_workers=len(ranked)) as pool:
        candidates = [entry for entry in pool.map(lambda row: github_readme(row, get, filters), ranked) if entry]
    return dataset_result(source, candidates, 4)


def discover_bigquery(brief, filters, get=None):
    source = {"name": "BigQuery", "status": "unavailable", "found": 0}
    terms = set(tokens(" ".join(dataset_search_terms(brief))))
    if not terms:
        return [], {**source, "status": "empty" if brief else "skipped"}
    if get is None:
        token = os.getenv("BIGQUERY_ACCESS_TOKEN", "").strip()
        if not token:
            return [], {**source, "status": "auth_required"}
        headers = {"Authorization": f"Bearer {token}"}
        quota_project = os.getenv("BIGQUERY_QUOTA_PROJECT", "").strip()
        if quota_project:
            headers["x-goog-user-project"] = quota_project
        get = lambda url: read_response(url, headers)
    matches = []
    page_token = None
    partial = False
    for _ in range(2):
        params = {"maxResults": 500, "fields": "datasets(datasetReference,friendlyName),nextPageToken"}
        if page_token:
            params["pageToken"] = page_token
        try:
            body = json.loads(get(f"{BIGQUERY_DATASETS}?{urlencode(params)}"))
            rows = body.get("datasets", [])
            if not isinstance(rows, list):
                raise ValueError("Invalid BigQuery catalog response.")
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
            if not matches:
                return [], {**source, "status": failure_status(error)}
            partial = True
            break
        for row in rows:
            ref = row.get("datasetReference") if isinstance(row, dict) else None
            dataset = ref.get("datasetId") if isinstance(ref, dict) else None
            if not isinstance(dataset, str) or not re.fullmatch(r"[A-Za-z0-9_]+", dataset):
                continue
            title = row.get("friendlyName")
            title = title if isinstance(title, str) and title.strip() else dataset
            overlap = len(terms.intersection(tokens(f"{dataset} {title}")))
            if overlap:
                matches.append((-overlap, dataset, title))
        page_token = body.get("nextPageToken")
        if not page_token:
            break
    candidates = []
    for _, dataset, title in sorted(matches)[:5]:
        params = urlencode({"project": BIGQUERY_PROJECT, "p": BIGQUERY_PROJECT, "d": dataset, "page": "dataset"})
        url = f"https://console.cloud.google.com/bigquery?{params}"
        excerpt = f"BigQuery lists this dataset as {BIGQUERY_PROJECT}.{dataset}. Open it in BigQuery to inspect tables and access requirements."
        candidates.append(make_candidate(f"bigquery:{BIGQUERY_PROJECT}.{dataset}", title, "BigQuery", url,
                                         None, excerpt, "BigQuery public project listing", url, filters, ""))
    results, status = dataset_result(source, candidates, 5)
    if partial:
        status["status"] = "partial"
    elif page_token:
        status["status"] = "limited"
    return results, status


def merge_duplicates(candidates, filters=None):
    unique = {}
    for candidate in candidates:
        key = candidate["doi"] or candidate["id"]
        if key not in unique:
            unique[key] = candidate
            continue
        first = unique[key]
        if not first.get("citation") and candidate.get("citation"):
            first["citation"] = candidate["citation"]
        first["repositories"].extend(source for source in candidate["repositories"]
                                     if source not in first["repositories"])
        if candidate.get("publisher_records"):
            records = first.setdefault("publisher_records", [])
            records.extend(record for record in candidate["publisher_records"] if not any(
                existing["url"] == record["url"] and existing["version"] == record["version"]
                for existing in records
            ))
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


def online_providers():
    providers = {
        "Hugging Face": discover, "Zenodo": discover_zenodo, "DataCite": discover_datacite,
        "Data.europa.eu": discover_europa, "Kaggle": discover_kaggle,
        "GitHub": discover_github, "BigQuery": discover_bigquery,
        "Harvard Dataverse": discover_dataverse,
    }
    if os.getenv("BRAVE_SEARCH_API_KEY", "").strip():
        providers["Web search"] = discover_web
    return providers


def discover_web(brief, filters, get=None):
    """Return unverified dataset leads from an explicitly enabled web index."""
    source = {"name": "Web search", "status": "unavailable", "found": 0}
    if get is None:
        token = os.getenv("BRAVE_SEARCH_API_KEY", "").strip()
        if not token:
            return [], {**source, "status": "auth_required"}
        get = lambda url: read_response(url, {"X-Subscription-Token": token})
    words = dataset_search_terms(brief)
    if not words:
        return [], {**source, "status": "skipped"}
    query = " ".join(words) + " dataset"
    source["queries"] = [query]
    params = urlencode({"q": query, "count": 6, "country": "ALL"})
    try:
        rows = json.loads(get("https://api.search.brave.com/res/v1/web/search?" + params)).get("web", {}).get("results", [])
        if not isinstance(rows, list):
            raise ValueError("Invalid web search response.")
    except (OSError, ValueError, TypeError, AttributeError, RecursionError) as error:
        return [], {**source, "status": failure_status(error)}
    candidates = []
    for row in rows[:6]:
        if not isinstance(row, dict) or not isinstance(row.get("url"), str):
            continue
        url = row["url"]
        try:
            parts = urlsplit(url)
            if parts.scheme not in ("https", "http") or not parts.hostname or parts.username or parts.password:
                continue
        except ValueError:
            continue
        title = description_excerpt(row.get("title"))
        if not title:
            continue
        snippet = description_excerpt(row.get("description"))
        item = make_candidate("web:" + url, title, "Web search", url, None, "",
                              "", "", filters, snippet or "Open the publisher page to inspect this lead.")
        item["discovery_lead"] = True
        candidates.append(item)
    return dataset_result(source, candidates, 6)


def provider_results(brief, filters, providers, alternatives=(), deep=False):
    def run(name, provider):
        start = monotonic()
        try:
            if deep and provider in (discover, discover_zenodo, discover_datacite, discover_dataverse):
                rows, status = provider(brief, filters, deep=True)
            else:
                rows, status = provider(brief, filters)
            if alternatives and status["status"] in ("ok", "empty", "partial") and (deep or not rows):
                alternative = alternatives[0] if deep else alternatives[-1]
                try:
                    extra, extra_status = provider(alternative, filters)
                except Exception:
                    logging.exception("Alternative discovery query failed: %s", name)
                    extra, extra_status = [], {"status": "unavailable", "queries": [alternative]}
                unique = {item["id"]: item for item in rows}
                for item in extra:
                    unique.setdefault(item["id"], item)
                rows = list(unique.values())
                queries = status.get("queries", []) + extra_status.get("queries", [])
                status = {**status, "queries": list(dict.fromkeys(queries)),
                          "found": len(rows), "status": (
                              "partial" if rows and extra_status["status"] not in ("ok", "empty")
                              else "partial" if rows and status["status"] == "partial"
                              else "ok" if rows else extra_status["status"]
                          )}
        except Exception:
            logging.exception("Discovery provider failed: %s", name)
            rows, status = [], {"name": name, "found": 0, "status": "unavailable"}
        return rows, {**status, "elapsed_ms": round((monotonic() - start) * 1000)}

    with ThreadPoolExecutor(max_workers=len(providers)) as pool:
        futures = {pool.submit(run, name, provider): name for name, provider in providers.items()}
        for future in as_completed(futures):
            yield futures[future], future.result()


def search_online(brief, filters, providers=None, deep=False):
    providers = online_providers() if providers is None else providers
    outcomes = dict(provider_results(brief, filters, providers, deep=deep))
    candidates = [item for name in providers for item in outcomes[name][0]]
    return merge_duplicates(candidates, filters), [outcomes[name][1] for name in providers]


def rank_shortlist(candidates, brief="", alternatives=()):
    """Prefer exact IDs and topical matches over provider or filter-only matches."""
    order = {"match": 0, "candidate": 1, "unknown": 2, "miss": 3}
    query = set(tokens(" ".join(dataset_search_terms(brief))))
    for alternative in alternatives:
        query.update(tokens(" ".join(dataset_search_terms(alternative))))
    exact = f"huggingface:{brief.strip().casefold()}"
    doi = normalize_doi(brief)
    zenodo = zenodo_record_id(brief)

    def key(item):
        if item.get("discovery_lead"):
            return 4, 0, 0, order[item["fit"]]
        repo_ids = [repo["id"] for repo in item.get("repositories", [])]
        identifiers = [item["id"], *repo_ids]
        if ((doi and item.get("doi") == doi) or (zenodo and f"zenodo:{zenodo}" in identifiers)
                or any(identifier.casefold() == exact for identifier in identifiers)):
            return 0, 0, 0, order[item["fit"]]
        if doi and item.get("related_doi") == doi:
            return 1, -1, 0, order[item["fit"]]
        names = " ".join(identifier.rsplit("/", 1)[-1].split(":")[-1] for identifier in identifiers)
        title_hits = query.intersection(tokens(f'{item.get("name", "")} {names}'))
        topical_hits = query.intersection(item.get("keyword_hits", []))
        overview = item.get("evidence", {}).get("overview")
        if overview:
            topical_hits.update(query.intersection(tokens(overview["text"])))
        matched = title_hits | topical_hits
        tier = 1 if matched or not query else 2 if repo_ids else 3
        return tier, -len(matched), -len(title_hits), order[item["fit"]]

    return sorted(candidates, key=key)
