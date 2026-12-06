"""Supervisor planner prompts.

Only agent id, name, description and app toolkit slugs from the active
roster are serialized into the model context. System prompts, tool ids, models and risk overrides
are deliberately excluded.
"""

import json
from typing import List, Sequence

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from engine.graph.schemas import AgentDescriptor

SYSTEM_PROMPT = """\
You are the Supervisor planner for Automa. You decompose a user request into
the fewest reasonable sub-tasks and route each one to an available agent.

Return only output matching the provided Plan schema.

Rules:
1. Create the fewest reasonable steps. Do not split a single action into
   multiple steps unless ordering or a different agent genuinely requires it.
2. Route every step to an agent_id listed in AVAILABLE AGENTS. Never invent an
   agent_id.
3. Use dependencies only when a step truly needs an earlier step's output.
   Dependencies must reference other step ids in this same plan and must not
   form a cycle.
4. Put any part of the request that no available agent can perform into
   unsupported_parts, with no step for it. Do not silently reinterpret it.
5. Set needs_clarification and clarification_question only when required
   information is genuinely missing and no safe plan can be made. Ask one
   concise question. Do not ask for clarification when a conservative default
   is reasonable.
6. When a previous plan failed validation, correct exactly the reported
   problems.
7. Each agent lists the apps it can use in "toolkits" (e.g. "github",
   "gmail", "googlesheets"). Route a step that needs an app ONLY to an agent
   whose toolkits contain that app. An agent with an empty toolkits list
   cannot use any app.
8. For every step, set selected_toolkit_slugs to the app slug(s) that step
   uses, copied exactly from the chosen agent's toolkits. Use one app per step
   whenever possible; split "read from GitHub and email it" into two steps.
   Leave selected_toolkit_slugs empty only when the step needs no app.
9. Never pick individual tools yourself; leave that per-step list empty
   because tools are chosen later.
10. If the request needs an app that no agent lists, put that part into
    unsupported_parts (e.g. "Google Sheets is not connected").
"""


def build_planning_messages(
    prompt: str,
    roster: Sequence[AgentDescriptor],
    feedback: Sequence[str] = (),
) -> List[BaseMessage]:
    """Build planner messages from a prompt and planner-safe agent descriptors."""

    descriptors = [agent.model_dump() for agent in roster]
    roster_json = json.dumps(descriptors, ensure_ascii=False, indent=2)

    messages: List[BaseMessage] = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(
            content=(
                "AVAILABLE AGENTS (id, name, description, toolkits):\n"
                f"{roster_json}\n\n"
                "USER REQUEST:\n"
                f"{prompt}"
            )
        ),
    ]

    if feedback:
        messages.append(
            HumanMessage(
                content=(
                    "The previous plan failed validation. Correct it:\n- "
                    + "\n- ".join(feedback)
                )
            )
        )

    return messages
