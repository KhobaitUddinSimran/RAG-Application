# Dataset Scout roadmap

Build Dataset Scout into a public portfolio project that helps students and ML practitioners decide whether a dataset fits a research brief. The project should demonstrate three skills an internship reviewer can verify from the repository. It should retrieve relevant datasets, assess requirements against cited evidence, and measure where either stage fails.

The core demo takes a brief such as “I need grayscale clothing images with at least 50,000 examples, a documented license, and a predefined test split.” It returns a ranked shortlist, shows which requirements each candidate satisfies, and links to the publisher documentation. A dataset can be useful and still have an unresolved requirement. The interface should make that visible.

## Where the project stands

| Area | Current implementation | Required for the portfolio release |
| --- | --- | --- |
| Catalog | Nine manually curated datasets across images, text, tabular data, and time series | Versioned, validated catalog with evidence provenance |
| Retrieval | BM25 over titles and overview summaries, with ranking influenced by structured filters | Reproducible benchmark and a measured comparison with semantic and hybrid retrieval |
| Requirements | Explicit filters for modality, task, minimum count, access, and license | Stable requirement states and clear treatment of unsupported facts |
| LLM review | Optional structured review through OpenAI with citation IDs and mock coverage | Live verification, a fixed evaluation set, failure handling, and measured citation support |
| Web app | Local Python server and responsive interface | Public or recorded demo, stable example searches, and a documented setup |
| Verification | Seven unit tests passing | Automated checks, benchmark artifacts, and a public repository with a tagged release |

The current app is a working local prototype. Embedding retrieval, benchmark results, live LLM behavior, deployment, and publication are release work.

For live discovery beyond the local catalog, see the [discovery development plan](DISCOVERY-DEVELOPMENT-PLAN.md).

## Release milestones

| Milestone | Part-time estimate | Exit artifact |
| --- | --- | --- |
| M1 · Make the catalog trustworthy | Week 1 | Validated snapshot of 25–35 datasets and an update workflow |
| M2 · Freeze the benchmark and measure BM25 | Week 2 | Labeled test set, offline runner, and a reproducible baseline |
| M3 · Compare retrieval approaches | Week 3 | Retrieval comparison, failure examples, and a decision on the default |
| M4 · Verify evidence-grounded LLM review | Week 4 | Live smoke run, grounding evaluation, and visible fallback states |
| M5 · Publish the portfolio release | Week 5 | Public GitHub repository, demo artifact, results report, and résumé entry |

The estimates assume one developer and a bounded catalog. Catalog quality and benchmark labels come before trying multiple embedding models. If the release window is shorter, ship 25 verified entries, a completed held-out benchmark, and a recorded demo first. Document any unfinished comparison explicitly.

## M1 · Build a catalog people can trust

- [ ] Move the current entries into a documented schema. Keep a stable dataset ID, publisher, canonical URL, version or snapshot date, modality, supported tasks, sample count and its unit, access method, license, and evidence IDs.
- [ ] Give evidence records a field or claim, a short summary, a source URL, a page or section reference where available, and a date checked. Distinguish a publisher-stated fact from a project interpretation such as “usable for forecasting.”
- [ ] Expand from nine to **25–35 entries**, keeping useful coverage across the four existing modalities. Include near-matches such as two datasets for the same task with different license terms, similar text corpora with different labels, and at least three entries with a material unknown or access restriction.
- [ ] Normalize fields that affect filter decisions. Distinguish total count from split count, public download from gated or unknown access, and an exact documented license from absent or ambiguous terms. Keep a data-entry guide with two annotated examples.
- [ ] Add a validation command for duplicate IDs, enums, invalid source URLs, broken evidence references, and inconsistent sample data. Check source links periodically or before a catalog release. Review ambiguous terms manually.
- [ ] Record the catalog snapshot used in evaluation. Keep publisher data files outside the repository and cite the documentation that supports the indexed metadata.

**Done when** a fresh checkout can validate the catalog and every populated value used by a hard filter has attributable evidence. A publicly downloadable entry with unknown licensing remains unknown when the license is required.

## M2 · Build the benchmark before tuning retrieval

