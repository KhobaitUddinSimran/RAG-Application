# Dataset Scout research platform expansion plan

## Product goal

A researcher should be able to bring a question, find candidate datasets across public sources, see which one best fits the brief, and understand what preparation it may need. Dataset Scout is **sign-in-free**. Search, recommendations, quality checks, comparisons, and exports are available without creating an account. Shortlists and notes can stay in the browser and can be shared by exporting a file. Publishers remain the authority for downloads, licenses, and access requests. An optional provider credential such as the app operator's BigQuery token is separate from user access to Dataset Scout.

The first platform release should serve three repeatable workflows.

- **Machine learning study.** Find datasets with annotated examples, compatible licenses, documented splits, and a manageable download or compute requirement.
- **Public data analysis.** Find observations for a specific geography and period, inspect the update cadence and delivery format, and locate the relevant file or API.
- **Research replication.** Start with a paper or DOI, identify the exact dataset version and supplements, and export the evidence used to decide whether replication is feasible.

Use football tracking as an end-to-end acceptance case. A user looking for off-ball movement should discover relevant repositories without hardcoded results, distinguish player-coordinate data from event-only records, identify approval conditions, and save the evidence for their selection. Verify the same workflow on unrelated topics before optimizing for football.

## Lightweight by default

- **One command, no setup services.** Keep the Python standard-library server and plain HTML, CSS, and JavaScript. The core app runs with `python3 app.py`, without package installation, a frontend build, accounts, API keys, or a database. Local search, recommendations, CSV checks, comparisons, and export work offline.
- **Do more work only when asked.** Keep local search usable on its own. For online discovery, use a small set of relevant sources for Quick Search. Make Deep Search, extra pages, and Gemini review explicit choices. Reuse the current request limits and in-process cache; add persistent storage only if a measured bottleneck justifies it.
- **Handle metadata, not datasets.** Keep user-provided CSVs in the browser, under the current 2 MiB and 5,000-row inspection limits. Keep full dataset downloads at the publisher. Save only notes, links, evidence, and summary findings locally or in export files.
- **Keep the main screen simple.** Lead with the brief, recommendation, and shortlist. Reveal source controls, evidence, comparison, and diagnostics when requested rather than adding permanent panels.
- **Prove the cost is worth it.** When a feature adds requests, browser work, or a dependency, compare it with the existing keyless workflow. Record request count, time to first useful result, and what new usable results or better decisions it delivers. Leave features that do not help the core workflow out of the release.

## Starting point

The app searches a nine-entry local catalog and seven online sources. Hugging Face, Zenodo, DataCite, Data.europa.eu, Kaggle, and GitHub contribute candidates, and BigQuery is configured separately with OAuth. Existing features include exact Hugging Face ID lookup, source outcomes, selected metadata checks, an optional Gemini evidence review, comparison of up to three results, and JSON export.

The gaps that matter most are explanations for top results, evidence about data quality and preparation effort, deeper search, and file-level access verification. The frozen benchmark covers 20 briefs and 52 deterministic checks. Its original provider captures predate several connectors, and the live Gemini example is a smoke test. The historical results remain useful as a baseline for the earlier system. [Current search documentation](../../README.md) · [Benchmark notes](../../evaluation/README.md)

## 1. Make the existing sources dependable

**Deliverable.** A dependable search across configured sources, with source choice, progress, and pagination.

- Extract a shared connector contract for query capabilities, credentials, pagination, coverage, normalized results, and source errors. Each adapter should return usable partial results when its verification step fails.
- Replace always-on fan-out with a source-aware query planner. Convert the brief into editable topic, task, mandatory constraints, and preferences. Route exact IDs directly, add bounded synonyms where supported, and record the actual query sent to each provider.
- Add **Quick Search** for the most relevant sources and **Deep Search** for broader sources and more pages. Show results as providers finish, preserve the order across pagination, and offer a retry for an individual failed source.
- Pilot multilingual search with original-language metadata preserved. Show the original title alongside any translation. Let researchers filter on dataset language, geography, and date where the publisher documents them.
- Compare rank fusion and topical reranking on the same candidate pool. Keep relevance, requirement fit, and evidence completeness as separate signals. Fit-only records can be explored as alternatives, with a visible indication that topical relevance is weak.
- Add timeout and rate-limit handling, bounded concurrency, per-source request budgets, and freshness timestamps. Start with the existing in-process metadata cache. Keep searches usable when Gemini, BigQuery credentials, or other optional providers are unavailable.

