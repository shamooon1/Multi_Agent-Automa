"""Clean, single-owner tool-to-agent registry.

``TOOLKIT_OWNERS`` (in the seed command) says which ONE built-in agent owns
each app. :func:`rebuild_registry` makes the database match it:

* every app is linked only to its owner among the built-in agents;
* the owner gets the full safe tool set of each synced app (create, write,
  update and read tools; never delete, clear or money-moving tools);
* grants a built-in agent holds for apps it does not own are disabled.

Custom agents registered through the API are never modified; any app they
share with another agent is reported as a clash instead.

The rebuild is idempotent and runs on every "Sync all".
"""

from collections import defaultdict
from io import StringIO
from typing import Dict, List

from django.core.management import call_command
from django.db import transaction

from engine.models import Agent, AgentToolkit, AgentToolPermission, ManagedTool, Toolkit
from engine.services.tool_grants import auto_pick_tools

# Per app, how many safe tools the owner gets. Each step still only sees the
# handful of tools that match it (tool selection), so this is about coverage.
REGISTRY_TOOLS_PER_TOOLKIT = 60


def _owners():
    from engine.management.commands.seed_toolkit_domains import (
        TOOLKIT_OWNERS,
        toolkit_owner_map,
    )

    return toolkit_owner_map(), set(TOOLKIT_OWNERS)


@transaction.atomic
def rebuild_registry(
    tools_per_toolkit: int = REGISTRY_TOOLS_PER_TOOLKIT,
) -> Dict[str, object]:
    call_command("seed_toolkit_domains", stdout=StringIO())
    owners, managed_agents = _owners()

    # 1. Built-in agents keep links only to apps they own.
    unlinked = 0
    for link in AgentToolkit.objects.filter(
        agent_id__in=managed_agents, toolkit__slug__in=owners, is_enabled=True
    ).select_related("toolkit"):
        if owners[link.toolkit.slug] != link.agent_id:
            link.is_enabled = False
            link.save(update_fields=["is_enabled"])
            unlinked += 1

    # 2. ...and lose grants for tools of apps they don't own.
    revoked = 0
    for permission in AgentToolPermission.objects.filter(
        agent_id__in=managed_agents,
        tool__toolkit__slug__in=owners,
        is_enabled=True,
    ).select_related("tool__toolkit"):
        if owners[permission.tool.toolkit.slug] != permission.agent_id:
            permission.is_enabled = False
            permission.save(update_fields=["is_enabled"])
            revoked += 1

    # Legacy per-agent tool lists bypass the registry; built-in agents use
    # grants only.
    Agent.objects.filter(agent_id__in=managed_agents).exclude(tool_ids=[]).update(
        tool_ids=[]
    )

    # 3. Owners get the full safe tool set of every synced app they own.
    granted = 0
    changes: List[Dict[str, object]] = []
    synced = Toolkit.objects.filter(
        slug__in=owners, is_enabled=True, sync_status=Toolkit.SYNC_SYNCED
    )
    for toolkit in synced:
        agent_id = owners[toolkit.slug]
        picked = auto_pick_tools(toolkit, limit=tools_per_toolkit)
        if not picked:
            continue
        ManagedTool.objects.filter(slug__in=picked, is_enabled=False).update(
            is_enabled=True
        )
        added = 0
        for tool in ManagedTool.objects.filter(slug__in=picked):
            permission, created = AgentToolPermission.objects.get_or_create(
                agent_id=agent_id,
                tool=tool,
                defaults={"is_enabled": True, "is_default": False},
            )
            if not created and not permission.is_enabled:
                permission.is_enabled = True
                permission.save(update_fields=["is_enabled"])
                created = True
            added += int(created)
        if added:
            granted += added
            changes.append(
                {"agent_id": agent_id, "toolkit_slug": toolkit.slug, "tool_count": added}
            )

    # 4. Apps outside the built-in catalog (added for custom agents on the
    # Agents page) keep working: their linked agents get the safe tool set.
    for link in AgentToolkit.objects.filter(
        is_enabled=True,
        agent__is_active=True,
        toolkit__is_enabled=True,
        toolkit__sync_status=Toolkit.SYNC_SYNCED,
    ).exclude(toolkit__slug__in=owners).select_related("toolkit"):
        picked = auto_pick_tools(link.toolkit, limit=tools_per_toolkit)
        ManagedTool.objects.filter(slug__in=picked, is_enabled=False).update(
            is_enabled=True
        )
        added = 0
        for tool in ManagedTool.objects.filter(slug__in=picked):
            _, created = AgentToolPermission.objects.get_or_create(
                agent_id=link.agent_id,
                tool=tool,
                defaults={"is_enabled": True, "is_default": False},
            )
            added += int(created)
        if added:
            granted += added
            changes.append(
                {
                    "agent_id": link.agent_id,
                    "toolkit_slug": link.toolkit.slug,
                    "tool_count": added,
                }
            )

    return {
        "granted": granted,
        "changes": changes,
        "unlinked": unlinked,
        "revoked": revoked,
        "clashes": find_clashes(),
        "unsynced": sorted(
            Toolkit.objects.filter(slug__in=owners, is_enabled=True)
            .exclude(sync_status=Toolkit.SYNC_SYNCED)
            .values_list("slug", flat=True)
        ),
    }


def find_clashes() -> Dict[str, List[str]]:
    """Apps that more than one active agent can currently use."""

    users = defaultdict(set)
    for agent_id, slug in AgentToolPermission.objects.filter(
        is_enabled=True,
        agent__is_active=True,
        tool__is_enabled=True,
        tool__toolkit__is_enabled=True,
    ).values_list("agent_id", "tool__toolkit__slug"):
        users[slug].add(agent_id)
    return {slug: sorted(agents) for slug, agents in sorted(users.items()) if len(agents) > 1}
