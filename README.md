<div align="center">

# Dataset Scout

**Find a dataset you can actually use.**

Search by research question, DOI, or dataset name. Check what the publisher documents about access, licensing, and sample counts before you commit to a dataset.

[**Open the live demo ↗**](https://dataset-scout-wine.vercel.app/) · [**Run locally**](#run-locally) · [**See the benchmark**](#what-the-benchmark-shows) · [**Read the user guide**](docs/USER-GUIDE.md)

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/media/dataset-scout-preview.png">
  <img src="docs/media/dataset-scout-walkthrough.gif" alt="Dataset Scout walkthrough: select a clothing-image classification brief, get a Fashion-MNIST recommendation, inspect publisher evidence, and compare candidates.">
</picture>

<sub>Recorded in the live app using the built-in Clothing images example. <a href="docs/media/dataset-scout-preview.png">Static preview</a></sub>

</div>

## Try it in 60 seconds

1. **Find a match.** Open the [live demo](https://dataset-scout-wine.vercel.app/) and choose **Clothing images**. The built-in brief asks for a labeled image dataset with a predefined split.
2. **Check the evidence.** Compare the recommendation against another candidate. Open **Filter checks** and **Source evidence** to see what the publisher documents and which requirements are still unverified.
3. **Try a live lookup.** Replace the brief with `rajpurkar/squad`, enable **Search online**, and choose **Find datasets**. Watch Hugging Face results arrive and inspect the linked dataset record.

The public demo doesn't require an account or API key. Gemini is optional in local setups and is **off** in the public demo.

## What you can do

- **Search beyond the bundled catalog.** Use Quick Search for Hugging Face, Zenodo, and DataCite, or choose Deep Search for broader coverage. Provider status and queries sent are visible, so a timeout doesn't look like a definitive no-match.
- **Separate a promising lead from a verified match.** Inspect evidence for access, license, task, and documented example counts. Missing or conflicting metadata stays unverified. For supported publisher files, check the endpoint without downloading the dataset.
- **Make a shortlist you can revisit.** Compare up to three results, save a shortlist with notes in your browser, and export a research report, JSON, or citation drafts.
- **Inspect a CSV sample without uploading it.** Check missing cells, duplicate rows, inconsistent columns, and classification label balance in the browser. The report describes the sample, not the entire dataset.

## How it works

```mermaid
flowchart LR
    A["Brief + required filters"] --> B["Local BM25 catalog"]
    A --> C["Bounded provider search"]
    B --> D["Normalize, deduplicate, rank"]
    C --> D
    D --> E["Check requirements against evidence"]
    D -. "Optional local Gemini review" .-> F["Evidence-linked shortlist"]
    E --> F
    F --> G["Compare, save, export"]
```

Python handles catalog search, public metadata requests, and deterministic checks. The browser receives incremental search results, handles CSV inspection, and stores shortlist notes locally. Dataset files stay with their publishers. See the [user guide](docs/USER-GUIDE.md) for provider settings and optional AI review.

## What the benchmark shows

| Check | Observed result |
| --- | --- |
| Deterministic requirement checks on the original frozen benchmark | **52/52** matched the reference labels |
| Deep Search top-10 recovery on a separate, source-constrained diagnostic | **27/40** designated targets: **20/20** exact lookups and **7/20** topic-style or paper-linked queries |

The two sets cover 60 queries in total. The first result measures **filter verdicts**, not search accuracy. The second measures recovery of known targets from selected sources; open-ended search remains weaker, and the keyless benchmark does not evaluate Gemini.

[Evaluation method and failure cases](evaluation/README.md) · [Deep Search snapshot](evaluation/holdout_deep_snapshot.json)

## Run locally

Python **3.10+**. No package installation, API key, or database is required for the core app.

```bash
git clone https://github.com/KhobaitUddinSimran/RAG-Application.git
cd RAG-Application
python3 app.py
```

Open [localhost:8000](http://127.0.0.1:8000). If needed, use `python3 app.py --port 8001`. For Gemini, optional provider credentials, or Vercel setup, see the [user guide](docs/USER-GUIDE.md).

## Verify or contribute

```bash
python3 -m unittest -v
python3 -m evaluation.benchmark --check
```

[Contributing guide](.github/CONTRIBUTING.md) · [CI workflow](.github/workflows/verify.yml) · [Project roadmap](docs/planning/ROADMAP.md) · [Discovery plan](docs/planning/DISCOVERY-DEVELOPMENT-PLAN.md) · [Platform plan](docs/planning/RESEARCH-PLATFORM-PLAN.md)
