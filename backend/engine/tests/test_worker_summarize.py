"""Bulky tool payloads are compacted and summarized into a readable answer."""

from django.test import TestCase

from engine.gateway.fakes import FakeGateway
from engine.tests.fakes import FakeDecisionLLM, finalize, make_step, tool_call
from engine.tests.test_worker_subgraph import TOOL_ID, jira_tool, tool_result
from engine.worker.finalize import compact_tool_data
from engine.worker.subgraph import run_worker_step


def github_repo(name):
    base = f"https://api.github.com/repos/someone/{name}"
    return {
        "id": 1,
        "node_id": "R_x",
        "name": name,
        "full_name": f"someone/{name}",
        "description": f"{name} description",
        "language": "Python",
        "html_url": f"https://github.com/someone/{name}",
        "url": base,
        "archive_url": base + "/{archive_format}{/ref}",
        "branches_url": base + "/branches{/branch}",
        "clone_url": f"https://github.com/someone/{name}.git",
        "owner": {
            "login": "someone",
            "html_url": "https://github.com/someone",
            "avatar_url": "https://avatars/x",
            "followers_url": "https://api.github.com/users/someone/followers",
        },
        "stargazers_count": 3,
        "updated_at": "2026-12-01T00:00:00Z",
    }


class CompactToolDataTests(TestCase):
    def test_drops_api_template_links_and_keeps_useful_fields(self):
        compact = compact_tool_data({"repositories": [github_repo("alpha")]})
        repo = compact["repositories"][0]
        self.assertEqual(repo["html_url"], "https://github.com/someone/alpha")
        self.assertEqual(repo["description"], "alpha description")
        self.assertEqual(repo["language"], "Python")
        for dropped in ("archive_url", "branches_url", "clone_url", "url", "node_id"):
            self.assertNotIn(dropped, repo)
        self.assertEqual(repo["owner"], {"login": "someone", "html_url": "https://github.com/someone"})


class WorkerSummarizeTests(TestCase):
    def _gateway(self, data):
        return FakeGateway(tools=[jira_tool()], script=[tool_result(True, data)])

    def test_large_payload_is_summarized_by_the_model(self):
        data = {"repositories": [github_repo(f"repo{i}") for i in range(8)]}
        llm = FakeDecisionLLM([tool_call(TOOL_ID, {"summary": "x"}), finalize("Report: 8 repos")])

        result = run_worker_step(step=make_step(), user_id="u", gateway=self._gateway(data), llm=llm)

        self.assertEqual(result.status, "success")
        self.assertEqual(result.output, "Report: 8 repos")
        self.assertEqual(len(llm.calls), 2)
        summary_prompt = "\n".join(m.content for m in llm.calls[1])
        self.assertIn("https://github.com/someone/repo0", summary_prompt)
        self.assertNotIn("archive_url", summary_prompt)
        self.assertNotIn("archive_url", str(result.data))

    def test_summary_failure_falls_back_to_compact_data(self):
        data = {"repositories": [github_repo(f"repo{i}") for i in range(8)]}
        llm = FakeDecisionLLM([tool_call(TOOL_ID, {"summary": "x"})])  # summary call raises

        result = run_worker_step(step=make_step(), user_id="u", gateway=self._gateway(data), llm=llm)

        self.assertEqual(result.status, "success")
        self.assertIn("repo0", result.output)
        self.assertNotIn("archive_url", result.output)

    def test_small_payload_skips_the_extra_model_call(self):
        llm = FakeDecisionLLM([tool_call(TOOL_ID, {"summary": "x"})])
        result = run_worker_step(
            step=make_step(), user_id="u", gateway=self._gateway({"id": "KEY-1"}), llm=llm
        )
        self.assertIn("KEY-1", result.output)
        self.assertEqual(len(llm.calls), 1)
