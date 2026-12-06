"""Deterministic task-level tool selection.

The selector is intentionally rule-based. It never calls an LLM and never
loads every tool owned by an agent. Access is narrowed by enabled toolkit
assignments and explicit per-agent tool permissions.
"""

import re
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Set, Tuple

from django.db.models import F

from engine.models import Agent, AgentToolPermission, AgentToolkit, ManagedTool


DEFAULT_MAX_TOOLS = 12
STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "i",
        "in",
        "into",
        "is",
        "it",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "please",
        "that",
        "the",
        "this",
        "to",
        "with",
        "you",
        "your",
    }
)
TOKEN_RE = re.compile(r"[a-z0-9]+")


class ToolSelectionError(ValueError):
    """The selector received an invalid agent or request."""


@dataclass(frozen=True)
class ToolSelectionResult:
    """Deterministic tool-selection outcome for one task."""

    agent_id: str
    selected_toolkit_slugs: List[str]
    selected_tool_ids: List[str]
    unavailable_tool_ids: List[str]
    missing_toolkits: List[str]
    selection_reason: str


def _task_tokens(task_text: str) -> Set[str]:
    if not isinstance(task_text, str):
        raise ToolSelectionError("task_text must be a string")
    return {
        token
        for token in TOKEN_RE.findall(task_text.lower())
        if len(token) >= 2 and token not in STOPWORDS
    }


def _normalize_requested(
    requested_tool_ids: Optional[Iterable[str]],
) -> List[str]:
    if requested_tool_ids is None:
        return []
    if isinstance(requested_tool_ids, str):
        raise ToolSelectionError("requested_tool_ids must be an array")
    try:
        values = list(requested_tool_ids)
    except TypeError as exc:
        raise ToolSelectionError("requested_tool_ids must be an array") from exc

    normalized: List[str] = []
    for value in values:
        if not isinstance(value, str) or not value.strip():
            raise ToolSelectionError(
                "requested_tool_ids must contain non-empty strings"
            )
        tool_id = value.strip()
        if tool_id not in normalized:
            normalized.append(tool_id)
    return normalized


def _normalize_max_tools(max_tools: int) -> int:
    if (
        not isinstance(max_tools, int)
        or isinstance(max_tools, bool)
        or max_tools <= 0
    ):
        raise ToolSelectionError("max_tools must be a positive integer")
    return max_tools


# Words a user writes -> words tool names use. Lets "add rows to a new
# sheet" find SPREADSHEETS_VALUES_APPEND and CREATE_GOOGLE_SHEET.
SYNONYMS = {
    "add": ("append", "insert", "create", "add"),
    "put": ("append", "insert", "update", "add"),
    "insert": ("append", "insert", "add"),
    "write": ("append", "update", "create", "write"),
    "save": ("append", "create", "update", "upload"),
    "new": ("create", "new"),
    "make": ("create",),
    "create": ("create", "new"),
    "email": ("send", "email", "mail"),
    "mail": ("send", "email", "mail"),
    "send": ("send",),
    "message": ("send", "message", "post"),
    "post": ("post", "send", "create"),
    "notify": ("send", "post", "message"),
    "reply": ("reply", "send"),
    "find": ("find", "search", "list", "get"),
    "search": ("search", "find", "list"),
    "show": ("list", "get"),
    "list": ("list", "get"),
    "get": ("get", "fetch", "list"),
    "fetch": ("get", "fetch", "list"),
    "read": ("get", "read", "list"),
    "check": ("get", "list", "search"),
    "recent": ("list",),
    "recently": ("list",),
    "change": ("update", "edit"),
    "edit": ("update", "edit"),
    "update": ("update", "edit"),
    "rows": ("row", "rows", "values", "append"),
    "row": ("row", "rows", "values"),
    "spreadsheet": ("spreadsheet", "sheet"),
    "sheet": ("sheet", "spreadsheet"),
    "repos": ("repo", "repos", "repository", "repositories"),
    "repo": ("repo", "repository", "repositories"),
    "issues": ("issue", "issues"),
    "ticket": ("issue", "ticket"),
    "tickets": ("issue", "ticket", "tickets"),
    "meeting": ("event", "meeting"),
    "schedule": ("event", "create"),
}


def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _expand(tokens: Set[str]) -> Set[str]:
    expanded: Set[str] = set()
    for token in tokens:
        expanded.add(token)
        expanded.add(_stem(token))
        expanded.update(SYNONYMS.get(token, ()))
    return {token for token in expanded if len(token) >= 2}


