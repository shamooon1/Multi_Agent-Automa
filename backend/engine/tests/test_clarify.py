"""Tests for the installed LangGraph interrupt/resume clarification API."""

import uuid

from django.test import SimpleTestCase
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.constants import END, START
from langgraph.graph import StateGraph
from langgraph.types import Command

from engine.graph.schemas import Budget, Plan
from engine.graph.state import AgentState
from engine.graph.supervisor.clarify import (
    CLARIFICATION_KIND,
    CLARIFICATION_STEP_ID,
    clarification_node,
)


def make_state(plan):
    return AgentState(
        session_id="session-1",
        user_id="user-1",
        messages=[],
        roster=[],
        plan=plan,
        results={},
        attempts={},
        review_feedback={},
        current_step_ids=[],
        status="ingested",
        final_answer=None,
        budget=Budget(),
    )


class ClarificationInterruptTests(SimpleTestCase):
    def test_interrupt_surfaces_question_and_resume_records_answer(self):
        plan = Plan(
            needs_clarification=True,
            clarification_question="Which repository should I use?",
            unsupported_parts=[],
            steps=[],
        )
        builder = StateGraph(AgentState)
        builder.add_node("clarify", clarification_node)
        builder.add_edge(START, "clarify")
        builder.add_edge("clarify", END)
        graph = builder.compile(checkpointer=InMemorySaver())
        config = {"configurable": {"thread_id": str(uuid.uuid4())}}

        chunks = list(graph.stream(make_state(plan), config))
        interrupts = [chunk["__interrupt__"] for chunk in chunks if "__interrupt__" in chunk]
        self.assertEqual(len(interrupts), 1)
        payload = interrupts[0][0].value
        self.assertEqual(payload["kind"], CLARIFICATION_KIND)
        self.assertEqual(payload["question"], "Which repository should I use?")

        resumed = list(graph.stream(Command(resume={"answer": "the backend repo"}), config))
        update = resumed[-1]["clarify"]
        self.assertEqual(update["status"], "planning")
        feedback = update["review_feedback"][CLARIFICATION_STEP_ID]
        self.assertIn("question: Which repository should I use?", feedback)
        self.assertIn("answer: the backend repo", feedback)

    def test_plain_string_resume_is_supported(self):
        plan = Plan(
            needs_clarification=True,
            clarification_question="Which team should own this?",
            unsupported_parts=[],
            steps=[],
        )
        builder = StateGraph(AgentState)
        builder.add_node("clarify", clarification_node)
        builder.add_edge(START, "clarify")
        builder.add_edge("clarify", END)
        graph = builder.compile(checkpointer=InMemorySaver())
        config = {"configurable": {"thread_id": str(uuid.uuid4())}}

        list(graph.stream(make_state(plan), config))
        resumed = list(graph.stream(Command(resume="the platform team"), config))
        feedback = resumed[-1]["clarify"]["review_feedback"][
            CLARIFICATION_STEP_ID
        ]
        self.assertIn("answer: the platform team", feedback)
