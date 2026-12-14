# Dataset Scout

Dataset Scout helps you shortlist research datasets and inspect the source evidence behind each result. It comes with nine datasets across images, text, tabular data, and time series, curated from UCI and author-maintained documentation.

## Run locally

Requires Python 3.10 or later. From this folder, run:

```sh
python3 app.py
```

Open [Dataset Scout](http://127.0.0.1:8000). Try **Clothing images**, **SMS spam**, or **Bike demand** for a complete search. Use **Browse catalog** for the full list and source links. Use `python3 app.py --port 8001` when the default port is busy.

### Search online

Enter a short dataset topic such as `mnist`, enable **Search online**, and select **Find datasets**. Dataset Scout searches [Hugging Face](https://huggingface.co/docs/hub/api) and [Zenodo](https://developers.zenodo.org/#records) concurrently and shows each source's status. It returns up to one Hugging Face candidate and three Zenodo candidates alongside local matches. Results with the same explicit version DOI share one card. Open **Source evidence** for the Hugging Face dataset card or the Zenodo record description. Online discovery and filter checks work without an API key.

Filter checks link to available publisher declarations. Hugging Face count checks use documented splits for a single configuration. Use **Example count scope** to choose total, training, validation, or test examples. Zenodo checks supported record licenses and explicit access metadata. Missing facts, ambiguous counts, and disagreements between merged records stay unverified. The checks assess the cited metadata and do not download dataset files.

### Enable the LLM

In zsh, enter your OpenAI API key at the hidden prompt, then start the app:

```zsh
read -rs 'OPENAI_API_KEY?OpenAI API key: '
export OPENAI_API_KEY
python3 app.py
```

Enable **AI review of brief** before submitting a search. It sends your brief and the retrieved catalog passages to the [OpenAI Responses API](https://developers.openai.com/api/docs/guides/structured-outputs). The key stays on the server. Set `OPENAI_MODEL` to override the default `gpt-5.4-mini`. The API request uses `store: false`. Provider charges may apply.

## How matching works

- BM25 ranks the title and overview passages against the brief. The app shows overlapping terms as retrieval clues. The catalog is local and searches cover its nine entries.
- Python checks explicit requirements against curated metadata. Results show which filters passed, failed, or could not be verified. **Meets filters** refers only to the structured filters you selected. With a brief alone, the app presents candidates ranked by keyword relevance.
- With AI review enabled, the model evaluates brief requirements against passages from up to six retrieved datasets. Its structured response must cite known evidence IDs for supported or conflicting claims. The app renders source links from catalog data. A permitted citation ID is checked programmatically, while whether a citation actually supports the reasoning still requires review.
- Evidence passages are short summaries of linked source pages. A file's availability and its reuse terms are separate fields. Review the maintainer's current terms before reusing a dataset.

Add entries in [data/catalog.json](data/catalog.json) and restart the server to refresh the index. The app stores metadata and source links. Dataset files remain with their publishers.

## Verification

```sh
python3 -m unittest -v
```

The checks cover example rankings, source-backed filter failures, missing license evidence, input handling, and the LLM response contract with a mocked API. They are smoke and regression checks against the starter catalog.
