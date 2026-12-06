"""Add the agentic browsing agent to the roster."""

from django.db import migrations

BROWSER_AGENT = {
    "agent_id": "browser_agent",
    "name": "Browser Agent",
    "description": (
        "Operates a real web browser for websites that no app integration "
        "covers: opens sites, searches within them, clicks through pages, "
        "fills ordinary non-sensitive forms and reads information such as "
        "prices, listings, articles, schedules or contact details. Use it for "
        "'go to <website>', 'check on <site>', 'find on the page'. It cannot "
        "sign in, enter passwords, pay, buy, check out or delete anything."
    ),
    "system_prompt": (
        "You are the Browser Agent. Browse public websites to complete the task "
        "and report only facts you saw on the pages."
    ),
    "tool_ids": [],
    "model": "gemini-3.5-flash-lite",
    "risk_overrides": {},
    "is_active": True,
}


def add_browser_agent(apps, schema_editor):
    Agent = apps.get_model("engine", "Agent")
    Agent.objects.update_or_create(
        agent_id=BROWSER_AGENT["agent_id"], defaults=BROWSER_AGENT
    )


def remove_browser_agent(apps, schema_editor):
    Agent = apps.get_model("engine", "Agent")
    Agent.objects.filter(agent_id=BROWSER_AGENT["agent_id"]).delete()


class Migration(migrations.Migration):
    dependencies = [("engine", "0004_toolkit_domains")]
    operations = [migrations.RunPython(add_browser_agent, remove_browser_agent)]
