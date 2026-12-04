"""Golden prompt file structure checks."""

from pathlib import Path

import yaml
from django.test import TestCase

from engine.registry.agents import get_active_roster

GOLDEN_PATH = Path(__file__).resolve().parent / "golden" / "prompts.yaml"


class GoldenPromptTests(TestCase):
    def test_golden_file_contains_thirty_unique_cases(self):
        data = yaml.safe_load(GOLDEN_PATH.read_text(encoding="utf-8"))
        cases = data["cases"]
        self.assertEqual(len(cases), 30)
        self.assertEqual(len({case["id"] for case in cases}), 30)
        self.assertEqual(len({case["prompt"] for case in cases}), 30)

    def test_golden_expected_agents_are_active(self):
        data = yaml.safe_load(GOLDEN_PATH.read_text(encoding="utf-8"))
        active_ids = {agent.agent_id for agent in get_active_roster()}
        for case in data["cases"]:
            self.assertIn(case["expected_agent"], active_ids)
            self.assertTrue(case["prompt"].strip())
