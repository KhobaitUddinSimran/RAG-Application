# Dataset Scout live discovery development plan

This plan extends the existing [Dataset Scout roadmap](ROADMAP.md). It covers discovery beyond the nine-entry local catalog, from the first live repository search to a measured portfolio release and a later public-web search mode.

The [research platform expansion plan](RESEARCH-PLATFORM-PLAN.md) covers work after the current multi-source app, including deeper discovery, distribution-level verification, saved projects, and reusable research exports.

**Release goal.** A researcher submits an unfamiliar dataset brief and gets a ranked shortlist from the local catalog, Hugging Face Hub, and Zenodo. Each candidate shows which requirements are met, contradicted, or unverified, with source links. The app shows the repositories searched and any that were unavailable during that run.

## 1. Product behavior

The researcher enters a brief such as “Find annotated images for crop disease classification, with at least 5,000 images and public download.” They can confirm or correct requirements before searching. A separate license preference can ask for a documented license or an exact license identifier.

1. Start discovery from the existing form using a **Search online** option. Online mode adds the two public repositories to the local catalog.
2. Show discovered candidates with dataset name, version or configuration when known, source, access, license, and a brief description.
3. Group the results by **Meets required criteria**, **Needs verification**, and **Conflicts with requirements**. Every judgment shows the source that supports it or names the missing evidence.
4. Let the user inspect the source, compare up to three candidates in a compact table, and export the shortlist and evidence as JSON. The export includes the brief, checked requirements, source status, dataset IDs, and evidence links.
5. When nothing meets every requirement, say **No verified match among the results checked**. Show promising candidates, unresolved requirements, and sources that failed. A repository outage must be distinguishable from a successful search with zero results.

The first release searches connected sources on demand and retrieves documentation and metadata only. Dataset files stay with publishers. General public-web discovery is a later release in section 9.

## 2. Source strategy

