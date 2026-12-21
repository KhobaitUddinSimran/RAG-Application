from base64 import b64encode
from contextlib import ExitStack
import json
from threading import Barrier
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from discovery import (discover, discover_bigquery, discover_datacite, discover_dataverse, discover_europa,
                       discover_github, discover_kaggle, discover_zenodo, merge_duplicates,
                       rank_shortlist, search_online, check_publisher_file, file_check_url)
from selector import search


class DiscoveryTests(unittest.TestCase):
    def test_dataverse_search_preserves_published_doi_without_inventing_access(self):
        rows = [
            {"type": "dataset", "versionState": "RELEASED", "name": "Heat measurements",
             "global_id": "doi:10.7910/DVN/EXAMPLE", "majorVersion": 2, "minorVersion": 0,
             "fileCount": 4, "description": "<p>Temperature readings.</p>"},
            {"type": "dataset", "versionState": "DRAFT", "name": "Draft", "global_id": "doi:10.7910/DVN/DRAFT"},
        ]
        get = Mock(return_value=json.dumps({"data": {"items": rows}}))
        items, status = discover_dataverse("heat measurements", {"access": "Public download"}, get)
        self.assertEqual(status["status"], "ok")
        self.assertEqual([item["doi"] for item in items], ["10.7910/dvn/example"])
        self.assertIsNone(items[0]["access"])
        self.assertEqual(items[0]["publisher_records"][0]["file_count"], 4)
        self.assertEqual(items[0]["fit"], "unknown")

    def test_dataverse_exact_lookup_keeps_mixed_restrictions_separate(self):
        doi = "10.7910/dvn/example"
        version = {"datasetPersistentId": "doi:" + doi, "versionState": "RELEASED",
                   "versionNumber": 3, "versionMinorNumber": 0,
                   "license": {"rightsIdentifier": "CC0-1.0"},
                   "metadataBlocks": {"citation": {"fields": [
                       {"typeName": "title", "value": "Heat measurements"},
                       {"typeName": "author", "value": [{"authorName": {"value": "Researcher"}}]}
                   ]}}, "files": [
                       {"label": "a.csv", "restricted": False, "dataFile": {"filesize": 10}},
                       {"label": "b.csv", "restricted": True, "dataFile": {"filesize": 20}}]}
        get = Mock(return_value=json.dumps({"data": {"latestVersion": version, "publicationDate": "2024-01-01"}}))
        items, status = discover_dataverse(doi, {"access": "Public download"}, get)
        self.assertEqual(status["status"], "ok")
        item, = items
        self.assertIsNone(item["access"])
        self.assertEqual(item["license"], "CC0 1.0")
        manifest = item["publisher_records"][0]
        self.assertEqual(manifest["version"], "3.0")
        self.assertEqual([file["access"] for file in manifest["files"]],
                         ["Unrestricted (publisher declaration)", "Restricted"])
        self.assertEqual(item["citation"]["creators"], ["Researcher"])

    def test_harvested_dataverse_record_retains_external_doi_without_native_lookup(self):
        row = {"type": "dataset", "versionState": "RELEASED", "name": "External dataset",
               "global_id": "doi:10.5683/sp2/example", "fileCount": 17,
               "name_of_dataverse": "Borealis Harvested Dataverse"}
        get = Mock(return_value=json.dumps({"data": {"items": [row]}}))
        items, status = discover_dataverse("permafrost data", {}, get, deep=True)
        self.assertEqual(status["status"], "ok")
        self.assertEqual(items[0]["url"], "https://doi.org/10.5683/sp2/example")
        self.assertIsNone(items[0]["access"])
        get.assert_called_once()

    def test_file_check_uses_only_fixed_publisher_paths(self):
        record = "https://huggingface.co/datasets/owner/repo"
        revision = "a" * 40
        self.assertEqual(file_check_url(record, revision, "data/train.csv"),
                         record + "/resolve/" + revision + "/data/train.csv")
        self.assertEqual(file_check_url("https://zenodo.org/records/123", None, "sample file.csv"),
                         "https://zenodo.org/api/records/123/files/sample%20file.csv/content")
        for url, name in [(record, "../secret"), ("https://example.org/records/123", "data.csv"),
                          (record, "%2e%2e/data")]:
            with self.subTest(url=url, name=name):
                with self.assertRaises(ValueError):
                    file_check_url(url, revision, name)

    def test_file_check_classifies_redirect_without_fetching_destination(self):
        opener = Mock()
        opener.open.side_effect = HTTPError("https://zenodo.org", 307, "Redirect", {}, None)
        with patch("discovery.build_opener", return_value=opener):
            result = check_publisher_file("https://zenodo.org/records/123", None, "data.csv")
        self.assertEqual(result["http_status"], 307)
        self.assertIn("destination not checked", result["status"])
        self.assertEqual(opener.open.call_args.args[0].get_method(), "HEAD")
    def test_exact_zenodo_record_exposes_version_and_files_without_downloading(self):
        fixture = {"id": 123, "metadata": {
            "title": "Weather measurements", "resource_type": {"type": "dataset"},
            "version": "2.1", "access_right": "restricted"},
            "files": [{"key": "observations.csv", "size": 1024}, {"key": "README.txt"}]}
        get = Mock(return_value=json.dumps(fixture))
        items, status = discover_zenodo("https://zenodo.org/records/123", {}, get)
        self.assertEqual(status["status"], "ok")
        record, = items[0]["publisher_records"]
        self.assertEqual((record["version"], record["access"], record["file_count"]),
                         ("2.1", "Publisher approval needed", 2))
        self.assertEqual(record["files"], [{"name": "observations.csv", "bytes": 1024},
                                          {"name": "README.txt", "bytes": None}])
        get.assert_called_once_with("https://zenodo.org/api/records/123")

    def test_zenodo_empty_file_metadata_is_not_public_download_evidence(self):
        fixture = {"hits": {"hits": [{"id": 123, "metadata": {
            "title": "Weather", "resource_type": {"type": "dataset"}, "access_right": "open"},
            "files": [{}]}]}}
        items, _ = discover_zenodo("weather", {"access": "Public download"},
                                   Mock(return_value=json.dumps(fixture)))
        self.assertIsNone(items[0]["access"])
        self.assertEqual(items[0]["publisher_records"][0]["file_count"], 0)

    def test_datacite_deep_search_fetches_page_two_and_keeps_first_page_on_failure(self):
        rows = [{"attributes": {"doi": f"10.1234/record-{index}", "types": {"resourceTypeGeneral": "Dataset"},
                                "titles": [{"title": f"Weather {index}"}]}} for index in range(8)]
        get = Mock(side_effect=[json.dumps({"data": rows}), TimeoutError()])
        results, status = discover_datacite("weather", {}, get, deep=True)
        self.assertEqual(len(results), 8)
        self.assertEqual(status["status"], "partial")
        self.assertEqual(status["pages"], [1, 2])
        self.assertIn("page%5Bnumber%5D=2", get.call_args.args[0])

    def test_datacite_exact_doi_rejects_non_dataset(self):
        get = Mock(side_effect=[json.dumps({"data": {"attributes": {
            "doi": "10.1234/article", "types": {"resourceTypeGeneral": "JournalArticle"}}}}),
            '{"data":[]}'])
        results, status = discover_datacite("https://doi.org/10.1234/article", {}, get)
        self.assertEqual(results, [])
        self.assertEqual(status["status"], "no_related_datasets")
        self.assertTrue(get.call_args_list[0].args[0].endswith("/dois/10.1234/article"))

    def test_paper_doi_returns_only_datasets_with_matching_declared_relations(self):
        paper = "10.1234/article"
        def row(doi, identifier, relation):
            return {"attributes": {"doi": doi, "types": {"resourceTypeGeneral": "Dataset"},
                "titles": [{"title": "Dataset " + doi}],
                "relatedIdentifiers": [{"relatedIdentifier": identifier,
                    "relatedIdentifierType": "DOI", "relationType": relation}]}}
        get = Mock(side_effect=[HTTPError("https://api.datacite.org", 404, "Not found", {}, None),
            json.dumps({"data": [row("10.1234/data", paper, "IsSupplementTo"),
                                 row("10.1234/other", "10.1234/different", "IsSupplementTo"),
                                 row("10.1234/version", paper, "IsVersionOf")]})])
        results, status = discover_datacite(paper, {}, get)
        self.assertEqual([item["doi"] for item in results], ["10.1234/data"])
        self.assertEqual(results[0]["related_doi"], paper)
        self.assertIn("IsSupplementTo", results[0]["evidence"]["doi_relationship"]["text"])
        self.assertEqual(status["status"], "ok")

    def test_europa_preserves_translated_metadata_and_license(self):
        rows = [{"id": "air-quality", "translation": {"en": {"title": "Air quality", "notes": "<p>Daily readings.</p>"}},
                 "license_id": "https://creativecommons.org/licenses/by/4.0/"}]
        item = discover_europa("air quality", {"license": "CC BY 4.0"},
                               Mock(return_value=json.dumps({"result": {"results": rows}})))[0][0]
        self.assertEqual((item["name"], item["summary"], item["fit"]), ("Air quality", "Daily readings.", "match"))
        self.assertIsNone(item["access"])

    def test_kaggle_does_not_treat_listed_dataset_as_public_download(self):
        rows = [{"ref": "publisher/weather", "titleNullable": "Weather", "licenseName": "CC0 1.0"}]
        item = discover_kaggle("weather", {"access": "Public download"},
                               Mock(return_value=json.dumps(rows)))[0][0]
        self.assertEqual((item["license"], item["fit"]), ("CC0 1.0", "unknown"))

    def test_github_requires_dataset_evidence_in_the_readme(self):
        def transport(url):
            if "/search/" in url:
                return json.dumps({"items": [{"full_name": f"owner/{repo}", "private": False}
                                              for repo in ("open-data", "tools")]})
            content = "This repository contains sample data." if "/open-data/" in url else "Command-line tools."
            return json.dumps({"encoding": "base64", "content": b64encode(content.encode()).decode()})
        items, source = discover_github("water", {}, transport)
        self.assertEqual([item["id"] for item in items], ["github:owner/open-data"])
        self.assertEqual(items[0]["evidence"]["overview"]["url"], "https://github.com/owner/open-data#readme")
        self.assertEqual(source["status"], "ok")

    def test_bigquery_lists_metadata_without_running_queries(self):
        fixture = {"datasets": [{"datasetReference": {"datasetId": value}}
                                for value in ("noaa_weather", "chicago_taxi_trips")]}
        get = Mock(return_value=json.dumps(fixture))
        items, source = discover_bigquery("weather", {}, get)
        self.assertEqual([item["id"] for item in items], ["bigquery:bigquery-public-data.noaa_weather"])
        self.assertIn("/projects/bigquery-public-data/datasets?", get.call_args.args[0])
        self.assertEqual(source["status"], "ok")
        with patch.dict("discovery.os.environ", {"BIGQUERY_ACCESS_TOKEN": ""}):
            self.assertEqual(discover_bigquery("weather", {})[1]["status"], "auth_required")

    def test_hub_retries_with_topic_words_on_unrelated_briefs(self):
        def fetch_fixture(url):
            query = parse_qs(urlsplit(url).query).get("search")
            if query:
                slug = {"permafrost thaw": "permafrost", "satellite observations": "satellite",
                        "chest x-ray": "xray"}.get(query[0])
                return json.dumps([{"id": f"author/{slug}"}] if slug else [])
            return "{}" if "/api/" in url else "Dataset documentation."

        cases = [
            ("I'm looking for permafrost thaw measurements in Alaska", "permafrost thaw measurements alaska",
             "permafrost thaw", "permafrost"),
            ("Can you find publicly available satellite observations of urban heat islands?",
             "satellite observations urban heat islands", "satellite observations", "satellite"),
            ("I'm looking for annotated chest X-ray images", "annotated chest x-ray images", "chest x-ray", "xray"),
        ]
        for brief, focused, fallback, slug in cases:
            with self.subTest(brief=brief):
                results, source = discover(brief, {}, fetch_fixture)
                self.assertEqual([item["id"] for item in results], [f"huggingface:author/{slug}"])
                self.assertEqual(source["queries"], [focused, fallback])

    def test_deep_hub_adds_distinctive_keyword_without_discarding_first_listing(self):
        def fixture(url):
            query = parse_qs(urlsplit(url).query).get("search")
            if query:
                name = "specific" if query[0] == "emotion" else "broad"
                return json.dumps([{"id": "publisher/" + name}])
            return "{}" if "/api/" in url else "Dataset description."
        items, status = discover("English social media emotions", {}, fixture, deep=True)
        self.assertEqual([item["id"] for item in items],
                         ["huggingface:publisher/broad", "huggingface:publisher/specific"])
        self.assertEqual(status["queries"][-1], "emotion")

    def test_generic_measurement_word_does_not_create_an_unrelated_local_match(self):
        self.assertEqual(search("I'm looking for permafrost thaw measurements", {}), [])

    def test_metadata_search_keeps_measurement_names_and_years(self):
        get = Mock(return_value='{"data":[]}')
        _, source = discover_datacite("Please find PM2.5 readings in 2023", {}, get)
        self.assertEqual(source["queries"], ['"pm2.5" AND "readings" AND "2023"', '"pm2.5" AND "readings"'])
        self.assertEqual(source["status"], "empty")

    def test_catalog_timeout_does_not_trigger_a_fallback_query(self):
        get = Mock(side_effect=TimeoutError())
        _, source = discover_zenodo("urban heat island measurements", {}, get)
        self.assertEqual(source["status"], "timeout")
        self.assertEqual(len(source["queries"]), 1)
        get.assert_called_once()

    def test_datacite_preserves_doi_and_leaves_access_unverified(self):
        attrs = {"doi": "10.1234/Football", "types": {"resourceTypeGeneral": "Dataset"},
                 "titles": [{"title": "Football tracking"}],
                 "descriptions": [{"descriptionType": "Abstract", "description": "<p>Player positions.</p>"}]}
        get = Mock(return_value=json.dumps({"data": [{"attributes": attrs}]}))
        results, source = discover_datacite("Football player tracking", {"access": "Public download"}, get)
        self.assertIn("resource-type-id=dataset", get.call_args.args[0])
        self.assertEqual(source["queries"], ['"football" AND "player" AND "tracking"'])
        self.assertEqual(source["status"], "ok")
        item = results[0]
        self.assertEqual(item["url"], "https://doi.org/10.1234/football")
        self.assertEqual(item["summary"], "Player positions.")
        self.assertEqual(item["fit"], "unknown")

    def test_exact_repository_lookup_reuses_metadata_and_pins_card(self):
        sha = "b" * 40
        get = Mock(side_effect=[
            json.dumps({"id": "publisher/dataset", "sha": sha, "cardData": {"license": "mit"}}),
            "Dataset card.",
        ])
        results, _ = discover("publisher/dataset", {"license": "MIT"}, get)
        self.assertEqual(results[0]["id"], "huggingface:publisher/dataset")
        self.assertEqual(results[0]["fit"], "match")
        self.assertEqual([call.args[0] for call in get.call_args_list], [
            "https://huggingface.co/api/datasets/publisher/dataset/revision/main",
            f"https://huggingface.co/datasets/publisher/dataset/raw/{sha}/README.md",
        ])

    def test_missing_exact_repository_does_not_substitute_a_near_match(self):
        get = Mock(side_effect=HTTPError("https://huggingface.co/api/datasets/a/b", 404, "Missing", {}, None))
        results, source = discover("a/b", {}, get)
        self.assertEqual(results, [])
        self.assertEqual(source["status"], "empty")
        self.assertEqual(get.call_count, 1)

    def test_relevance_precedes_filter_fit_but_empty_briefs_use_filters(self):
        exact = {"id": "huggingface:nyu-mll/glue", "fit": "unknown"}
        related = {"id": "related", "keyword_hits": ["glue"], "fit": "unknown"}
        unrelated = {"id": "fashion-mnist", "keyword_hits": [], "fit": "match"}
        candidates = [unrelated, related, exact]
        self.assertEqual(rank_shortlist(candidates, "nyu-mll/glue"), [exact, related, unrelated])
        self.assertEqual(rank_shortlist(candidates)[0], unrelated)

    def test_multiple_topic_matches_outrank_generic_provider_matches(self):
        generic = {"id": "repo:temperature", "name": "Temperature records", "fit": "match"}
        specific = {"id": "repo:city-observations", "name": "Urban heat islands", "fit": "unknown",
                    "evidence": {"overview": {"text": "Satellite observations of city temperatures."}}}
        self.assertEqual(rank_shortlist([generic, specific], "Urban heat islands satellite"), [specific, generic])

    def test_rate_limit_and_malformed_responses_preserve_source_status(self):
        rate_limit = HTTPError("https://zenodo.org/api/records", 429, "Too many requests", {}, None)
        rows, source = discover_zenodo("example", {}, Mock(side_effect=rate_limit))
        self.assertEqual(rows, [])
        self.assertEqual(source["status"], "rate_limited")
        for adapter in (discover, discover_zenodo):
            rows, source = adapter("example", {}, Mock(return_value="not JSON"))
            self.assertEqual(rows, [])
            self.assertEqual(source["status"], "unavailable")
    def test_card_is_linked_to_listing_revision_and_filters_remain_unverified(self):
        sha = "a" * 40
        get = Mock(side_effect=[
            json.dumps([{"id": "../unsafe"}, {"id": "publisher/example", "sha": sha}]),
            "---\nlicense: mit\n---\n# Example\nDataset description.",
            "{}",
        ])
        results, source = discover("example & terrain", {"task": "Classification"}, get)
        self.assertIn("example+%26+terrain", get.call_args_list[0].args[0])
        self.assertIn(f"/raw/{sha}/README.md", get.call_args_list[1].args[0])
        item = results[0]
        self.assertEqual(item["summary"], "Dataset description.")
        self.assertTrue(item["evidence"]["overview"]["url"].endswith(f"/blob/{sha}/README.md"))
        self.assertEqual(item["checks"][0]["status"], "unknown")
        self.assertEqual(source["cards_read"], 1)

    def test_missing_card_keeps_candidate_and_source_outcome(self):
        get = Mock(side_effect=[json.dumps([{"id": "publisher/example"}]), TimeoutError(), "{}"])
        results, source = discover("example", {}, get)
        self.assertEqual(source["status"], "partial")
        self.assertEqual(results[0]["evidence"], {})

    def test_unavailable_search_is_distinct_from_empty_results(self):
        self.assertEqual(discover("example", {}, Mock(side_effect=TimeoutError()))[1]["status"], "timeout")
        self.assertEqual(discover("example", {}, Mock(return_value="[]"))[1]["status"], "empty")

    def test_zenodo_listing_keeps_version_doi_and_plain_description(self):
        data = {"hits": {"hits": [
            {"id": 123, "doi": "10.5281/zenodo.123", "conceptdoi": "10.5281/zenodo.122",
             "metadata": {"title": "Terrain", "description": "<p>Elevation &amp; slope</p>",
                          "resource_type": {"type": "dataset"}}},
            {"id": 122, "metadata": {"title": "Methods", "resource_type": {"type": "publication"}}},
        ]}}
        get = Mock(return_value=json.dumps(data))
        results, source = discover_zenodo("terrain", {"license": "MIT"}, get)
        self.assertIn("type=dataset", get.call_args.args[0])
        self.assertEqual(source["found"], 1)
        item = results[0]
        self.assertEqual(item["doi"], "10.5281/zenodo.123")
        self.assertEqual(item["evidence"]["overview"]["url"], "https://zenodo.org/records/123")
        self.assertEqual(item["summary"], "Elevation & slope")
        self.assertEqual(item["checks"][0]["status"], "unknown")

    def test_same_version_doi_merges_and_preserves_both_evidence_links(self):
        hub, _ = discover("example", {}, Mock(side_effect=[
            '[{"id":"publisher/example","tags":["doi:10.5281/ZENODO.123"]}]', "Hub evidence.",
            '{"cardData":{"license":"mit"}}',
        ]))
        zenodo, _ = discover_zenodo("example", {}, Mock(return_value=json.dumps({"hits": {"hits": [
            {"id": record, "doi": f"10.5281/zenodo.{record}", "conceptdoi": "10.5281/zenodo.120",
             "metadata": {"title": "Example", "description": "Zenodo evidence.", "license": {"id": "cc-by-4.0"},
                          "resource_type": {"type": "dataset"}}}
            for record in (123, 124)
        ]}})))
        first, second = merge_duplicates(hub + zenodo, {"license": "MIT"})
        self.assertEqual(len(first["repositories"]), 2)
        self.assertEqual(first["evidence"]["alternate"]["url"], "https://zenodo.org/records/123")
        self.assertEqual(second["doi"], "10.5281/zenodo.124")
        self.assertEqual(first["checks"][0]["status"], "unknown")
        self.assertEqual(first["checks"][0]["evidence_ids"], ["license_1", "license_2"])
        self.assertEqual(second["checks"][0]["status"], "fail")

    def test_hub_requirements_distinguish_total_from_test_and_unknown_split(self):
        def run(filters):
            details = {
                "gated": "auto", "private": False,
                "cardData": {"license": ["mit"], "dataset_info": {"config_name": "single", "splits": [
                    {"name": "train", "num_examples": 60000}, {"name": "test", "num_examples": 10000},
                ]}},
            }
            get = Mock(side_effect=['[{"id":"publisher/example"}]', "Card.", json.dumps(details)])
            return discover("example", filters, get)[0][0]

        total = run({"minimum": 50000, "license": "MIT"})
        self.assertEqual(total["fit"], "match")
        self.assertEqual(total["samples"], 70000)
        test = run({"minimum": 50000, "sample_scope": "test", "access": "Public download"})
        self.assertEqual(test["fit"], "miss")
        self.assertEqual([(c["status"], c["observed"]) for c in test["checks"]],
                         [("fail", "10,000 examples"), ("fail", "Gated access")])
        self.assertEqual(test["checks"][0]["evidence_ids"], ["samples_test_1"])
        self.assertEqual(run({"minimum": 1, "sample_scope": "validation"})["fit"], "unknown")

    def test_sources_run_in_parallel_and_a_timeout_preserves_other_results(self):
        both_started = Barrier(2, timeout=2)

        def hub(brief, filters):
            both_started.wait()
            return discover(brief, filters, Mock(side_effect=['[{"id":"publisher/example"}]', "Card.", "{}"]))

        def zenodo(brief, filters):
            both_started.wait()
            return discover_zenodo(brief, filters, Mock(side_effect=TimeoutError()))

        with ExitStack() as mocked:
            mocked.enter_context(patch("discovery.discover", hub))
            mocked.enter_context(patch("discovery.discover_zenodo", zenodo))
            for adapter, name in (("datacite", "DataCite"), ("europa", "Data.europa.eu"), ("kaggle", "Kaggle"),
                                  ("github", "GitHub"), ("bigquery", "BigQuery"), ("dataverse", "Harvard Dataverse")):
                mocked.enter_context(patch(f"discovery.discover_{adapter}", return_value=(
                    [], {"name": name, "status": "empty", "found": 0},
                )))
            results, sources = search_online("example", {})
        self.assertEqual([item["id"] for item in results], ["huggingface:publisher/example"])
        self.assertEqual([source["status"] for source in sources], ["ok", "timeout"] + ["empty"] * 6)