- [ ] Write **45 realistic briefs** against the expanded catalog. Use 15 for development and freeze 30 for the final evaluation. Place near-duplicate briefs in the same split.
- [ ] Include direct queries, paraphrases, multiple mandatory requirements, confusable datasets, and empty or unanswerable searches. Aim for at least eight held-out briefs involving a deal-breaking conflict, missing evidence, or no suitable dataset in the catalog. Record case tags so failures can be broken down by type.
- [ ] For each brief, mark requirements as mandatory or preferred. Label dataset relevance independently from requirement compatibility. Mark the evidence IDs that support important judgments and identify cases where the available documentation cannot resolve the requirement.
- [ ] Judge each brief against the entire small catalog so retrieval recall has a known denominator. Label a dataset as **suitable**, **related but unsuitable**, or **irrelevant**. Keep a reason for hard negatives and unknowns.
- [ ] Write an offline runner that takes a catalog snapshot and benchmark version, runs BM25, and writes per-query results and aggregates. Keep the input briefs and labels reviewable in the repository.
- [ ] Spot-check labels for ambiguous wording, sample units, and inconsistent licensing assumptions. If a second reviewer is unavailable, identify the set as single-annotator and run a separate self-review pass before freezing it.

**Done when** one documented command reproduces the BM25 baseline without a key, the 30 held-out briefs are frozen before retrieval tuning, and both expected and retrieved dataset IDs appear in per-query output.

## M3 · Compare BM25, semantic retrieval, and hybrid retrieval

- [ ] Keep the existing BM25 approach as the lexical baseline. Add one embedding model with a documented version. Index the same title and overview content for both approaches so the first comparison changes the retrieval method only.
- [ ] Cache corpus embeddings against the catalog snapshot and model version. Record how to rebuild the cache. For this catalog size, keep the storage and search path reproducible on a laptop.
- [ ] Add a hybrid ranker that combines lexical and semantic ranks. Use the development split to choose the cutoff and fusion settings, then freeze them before running the held-out evaluation.
- [ ] Use a common output contract so each retriever can return candidates and their source records through the same app path. Keep structured requirement checks independent from the retriever and distinguish candidate retrieval from the decision to recommend it.
- [ ] Compare all three approaches on the same queries and candidate budget. Also measure the final shortlist with structured checks. Report the default choice, the cases that drive it, and one query where the chosen approach still struggles.
- [ ] Make the chosen default match the evidence. A simpler retriever is a defensible release choice if a more complex method brings little gain or worsens important cases.

**Done when** the results table covers BM25, embedding-only, and hybrid retrieval. Record the catalog and benchmark versions, embedding model, retrieval depth, settings, elapsed time, and a few representative failures. If embedding retrieval fails to improve the project, publish the experiment and keep the stronger default.

## M4 · Finish the LLM and evidence workflow

- [ ] Add a brief-to-requirements step for the AI path. Display interpreted mandatory requirements and preferences so a user can correct a misunderstanding. Treat confirmed structured filters as authoritative.
- [ ] Evaluate each retrieved candidate against the requirements it can substantiate. Use **Met**, **Conflict**, and **Unverified** consistently, and distinguish a documented negative from missing evidence. Never present a candidate as a full match while a mandatory criterion is unresolved.
- [ ] Use deterministic checks for catalog facts such as exact licenses, numeric thresholds, sample units, and explicit access conditions. Use the LLM for brief interpretation and semantic fit judgments. Attach evidence IDs to each factual model judgment and validate them against that dataset's retrieved passages.
- [ ] Link each check to the most specific available publisher source. Distinguish a valid link from evidence that genuinely supports the claim. Include disagreement cases such as “public download” versus “documented reuse license.”
- [ ] Keep retrieval usable without a key and when the provider is slow, fails, or returns incomplete output. Clearly mark which checks came from the catalog and whether the optional AI review completed. Run one live replay using a funded API key and record the model, output, and date.
- [ ] Add regression coverage for contradictory requirements, unknown licenses, well-formed responses with invalid citation IDs, conflicting sample units, irrelevant but superficially similar datasets, and provider failure.
- [ ] Manually assess model judgments on at least 15 held-out briefs. Include no-match and unknown cases, and record how many requirement judgments were inspected. Keep the exact prompt, model, and evaluation rubric pinned for that run.

**Done when** a user can follow a single requirement from the brief through the match state to the source, and the app gives a clear next step when evidence is missing. The live smoke run and the labeled audit must be distinguishable from mock tests.

### Metrics to publish

