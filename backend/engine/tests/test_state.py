"""Reducer tests for the mergeable AgentState dictionaries."""

from copy import deepcopy

from django.test import SimpleTestCase

from engine.graph.schemas import StepResult
from engine.graph.state import (
    merge_attempts,
    merge_review_feedback,
    merge_step_results,
)


def make_result(step_id, output):
    return StepResult(step_id=step_id, agent_id="it_agent", output=output)


class StateReducerTests(SimpleTestCase):
    def test_step_results_merge_independent_step_ids(self):
        left = {"s1": make_result("s1", "first")}
        right = {"s2": make_result("s2", "second")}
        original_left, original_right = deepcopy(left), deepcopy(right)

        merged = merge_step_results(left, right)

        self.assertEqual(set(merged), {"s1", "s2"})
        self.assertEqual(merged["s1"].output, "first")
        self.assertEqual(merged["s2"].output, "second")
        self.assertEqual(left, original_left)
        self.assertEqual(right, original_right)

    def test_step_results_later_value_wins_on_same_step_id(self):
        merged = merge_step_results(
            {"s1": make_result("s1", "old")},
            {"s1": make_result("s1", "new")},
        )
        self.assertEqual(merged["s1"].output, "new")

    def test_attempts_merge_independent_step_ids(self):
        merged = merge_attempts({"s1": 1}, {"s2": 2})
        self.assertEqual(merged, {"s1": 1, "s2": 2})

    def test_attempts_later_value_wins_on_same_step_id(self):
        self.assertEqual(merge_attempts({"s1": 1}, {"s1": 3}), {"s1": 3})

    def test_review_feedback_merge_independent_step_ids(self):
        merged = merge_review_feedback(
            {"s1": "looks good"},
            {"s2": "needs revision"},
        )
        self.assertEqual(
            merged, {"s1": "looks good", "s2": "needs revision"}
        )

    def test_reducers_tolerate_missing_values(self):
        self.assertEqual(merge_step_results(None, None), {})
        self.assertEqual(merge_attempts({}, None), {})
        self.assertEqual(merge_review_feedback(None, {}), {})