**Acceptance.** A slow or unauthorized provider does not block other results. A researcher can see which sources were attempted and load additional unique candidates. The GLUE query continues to place the relevant record above unrelated datasets that pass a size filter.

## 2. Expand discovery beyond connected repositories

**Deliverable.** Deep Search finds public dataset pages even when they are absent from the connected repositories.

- Add one opt-in web-search adapter. Use targeted searches such as a topic plus task, geography, file format, or publisher. Treat returned URLs and snippets as discovery leads. Verify substantive claims against the publisher record.
- Add **Inspect a URL or DOI**. Accept a publisher dataset page, repository, or paper. Resolve canonical links and identify whether it points to data, software, a paper, or a supplement. Reuse the same evidence extraction in web search.
- Extract structured metadata from supported pages first, including Schema.org Dataset and DCAT. Add parsers for dataset cards, repository READMEs, linked documentation, and selected plain-text or PDF supplements when the structured data is incomplete. Use a controlled set of publisher domains in the pilot and expand it based on missed results. [Schema.org Dataset](https://schema.org/Dataset) · [W3C DCAT 3](https://www.w3.org/TR/vocab-dcat-3/)
- Add literature-to-data discovery after web search. Start with paper and dataset records from OpenAlex or DOI metadata, follow disclosed data-availability links, and preserve how the dataset relates to the paper. A paper that mentions a dataset is a lead until a publisher record can be identified. [OpenAlex Works](https://help.openalex.org/data/works/)
- Prioritize new connectors by the unique relevant datasets or stronger evidence they contribute. Dataverse is a candidate for repository and file metadata. A reusable CKAN adapter can expand coverage to participating government catalogs. Pilot subject-specific sources when the benchmark shows a gap. [Harvard Dataverse](https://library.harvard.edu/services-tools/harvard-dataverse) · [CKAN API guide](https://docs.ckan.org/en/latest/api/)

**Acceptance.** Deep Search adds relevant, publisher-linked candidates from outside today's connectors on multiple held-out briefs. The results distinguish a search lead from a dataset whose metadata or access has been checked. Record source coverage and search cost.

## 3. Explain recommendations and data quality

**Deliverable.** A **Why this dataset?** card on the shortlist and a **Data quality** panel on each dataset detail page.

- Recommend a **Top choice for this brief** only when the dataset is topically relevant and the mandatory requirements are supported. Show up to three concrete reasons with evidence links, the main trade-off, and what the researcher should check next. For a brief with no explicit requirements, use **Most relevant result**. If an essential requirement is contradicted or unverified for every candidate, show **No verified match** and explain the strongest near-match.
- Explain the next-best alternative and what changes the recommendation. For example, a football dataset can rank first because it has per-frame player coordinates and a usable access path. A larger event-only dataset may suit match-event analysis when trajectories are optional. Use the same evidence-backed inputs for ranking and explanations.
- Keep quality separate from fit and access. Use **No issues found in this sample**, **Issues found in this sample**, **Publisher-reported limitations**, and **Not assessed**. Display the inspected file or split, sample size, version, checks performed, and date. A small clean sample cannot establish whole-dataset cleanliness. Raw data may be valuable even when it needs substantial preparation.
- Start with a local CSV preview or a small CSV sample that the publisher explicitly permits. Measure missing values, duplicate rows, parse errors, inconsistent types, invalid key fields, and documented validation rules. Show counts and denominators, with column-level findings. Keep researcher-provided sample files in the browser for the initial version. If bytes are unavailable, report documentation and leave measured quality unassessed.
- Add task-specific checks in small increments. For classification, report label counts and split coverage when the label is declared. For time series, check gaps and duplicate timestamps against the expected cadence. For tracking, check missing coordinates and discontinuities against documented rules. Show the rule and what it actually establishes. Treat suspected leakage or label problems as flags for investigation.
- Turn detected issues into a preparation checklist, such as inspecting incomplete rows, validating label mappings, or reconciling split definitions. Show the original values and findings. Keep downloads, cleaning, and changes to source data user-initiated.

**Acceptance.** A researcher can see why the first result outranks a near-match and trace each reason to evidence. Test a clean sample, a deliberately dirty sample, and an inaccessible dataset. The panel must distinguish a measured result from a publisher claim and show **Not assessed** when there is no suitable data sample.

## 4. Verify versions and access

**Deliverable.** A dataset detail page that shows what is available, under which terms, and at what version.

- Use a normalized model with separate records for a dataset family, version or configuration, distribution or file, provider listing, and evidence. Deduplicate by authoritative DOI or canonical ID. Keep different versions and file variants separate. Flag probable duplicates for review.
- Store claims as field, value, unit, scope, source URL, metadata location or evidence passage, and time checked. Distinguish publisher claims, independently checked facts, and inferences. Preserve disagreements. A paper's terms, repository code license, dataset license, and file license can differ.
- Show the effective access path for each relevant distribution. Use **Direct download**, **Publisher approval needed**, **Restricted**, **Query in warehouse**, and **Unverified**. Keep licensing separate. Link users to the publisher's download, access application, or query console. If a publisher imposes access conditions, describe them on that result and surface equivalent open alternatives where possible. Leave data transfer with publishers in the first release.
- Add research-fit fields where sources document them, including time and geographic coverage, annotation scope, missingness, size units, splits, version history, and known limitations. Distinguish events from trajectories, split counts from total counts, and samples from people or files.
- Keep exact comparisons deterministic. Use Gemini for requirement suggestions and semantic assessment of cited passages. Validate each cited evidence ID against the candidate and version. Show unresolved requirements and retain proof for conflicts. A returned citation still needs a human grounding audit before it supports a product-quality claim.
- Give web retrieval a controlled transport. Limit which hosts and redirects can be fetched, block private network targets, bound document size and time, and treat retrieved text as untrusted data. Keep app operator tokens server-side. Show what external services receive before sending a brief to them.

**Acceptance.** A researcher can follow a requirement to a specific dataset version and evidence item, then reach the publisher's appropriate access path. A missing or conflicting mandatory fact never produces a verified full match.

## 5. Save and export decisions locally

**Deliverable.** A simple shortlist stored in the browser that researchers can export and reopen.

- Start with **Save locally**, decision notes, and **Keep**, **Exclude**, and **Needs review** labels. Preserve the brief, search date, source status, dataset version, and reasons. Let users clear local saves and import a previously exported shortlist.
- Use file export for sharing. Keep account creation, hosted workspaces, user roles, and live collaborative editing out of scope.
- Expand export from JSON to CSV and a human-readable decision report. Include citations, criteria, decisions, obvious blind spots, and the date checked. Add a RO-Crate-compatible metadata export once the data model and older exports are stable. Exports should contain identifiers, evidence references, and notes rather than copies of restricted data. [RO-Crate](https://www.researchobject.org/ro-crate/)
- Add dataset updates after saved searches work reliably. Show license, access, version, and link changes since the last check. Keep an old export tied to its original snapshot so it remains interpretable after an update.
- Add reuse helpers only once the publisher path is verified. Examples include citation text, a permitted file link, or a BigQuery table reference. Keep warehouse queries and data downloads user-initiated.

**Acceptance.** A collaborator can open an exported shortlist and reproduce the discovery inputs, identify the selected version, and see why other candidates were excluded.

## 6. Build an evaluation and release loop

**Deliverable.** Each expansion ships with enough evidence to know whether it improved a research workflow.

1. **Freeze a broader test set.** Start with 60 research briefs spanning four or more domains and split them before tuning. Include exact IDs, paraphrases, obscure publisher pages, gated and unavailable datasets, mirrors, version changes, contradictory claims, misleading near-matches, and legitimate no-match cases.
2. **Separate source contribution from ranking.** Compare the existing connectors, connectors plus web search, and connectors plus web and paper trails. Report known-target recall at a fixed cutoff, judged precision with judgment coverage, unique relevant accessible additions per source, duplicate rate, and query cost. Use the pooled judgments to make the limits of coverage clear.
3. **Audit evidence and access.** Label at least 50 new claim–evidence judgments across sources and formats, including model claims. Have a second reviewer check a sample and document disagreements. Report citation support, access classification accuracy, false full matches, and cases where the app should abstain. A provisional starting goal is at least 90% support on audited citations and zero known false full matches in the labeled mandatory cases. These are targets to measure.
4. **Check recommendations, sample diagnostics, and usability.** Verify top-choice reasons against independently labeled briefs. Use fixtures with known missingness, duplicates, invalid values, and split problems to confirm counts and warnings. Measure time to first useful result and partial-result rates. In the researcher pilot, check whether users can choose a dataset, recognize what remains unverified, and export a shortlist in a fresh browser without an account. Test keyboard-only comparison and export, narrow layouts, and the supported search languages.
5. **Ship repeatably.** Add keyless CI for tests and frozen replays, opt-in live provider checks, documented clean setup, and a release demo. Include a provider failure or an unverified license in the demo. Publish the measured results, known limitations, and the exact software version used.

## Build order and decisions

- **Release A · Explain the shortlist.** Keep the existing progressive search. Add **Why this dataset?**, a next-best alternative, and a no-verified-match state that explains the blocker. Continue source routing and provider-side pagination after the recommendation behavior is tested.
- **Release B · Quality and useful comparisons.** Add the quality panel for CSV samples, a preparation checklist, and side-by-side comparisons of observed issues. Run the clean, dirty, and unassessed demo cases.
- **Release C · Broader discovery and access.** Start with URL or DOI inspection and publisher access links. Pilot one opt-in web adapter only if it adds usable results on missed benchmark briefs.
- **Release D · Local reproducibility.** Add browser-local saved shortlists and decision notes. Reuse the existing JSON export format for sharing and reopening a shortlist before adding new formats.

Defer scheduled dataset monitoring, broad crawling, full PDF ingestion, and additional domain connectors until the benchmark or researcher feedback shows a concrete gap. No separate workers, hosted storage, or vector database are planned for the core app. Choose a public-web provider only after checking its terms, cost, and coverage on representative briefs.

### Release A progress

The first slice is implemented. The web app lets researchers choose online sources and streams preliminary results and status as each finishes. Comparison and export use the final deduplicated ranking. **Load more results** reveals eight additional candidates from that ranking while preserving selected datasets. The original synchronous API remains available. Browser checks cover partial provider failure, cancellation, source selection, and a stable second page.

This pagination reveals more of the current shortlist. Online searches now extract topic words, use bounded shorter queries after empty listings, and show the queries actually sent. This replaces football-only query branches. Researchers can also enter more precise online terms while keeping their brief and filters. The shortlist ranks title and evidence matches ahead of filter-only matches. Provider-side pagination, Quick and Deep routing, and evaluation of the expanded sources remain open in Release A.

A completed search explains its top choice or its closest unverified candidate with source links. An independent recommendation audit remains open.

### Release B progress

Researchers can check a local CSV sample in the browser and get measured findings and a preparation checklist. The comparison shows observed issues with denominators and distinguishes clean, dirty, and unassessed cases. Reports stay in the current search until removed, replaced, or reset. Shortlist JSON exports can carry aggregate counts and check times without copying CSVs or including filenames or column names.

Researchers can now select a label column for observed class counts, missing labels, proportions and class ratio. Publisher-hosted previews and other task-specific checks remain optional follow-ups.

### Further implementation

- Release A: Quick and Deep source presets, bounded page-two retrieval for Zenodo and DataCite, optional Gemini topic expansion and evidence-linked semantic reranking. More provider-specific pagination and expanded live relevance evaluation remain open.
- Release C: exact DataCite DOI, Zenodo record URL and Hugging Face dataset URL lookup; version metadata when declared; bounded publisher file listings from Zenodo and Hugging Face with sizes and access declarations; and an opt-in Brave web-search adapter for unverified leads. File downloads remain untested, and publisher-page verification for arbitrary websites and paper-to-data traversal remain open. Web search requires a separately configured provider key.
- Release D: browser-local shortlist snapshot, decision notes, import and JSON export. No account or new dependency.
- Release validation: keyless GitHub Actions workflow added. The broader held-out evaluation, independent claim audit, published demo and deployment remain open.

### Research workflow improvements

- Paper DOI lookup now searches DataCite for dataset records with explicitly matching declared relationships. The app verifies the relation on each returned record and does not interpret a reference as proof of usage.
- User-initiated, header-only file endpoint checks cover Zenodo and pinned Hugging Face files. They distinguish a responsive endpoint, redirect, access rejection, and missing or hidden file without downloading content.
- Quick search uses download-sorted Hugging Face listings. Deep Search can diversify its listing with a distinct keyword, and optional Gemini planning can suggest established dataset names as unverified retrieval hints.
- JSON, human-readable reports and citation drafts can be exported for current and saved shortlists.
- [Expanded evaluation](../../evaluation/README.md) adds 40 separate diagnostic briefs to the earlier 20. On the new set Deep Search retrieved 27/40 known targets, including 7/20 topic-style searches, versus 24/40 in the pre-change baseline. Independent claim judgments, general publisher-page verification, broader paper traversal, demo and deployment remain open.
- Harvard Dataverse is now a keyless eighth online source. Deep Search retrieves up to two pages and inspects the published metadata for at most two locatable versions, preserving restricted and unrestricted file declarations separately. Harvested records remain DOI-linked listings.
