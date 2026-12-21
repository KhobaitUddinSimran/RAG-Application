# Dataset Scout benchmark

Run from the repository root to reproduce the report without a network connection or an API key.

```sh
python3 -m evaluation.benchmark
```

The runner reads the frozen provider snapshot, reruns local search, and compares provider order, the original filter-only ranker, and the current topic-aware ranker on the same candidate pool. It checks the catalog and query-label digests before replay. The report includes rankings, raw metric counts, requirement outcomes, source availability, and per-query drift when a comparison is requested.

To measure current repository behavior and compare it with the frozen capture, write to a separate path.

```sh
python3 -m evaluation.benchmark --capture --snapshot /tmp/dataset-scout-live.json --compare-to evaluation/snapshot.json
```

Live capture sends the fixed query set to the configured discovery sources. The frozen captures used Hugging Face and Zenodo. New captures also query DataCite. Each cold search starts with an empty in-process cache and is immediately repeated to measure cache reuse. Cold latency covers online discovery, normalization, and merging in one local process. Fetch counts are uncached transport calls; provider HTTP redirects may add round trips. Successful cache hits produce no transport call. Failed responses are eligible for another attempt during the repeat.

## Data and scoring

### Expanded diagnostic set (40 new briefs)

[holdout_cases.json](holdout_cases.json) adds 20 target records, each with one exact lookup and one topic-style or paper-link query. The target records were checked against provider metadata before running the benchmark. Each query selects the target's provider; this diagnostic measures retrieval from a known source, not full cross-source coverage. It is a manually curated set, not an independently judged blind benchmark. Positives are known targets only; other relevant results may exist.

Replay the pre-change baseline:

```sh
python3 -m evaluation.benchmark --cases evaluation/holdout_cases.json --snapshot evaluation/holdout_baseline.json
```

The baseline captured 20/20 exact targets and 4/20 topic-style or paper-linked targets in the top ten (24/40 overall). New captures preserve the bounded title and evidence fields used by the reranker, unlike the original legacy snapshot. No exhaustive precision judgments are available for this new set.

On the subsequent live captures, [Quick Search](holdout_snapshot.json) found 23/40 known targets (20 exact, 3 topic-style); one Zenodo topic query timed out. [Deep Search](holdout_deep_snapshot.json) found 27/40 (20 exact, 7 topic-style), with median cold retrieval of 1.80 seconds and p95 of 4.12 seconds on this source-constrained set. These were separate live captures, so provider variability and search strategy both contribute to the difference. Deep Search improves observed coverage but still misses most topic-style targets; do not report these figures as general internet recall.

Capture a fresh keyless comparison without repeating each request:

```sh
python3 -m evaluation.benchmark --capture --cases evaluation/holdout_cases.json --snapshot /tmp/holdout-live.json --no-repeat --compare-to evaluation/holdout_baseline.json
```

Add `--deep` to measure Deep Search. The original frozen regression benchmark remains unchanged; `--check` makes deterministic requirement regressions fail in CI.

### Harvard Dataverse source pilot

A live comparison of bounded Deep Search listings on three diverse briefs found Harvard Dataverse contributed 10 additional DOI records for urban heat islands, seven for voter turnout surveys, and 10 for permafrost thaw measurements, relative to the same-query Zenodo and DataCite listings. These are query–DOI additions, not independently judged relevant hits. For example, the exact Urban Land Cover and Urban Heat Island Effect Database record returned a published version 3.0, CC0 declaration and five listed files. This pilot demonstrates incremental catalog coverage; independently judged contribution and download verification remain separate tasks.

- [cases.json](cases.json) contains 20 briefs, including a no-match control, with 21 known query–target pairs across the 19 positive queries. The set combines direct lookup and paraphrased queries. IDs refer to specific index records. Other mirrors or relevant candidates can be unjudged.
- [judgments.json](judgments.json) adds manually labeled retrieval negatives for five diagnostic queries. Judged precision@5 uses only labeled positions and is reported with judgment coverage. These queries were chosen for failure inspection after capture. **Known-target recall@10** uses the declared target set, and the all-query hit fraction at five is a lower bound on precision for this incomplete pool.
- [criteria.json](criteria.json) defines expected deterministic verdicts from documented metadata. It covers 50 local criteria and two for the live Hugging Face MNIST record when that record is present. The CIFAR-10 test-split check is unverified because the local catalog lacks a structured split count. The runner checks whether returned source links exist for the cited evidence IDs. That is a linkage check, not a manual assessment of every cited page or model claim.
- [snapshot.json](snapshot.json) contains normalized online responses, candidate IDs, source URLs, filter verdicts, and timing. It omits raw dataset card text, credentials, and dataset files. Unit tests exercise the adapter parsing and recovery behavior underneath this replay boundary.

## First frozen capture

Captured December 15, 2026, Malaysia time, on Python 3.13.3 and macOS arm64. This was a keyless discovery run.

- Local-only search retrieved **8/21 known targets** in the top 10. Both provider order and the app's filter reranker retrieved **18/21**. Live discovery contributed **10 distinct known target records** beyond the local catalog. All 10 were Hugging Face IDs. No Zenodo ID was in the known target set, so this run cannot establish Zenodo recall or incremental relevance.
- On the five diagnostic queries, judged precision@5 was **2/15** for local search, **6/15** for provider order, and **6/19** for the filter reranker. Judgment coverage was **15/19**, **15/25**, and **19/25** returned positions respectively. The labeled subset differs by ranking; these values alone do not establish the better ranker.
- All **52/52 deterministic judgments** matched the reference labels. Fifty supported or conflicting checks linked to evidence IDs with URLs, and both expected unknown checks remained unknown. There were **zero false full matches** in these labeled cases. The reference judgments are mostly local and are not independent annotator agreement or a model citation audit.
- Cold online discovery took **3.38 s p50** and **4.52 s p95** over 20 queries and 68 uncached fetch calls. Eight runs were partial. Zenodo timed out on eight queries, and one Hugging Face result had no card excerpt within a run already affected by a Zenodo timeout.

## Failure cases

- **GLUE** appears first in provider order and fourth with the original filter-only ranker. Three unrelated image datasets pass the 50,000-example filter while GLUE has no supported single-configuration total. The current ranker returns GLUE first on the same candidates and leaves the count unverified.
- The frozen **SQuAD** pool contains SQuAD v2 and misses the specified SQuAD v1 record. A separate live check confirmed direct lookup of `rajpurkar/squad` now returns that repository first. The frozen pool still measures ranking on the original retrieval results.
- The **handwritten digits** paraphrase misses the specified MNIST ID. Other returned datasets may fit. Annotate topical relevance across alternatives before drawing conclusions from exact-target recall.

The next evaluation pass needs more Zenodo targets and independently audited citation support. This keyless benchmark did not measure model review or usage.

On the first frozen pool, the current ranker retains **18/21 known targets** in the top 10. Judged precision@5 is **6/15** across the five selected queries, with **15/25** returned positions judged. This matches provider order on this subset. The GLUE case was a known regression used in development, so the replay is not an independent post-tuning test.

## Repeat capture

A second capture on the same night, started about 78 seconds after the first, returned a different set of candidate IDs for **11/20 queries**. This includes transient provider outcomes as well as candidate changes. Its cold p95 was **4.61 s**. Twelve immediate repeats were served entirely from cache with **5 ms p95** in this process. Eight needed at least one new fetch.

```sh
python3 -m evaluation.benchmark --snapshot evaluation/snapshot-repeat.json --compare-to evaluation/snapshot.json
```
