"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bot,
  Boxes,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Cpu,
  Loader2,
  MoreVertical,
  Plus,
  RefreshCw,
  Search,
  Shield,
  ToggleLeft,
  ToggleRight,
  Wrench,
  X,
} from "lucide-react";

import { engineRequest } from "@/lib/api";

const AGENTS = [
  {
    id: "supervisor",
    name: "Supervisor Agent",
    role: "Cognitive Planner & Orchestrator",
    status: "online",
    model: "Gemini 3.5 Flash",
    tasksCompleted: 312,
    lastActive: "Active",
    skills: [
      "Task Decomposition",
      "Dynamic DAG Routing",
      "Cyclic Quality Review",
      "Ambiguity Clarification",
    ],
    domain: "System Brain",
    managed: false,
  },
  {
    id: "it_agent",
    name: "IT & Engineering Agent",
    role: "DevOps & Technical Docs",
    status: "online",
    model: "Gemini 3.5 Flash",
    tasksCompleted: 148,
    lastActive: "Just now",
    skills: [
      "GitHub Repositories",
      "Jira Bug Issues",
      "Notion Architecture Specs",
      "Live Tech Research",
    ],
    domain: "IT & Engineering",
    managed: true,
  },
  {
    id: "crm_agent",
    name: "CRM & Customer Relations Agent",
    role: "Lead Management & Pipelines",
    status: "online",
    model: "Gemini 3.5 Flash",
    tasksCompleted: 94,
    lastActive: "Just now",
    skills: [
      "HubSpot Contacts & Deals",
      "Salesforce Leads",
      "Google Sheets Pipelines",
      "WhatsApp Business Updates",
    ],
    domain: "CRM & Pipeline",
    managed: true,
  },
  {
    id: "sales_agent",
    name: "Sales, Marketing & Social Agent",
    role: "Outreach & Social Media",
    status: "online",
    model: "Gemini 3.5 Flash",
    tasksCompleted: 121,
    lastActive: "Just now",
    skills: [
      "LinkedIn Posts & Shares",
      "Canva Creative Assets",
      "Slack Alerts & DMs",
      "Gmail Campaigns",
      "WhatsApp Messaging",
    ],
    domain: "Sales, Marketing & Social",
    managed: true,
  },
  {
    id: "hr_agent",
    name: "HR & Administrative Agent",
    role: "Personnel & Corporate Docs",
    status: "online",
    model: "Gemini 3.5 Flash",
    tasksCompleted: 56,
    lastActive: "1h ago",
    skills: [
      "Google Docs Authoring",
      "Google Drive Storage",
      "Microsoft 365 Outlook & Teams",
      "Calendar Scheduling",
      "Notion HR Wikis",
    ],
    domain: "Human Resources",
    managed: true,
  },
];

const MANAGED_AGENT_IDS = AGENTS.filter((agent) => agent.managed).map(
  (agent) => agent.id,
);

function riskClasses(risk) {
  if (risk === "high") return "text-rose-300 border-rose-500/20 bg-rose-500/10";
  if (risk === "low") return "text-emerald-300 border-emerald-500/20 bg-emerald-500/10";
  return "text-amber-300 border-amber-500/20 bg-amber-500/10";
}

