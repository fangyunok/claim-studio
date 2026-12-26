"""Check denominators, product scope and truncation independently of model quality."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from growth_agent import retrieval_evaluation as ev
from growth_agent.resources import (
    DEFAULT_AUDIT_EVAL_CASES,
    DEFAULT_AUDIT_EVAL_GOLD,
    DEFAULT_AUDIT_KNOWLEDGE,
    DEFAULT_AUDIT_KNOWLEDGE_OBS,
    DEFAULT_RETRIEVAL_QUERIES,
)


class RankingEvaluationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.queries = self.folder / "queries.jsonl"
        self.first = json.loads(DEFAULT_RETRIEVAL_QUERIES.read_text(encoding="utf-8").splitlines()[0])
        self.queries.write_text(json.dumps(self.first), encoding="utf-8")

    def topics(self, k=5):
        return ev.evaluate_feature_retrieval("lexical", self.queries, DEFAULT_AUDIT_KNOWLEDGE_OBS, k)

    def facts(self, gold=DEFAULT_AUDIT_EVAL_GOLD, k=5):
        return ev.evaluate_retrieval("lexical", DEFAULT_AUDIT_EVAL_CASES, gold, DEFAULT_AUDIT_KNOWLEDGE, k)

    def test_invalid_cutoffs_and_empty_inputs_fail_early(self):
        for k in (0, -1, True, 1.5):
            with self.subTest(k=k), self.assertRaises(ValueError):
                self.topics(k)
            with self.subTest(k=k), self.assertRaises(ValueError):
                self.facts(k=k)
        self.queries.write_text("", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.topics()

    def test_duplicate_gold_is_not_silently_overwritten(self):
        obj = json.loads(DEFAULT_AUDIT_EVAL_GOLD.read_text(encoding="utf-8"))
        obj["cases"].append(obj["cases"][0])
        gold = self.folder / "bad.json"
        gold.write_text(json.dumps(obj), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unique"):
            self.facts(gold)

    def test_batch_must_return_exactly_one_row_per_query(self):
        for rows in ([], [[], []]):
            with patch.object(ev.KnowledgeBase, "search_many", return_value=rows):
                with self.assertRaisesRegex(ValueError, "batch"):
                    self.topics()

    def test_wrong_product_consumes_a_rank_but_never_earns_credit(self):
        match = {"feature": self.first["expected_feature"], "product_id": self.first["product_id"]}
        rows = [[dict(match, product_id="other"), match]]
        with patch.object(ev.KnowledgeBase, "search_many", return_value=rows):
            at_one = self.topics(1)
            at_two = self.topics(2)
        self.assertEqual(at_one["product_leakage"]["numerator"], 1)
        self.assertEqual(at_one["overall"]["hit_at_k"]["numerator"], 0)
        self.assertEqual(at_two["per_case"][0]["rank"], 2)
        self.assertEqual(at_two["overall"]["mean_reciprocal_rank"], 0.5)

    def test_topic_must_exist_for_requested_product(self):
        self.queries.write_text(json.dumps(dict(self.first, product_id="unrelated")), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "catalog"):
            self.topics()

    def test_repeated_ids_count_once_and_records_beyond_k_do_not_score(self):
        card = {"id": "obs-wizard", "product_id": "obs-studio"}
        with patch.object(ev.KnowledgeBase, "search", return_value=[
            card, card, dict(card, id="obs-test-recording")
        ]):
            report = self.facts(k=2)
        first = report["per_case"][0]
        self.assertEqual(first["hits"], ["obs-wizard"])
        self.assertEqual(first["returned"], ["obs-wizard", "obs-wizard"])
        self.assertEqual(report["hit_at_k"]["denominator"], report["hit_at_1"]["denominator"])
        self.assertEqual(report["hit_at_k"]["numerator"], report["recall_at_k"]["numerator"])

    def test_lexical_reference_preserves_all_denominators(self):
        report = ev.evaluate_feature_retrieval(
            "lexical", DEFAULT_RETRIEVAL_QUERIES, DEFAULT_AUDIT_KNOWLEDGE_OBS
        )
        self.assertEqual(report["overall"]["hit_at_k"], ev._ratio(6, 60))
        self.assertEqual(report["by_locale"]["zh-CN"]["hit_at_k"], ev._ratio(0, 30))
        self.assertEqual(len(report["per_case"]), 60)
        self.assertTrue(all("product_id" in row for row in report["per_case"]))