| Metric | What to count |
| --- | --- |
| Recall@5 | Fraction of labeled suitable datasets retrieved in the first five, averaged over briefs with at least one suitable dataset. Also report how many briefs qualify. |
| nDCG@5 | Ranking quality using graded labels for suitable, related but unsuitable, and irrelevant candidates. Use the same label mapping for every retriever. |
| False full-match rate | Share of candidates shown as full matches that fail a mandatory requirement or have an unresolved mandatory requirement. Record raw counts. |
| Criterion accuracy | Share of reviewed requirement judgments assigned the same state as the frozen label. Include counts for Met, Conflict, and Unverified. |
| Citation support rate | Share of audited factual judgments whose cited source actually supports the specific claim. Count missing citations as unsupported. |
| Unanswerable handling | Share of briefs with zero suitable indexed datasets where the app avoids presenting a full match. |
| Latency and model usage | Median and p95 elapsed time for the measured path, alongside run size and token usage for the AI path where available. |

Use these release targets as quality gates, pending measurement. Require no false full matches caused by deterministic filter checks on the held-out set. Target at least 90% citation support in the manual audit. If a metric misses its target, show the result, fix the dominant error, and rerun under the same conditions. Keep counts and sample sizes visible. A small curated benchmark characterizes this release, with no implied performance on arbitrary web datasets.

## M5 · Publish a portfolio release

### GitHub repository

- [ ] Initialize version control if needed, review tracked files for keys and personal data, and publish to a repository named `dataset-scout`. Choose a code license before publishing and explain separately how catalog summaries and linked datasets are attributed.
- [ ] Put a screenshot or short demo clip near the top of the README. Follow it with the problem, a real example, the local setup command, a small architecture diagram, the measured results, and links to the benchmark and catalog.
- [ ] Document setup for a fresh clone. Keep AI configuration optional, provide safe environment variable examples, and give one command each for running the app, tests, and offline evaluation. Record supported runtimes and any dependency setup actually introduced.
- [ ] Add CI that runs unit tests, catalog validation, and an offline evaluation smoke check without secrets. Keep the live provider check separate from ordinary CI.
- [ ] Add a results report with the frozen versions, measured table, per-case output, citation-audit sample size, and at least two failures with proposed fixes. Link it from the README beside the demo.
- [ ] Verify the instructions from a clean checkout, tag `v1.0.0`, and publish release notes. Pin the repository on the GitHub profile you use for applications.

### Demo

- [ ] Record a 60–90 second walkthrough. Submit a brief, open a cited match, show a near-match blocked by a requirement, and finish on the benchmark results.
- [ ] Demonstrate a no-match or unverified case to show how the app behaves when it cannot support a recommendation.
- [ ] If offering a live site, serve the catalog and deterministic checks publicly first. Keep model calls opt-in with bounded use, timeouts, and a cost limit. Use a deployment-ready serving setup and verify the public URL from a separate browser session. A visible recorded demo and runnable clone cover the walkthrough if live hosting is unavailable.
- [ ] Check the desktop and narrow mobile layouts, source links, empty results, slow requests, and provider fallback on the release version.

### Résumé and interview evidence

Use the strongest wording your published artifacts support. Replace bracketed values with measured results and remove clauses for features you did not ship.

**Résumé entry once the evaluation is published**

> **Dataset Scout · Evidence-grounded dataset search**  
> Built a Python RAG application that retrieves candidates from [N] curated datasets and checks research requirements against cited publisher documentation. Evaluated BM25, embedding, and hybrid retrieval on [N] held-out briefs, achieving [result] with [selected method].

**Alternative when grounding is the strongest result**

> Built a dataset selection assistant with deterministic eligibility checks and source-linked LLM assessments. Audited [N] factual judgments across [N] held-out briefs and verified that [X]% were supported by their cited evidence.

Link the repository beside the project title. Use one measurable bullet if résumé space is limited. In an interview, be ready to explain one retrieval failure, one unsupported model judgment, and one design decision that improved the handling of either.

## What makes the release complete

A reviewer can open the public GitHub repository, understand the use case from the README, run the app with the documented setup, inspect a source-backed result, and reproduce the reported offline benchmark. The release links to a demo and includes both the results and the cases where the system failed. Each résumé claim points to an artifact the reviewer can inspect.

After that release, consider broader catalog ingestion, additional modalities, saved comparisons, or a larger independent benchmark. Keep those out of the initial release unless they directly address a measured failure.