export default function AgentsPage() {
  const [catalog, setCatalog] = useState([]);
  const [catalogError, setCatalogError] = useState("");
  const [agentState, setAgentState] = useState({});
  const [expanded, setExpanded] = useState(null);
  const [busy, setBusy] = useState("");
  const [assignChoice, setAssignChoice] = useState({});

  const loadAgent = useCallback(async (agentId) => {
    setAgentState((current) => ({
      ...current,
      [agentId]: {
        ...(current[agentId] || {}),
        loading: true,
        error: "",
      },
    }));

    try {
      const data = await engineRequest(
        `/agents/${encodeURIComponent(agentId)}/toolkits/`,
      );
      setAgentState((current) => ({
        ...current,
        [agentId]: {
          ...(current[agentId] || {}),
          loading: false,
          error: "",
          toolkits: Array.isArray(data?.toolkits) ? data.toolkits : [],
        },
      }));
    } catch (error) {
      setAgentState((current) => ({
        ...current,
        [agentId]: {
          ...(current[agentId] || {}),
          loading: false,
          error: error.message || "Unable to load agent toolkits.",
          toolkits: [],
        },
      }));
    }
  }, []);

  const loadAgentTools = useCallback(async (agentId) => {
    setAgentState((current) => ({
      ...current,
      [agentId]: {
        ...(current[agentId] || {}),
        toolsLoading: true,
        toolsError: "",
      },
    }));

    try {
      const data = await engineRequest(
        `/tools/?agent_id=${encodeURIComponent(agentId)}`,
      );
      setAgentState((current) => ({
        ...current,
        [agentId]: {
          ...(current[agentId] || {}),
          toolsLoading: false,
          toolsError: "",
          tools: Array.isArray(data?.tools) ? data.tools : [],
        },
      }));
    } catch (error) {
      setAgentState((current) => ({
        ...current,
        [agentId]: {
          ...(current[agentId] || {}),
          toolsLoading: false,
          toolsError: error.message || "Unable to load tool permissions.",
          tools: [],
        },
      }));
    }
  }, []);

  useEffect(() => {
    let active = true;

    async function loadInitialData() {
      try {
        const data = await engineRequest("/toolkits/");
        if (active) {
          setCatalog(Array.isArray(data?.toolkits) ? data.toolkits : []);
        }
      } catch (error) {
        if (active) {
          setCatalogError(error.message || "Unable to load toolkit catalog.");
        }
      }

      await Promise.all(MANAGED_AGENT_IDS.map((agentId) => loadAgent(agentId)));
    }

    loadInitialData();
    return () => {
      active = false;
    };
  }, [loadAgent]);

  const assignedTotal = useMemo(() => {
    let count = 0;
    for (const agentId of MANAGED_AGENT_IDS) {
      count += agentState[agentId]?.toolkits?.length || 0;
    }
    return count;
  }, [agentState]);

  function toggleExpanded(agentId) {
    if (expanded === agentId) {
      setExpanded(null);
      return;
    }
    setExpanded(agentId);
    const state = agentState[agentId];
    if (!state?.tools && !state?.toolsLoading) {
      loadAgentTools(agentId);
    }
  }

  async function refreshAgent(agentId) {
    setBusy(`refresh:${agentId}`);
    await loadAgent(agentId);
    if (expanded === agentId) {
      await loadAgentTools(agentId);
    }
    setBusy("");
  }

  async function assignToolkit(agentId) {
    const slug = assignChoice[agentId];
    if (!slug) return;
    setBusy(`assign:${agentId}`);
    try {
      await engineRequest(`/agents/${encodeURIComponent(agentId)}/toolkits/`, {
        method: "POST",
        body: { toolkit_slug: slug, assigned: true },
      });
      setAssignChoice((current) => ({ ...current, [agentId]: "" }));
      await loadAgent(agentId);
      if (expanded === agentId) {
        await loadAgentTools(agentId);
      }
    } catch (error) {
      setAgentState((current) => ({
        ...current,
        [agentId]: {
          ...(current[agentId] || {}),
          error: error.message || "Unable to assign toolkit.",
        },
      }));
    } finally {
      setBusy("");
    }
  }

  async function unassignToolkit(agentId, slug) {
    setBusy(`unassign:${agentId}:${slug}`);
    try {
      await engineRequest(`/agents/${encodeURIComponent(agentId)}/toolkits/`, {
        method: "POST",
        body: { toolkit_slug: slug, assigned: false },
      });
      await loadAgent(agentId);
      if (expanded === agentId) {
        await loadAgentTools(agentId);
      }
    } catch (error) {
      setAgentState((current) => ({
        ...current,
        [agentId]: {
          ...(current[agentId] || {}),
          error: error.message || "Unable to unassign toolkit.",
        },
      }));
    } finally {
      setBusy("");
    }
  }

  async function togglePermission(agentId, tool) {
    const enabled = tool.agent_permission?.is_enabled !== true;
    setBusy(`permission:${agentId}:${tool.slug}`);
    try {
      const data = await engineRequest(
        `/agents/${encodeURIComponent(agentId)}/tools/`,
        {
          method: "POST",
          body: { tool_slug: tool.slug, enabled },
        },
      );
      setAgentState((current) => ({
        ...current,
        [agentId]: {
          ...(current[agentId] || {}),
          tools: (current[agentId]?.tools || []).map((item) =>
            item.slug === tool.slug
              ? {
                  ...item,
                  agent_permission: data?.permission ?? null,
                  allowed: Boolean(data?.allowed),
                }
              : item,
          ),
        },
      }));
    } catch (error) {
      setAgentState((current) => ({
        ...current,
        [agentId]: {
          ...(current[agentId] || {}),
          toolsError: error.message || "Unable to update tool permission.",
        },
      }));
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="flex h-full flex-col bg-[#000000] text-white overflow-hidden selection:bg-white/20">
      <div className="absolute inset-0 bg-[radial-gradient(circle_at_top,rgba(255,255,255,0.02),transparent_50%)] pointer-events-none" />

      <header className="min-h-20 flex flex-wrap items-center justify-between gap-4 px-8 py-4 border-b border-white/[0.08] bg-[#000000]/80 backdrop-blur-md shrink-0 relative z-10">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-white flex items-center gap-2">
            <Bot className="w-5 h-5 text-gray-400" />
            Agent Fleet
          </h1>
          <p className="text-[13px] text-gray-500 mt-1">
            Manage toolkit access and per-tool permissions for each worker.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Link
            href="/dashboard/toolkits"
            className="flex items-center gap-2 bg-[#0d0d0d] hover:bg-[#161616] border border-white/[0.12] text-white px-3.5 py-2 rounded-lg text-[13px] font-medium transition-all shadow-sm"
          >
            <Wrench className="w-4 h-4 text-gray-400" />
            <span>Toolkits</span>
            <ArrowRight className="w-3.5 h-3.5 text-gray-500" />
          </Link>
          <Link
            href="/dashboard/tools"
            className="flex items-center gap-2 bg-[#0d0d0d] hover:bg-[#161616] border border-white/[0.12] text-white px-3.5 py-2 rounded-lg text-[13px] font-medium transition-all shadow-sm"
          >
            <Boxes className="w-4 h-4 text-gray-400" />
            <span>MCP Tool Registry</span>
            <ArrowRight className="w-3.5 h-3.5 text-gray-500" />
          </Link>
          <div className="relative">
            <Search className="w-4 h-4 text-gray-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="Search agents..."
              className="bg-[#0a0a0a] border border-white/[0.12] rounded-lg pl-9 pr-4 py-2 text-[13px] text-white placeholder-gray-600 focus:outline-none focus:ring-1 focus:ring-white/20 w-56 shadow-inner"
            />
          </div>
          <button className="flex items-center gap-2 bg-white text-black px-4 py-2 rounded-lg text-[13px] font-medium hover:bg-gray-100 transition-colors shadow-[0_1px_2px_rgba(255,255,255,0.2)_inset]">
            <Plus className="w-4 h-4" />
            New Agent
          </button>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto p-8 relative z-10">
        <div className="max-w-7xl mx-auto">
          <div className="mb-5 flex flex-wrap gap-3 text-[11px]">
            <span className="rounded-md border border-white/[0.08] bg-[#0a0a0a] px-3 py-1.5 text-gray-400">
              {MANAGED_AGENT_IDS.length} managed worker agents
            </span>
            <span className="rounded-md border border-white/[0.08] bg-[#0a0a0a] px-3 py-1.5 text-gray-400">
              {assignedTotal} toolkit assignments
            </span>
            <span className="rounded-md border border-white/[0.08] bg-[#0a0a0a] px-3 py-1.5 text-gray-400">
              {catalog.length} catalog toolkits
            </span>
          </div>

          {catalogError && (
            <div className="mb-5 flex items-start gap-3 rounded-xl border border-amber-500/20 bg-amber-500/[0.06] p-4 text-[12px] text-amber-200">
              <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
              <div>
                <p className="font-medium">Toolkit catalog unavailable</p>
                <p className="mt-1 text-amber-300/80">{catalogError}</p>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {AGENTS.map((agent) => {
              const state = agentState[agent.id] || {};
              const isExpanded = expanded === agent.id;
              const assignedToolkits = state.toolkits || [];
              const availableToolkits = catalog.filter(
                (toolkit) =>
                  !assignedToolkits.some((assigned) => assigned.slug === toolkit.slug),
              );
              const enabledToolCount = assignedToolkits.reduce(
                (total, toolkit) => total + (toolkit.enabled_tool_count || 0),
                0,
              );

              return (
                <div
                  key={agent.id}
                  className={`bg-[#0a0a0a] border border-white/[0.08] rounded-xl p-5 hover:border-white/[0.15] transition-all group shadow-sm flex flex-col ${
                    isExpanded ? "md:col-span-2 lg:col-span-3" : ""
                  }`}
                >
                  <div className="flex justify-between items-start mb-4">
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 rounded-lg bg-[#111] border border-white/[0.1] flex items-center justify-center shadow-inner">
                        <Bot className="w-5 h-5 text-gray-300 group-hover:text-white transition-colors" />
                      </div>
                      <div>
                        <h3 className="font-semibold text-[14px] text-white tracking-tight">
                          {agent.name}
                        </h3>
                        <p className="text-[12px] text-gray-500">{agent.role}</p>
                      </div>
                    </div>
                    <button className="text-gray-600 hover:text-white transition-colors">
                      <MoreVertical className="w-4 h-4" />
                    </button>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 mb-4 text-[12px]">
                    <div className="flex items-center gap-1.5 bg-[#111] px-2 py-1 rounded-md border border-white/[0.05]">
                      <div
                        className={`w-1.5 h-1.5 rounded-full ${
                          agent.status === "online"
                            ? "bg-emerald-500 shadow-[0_0_5px_rgba(16,185,129,0.5)]"
                            : agent.status === "idle"
                              ? "bg-yellow-500"
                              : "bg-red-500"
                        }`}
                      />
                      <span className="text-gray-400 capitalize">{agent.status}</span>
                    </div>
                    <div className="flex items-center gap-1.5 bg-[#111] px-2 py-1 rounded-md border border-white/[0.05]">
                      <Cpu className="w-3.5 h-3.5 text-gray-500" />
                      <span className="text-gray-400">{agent.model}</span>
                    </div>
                  </div>

                  {agent.managed ? (
                    <div className="mb-4 rounded-lg border border-white/[0.06] bg-black/30 p-3">
                      <div className="flex items-center justify-between text-[11px] text-gray-500">
                        <span className="flex items-center gap-1.5">
                          <Shield className="w-3.5 h-3.5" />
                          Tool access
                        </span>
                        {state.loading ? (
                          <Loader2 className="w-3.5 h-3.5 animate-spin text-gray-500" />
                        ) : (
                          <span>
                            {assignedToolkits.length} toolkits · {enabledToolCount} enabled
                            tools
                          </span>
                        )}
                      </div>

                      <div className="mt-2 flex flex-wrap gap-1.5 min-h-6">
                        {assignedToolkits.length > 0 ? (
                          assignedToolkits.map((toolkit) => (
                            <span
                              key={toolkit.slug}
                              className={`rounded-md border px-2 py-0.5 text-[10px] ${
                                toolkit.assignment_enabled
                                  ? "border-white/[0.08] bg-white/[0.04] text-gray-300"
                                  : "border-white/[0.06] bg-transparent text-gray-600 line-through"
                              }`}
                            >
                              {toolkit.slug}
                            </span>
                          ))
                        ) : (
                          <span className="text-[11px] text-gray-600">
                            {state.loading ? "Loading toolkit access..." : "No toolkits assigned."}
                          </span>
                        )}
                      </div>

                      {state.error && (
                        <p className="mt-2 text-[11px] text-rose-300">{state.error}</p>
                      )}

                      <button
                        type="button"
                        onClick={() => toggleExpanded(agent.id)}
                        className="mt-3 flex items-center gap-1.5 text-[11px] font-medium text-gray-400 hover:text-white transition-colors"
                      >
                        {isExpanded ? (
                          <ChevronUp className="w-3.5 h-3.5" />
                        ) : (
                          <ChevronDown className="w-3.5 h-3.5" />
                        )}
                        {isExpanded ? "Hide tool access" : "Manage toolkits and tools"}
                      </button>
                    </div>
                  ) : (
                    <div className="mb-4 rounded-lg border border-white/[0.06] bg-black/30 p-3 text-[11px] text-gray-500">
                      Supervisor routing is not a toolkit-managed worker. Use a worker
                      agent to manage tools.
                    </div>
                  )}

                  {isExpanded && agent.managed && (
                    <div className="mb-5 space-y-4 rounded-xl border border-white/[0.08] bg-black/20 p-4">
                      <div>
                        <div className="flex items-center justify-between gap-3">
                          <h4 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-gray-500">
                            Assigned toolkits
                          </h4>
                          <button
                            type="button"
                            onClick={() => refreshAgent(agent.id)}
                            disabled={busy === `refresh:${agent.id}`}
                            className="flex items-center gap-1.5 text-[11px] text-gray-500 hover:text-white disabled:opacity-40"
                          >
                            <RefreshCw
                              className={`w-3.5 h-3.5 ${
                                busy === `refresh:${agent.id}` ? "animate-spin" : ""
                              }`}
                            />
                            Refresh
                          </button>
                        </div>

                        <div className="mt-2 flex flex-wrap gap-2">
                          {assignedToolkits.map((toolkit) => (
                            <span
                              key={toolkit.slug}
                              className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.1] bg-[#111] px-2.5 py-1 text-[11px] text-gray-300"
                            >
                              {toolkit.slug}
                              <button
                                type="button"
                                onClick={() => unassignToolkit(agent.id, toolkit.slug)}
                                disabled={busy === `unassign:${agent.id}:${toolkit.slug}`}
                                className="text-gray-500 hover:text-rose-300 disabled:opacity-40"
                                title={`Unassign ${toolkit.slug}`}
                              >
                                {busy === `unassign:${agent.id}:${toolkit.slug}` ? (
                                  <Loader2 className="w-3 h-3 animate-spin" />
                                ) : (
                                  <X className="w-3 h-3" />
                                )}
                              </button>
                            </span>
                          ))}
                          {assignedToolkits.length === 0 && (
                            <span className="text-[11px] text-gray-600">
                              No toolkit assignments.
                            </span>
                          )}
                        </div>

                        <div className="mt-3 flex flex-wrap items-center gap-2">
                          <select
                            value={assignChoice[agent.id] || ""}
                            onChange={(event) =>
                              setAssignChoice((current) => ({
                                ...current,
                                [agent.id]: event.target.value,
                              }))
                            }
                            className="min-w-[180px] bg-[#111] border border-white/[0.12] rounded-lg px-3 py-2 text-[11px] text-white focus:outline-none focus:ring-1 focus:ring-white/20"
                          >
                            <option value="">Select toolkit...</option>
                            {availableToolkits.map((toolkit) => (
                              <option key={toolkit.slug} value={toolkit.slug}>
                                {toolkit.name}
                                {toolkit.is_enabled ? "" : " (disabled)"}
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            onClick={() => assignToolkit(agent.id)}
                            disabled={
                              !assignChoice[agent.id] ||
                              busy === `assign:${agent.id}`
                            }
                            className="inline-flex items-center gap-1.5 bg-white text-black disabled:bg-white/10 disabled:text-white/40 px-3 py-2 rounded-lg text-[11px] font-semibold transition-colors"
                          >
                            {busy === `assign:${agent.id}` ? (
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            ) : (
                              <Plus className="w-3.5 h-3.5" />
                            )}
                            Assign
                          </button>
                        </div>
                      </div>

                      <div className="border-t border-white/[0.06]" />

                      <div>
                        <div className="flex items-center justify-between gap-3">
                          <h4 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-gray-500">
                            Tool permissions
                          </h4>
                          {state.toolsLoading && (
                            <Loader2 className="w-3.5 h-3.5 animate-spin text-gray-500" />
                          )}
                        </div>

                        {state.toolsError && (
                          <p className="mt-2 text-[11px] text-rose-300">
                            {state.toolsError}
                          </p>
                        )}

                        {assignedToolkits.length === 0 ? (
                          <p className="mt-2 text-[11px] text-gray-600">
                            Assign a toolkit to manage individual tool permissions.
                          </p>
                        ) : state.toolsLoading ? (
                          <div className="mt-3 grid grid-cols-1 xl:grid-cols-2 gap-2">
                            {[0, 1, 2, 3].map((item) => (
                              <div
                                key={item}
                                className="h-16 rounded-lg border border-white/[0.05] bg-[#0a0a0a] animate-pulse"
                              />
                            ))}
                          </div>
                        ) : (state.tools || []).length === 0 ? (
                          <p className="mt-2 text-[11px] text-gray-600">
                            No catalog tools are available in the assigned toolkits.
                          </p>
                        ) : (
                          <div className="mt-3 grid grid-cols-1 xl:grid-cols-2 gap-2">
                            {state.tools.map((tool) => {
                              const permissionOn =
                                tool.agent_permission?.is_enabled === true;
                              const isBusy =
                                busy === `permission:${agent.id}:${tool.slug}`;
                              return (
                                <div
                                  key={tool.slug}
                                  className="rounded-lg border border-white/[0.07] bg-[#0a0a0a] p-3"
                                >
                                  <div className="flex items-start justify-between gap-3">
                                    <div className="min-w-0">
                                      <p className="text-[12px] font-medium text-gray-200 truncate">
                                        {tool.name}
                                      </p>
                                      <p className="mt-0.5 font-mono text-[10px] text-gray-500 truncate">
                                        {tool.slug}
                                      </p>
                                    </div>
                                    <button
                                      type="button"
                                      onClick={() => togglePermission(agent.id, tool)}
                                      disabled={isBusy}
                                      className={`shrink-0 inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-[10px] font-medium transition-colors ${
                                        permissionOn
                                          ? "border-emerald-500/20 bg-emerald-500/10 text-emerald-300"
                                          : "border-white/[0.08] bg-white/[0.03] text-gray-500"
                                      } disabled:opacity-40`}
                                      title={
                                        permissionOn
                                          ? "Disable permission for this agent"
                                          : "Enable permission for this agent"
                                      }
                                    >
                                      {isBusy ? (
                                        <Loader2 className="w-3 h-3 animate-spin" />
                                      ) : permissionOn ? (
                                        <ToggleRight className="w-3.5 h-3.5" />
                                      ) : (
                                        <ToggleLeft className="w-3.5 h-3.5" />
                                      )}
                                      {permissionOn ? "Allowed" : "Blocked"}
                                    </button>
                                  </div>

                                  <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[10px]">
                                    <span
                                      className={`rounded border px-1.5 py-0.5 ${riskClasses(
                                        tool.risk_level,
                                      )}`}
                                    >
                                      {tool.risk_level} risk
                                    </span>
                                    <span className="rounded border border-white/[0.08] bg-white/[0.03] px-1.5 py-0.5 text-gray-500">
                                      {tool.is_mutating ? "mutating" : "read-only"}
                                    </span>
                                    {!tool.is_enabled && (
                                      <span className="rounded border border-amber-500/20 bg-amber-500/10 px-1.5 py-0.5 text-amber-300">
                                        globally disabled
                                      </span>
                                    )}
                                    {!tool.allowed && permissionOn && tool.is_enabled && (
                                      <span className="rounded border border-rose-500/20 bg-rose-500/10 px-1.5 py-0.5 text-rose-300">
                                        not effective
                                      </span>
                                    )}
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    </div>
                  )}

                  <div className="mt-auto pt-4 border-t border-white/[0.05]">
                    <div className="mb-3">
                      <p className="text-[11px] text-gray-500 mb-1.5 uppercase tracking-wider font-semibold">
                        Capabilities
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {agent.skills.map((skill, index) => (
                          <span
                            key={index}
                            className="text-[11px] bg-white/[0.04] border border-white/[0.08] text-gray-300 px-2 py-0.5 rounded-md"
                          >
                            {skill}
                          </span>
                        ))}
                      </div>
                    </div>

                    <div className="flex justify-between items-center text-[11px] text-gray-500 mt-4">
                      <span className="flex items-center gap-1">
                        <CheckCircle2 className="w-3.5 h-3.5" /> {agent.tasksCompleted} tasks
                      </span>
                      <span className="flex items-center gap-1">
                        <Activity className="w-3.5 h-3.5" /> {agent.lastActive}
                      </span>
                    </div>
                  </div>
                </div>
              );
            })}

            <div className="bg-transparent border border-dashed border-white/[0.15] rounded-xl p-5 hover:bg-white/[0.02] hover:border-white/[0.3] transition-all cursor-pointer flex flex-col items-center justify-center min-h-[260px] text-gray-500 hover:text-white">
              <div className="w-12 h-12 rounded-full bg-[#111] border border-white/[0.1] flex items-center justify-center mb-3 shadow-inner">
                <Plus className="w-5 h-5" />
              </div>
              <p className="text-[14px] font-medium">Create Custom Agent</p>
              <p className="text-[12px] text-gray-600 mt-1">
                Define new roles and capabilities
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
