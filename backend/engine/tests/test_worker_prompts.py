from django.test import SimpleTestCase

from engine.gateway.registry import ToolDefinition
from engine.graph.schemas import StepResult
from engine.tests.fakes import make_step
from engine.worker.profile import AgentProfile
from engine.worker.prompts import build_dependency_summaries, build_worker_messages


def profile():
    return AgentProfile(
        agent_id="it_agent",
        name="IT & Engineering Agent",
        description="Handles engineering tasks",
        system_prompt="Be concise and safe",
        model="gemini-3.5-flash-lite",
        tool_ids=("JIRA_CREATE_ISSUE",),
        risk_overrides={"JIRA_CREATE_ISSUE": {"require_approval": False}},
    )


def tool():
    return ToolDefinition(
        tool_id="JIRA_CREATE_ISSUE",
        toolkit="jira",
        name="Create issue",
        description="Create a Jira issue",
        input_schema={"type": "object", "required": ["summary"]},
    )


class WorkerPromptTests(SimpleTestCase):
    def test_context_contains_only_allowed_material(self):
        step = make_step(instruction="Create a Jira issue", agent_id="it_agent")
        results = {
            "step-0": StepResult(
                step_id="step-0",
                agent_id="hr_agent",
                status="success",
                output="Prior summary",
            )
        }
        messages = build_worker_messages(
            step, profile(), [tool()], build_dependency_summaries(results)
        )
        payload = "\n".join(message.content for message in messages)

        self.assertIn("step-1", payload)
        self.assertIn("Create a Jira issue", payload)
        self.assertIn("it_agent", payload)
        self.assertIn("JIRA_CREATE_ISSUE", payload)
        self.assertIn("step-0", payload)
        self.assertIn("Prior summary", payload)

        self.assertNotIn("hr_agent", payload)
        self.assertNotIn("require_approval", payload)
        self.assertNotIn("Sales, Marketing", payload)

    def test_feedback_is_appended_as_a_separate_message(self):
        messages = build_worker_messages(
            make_step(), profile(), [tool()], {}, feedback="Fix the summary field"
        )
        self.assertEqual(len(messages), 3)
        self.assertIn("Fix the summary field", messages[-1].content)

    def test_dependency_summaries_are_trimmed(self):
        result = StepResult(
            step_id="step-0", agent_id="it_agent", status="success", output="X" * 9000
        )
        summary = build_dependency_summaries({"step-0": result})["step-0"]
        self.assertLessEqual(len(summary), 4100)
        self.assertTrue(summary.endswith("..."))