| Source | Role | Evidence to retrieve |
| --- | --- | --- |
| [Local catalog](../../data/catalog.json) | Offline baseline and curated evidence | Existing catalog summaries and publisher URLs |
| [Hugging Face Hub API](https://huggingface.co/docs/hub/api) | ML-oriented dataset discovery | Dataset repository details and the [dataset card](https://huggingface.co/docs/hub/datasets-cards), pinned to the source revision when available. Use documented [gating](https://huggingface.co/docs/hub/datasets-gated) as a separate access signal. |
| [Zenodo Records API](https://developers.zenodo.org/#records) | Research datasets and institutional deposits | Published record title, description, DOI, version, attached-file names, and declared metadata, with the record's public landing page as the source |
| [DataCite REST API](https://support.datacite.org/docs/rest-api) | Candidate for the next source expansion | Findable dataset DOI records across repositories. Follow supported publisher links for requirement evidence when possible. Use DOI identity to detect overlap with Zenodo. |

Planning probes on December 15, 2026 returned HTTP 200 and three records each for small anonymous Hugging Face, Zenodo, and DataCite searches. This established that the sample list requests responded. Detail-page usability, metadata completeness, and real-query ranking still need testing.

Implement Hugging Face and Zenodo against their documented APIs. Verify actual response fields with fixtures for the listing and detail paths before committing parser assumptions. Make each provider report its own result count, timing, freshness, and outcome. A source can return zero candidates, be rate-limited, time out, or return an unusable response. Those states should remain distinct.

## 3. Architecture and code changes

```mermaid
flowchart LR
    A[Brief and required filters] --> B[Query and requirements]
    B --> C[Local catalog, Hugging Face, Zenodo]
    C --> D[Normalize, deduplicate, rank]
    D --> E[Fetch documentation for top candidates]
    E --> F[Retrieve requirement-specific evidence]
    F --> G[Deterministic checks and optional LLM review]
    G --> H[Ranked shortlist, evidence, source status]
```

Keep the Python backend and the current HTML, CSS, and JavaScript. Add discovery behind a service used by the current search handler. Introduce only the modules needed for the first vertical slice, then split files if their responsibilities grow.

| Existing area | Planned work |
| --- | --- |
| [app.py](../../app.py) | Extend `POST /api/search` with `mode: "catalog" | "online"`, defaulting to catalog for existing callers. Return source outcomes and coverage with the results. Extend catalog capabilities to expose available online sources. |
| [selector.py](../../selector.py) | Reuse input checks and the current BM25 baseline. Make requirement evaluation work on normalized local and live candidates. Preserve offline rankings through regression tests. |
| Proposed `discovery/` | Implement source adapters, candidate normalization and deduplication, bounded fetch, cache, and orchestration. Inject a transport and clock for repeatable tests. |
| [llm.py](../../llm.py) | Accept normalized requirement IDs and retrieved evidence. Validate output against both IDs and the candidate they belong to. Keep the AI step opt-in. |
| [static/app.js](../../static/app.js) | Add online mode, required versus preferred controls, status and coverage display, evidence details, comparison, and export. Keep existing local examples functional. |
| Proposed `evaluation/live/` | Hold fixtures, query labels, reproducible evaluation commands, per-query results, and a report. Commit permitted test data only. |

Use one synchronous request for the initial bounded pipeline. Run the two repository searches concurrently, with bounded parallelism for evidence fetches. Return partial results at a shared deadline. Add background jobs only if measured verification time makes a single request impractical.

## 4. Data contracts and matching rules

| Record | Required fields |
| --- | --- |
| Requirement | ID, field, operator, target, unit or scope where relevant, mandatory or preferred, original brief span or form origin |
| Dataset candidate | Internal ID, source IDs, canonical URL, title, description, DOI when available, version or revision, available configurations, discovery provenance |
| Evidence | ID, candidate ID, version or configuration, source URL, title, section or metadata field, observation, retrieval time, and source status |
| Assessment | Candidate ID, requirement ID, state, observed value, supporting evidence IDs, concise explanation |
| Search coverage | Attempted queries by source, status and freshness per source, candidates found before and after deduplication, number checked against documentation, and any budget limit reached |

- Normalize DOI case and known resolver forms. Merge identical version DOIs and exact source IDs. Keep distinct versions under one dataset family when that relationship is documented. Keep different configurations distinct when sample size, access, or license varies. Flag cross-source duplicates on weaker evidence for review.
- Store counts with units and scope. A total-record count does not satisfy a minimum-image requirement or a minimum-training-split requirement unless the source supports that interpretation.
- Track access and license independently. Treat publisher license metadata as a declaration tied to the specific version, configuration, or file where possible. A visible landing page, a public description, or a software license alone does not establish a dataset license. Preserve disagreements across sources instead of picking whichever value satisfies the brief.
- **Met** requires positive evidence. **Conflict** requires evidence of a contradiction. **Unverified** covers missing, inaccessible, ambiguous, or disagreeing evidence. An unresolved mandatory criterion prevents a full match.
- Normalize confirmed filters into typed operators. Resolve a brief that contradicts a form filter with a visible prompt for correction. Keep the original wording so researchers can inspect how the app interpreted their brief.

## 5. Discovery, retrieval, and evidence review

1. **Plan queries.** From the brief, extract the topic, alternatives, task, and modality. Start with a deterministic query builder using up to two queries per source. Keep license, exact sample counts, and access checks for verification unless the provider has a reliable matching field. Missing provider metadata should not silently remove a potentially useful result. Optional LLM query suggestions use a strict, bounded schema and do not control which hosts the app calls.
2. **Discover and rank candidates.** Collect up to 20 results per source before deduplication. Combine relative source rank and lexical relevance over the available title and description. Compare with both a local-only baseline and an online provider-order baseline. Test embeddings only once the candidate pool and labels are stable.
3. **Verify a bounded set.** Fetch publisher documentation for up to eight unique candidates in the first release. Index small sections with heading, revision, and URL. Prefer structured metadata for exact checks and retrieve a few relevant passages per free-text requirement. Leave unprocessed candidates visibly unverified or report them only in coverage counts.
4. **Evaluate requirements.** Python evaluates explicit numeric, license, and access requirements. The LLM can extract candidate claims and assess semantic requirements such as “annotations suitable for object detection.” It receives only the selected evidence. For a Met or Conflict result, check that its approved evidence IDs belong to the candidate and its version. An eligible link still needs manual auditing for claim support.
5. **Rank the shortlist.** Put fully verified matches first, partial candidates with unresolved mandatory criteria next, and candidates with evidenced mandatory conflicts last. Rank within each group by domain relevance and met preferences. Explain the decisive criterion and show each source searched.

The initial request limits in this plan are app settings, not provider quotas. Tune them from the development benchmark and publish the release settings. Start with a 12-second route budget, shorter per-provider timeouts, and at most one retry for a transient failure if time remains. Cache successful metadata and evidence separately from search responses. Show cached evidence timestamps and treat stale access or license evidence as unverified when freshness matters.

## 6. Build order and acceptance checks

The estimates assume one developer working part-time. Expect roughly **six weeks** for the two-source portfolio release, with separate scope for broader web discovery.

| Week | Tasks | Done when |
| --- | --- | --- |
| 1 · First vertical slice | Capture three real list and detail fixtures from Hugging Face. Define candidate and source-status records. Implement one online adapter and display source links for newly discovered candidates. | An unfamiliar brief returns at least one candidate outside the local catalog, with a real source URL. Current catalog searches still pass. |
| 2 · Two-source discovery | Implement Zenodo. Run both sources concurrently. Add DOI deduplication, bounded requests, a memory cache, independent source outcomes, and fixture-based tests. | The same search can return candidates from both sources. One source timing out still allows the other source and the local catalog to return results. |
| 3 · Evidence and requirements | Fetch bounded dataset cards and record metadata. Implement typed criterion checks and version scope. Add evidence panels, the no-verified-match state, and coverage counts. | A traceable demo covers a verified match, a rejected candidate, an unknown license, and a total versus split-count mismatch. |
| 4 · Optional AI review | Add editable brief interpretation, evidence retrieval by criterion, structured LLM output, and fallback paths. Pass a live smoke run and replay the contract with fixtures. | The AI path completes with a real provider call. With the provider off or failing, online discovery and explicit checks still work. |
| 5 · Evaluation and tuning | Freeze labels, replay saved discovery responses, compare baselines with the final system, inspect failure categories, and measure latency and model use. | The report can be reproduced without external APIs. A separate live run records date, source availability and drift. |
| 6 · Release | Finish the comparison table and JSON export. Add CI, clean setup instructions, screenshot, walkthrough, results, and a tagged GitHub release. Deploy the keyless app if the public configuration is ready, or record the complete local flow. | A reviewer can run the offline benchmark, follow a newly discovered dataset through its evidence, and inspect one failure from the README. |

In the first development session, implement the single Hugging Face vertical slice for **one free-text query, one fetched dataset card, and one displayed source link**. That verifies the full provider-to-UI path before implementing additional providers or replacing the ranking logic.

**Search online** queries Hugging Face and Zenodo concurrently, shows independent outcomes, and merges candidates with matching version DOIs. A bounded in-memory cache reuses successful responses within each 60-second cache window. Results check supported publisher declarations for license, access, and Hugging Face split counts and supported tasks. The interface links evidence per requirement and flags missing or conflicting facts.

Optional AI review uses Gemini. Users can suggest and edit requirements, and the app selects evidence for each edited requirement before validating the model's citations. Automated tests cover the Gemini request and response contract and provider failure. On December 16, 2026, a live `gemini-3.5-flash-lite` check extracted an SMS spam requirement and cited the catalog overview in its review. The configured default, `gemini-3.8-flash`, returned an availability error during the check.

The [evaluation baseline](../../evaluation/README.md) is reproducible from two saved provider captures. It covers 20 queries and records 52 deterministic requirement judgments. The first run compared three rankings and found weak topical placement on the GLUE query and intermittent Zenodo timeouts. Zenodo relevance labels and an independent citation audit remain open.

Online search now prioritizes exact IDs and topical matches within the shortlist and looks up explicit Hugging Face repository IDs directly. The replay records the old and new rankings. Results support side-by-side comparison of up to three datasets and JSON export with query settings, source coverage, and evidence links. Release automation, a demo, and a broader Gemini citation audit remain open.

Online discovery now includes DataCite dataset DOI records and broader Hugging Face query variants. A football off-ball movement brief can search for soccer tracking and player-position data. The existing frozen benchmark predates this provider expansion. Evaluate its incremental relevance on a new labeled capture.

Discovery now also searches Data.europa.eu, Kaggle, GitHub, and the BigQuery public datasets project. GitHub checks repository READMEs for dataset evidence. BigQuery requires an OAuth token and reads dataset listings without running SQL. The app reports credential and provider failures independently. General public-web search remains a separate milestone.

## 7. Evaluation and release gates

Build on the roadmap's benchmark instead of maintaining two disconnected sets. Add **at least 20 online discovery cases**, with most targets absent from the nine-entry starter catalog. Include a subset of target datasets identified independently of the app. Keep held-out queries separate from ranker tuning. Cover direct queries, paraphrases, version ambiguity, duplicate mirrors, documented gating, ambiguous license, and no known match in the frozen pool.

Use three evaluation layers.

| Layer | Comparison and evidence |
| --- | --- |
| Discovery | Compare **local only**, **local plus provider order**, and **local plus normalized reranking**. Report known-target recall@10, precision@5 on pooled judgments, unique suitable datasets added beyond local search, and contribution by source. A second source is valuable when it adds relevant records after deduplication. |
| Requirements | Audit at least 50 held-out requirement judgments. Report Met, Conflict, and Unverified separately. Measure false full matches, citation support, and how often missing evidence stays unverified. Publish numerator, denominator, and representative mistakes. |
| Reliability | Replay timeouts, rate limits, malformed payloads, withheld documentation, and conflicting metadata. Report p50 and p95 latency, request counts, AI usage if enabled, and partial-result rate. Separate cached and uncached runs and note environment and sample size. |

For internet-scale coverage, use known-target recall or pooled relevance judgments and state the pool construction. There is no known denominator for all suitable datasets on the internet. Report how many briefs have suitable candidates beyond the local catalog so the comparison reflects the opportunity for discovery.

**Release gates.** Require the fixed deterministic tests to show zero confirmed full matches with an unmet or unresolved mandatory criterion. Require the fixture replay and one real smoke search per provider. Treat 90% citation support on the manual audit and p95 under the configured keyless deadline as initial engineering targets. Record shortfalls and limitations alongside results. Commit query sets, permitted minimal fixtures or extracted metadata, provider options, timestamps, labels, and a repeatable report command.

## 8. Reliability and public release

- Restrict first-release automatic fetches to provider routes and explicitly supported source domains. Validate redirect destinations, reject private and loopback targets, cap response size, and accept metadata and documentation types. Never execute instructions or code returned by a repository or a dataset card.
- Keep provider and model credentials on the server. Show that online mode sends query terms to connected providers and disclose what the separate AI mode sends. Keep raw briefs out of persistent operational logs by default. Cache provider evidence and use documented retention limits.
- Add budget, concurrency, and rate limits before deployment. Keep model review optional on the public demo. Use a deployment-ready server and test the actual public URL, including unsuccessful source calls and missing keys.
- Ship source coverage, supported evidence types, and known failure cases in the README. A strong 90-second demo starts with a query outside the seed catalog, opens proof for a suitable result, shows why a close alternative failed, and ends on the reproducible benchmark.

**Résumé wording after measurement**

> Built a federated dataset discovery and verification app across Hugging Face Hub, Zenodo, and a curated catalog. Evaluated [N] held-out research briefs and measured [X] additional suitable datasets discovered and [Y]% support across audited citations.

Publish only the clauses and values the results report supports.

## 9. Beyond the two-source release

1. **Add DataCite for broader repository coverage.** Implement a dataset-record adapter and measure its unique verified additions after DOI deduplication. Follow only supported publisher links for evidence. Keep it if the added relevant results justify more latency and unresolved metadata.
2. **Pilot public-web search.** Use an opt-in search API to discover publisher pages, benchmark sites, university repositories, and supplementary material missed by connectors. Start with a bounded source-domain policy and a small fetch budget. Search snippets can help discovery. Evidence for a requirement comes from the underlying source page or documented metadata.
3. **Expand evidence sources selectively.** Add structured metadata extraction from publisher pages and document formats only after measuring what information is missing. For a paper that describes a dataset, resolve the dataset record and clarify if a link points to a paper, dataset, or supplementary file.
4. **Repeat the comparisons.** Evaluate local catalog, connectors, connectors plus DataCite, and connectors plus public-web search on the same held-out set. Report incremental suitable datasets, duplicate rate, verifiable evidence, latency, and cost. In the UI, describe each run by the sources attempted and the candidates examined.

The long-term capability is evidence-backed discovery across connected repositories and searchable public pages. The portfolio release proves the same workflow on a bounded, reproducible scope.
