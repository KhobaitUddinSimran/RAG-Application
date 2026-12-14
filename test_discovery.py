import json
import unittest
from unittest.mock import Mock

from discovery import discover


class DiscoveryTests(unittest.TestCase):
    def test_card_is_linked_to_listing_revision_and_filters_remain_unverified(self):
        sha = "a" * 40
        get = Mock(side_effect=[
            json.dumps([{"id": "../unsafe"}, {"id": "publisher/example", "sha": sha}]),
            "---\nlicense: mit\n---\n# Example\nDataset description.",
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
        get = Mock(side_effect=[json.dumps([{"id": "publisher/example"}]), TimeoutError()])
        results, source = discover("example", {}, get)
        self.assertEqual(source["status"], "partial")
        self.assertEqual(results[0]["evidence"], {})

    def test_unavailable_search_is_distinct_from_empty_results(self):
        self.assertEqual(discover("example", {}, Mock(side_effect=TimeoutError()))[1]["status"], "unavailable")
        self.assertEqual(discover("example", {}, Mock(return_value="[]"))[1]["status"], "empty")
