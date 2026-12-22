# Dataset Scout

Dataset Scout helps you shortlist research datasets and inspect the source evidence behind each result. It comes with nine datasets across images, text, tabular data, and time series, curated from UCI and author-maintained documentation.

## Run locally

Requires Python 3.10 or later. From this folder, run:

```sh
python3 app.py
```

Open [Dataset Scout](http://127.0.0.1:8000). Try **Clothing images**, **SMS spam**, or **Bike demand** for a complete search. Use **Browse catalog** for the full list and source links. Use `python3 app.py --port 8001` when the default port is busy.

### Search online

Enter a dataset topic such as `air quality` or `Football off the ball Movement`, enable **Search online**, and select **Find datasets**. Dataset Scout searches the local catalog plus [Hugging Face](https://huggingface.co/docs/hub/api), [Zenodo](https://developers.zenodo.org/#records), [DataCite](https://support.datacite.org/docs/rest-api), [Data.europa.eu](https://data.europa.eu/api/hub/search/), [Kaggle](https://www.kaggle.com/docs/api), [GitHub](https://docs.github.com/en/rest/search/search#search-repositories), [Harvard Dataverse](https://dataverse.harvard.edu/), and the [BigQuery public datasets project](https://docs.cloud.google.com/bigquery/public-data). Each provider reports its own status. The shortlist is bounded per source, and results with the same explicit DOI share one card. GitHub candidates require dataset evidence in the repository README. Do not infer a dataset license from the repository's software license.

Open **Online sources and terms** to choose Quick Search (Hugging Face, Zenodo and DataCite), Deep Search (broader source coverage and a bounded second page from Zenodo, DataCite and Harvard Dataverse), or supply a more specific topic, such as `football player tracking`. This changes online retrieval and ranking without changing your research brief or filters. Preliminary candidates appear as individual sources finish. Once the final ranking is ready, **Load more results** reveals the next eight candidates from the same deduplicated shortlist. **Cancel search** stops receiving updates. A provider request already in flight can continue until it returns or times out.

Harvard Dataverse needs no API key. It contributes published dataset records, including metadata harvested from other repositories. Deep Search inspects the published version, license and file restrictions of up to two locally indexed versions. It retains external DOI links for harvested listings and does not infer their access. For a direct Harvard Dataverse record URL, include Harvard Dataverse in the online sources; the exact lookup retrieves its published metadata.

Online search pulls topic words from the brief and tries a shorter query when a source returns no results. It preserves terms such as `PM2.5` and years. Optionally enable **AI search terms** to ask Gemini for domain-specific alternatives and semantically rerank up to ten evidence-bearing candidates. Deep mode may use a second alternative; the manual online topic takes precedence. AI failure falls back to ordinary retrieval or ranking. Open **Queries sent to sources** to see queries and attempted pages. If a local search has no candidates, **Search public sources** reruns the brief online.

Paste a DataCite DOI, [Zenodo record URL](https://developers.zenodo.org/#records), or Hugging Face dataset URL into an online brief to inspect an exact record. Enter a paper DOI to look for datasets that explicitly declare a matching [DataCite relationship](https://support.datacite.org/docs/connecting-to-works). A declared relationship is not independent proof that a paper used the data. **Publisher files and versions** displays up to 20 named files per publisher record, documented sizes, version or revision, access declarations and metadata observation time. Choose **Check file endpoint** to test the HTTP response for a Zenodo file or a pinned Hugging Face file; no content is downloaded and redirects are not followed. If configured with `BRAVE_SEARCH_API_KEY`, the optional **Web search** source adds unverified web leads (never verified recommendations); it may require a separately billed provider plan and is never selected automatically. See [Brave Web Search API](https://api-dashboard.search.brave.com/documentation/services/web-search) and [DataCite pagination](https://support.datacite.org/docs/pagination).

BigQuery uses the public project's dataset listing API and links to the console. It reads metadata and does not run SQL or export data. To enable it, set `BIGQUERY_ACCESS_TOKEN` to a Google Cloud OAuth access token with BigQuery or Cloud Platform scope before starting the app. If Google requires a quota project, set `BIGQUERY_QUOTA_PROJECT` to your project ID. Refresh the token when it expires. Kaggle tries public listing and supports a server-side `KAGGLE_API_TOKEN` when authentication is needed. Keep those values in your local Git-ignored `.env`.

Filter checks link to available source declarations. Hugging Face count checks use documented splits for a single configuration. Use **Example count scope** to choose total, training, validation, or test examples. Zenodo checks supported record licenses and explicit access metadata. DataCite, Data.europa.eu, and Kaggle report supported license declarations when available. Public listings leave file access unverified unless the source explicitly provides suitable evidence. Missing facts, ambiguous counts, and disagreements between merged records stay unverified.

Enter an exact Hugging Face identifier such as `rajpurkar/squad` to look up that repository directly. For online searches, exact matches come first, then records with more overlap in their titles and available evidence. Filter compatibility breaks ties between equally topical candidates.

Select **Compare** on up to three results to see their metadata and filter evidence side by side. The JSON export includes the submitted query, source status, and evidence for your selected results. With no selection, it exports the full ranked shortlist, including results you have yet to reveal.

The recommendation shows why a candidate fits, links the evidence, and shows a close alternative when one is available. If a required condition fails or cannot be verified, the app can show **No verified match** and explain the closest candidate's blocker. Recommendations are based on the requirements you entered and the available evidence.

Choose **Check CSV sample** on any result to inspect a local UTF-8 CSV with a header row. The browser checks up to 5,000 data rows in files up to 2 MiB for blank cells, duplicate rows, inconsistent column counts, and header problems. It shows the scope and a preparation checklist when it finds issues. Your CSV stays in the browser. The report applies to the file you selected and is not a quality claim about the whole published dataset.

Select **Compare** on two or three results to see their CSV findings side by side, including the row count, issue counts with denominators, and **Not assessed** for results without a sample. Reports can be reopened, replaced, or removed until you start a new search or reload. The existing JSON export includes aggregate findings and the check time for exported results with an assessment, but excludes the CSV, filename, and column names.

In a CSV report, choose a classification label column to inspect missing labels, class counts, proportions and the largest-to-smallest observed class ratio. Use **Save shortlist locally** to capture selected results (or all results if none are selected), then add notes and mark decisions. **Saved shortlist** reopens the browser-local snapshot or imports a previously exported JSON file. Notes and decision labels remain local unless you export them.

Export either the current or saved shortlist as JSON, a plain-text research report, or BibTeX/APA-style citation drafts. Citation drafts use the available publisher metadata; missing creator and year fields are not invented.

### Enable the LLM

Create a Gemini API key in [Google AI Studio](https://aistudio.google.com/api-keys). In zsh, enter it at the hidden prompt, then start the app.

```zsh
read -rs 'GEMINI_API_KEY?Gemini API key: '
export GEMINI_API_KEY
python3 app.py
```

If you keep the environment variables in a local Git-ignored `.env` file as shell exports, start the app with `source .env && python3 app.py`.

Enable **AI review of brief** before submitting a search. You can type up to five requirements or choose **Suggest from brief** and edit the suggestions. Gemini receives the brief for suggestions and receives the brief, edited requirements, and retrieved evidence for review. The key stays on the server. The default is `gemini-3.8-flash`. Set `GEMINI_MODEL` to another model that supports [structured output](https://aistudio.google.com/docs/structured-output) if needed. Google lists Gemini 3.8 Flash text generation on its [free tier](https://aistudio.google.com/docs/pricing#gemini-3.8-flash) and may use free-tier prompts and responses to improve its products. Search and explicit filters work without a key.

## How matching works

- BM25 ranks the title and overview passages against the brief. The app shows overlapping terms as retrieval clues. The catalog is local and searches cover its nine entries.
- Python checks explicit requirements against curated metadata. Results show which filters passed, failed, or could not be verified. **Meets filters** refers only to the structured filters you selected. With a brief alone, the app presents candidates ranked by keyword relevance.
- A weak match to the research topic is flagged independently of filter compatibility. Optional AI topical assessments must cite retrieved descriptive evidence, not licensing or access metadata; a candidate assessed as unrelated is not recommended.
- With AI review enabled, the model evaluates brief requirements against passages from up to six retrieved datasets. Its structured response must cite known evidence IDs for supported or conflicting claims. The app renders source links from catalog data. A permitted citation ID is checked programmatically, while whether a citation actually supports the reasoning still requires review.
- Evidence passages are short summaries of linked source pages. A file's availability and its reuse terms are separate fields. Review the maintainer's current terms before reusing a dataset.

Add entries in [data/catalog.json](data/catalog.json) and restart the server to refresh the index. The app stores metadata and source links. Dataset files remain with their publishers.

## Architecture

```mermaid
flowchart LR
    A["Research brief + filters"] --> B["Query planning"]
    B --> C["Local BM25 catalog"]
    B --> D["Bounded public metadata APIs"]
    C --> E["Normalize, deduplicate, rank"]
    D --> E
    E --> F["Deterministic requirements"]
    F --> G["Evidence-linked recommendation"]
    F -. "Optional Gemini review" .-> G
    G --> H["Compare, save, export"]
    I["Local CSV sample"] --> H
```

The Python server handles retrieval, provider timeouts, normalization and deterministic checks. Optional Gemini planning, topical reranking and criterion review use retrieved metadata rather than inventing dataset facts. Browser JavaScript handles CSV inspection, comparisons and local saved snapshots. The core workflow needs no database, package installation or sign-in.

## Verification

The [discovery benchmark](evaluation/README.md) documents 60 queries across the original 20-query frozen benchmark and a separate 40-query diagnostic. The original benchmark passes 52/52 deterministic requirement judgments; the recent source-constrained Deep Search diagnostic retrieves 27/40 designated targets in the top ten, including 7/20 topic-style queries. These results are reproducible snapshots, not a claim of general internet search accuracy.

```sh
python3 -m unittest -v
python3 -m evaluation.benchmark --check
python3 -m evaluation.benchmark --cases evaluation/holdout_cases.json --snapshot evaluation/holdout_deep_snapshot.json
```

The checks cover example rankings, source-backed filter failures, missing license evidence, input handling, partial provider failure, file endpoint checks and the LLM response contract with a mocked API.

### Demo workflow

1. Search for a research topic with Deep Search, then inspect the queries sent and the recommendation evidence.
2. Search online for paper DOI `10.1080/11287462.2026.2728769`; inspect a declared dataset relationship.
3. Search online for `https://zenodo.org/records/7729080`; expand publisher files and choose a header-only file endpoint check.
4. Compare candidate datasets, inspect a local CSV sample, save research notes and export a report.

Provider responses can change.

## Deploy to Vercel

Import the repository into Vercel using the **Other** framework preset, or run `npx vercel deploy` from the repository root for a preview. The [deployment configuration](vercel.json) routes the UI and API to the same Python function, including the streaming search endpoint. Local startup still uses `python3 app.py`.

The catalog and uncredentialed sources work without environment variables. Leave provider keys unset for a public demo. If you enable optional providers, configure the keys as server-side Vercel environment variables and protect the credentialed deployment with access or rate controls. Do not upload your local `.env`; it is excluded by [.vercelignore](.vercelignore). The app's local concurrency limit is per process, not a deployment-wide rate limit.
