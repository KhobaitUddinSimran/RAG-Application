from contextlib import closing
from threading import Event
import unittest
from unittest.mock import patch

from app import progressive_search
from discovery import make_candidate


def candidate(identifier, provider, doi=None):
    url = f"https://example.com/{identifier}"
    return make_candidate(identifier, identifier, provider, url, doi, f"Evidence from {provider}.",
                          "Dataset documentation", url, {}, "")


class ProgressiveSearchTests(unittest.TestCase):
    def test_local_preview_has_renderable_empty_review_list(self):
        brief = "Diabetic retinopathy retinal images classification"
        with closing(progressive_search(brief, {}, False, [], {"Provider": lambda *_: ([], {})})) as updates:
            preview = next(updates)
        self.assertTrue(preview["results"])
        self.assertTrue(all(item["review"] == [] for item in preview["results"]))

    def test_ai_search_expands_terms_and_keeps_original_brief(self):
        calls = []

        def provider(topic, filters):
            calls.append(topic)
            return [candidate(topic, "Provider")], {"name": "Provider", "status": "ok", "found": 1}

        with patch("app.llm.configured", return_value=True), patch(
            "app.llm.suggest_topics", return_value=["player tracking", "player trajectories"]
        ):
            final = list(progressive_search("off-ball movement", {}, False, [],
                                           {"Provider": provider}, ai_search=True, depth="deep"))[-1]
        self.assertEqual(calls, ["player tracking", "player trajectories"])
        self.assertEqual(final["search_plan"]["status"], "expanded")
        self.assertEqual(len(final["results"]), 2)

    def test_online_topic_override_keeps_original_brief_for_review(self):
        filters = {"access": "Public download"}

        def provider(topic, received_filters):
            self.assertEqual(topic, "football player tracking")
            self.assertEqual(received_filters, filters)
            return [], {"name": "Provider", "status": "empty", "found": 0, "queries": [topic]}

        brief = "How do football players move off the ball?"
        with patch("app.review_results", return_value={}) as review:
            updates = list(progressive_search(brief, filters, False, [], {"Provider": provider},
                                              search_topic="football player tracking"))
        self.assertEqual(updates[-2]["sources"][-1]["queries"], ["football player tracking"])
        self.assertEqual(review.call_args.args[:2], (brief, filters))

    def test_fast_results_arrive_before_slow_provider_and_final_rank_is_stable(self):
        release = Event()

        def slow(brief, filters):
            release.wait(timeout=3)
            return [candidate("first", "Slow")], {"name": "Slow", "status": "ok", "found": 1}

        def fast(brief, filters):
            return [candidate("second", "Fast")], {"name": "Fast", "status": "ok", "found": 1}

        with closing(progressive_search("unrelated topic", {}, False, [], {"Slow": slow, "Fast": fast})) as updates:
            try:
                self.assertEqual([s["status"] for s in next(updates)["sources"]], ["ok", "searching", "searching"])
                preview = next(updates)
                self.assertEqual([item["id"] for item in preview["results"]], ["second"])
                self.assertEqual(preview["sources"][1]["status"], "searching")
            finally:
                release.set()
            final = list(updates)[-1]
        self.assertEqual(final["stage"], "complete")
        self.assertEqual([item["id"] for item in final["results"]], ["first", "second"])

    def test_final_snapshot_merges_evidence_and_preserves_provider_failure_status(self):
        def provider(name, identifier, status):
            return lambda brief, filters: (
                [candidate(identifier, name, "10.1234/example")] if identifier else [],
                {"name": name, "status": status, "found": int(bool(identifier))},
            )

        providers = {"First": provider("First", "record", "ok"),
                     "Second": provider("Second", "mirror", "ok"),
                     "Third": provider("Third", None, "timeout")}
        final = list(progressive_search("unrelated topic", {}, False, [], providers))[-1]
        self.assertEqual(len(final["results"]), 1)
        item = final["results"][0]
        self.assertEqual([source["id"] for source in item["repositories"]], ["record", "mirror"])
        self.assertEqual(set(item["evidence"]), {"overview", "alternate"})
        self.assertEqual(final["sources"][-1]["status"], "timeout")
