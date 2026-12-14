import io
import json
import os
import unittest
from unittest.mock import patch

import llm
from selector import CATALOG, search, validate_request


class SearchTests(unittest.TestCase):
    def test_examples_rank_expected_dataset_first(self):
        cases = [
            ("grayscale clothing and footwear images", {"modality": "Image"}, "fashion-mnist"),
            ("binary SMS spam detector", {"modality": "Text", "minimum": 5000}, "sms-spam"),
            ("hourly bicycle rental demand with weather", {"task": "Forecasting"}, "bike-sharing"),
        ]
        for brief, filters, expected in cases:
            with self.subTest(brief=brief):
                first = search(brief, filters)[0]
                self.assertEqual(first["id"], expected)
                self.assertEqual(first["fit"], "match")

    def test_license_unknown_despite_public_download(self):
        item = search("CIFAR-10", {"access": "Public download", "license": "Documented"})
        cifar = next(entry for entry in item if entry["id"] == "cifar-10")
        self.assertEqual(cifar["fit"], "unknown")
        self.assertEqual([check["status"] for check in cifar["checks"]], ["pass", "unknown"])

    def test_relevant_candidate_can_fail_minimum(self):
        matches = search("review sentiment", {"modality": "Text", "minimum": 5000})
        sentiment = next(entry for entry in matches if entry["id"] == "sentiment-sentences")
        self.assertEqual(sentiment["fit"], "miss")
        self.assertEqual(sentiment["checks"][-1]["observed"], "3,000 examples")
        self.assertIn(sentiment["checks"][-1]["evidence"], sentiment["evidence"])

    def test_unrelated_brief_returns_no_candidate(self):
        self.assertEqual(search("volcanology seismograms", {}), [])

    def test_validation_and_catalog_integrity(self):
        for payload in ({}, {"brief": []}, {"filters": {"minimum": True}},
                        {"filters": {"task": "unsupported"}}, {"brief": "spam", "use_ai": "true"}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                validate_request(payload)
        self.assertEqual(len({item["id"] for item in CATALOG}), len(CATALOG))
        for item in CATALOG:
            self.assertTrue(item["url"].startswith("https://"))


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.results = search("sms spam", {})
        self.criterion = {"requirement": "Spam labels", "reason": "The corpus labels spam and ham.",
                          "status": "supported", "evidence_ids": ["overview"]}

    @patch.dict(os.environ, {"OPENAI_API_KEY": "local-mock-key"})
    @patch("llm.urlopen")
    def test_response_contract(self, open_url):
        model_review = {"reviews": [{"dataset_id": "sms-spam", "criteria": [self.criterion]}]}
        response = {"status": "completed", "output": [
            {"type": "reasoning"},
            {"type": "message", "content": [{"type": "output_text", "text": json.dumps(model_review)}]},
        ]}
        open_url.return_value = io.BytesIO(json.dumps(response).encode())
        self.assertEqual(llm.review("sms spam", self.results), {"sms-spam": [self.criterion]})
        request = open_url.call_args.args[0]
        payload = json.loads(request.data)
        self.assertTrue(payload["text"]["format"]["strict"])
        self.assertFalse(payload["store"])
        self.assertIn("spam or ham", payload["input"])

    def test_supported_claim_requires_known_evidence(self):
        invalid = {**self.criterion, "evidence_ids": ["invented"]}
        payload = {"reviews": [{"dataset_id": "sms-spam", "criteria": [invalid]}]}
        self.assertEqual(llm.validate_reviews(payload, self.results), {})


if __name__ == "__main__":
    unittest.main()
