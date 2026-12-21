import unittest

from recommendation import recommend
from selector import search


class RecommendationTests(unittest.TestCase):
    def test_unrelated_ai_assessment_does_not_become_top_choice(self):
        brief = "SMS spam"
        item = search(brief, {})[0]
        item["semantic_relevance"] = {"rating": "unrelated", "evidence_id": "overview"}
        result = recommend(brief, {}, [], [item])
        self.assertEqual(result["status"], "no_verified_match")

    def test_verified_choice_includes_evidence_and_a_close_alternative(self):
        filters = {"modality": "Image", "minimum": 50000}
        results = search("MNIST", filters)
        recommendation = recommend("MNIST", filters, [], results)
        self.assertEqual(recommendation["status"], "top_choice")
        self.assertTrue(all(reason["sources"] for reason in recommendation["choice"]["reasons"]))
        self.assertIsNotNone(recommendation["alternative"])

    def test_unknown_mandatory_license_stays_unverified_despite_other_matches(self):
        brief = "CIFAR-10"
        filters = {"license": "Documented", "minimum": 50000}
        recommendation = recommend(brief, filters, [], search(brief, filters))
        self.assertEqual(recommendation["status"], "no_verified_match")
        self.assertIsNone(recommendation["choice"])
        self.assertEqual(recommendation["alternative"]["id"], "cifar-10")
        self.assertIn("Unverified: Documented license", recommendation["alternative"]["trade_off"]["text"])

    def test_edited_requirement_without_linked_evidence_does_not_qualify(self):
        brief = "SMS spam"
        [item, *_] = search(brief, {})
        item["review"] = [{"requirement": "Spanish labels", "status": "supported",
                           "reason": "Unsubstantiated.", "evidence_ids": ["invalid"]}]
        result = recommend(brief, {}, ["Spanish labels"], [item])
        self.assertEqual(result["status"], "no_verified_match")

    def test_topic_only_and_filter_only_searches_have_distinct_labels(self):
        self.assertEqual(recommend("SMS spam", {}, [], search("SMS spam", {}))["status"], "most_relevant")
        filters = {"minimum": 50000}
        self.assertEqual(recommend("", filters, [], search("", filters))["status"], "top_choice")
