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

    def test_semantic_rerank_rejects_license_as_topic_evidence(self):
        items = [
            {"id": "a", "name": "Weather", "evidence": {"overview": {"text": "Meteorological observations"},
                                                        "license_1": {"text": "MIT"}}},
            {"id": "b", "name": "Football", "evidence": {"overview": {"text": "Player tracking"}}},
        ]
        payload = {"rankings": [{"dataset_id": "b", "relevance": "direct", "evidence_id": "overview"},
                                {"dataset_id": "a", "relevance": "unrelated", "evidence_id": "license_1"}]}
        with patch("llm.structured_completion", return_value=payload):
            self.assertIs(llm.semantic_rerank("football", items), items)
        payload["rankings"][1]["evidence_id"] = "overview"
        with patch("llm.structured_completion", return_value=payload):
            ranked = llm.semantic_rerank("football", items)
        self.assertEqual([item["id"] for item in ranked], ["b", "a"])

    @patch.dict(os.environ, {"GEMINI_API_KEY": "local-mock-key", "GEMINI_MODEL": ""})
    @patch("llm.urlopen")
    def test_response_contract(self, open_url):
        model_review = {"reviews": [{"dataset_id": "sms-spam", "criteria": [self.criterion]}]}
        answer = json.dumps(model_review)
        response = {"candidates": [{"finishReason": "STOP", "content": {"parts": [
            {"thought": True, "text": "Internal reasoning"},
            {"text": answer[:15]}, {"text": answer[15:]},
        ]}}]}
        open_url.return_value = io.BytesIO(json.dumps(response).encode())
        self.assertEqual(llm.review("sms spam", self.results), {"sms-spam": [self.criterion]})
        request = open_url.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(request.full_url,
                         "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent")
        self.assertEqual(request.get_header("X-goog-api-key"), "local-mock-key")
        response_format = payload["generationConfig"]["responseFormat"]["text"]
        self.assertEqual(response_format["mimeType"], "APPLICATION_JSON")
        self.assertEqual(response_format["schema"], llm.REVIEW_SCHEMA)
        self.assertIn("spam or ham", payload["contents"][0]["parts"][0]["text"])

    @patch.dict(os.environ, {"GEMINI_API_KEY": "local-mock-key"})
    @patch("llm.urlopen", side_effect=TimeoutError)
    def test_provider_failure_keeps_review_optional(self, _):
        self.assertEqual(llm.review("sms spam", self.results, ["Spam labels"]), {})
        self.assertIsNone(llm.suggest_requirements("sms spam"))

    @patch.dict(os.environ, {"GEMINI_API_KEY": "local-mock-key"})
    @patch("llm.urlopen")
    def test_blocked_or_truncated_output_is_not_used(self, open_url):
        for response in ({"promptFeedback": {"blockReason": "SAFETY"}},
                         {"candidates": [{"finishReason": "MAX_TOKENS"}]}):
            open_url.return_value = io.BytesIO(json.dumps(response).encode())
            self.assertIsNone(llm.suggest_requirements("sms spam"))

    @patch("llm.structured_completion", return_value={"requirements": ["Spam labels"]})
    def test_requirement_suggestions_are_editable(self, _):
        self.assertEqual(llm.suggest_requirements("SMS data with spam labels"), ["Spam labels"])
        edited = "Spanish SMS messages"
        reply = {"reviews": [{"dataset_id": "sms-spam", "criteria": [self.criterion]}]}
        with patch("llm.structured_completion", return_value=reply) as completion:
            review = llm.review("SMS data with spam labels", self.results, [edited])
        self.assertEqual(completion.call_args.args[2]["requirements"], [edited])
        self.assertEqual(review["sms-spam"][0]["requirement"], edited)
        self.assertEqual(review["sms-spam"][0]["status"], "unknown")

    def test_supported_claim_requires_known_evidence(self):
        invalid = {**self.criterion, "evidence_ids": ["invented"]}
        payload = {"reviews": [{"dataset_id": "sms-spam", "criteria": [invalid]}]}
        self.assertEqual(llm.validate_reviews(payload, self.results), {})


if __name__ == "__main__":
    unittest.main()
