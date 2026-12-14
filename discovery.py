"""Bounded, anonymous discovery of a Hugging Face dataset and its card."""
import json
import re
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from selector import requirement_checks


HOST = "huggingface.co"
BASE = f"https://{HOST}"
TIMEOUT = 4
MAX_BYTES = 256 * 1024
REPO_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*(?:/[A-Za-z0-9][A-Za-z0-9_.-]*)?")
REVISION = re.compile(r"[0-9a-f]{40}")


class HubRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if target.scheme != "https" or target.netloc != HOST:
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    request = Request(url, headers={"User-Agent": "DatasetScout/0.1"})
    with build_opener(HubRedirect()).open(request, timeout=TIMEOUT) as response:
        body = response.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("Provider response exceeded the size limit.")
    return body.decode("utf-8")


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
    except HTTPError as error:
        return [], {**source, "status": "rate_limited" if error.code == 429 else "unavailable"}
    except (OSError, ValueError, RecursionError):
        return [], source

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

    entry = {
        "id": f"huggingface:{repo}", "name": repo, "publisher": "Hugging Face",
        "url": page, "modality": None, "tasks": None, "samples": None, "access": None, "license": None,
        "evidence": {}, "keyword_hits": [], "review": [],
        "summary": excerpt or "A dataset card excerpt was unavailable.",
    }
    entry["checks"] = requirement_checks(entry, filters)
    entry["fit"] = "unknown" if entry["checks"] else "candidate"
    if excerpt:
        entry["evidence"]["overview"] = {"title": "Dataset card", "text": excerpt, "url": card_url}
    return [entry], {**source, "status": "ok" if excerpt else "partial",
                     "found": len(candidates), "cards_read": int(bool(excerpt))}
