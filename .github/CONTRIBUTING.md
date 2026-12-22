# Contributing to Dataset Scout

Found a dataset that should be in the catalog, a misleading evidence claim, or a query the app mishandles? Include the exact brief, search mode, selected sources, and a publisher URL or dataset ID. Describe what you expected and what came back. Remove credentials or sensitive research details from examples.

- For a catalog entry, update [the bundled catalog](../data/catalog.json) with links to the publisher's documentation. Leave licensing, access, and counts unverified if the publisher doesn't state them clearly.
- For a provider or ranking change, include a reproducible case and preserve the distinction between a provider failure, no results, and missing evidence. See the [benchmark notes](../evaluation/README.md) before changing frozen data.
- For a UI or documentation change, describe the user-facing difference and include a screenshot if it helps reviewers.

Run `python3 -m unittest -v` and `python3 -m evaluation.benchmark --check` from the repository root before submitting a pull request. These checks do not need provider credentials.
