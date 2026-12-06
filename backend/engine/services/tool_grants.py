"""Safe automatic tool grants for synced toolkits.

Synced tools are imported disabled and agents are deny-by-default. This grants
each agent a bounded, non-destructive tool set for every synced toolkit it is
linked to, skipping toolkits the agent already has grants for (so manual
choices are never overwritten).
"""

import re
from typing import Dict, List, Optional

from django.db import transaction

from engine.models import Agent, AgentToolkit, AgentToolPermission, ManagedTool, Toolkit

ALLOW_RE = re.compile(
    r"(CREATE|GET|LIST|FIND|SEARCH|FETCH|READ|APPEND|ADD|UPDATE|SEND|POST|BATCH|QUERY|SCRAPE|CRAWL|EXTRACT|GENERATE)"
)
DENY_RE = re.compile(
    r"(DELETE|REMOVE|DESTROY|CLEAR|TRUNCATE|ARCHIVE|TRANSFER|ADMIN|SUSPEND|REVOKE|PURGE|WIPE|TRASH|EMPTY|"
    r"REFUND|PAYOUT|CHARGE|CAPTURE|CANCEL|VOID|DISPUTE|WITHDRAW|PAY_|_PAY$)"
)
AUTO_TOOLS_PER_TOOLKIT = 24

# Verb families, in the order they are interleaved. Picking by name length
# alone favoured short read tools and left out the long "create spreadsheet"
# or "append rows" tools, so agents said they had "tool limitations".
_FAMILIES = (
    re.compile(r"CREATE|GENERATE"),
    re.compile(r"APPEND|ADD|SEND|POST|BATCH|SCRAPE|CRAWL|EXTRACT"),
    re.compile(r"UPDATE"),
    re.compile(r"GET|LIST|FIND|SEARCH|FETCH|READ|QUERY"),
)


def _allowed(slug: str) -> bool:
    return bool(ALLOW_RE.search(slug)) and not DENY_RE.search(slug)


def _interleave(slugs: List[str], limit: int) -> List[str]:
    """Round-robin across create / write / update / read tools."""

    buckets: List[List[str]] = [[] for _ in _FAMILIES]
    for slug in sorted(slugs, key=lambda item: (len(item), item)):
        for bucket, family in zip(buckets, _FAMILIES):
            if family.search(slug):
                bucket.append(slug)
                break
    picked: List[str] = []
    index = 0
    while len(picked) < limit and any(buckets):
        bucket = buckets[index % len(buckets)]
        if bucket:
            picked.append(bucket.pop(0))
        index += 1
    return picked


def auto_pick_tools(toolkit: Toolkit, limit: int = AUTO_TOOLS_PER_TOOLKIT) -> List[str]:
    """Everyday read/create/update/send tools; never destructive or money-moving."""

    slugs = [
        slug
        for slug in toolkit.tools.values_list("slug", flat=True)
        if _allowed(slug)
    ]
    return _interleave(slugs, limit)


@transaction.atomic
def auto_grant(
    agent_id: Optional[str] = None, top_up: bool = False
) -> List[Dict[str, object]]:
    """Grant safe tools; return one entry per (agent, toolkit) that changed.

    With ``top_up`` an agent that already has grants for a toolkit also gets
    any missing tools from the safe set added (nothing is ever removed), which
    repairs earlier grants that missed the create/append tools.
    """

    changes: List[Dict[str, object]] = []
    agents = Agent.objects.filter(is_active=True)
    if agent_id:
        agents = agents.filter(agent_id=agent_id)
    for agent in agents:
        links = AgentToolkit.objects.filter(
            agent=agent, is_enabled=True, toolkit__sync_status=Toolkit.SYNC_SYNCED
        ).select_related("toolkit")
        for link in links:
            toolkit = link.toolkit
            existing = AgentToolPermission.objects.filter(
                agent=agent, tool__toolkit=toolkit
            )
            if existing.exists() and not top_up:
                continue
            picked = auto_pick_tools(toolkit)
            if top_up:
                granted = set(existing.values_list("tool__slug", flat=True))
                picked = [slug for slug in picked if slug not in granted]
            if not picked:
                continue
            ManagedTool.objects.filter(slug__in=picked, is_enabled=False).update(is_enabled=True)
            for tool in ManagedTool.objects.filter(slug__in=picked):
                AgentToolPermission.objects.get_or_create(
                    agent=agent,
                    tool=tool,
                    defaults={"is_enabled": True, "is_default": False},
                )
            changes.append(
                {"agent_id": agent.agent_id, "toolkit_slug": toolkit.slug, "tool_count": len(picked)}
            )
    return changes