def _score_tool(
    tokens: Set[str],
    tool: ManagedTool,
    toolkit_name: str,
) -> int:
    """Weighted match: tool slug words 3, display name 2, description/domains 1.

    The toolkit name itself is ignored, because every tool of an app shares
    it and it would make all of them look equally relevant.
    """

    if not tokens:
        return 0
    words = _expand(tokens)
    toolkit_words = {
        word for word in TOKEN_RE.findall((toolkit_name or "").lower())
    } | {_stem(word) for word in TOKEN_RE.findall((toolkit_name or "").lower())}
    slug_words = {
        _stem(part) for part in tool.slug.lower().split("_") if part
    } | {part for part in tool.slug.lower().split("_") if part}
    name_words = {
        _stem(part) for part in TOKEN_RE.findall((tool.name or "").lower())
    }
    text = " ".join([tool.description or "", " ".join(tool.domains or [])]).lower()
    score = 0
    for word in words:
        if word in toolkit_words:
            continue
        if word in slug_words:
            score += 3
        elif word in name_words:
            score += 2
        elif word in text:
            score += 1
    return score


_COMPACT_RE = re.compile(r"[^a-z0-9]+")


def _compact(value: str) -> str:
    return _COMPACT_RE.sub("", (value or "").lower())


def _mentioned_toolkits(task_text: str, candidates: Sequence[ManagedTool]) -> Set[int]:
    """Toolkits the task names explicitly, e.g. "GitHub" or "Google Sheet"."""

    task = _compact(task_text)
    if not task:
        return set()
    mentioned: Set[int] = set()
    for tool in candidates:
        toolkit = tool.toolkit
        names = {_compact(toolkit.slug), _compact(toolkit.name)}
        for name in names:
            if len(name) < 4:
                continue
            # "googlesheets" also matches "google sheet".
            stem = name[:-1] if name.endswith("s") else name
            if name in task or (len(stem) >= 4 and stem in task):
                mentioned.add(toolkit.pk)
                break
    return mentioned


def _dedupe(values: Iterable[str]) -> List[str]:
    result: List[str] = []
    for value in values:
        if value and value not in result:
            result.append(value)
    return result


def _toolkit_slugs(tool_ids: Sequence[str]) -> List[str]:
    if not tool_ids:
        return []
    return _dedupe(
        ManagedTool.objects.filter(slug__in=tool_ids)
        .order_by("toolkit__slug", "slug")
        .values_list("toolkit__slug", flat=True)
    )


class ToolSelectionService:
    """Deterministic, database-backed selector for one worker task."""

    def select_tools_for_task(
        self,
        agent_id: str,
        task_text: str,
        requested_tool_ids: Optional[Iterable[str]] = None,
        max_tools: int = DEFAULT_MAX_TOOLS,
        toolkit_slugs: Optional[Iterable[str]] = None,
    ) -> ToolSelectionResult:
        return self._select(
            agent_id=agent_id,
            task_text=task_text,
            requested_tool_ids=requested_tool_ids,
            max_tools=max_tools,
            requested_only=False,
            toolkit_slugs=toolkit_slugs,
        )

    def select_requested_tools(
        self,
        agent_id: str,
        requested_tool_ids: Iterable[str],
        max_tools: int = DEFAULT_MAX_TOOLS,
    ) -> ToolSelectionResult:
        """Validate an already-populated PlanStep selection without widening it."""
        return self._select(
            agent_id=agent_id,
            task_text="",
            requested_tool_ids=requested_tool_ids,
            max_tools=max_tools,
            requested_only=True,
        )

    def _select(
        self,
        *,
        agent_id: str,
        task_text: str,
        requested_tool_ids: Optional[Iterable[str]],
        max_tools: int,
        requested_only: bool,
        toolkit_slugs: Optional[Iterable[str]] = None,
    ) -> ToolSelectionResult:
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise ToolSelectionError("agent_id is required")
        agent_id = agent_id.strip()
        try:
            agent = Agent.objects.get(pk=agent_id, is_active=True)
        except Agent.DoesNotExist as exc:
            raise ToolSelectionError(
                f"agent is unknown or inactive: {agent_id}"
            ) from exc

        limit = _normalize_max_tools(max_tools)
        requested = _normalize_requested(requested_tool_ids)
        tokens = _task_tokens(task_text)

        has_permissions = AgentToolPermission.objects.filter(
            agent_id=agent_id
        ).exists()
        if not has_permissions:
            return self._legacy_selection(
                agent=agent,
                requested=requested,
                limit=limit,
                requested_only=requested_only,
            )

        candidates = list(
            ManagedTool.objects.filter(
                is_enabled=True,
                toolkit__is_enabled=True,
                toolkit__agent_links__agent_id=agent_id,
                toolkit__agent_links__is_enabled=True,
                agent_permissions__agent_id=agent_id,
                agent_permissions__is_enabled=True,
            )
            .select_related("toolkit")
            .annotate(permission_default=F("agent_permissions__is_default"))
            .distinct()
            .order_by("slug")
        )
        candidate_by_id = {tool.slug: tool for tool in candidates}

        requested_allowed = [
            tool_id for tool_id in requested if tool_id in candidate_by_id
        ]
        unavailable = [
            tool_id for tool_id in requested if tool_id not in candidate_by_id
        ]

        requested_rows = {
            tool.slug: tool
            for tool in ManagedTool.objects.filter(
                slug__in=unavailable
            ).select_related("toolkit")
        }
        missing_toolkits: List[str] = []
        for tool_id in unavailable:
            row = requested_rows.get(tool_id)
            if row is None:
                continue
            assigned = AgentToolkit.objects.filter(
                agent_id=agent_id,
                toolkit_id=row.toolkit_id,
                is_enabled=True,
                toolkit__is_enabled=True,
            ).exists()
            if not assigned and row.toolkit.slug not in missing_toolkits:
                missing_toolkits.append(row.toolkit.slug)

        selected = list(requested_allowed)
        if not requested_only:
            # When the task names an app ("GitHub", "Google Sheet"), only
            # offer that app's tools, so an agent with several toolkits
            # doesn't pick e.g. a Jira tool for a GitHub step.
            # The planner's per-step app choice wins over text matching.
            planned = {
                slug for slug in (toolkit_slugs or []) if isinstance(slug, str)
            }
            planned_pool = [
                tool for tool in candidates if tool.toolkit.slug in planned
            ]
            mentioned = _mentioned_toolkits(task_text, candidates)
            if planned_pool:
                pool = planned_pool
            elif mentioned:
                pool = [
                    tool for tool in candidates if tool.toolkit_id in mentioned
                ]
            else:
                pool = candidates
            defaults = [tool.slug for tool in pool if tool.permission_default]
            scored: List[Tuple[int, str]] = []
            for tool in pool:
                score = _score_tool(tokens, tool, tool.toolkit.name)
                if score:
                    scored.append((score, tool.slug))
            scored.sort(key=lambda item: (-item[0], item[1]))
            selected.extend(defaults)
            selected.extend(slug for _, slug in scored)
            if pool is not candidates and not defaults and not scored:
                # The app is known but no tool name matched the wording:
                # offer that app's granted tools and let the worker choose.
                selected.extend(tool.slug for tool in pool)

        selected = _dedupe(selected)[:limit]
        selected_toolkits = _toolkit_slugs(selected)

        mode = "requested_only" if requested_only else "task"
        reason_parts = [
            f"{mode}_selection",
            f"candidates={len(candidates)}",
            f"selected={len(selected)}",
            f"requested={len(requested)}",
        ]
        if unavailable:
            reason_parts.append(f"unavailable={len(unavailable)}")
        if selected_toolkits:
            reason_parts.append("toolkits=" + ",".join(selected_toolkits))
        if len(_dedupe(requested_allowed + list(selected))) > limit:
            reason_parts.append(f"capped_at={limit}")

        return ToolSelectionResult(
            agent_id=agent_id,
            selected_toolkit_slugs=selected_toolkits,
            selected_tool_ids=selected,
            unavailable_tool_ids=unavailable,
            missing_toolkits=missing_toolkits,
            selection_reason="; ".join(reason_parts),
        )

    def _legacy_selection(
        self,
        *,
        agent: Agent,
        requested: List[str],
        limit: int,
        requested_only: bool,
    ) -> ToolSelectionResult:
        legacy_ids = _dedupe(
            value
            for value in (agent.tool_ids or [])
            if isinstance(value, str) and value.strip()
        )
        legacy_set = set(legacy_ids)
        requested_allowed = [
            tool_id for tool_id in requested if tool_id in legacy_set
        ]
        unavailable = [
            tool_id for tool_id in requested if tool_id not in legacy_set
        ]

        if requested_only:
            selected = requested_allowed
        else:
            selected = requested_allowed + [
                tool_id
                for tool_id in legacy_ids
                if tool_id not in requested_allowed
            ]
        selected = _dedupe(selected)[:limit]
        toolkits = _toolkit_slugs(selected)

        reason_parts = [
            "legacy_fallback",
            "no AgentToolPermission records",
            "source=Agent.tool_ids",
            f"selected={len(selected)}",
        ]
        if unavailable:
            reason_parts.append(f"unavailable={len(unavailable)}")
        if len(legacy_ids) > limit:
            reason_parts.append(f"capped_at={limit}")

        return ToolSelectionResult(
            agent_id=agent.agent_id,
            selected_toolkit_slugs=toolkits,
            selected_tool_ids=selected,
            unavailable_tool_ids=unavailable,
            missing_toolkits=[],
            selection_reason="; ".join(reason_parts),
        )


def select_tools_for_task(
    agent_id: str,
    task_text: str,
    requested_tool_ids: Optional[Iterable[str]] = None,
    max_tools: int = DEFAULT_MAX_TOOLS,
) -> ToolSelectionResult:
    """Convenience wrapper around :class:`ToolSelectionService`."""
    return ToolSelectionService().select_tools_for_task(
        agent_id=agent_id,
        task_text=task_text,
        requested_tool_ids=requested_tool_ids,
        max_tools=max_tools,
    )
