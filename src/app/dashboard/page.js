"use client";

import { useState, useRef, useEffect } from "react";
import { useSession } from "next-auth/react";
import { apiUrl, engineRequest } from "@/lib/api";
import { ENGINE_ORCHESTRATION_ENABLED } from "@/lib/orchestrationMode.mjs";
import {
  Send, Bot, User, Users, CheckCircle2, CircleDashed, Loader2,
  Code, Terminal, Cpu, Layers, GitBranch, Mail, TrendingUp,
  ShieldCheck, AlertTriangle, XCircle, RotateCcw, Wrench, PlugZap,
  ListChecks, Sparkles, FolderOpen, CreditCard, Headphones, Phone
} from "lucide-react";

// --- Agent display config ---
const AGENT_META = {
  it_agent:    { label: "IT & Engineering",   icon: GitBranch, color: "text-sky-400",    bg: "bg-sky-500/10",    border: "border-sky-500/25" },
  crm_agent:   { label: "CRM & Relations",    icon: Users,     color: "text-amber-400",  bg: "bg-amber-500/10",  border: "border-amber-500/25" },
  hr_agent:    { label: "HR & Admin",          icon: User,      color: "text-violet-400", bg: "bg-violet-500/10", border: "border-violet-500/25" },
  sales_agent: { label: "Sales & Marketing",   icon: TrendingUp,color: "text-emerald-400",bg: "bg-emerald-500/10",border: "border-emerald-500/25" },
  marketing_agent: { label: "Marketing",       icon: TrendingUp,color: "text-pink-400",   bg: "bg-pink-500/10",   border: "border-pink-500/25" },
  research_agent:  { label: "Research",        icon: Layers,    color: "text-cyan-400",   bg: "bg-cyan-500/10",   border: "border-cyan-500/25" },
  security_ops_agent: { label: "Security Ops", icon: ShieldCheck,color:"text-orange-400",bg: "bg-orange-500/10", border: "border-orange-500/25" },
  productivity_agent: { label: "Productivity",   icon: ListChecks, color: "text-lime-400",   bg: "bg-lime-500/10",   border: "border-lime-500/25" },
  ai_agent:        { label: "AI Models",          icon: Sparkles,   color: "text-fuchsia-400",bg: "bg-fuchsia-500/10",border: "border-fuchsia-500/25" },
  content_agent:   { label: "Content & Files",    icon: FolderOpen, color: "text-yellow-400", bg: "bg-yellow-500/10", border: "border-yellow-500/25" },
  commerce_agent:  { label: "Commerce & Payments",icon: CreditCard, color: "text-teal-400",   bg: "bg-teal-500/10",   border: "border-teal-500/25" },
  support_agent:   { label: "Customer Support",   icon: Headphones, color: "text-rose-300",   bg: "bg-rose-400/10",   border: "border-rose-400/25" },
  communication_agent: { label: "Communication", icon: Phone, color: "text-teal-300", bg: "bg-teal-400/10", border: "border-teal-400/25" },
  supervisor:  { label: "Supervisor",          icon: ShieldCheck,color:"text-indigo-400", bg: "bg-indigo-500/10", border: "border-indigo-500/25" },
  clarification:{ label: "Clarification",     icon: AlertTriangle,color:"text-rose-400", bg: "bg-rose-500/10",   border: "border-rose-500/25" },
};

const PREVIEW_AGENT_IDS = [
  "it_agent",
  "crm_agent",
  "sales_agent",
  "marketing_agent",
  "hr_agent",
  "research_agent",
  "security_ops_agent",
  "productivity_agent",
  "ai_agent",
  "content_agent",
  "commerce_agent",
  "support_agent",
  "communication_agent",
];

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function formatToolResult(value) {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

function buildEngineTrace(planPayload, snapshot) {
  const steps = planPayload?.plan?.steps || snapshot?.plan?.steps || [];
  const entries = [
    {
      node: "supervisor",
      action: "plan_created",
      reasoning: `Engine plan created with ${steps.length} step(s) across ${new Set(steps.map((step) => step.agent_id)).size} agent(s).`,
    },
  ];

  for (const step of steps) {
    const result = snapshot?.results?.[step.id];
    if (!result) {
      entries.push({
        node: step.agent_id,
        action: "task_executed",
        task: step.instruction,
        status: "skipped",
        tools_called: [],
        error: "Step did not run.",
      });
      continue;
    }

    entries.push({
      node: step.agent_id,
      action: "task_executed",
      task: step.instruction,
      verdict:
        result.status === "success"
          ? "pass"
          : result.status === "failed"
            ? "fail"
            : undefined,
      status: result.status,
      tools_called: (result.tool_calls || []).map((call) => ({
        tool: call.tool_id,
        result: formatToolResult(call.error || call.result),
      })),
      error: result.error || "",
    });
  }

  if (snapshot?.error) {
    entries.push({
      node: "supervisor",
      action: "evaluation",
      verdict: "fail",
      reasoning: snapshot.error,
    });
  }

  return entries;
}

function buildPlanTasks(plan) {
  return (plan?.steps || []).map((step) => ({
    agent: step.agent_id,
    task: step.instruction,
  }));
}

function AgentChip({ nodeKey }) {
  const meta = AGENT_META[nodeKey] ?? { label: nodeKey, icon: Cpu, color: "text-gray-400", bg: "bg-white/5", border: "border-white/10" };
  const Icon = meta.icon;
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-semibold uppercase tracking-wide border ${meta.bg} ${meta.border} ${meta.color}`}>
      <Icon className="w-2.5 h-2.5" />
      {meta.label}
    </span>
  );
}

function TraceEntry({ entry, index }) {
  const {
    node,
    action,
    verdict,
    reasoning,
    task,
    tools_called = [],
    error,
    status,
  } = entry;
  const isEval = action === "evaluation";
  const isPlan = action === "plan_created";
  const isWorker = action === "task_executed";
  const isClarify = action === "awaiting_user_input";

  const verdictColor = verdict === "pass"
    ? "text-emerald-400" : verdict === "fail"
    ? "text-rose-400" : "text-amber-400";

  return (
    <div className="relative pl-9">
      {/* Timeline dot */}
      <div className={`absolute left-2 top-1 w-3 h-3 rounded-full border-2 flex items-center justify-center
        ${node === "supervisor" ? "border-indigo-500 bg-indigo-500/20"
        : node === "it_agent" ? "border-sky-500 bg-sky-500/20"
        : node === "crm_agent" ? "border-amber-500 bg-amber-500/20"
        : node === "hr_agent" ? "border-violet-500 bg-violet-500/20"
        : node === "sales_agent" ? "border-emerald-500 bg-emerald-500/20"
        : "border-gray-500 bg-gray-500/20"}`}
      />

      <div className="mb-4">
        <div className="flex items-center gap-2 mb-1.5">
          <span className="text-[10px] text-gray-600 font-mono">#{index + 1}</span>
          <AgentChip nodeKey={node} />
          {verdict && (
            <span className={`text-[10px] font-bold uppercase ${verdictColor}`}>
              {verdict === "pass" ? "✓ PASS" : verdict === "fail" ? "✗ FAIL" : "? CLARIFY"}
            </span>
          )}
        </div>

        {isPlan && reasoning && (
          <div className="bg-black/40 border border-amber-500/10 rounded-lg p-2.5 text-[11px] text-gray-400 leading-relaxed">
            <span className="text-amber-400 font-semibold">Plan: </span>{reasoning}
          </div>
        )}

        {isEval && reasoning && (
          <div className={`bg-black/40 rounded-lg p-2.5 text-[11px] leading-relaxed border
            ${verdict === "pass" ? "border-emerald-500/15 text-emerald-300/70" : verdict === "fail" ? "border-rose-500/15 text-rose-300/70" : "border-amber-500/15 text-amber-300/70"}`}>
            {reasoning}
          </div>
        )}

        {isWorker && task && (
          <div className="space-y-1.5">
            <div className="text-[11px] text-gray-400 bg-black/40 border border-white/[0.06] rounded-lg p-2.5 leading-relaxed">
              <span className="text-white/60 font-semibold">Task: </span>{task}
            </div>
            {tools_called.length > 0 && (
              <div className="space-y-1">
                {tools_called.map((t, i) => (
                  <div key={i} className="text-[10px] font-mono bg-black/60 border border-white/[0.05] rounded p-2 text-gray-500">
                    <span className="text-gray-300">⚡ {t.tool}</span>
                    {t.result && <div className="mt-1 text-gray-600 truncate">{t.result.substring(0, 120)}</div>}
                  </div>
                ))}
              </div>
            )}
            {error && (
              <div className="text-[10px] bg-rose-500/5 border border-rose-500/15 rounded p-2 text-rose-300/80 leading-relaxed">
                <span className="font-semibold uppercase tracking-wide">
                  {status || "failed"}:{" "}
                </span>
                {error}
              </div>
            )}
          </div>
        )}

        {isClarify && (
          <div className="bg-rose-500/5 border border-rose-500/15 rounded-lg p-2.5 text-[11px] text-rose-300/80 leading-relaxed">
            <span className="font-semibold">Clarification needed</span>
          </div>
        )}
      </div>
    </div>
  );
}

function PlanBadge({ tasks }) {
  if (!tasks || tasks.length === 0) return null;
  return (
    <div className="mt-3 space-y-1">
      {tasks.map((t, i) => {
        const meta = AGENT_META[t.agent] ?? { label: t.agent, color: "text-gray-400", bg: "bg-white/5", border: "border-white/10" };
        return (
          <div key={i} className={`flex items-start gap-2 px-2.5 py-1.5 rounded-lg border text-[11px] ${meta.bg} ${meta.border}`}>
            <span className={`font-bold shrink-0 ${meta.color}`}>{i + 1}.</span>
            <span className="text-gray-300 leading-relaxed">[{meta.label}] {t.task}</span>
          </div>
        );
      })}
    </div>
  );
}

export default function DashboardPage() {
  const { data: session } = useSession();
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState([
    {
      id: 1,
      role: "assistant",
      content: "Hello! I am your Automa orchestrator. I can route tasks across IT, CRM, Sales & Marketing, and HR agents simultaneously. What would you like me to do today?",
      tasks: null,
    }
  ]);
  const [isExecuting, setIsExecuting] = useState(false);
  const [trace, setTrace] = useState([]);
  const [activeAgents, setActiveAgents] = useState([]);
  const [previewAgent, setPreviewAgent] = useState("it_agent");
  const [toolPreview, setToolPreview] = useState(null);
  const [previewError, setPreviewError] = useState("");
  const [previewConnectionError, setPreviewConnectionError] = useState("");
  const [isPreviewing, setIsPreviewing] = useState(false);
  const [enginePhase, setEnginePhase] = useState("");
  const messagesEndRef = useRef(null);
  const traceEndRef = useRef(null);

  useEffect(() => { messagesEndRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages]);
  useEffect(() => { traceEndRef.current?.scrollIntoView({ behavior: "smooth" }); }, [trace]);

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!input.trim() || isExecuting) return;
    const userPrompt = input;
    const nextMessages = [...messages, { id: Date.now(), role: "user", content: userPrompt, tasks: null }];
    setMessages(nextMessages);
    setInput("");
    startExecution(userPrompt, nextMessages);
  };

  const runToolPreview = async (prompt) => {
    setIsPreviewing(true);
    setToolPreview(null);
    setPreviewError("");
    setPreviewConnectionError("");

    const [selectionResult, connectionResult] = await Promise.allSettled([
      engineRequest("/tool-selection/", {
        method: "POST",
        body: { agent_id: previewAgent, task_text: prompt, max_tools: 12 },
      }),
      engineRequest("/connections/"),
    ]);

    if (selectionResult.status === "fulfilled") {
      const selection = selectionResult.value;
      let connections = [];
      if (connectionResult.status === "fulfilled") {
        const selectedToolkits = new Set(selection.selected_toolkit_slugs || []);
        connections = (connectionResult.value?.connections || []).filter((item) =>
          selectedToolkits.has(item.toolkit_slug),
        );
      } else {
        setPreviewConnectionError(
          connectionResult.reason?.message || "Connection status is unavailable.",
        );
      }
      setToolPreview({ ...selection, connections });
    } else {
      setPreviewError(
        selectionResult.reason?.message || "Tool selection preview failed.",
      );
    }

    setIsPreviewing(false);
  };

  const runEngineExecution = async (prompt) => {
    setIsPreviewing(true);
    setToolPreview(null);
    setPreviewError("");
    setPreviewConnectionError("");

    const userId = session?.user?.id ?? session?.user?.email;
    if (!userId) {
      throw new Error("Sign in is required before running the database engine.");
    }
    const authenticatedUserId = String(userId);

    let planPayload;
    try {
      setEnginePhase("Creating engine plan...");
      planPayload = await engineRequest("/plans/", {
        method: "POST",
        body: {
          prompt,
          user_id: authenticatedUserId,
          max_tools: 12,
        },
      });

      setToolPreview({
        ...planPayload,
        selected_agents: planPayload.selected_agents || [],
        connections: [],
      });

      if (
        planPayload.status === "awaiting_clarification" ||
        planPayload.plan?.needs_clarification
      ) {
        setEnginePhase("");
        setMessages((prev) => [
          ...prev,
          {
            id: Date.now(),
            role: "assistant",
            content:
              planPayload.plan?.clarification_question ||
              "The planner needs more information before it can continue.",
            tasks: null,
          },
        ]);
        return;
      }

      if (planPayload.status === "unsupported") {
        const unsupported = planPayload.plan?.unsupported_parts || [];
        setEnginePhase("");
        setMessages((prev) => [
          ...prev,
          {
            id: Date.now(),
            role: "assistant",
            content: unsupported.length
              ? `The requested task includes unsupported work:\n- ${unsupported.join("\n- ")}`
              : "The planner could not support this request with the available agents.",
            tasks: null,
          },
        ]);
        return;
      }

      if (!planPayload.ok || !planPayload.plan) {
        throw new Error(
          (planPayload.errors || []).join("; ") || "Engine planning failed.",
        );
      }

      setEnginePhase("Checking app connections...");
      try {
        const connectionData = await engineRequest("/connections/");
        const selectedToolkits = new Set(
          planPayload.selected_toolkit_slugs || [],
        );
        const connections = (connectionData?.connections || []).filter((item) =>
          selectedToolkits.has(item.toolkit_slug),
        );
        setToolPreview((prev) =>
          prev ? { ...prev, connections } : prev,
        );
      } catch (error) {
        setPreviewConnectionError(
          error?.message || "Connection status is unavailable.",
        );
      }
    } finally {
      setIsPreviewing(false);
    }

    setEnginePhase("Starting plan run...");
    const planRun = await engineRequest("/plan-runs/", {
      method: "POST",
      body: {
        session_id: `dashboard-${Date.now()}`,
        user_id: authenticatedUserId,
        plan: planPayload.plan,
      },
    });

    let snapshot = planRun;
    const deadline = Date.now() + 120000;
    while (snapshot.status === "queued" || snapshot.status === "running") {
      if (Date.now() > deadline) {
        throw new Error("Engine run timed out while polling for completion.");
      }
      setEnginePhase(
        snapshot.status === "queued"
          ? "Plan queued..."
          : "Agents are executing the plan...",
      );
      await sleep(1000);
      snapshot = await engineRequest(`/plan-runs/${snapshot.plan_run_id}/`);
    }

    const plan = snapshot.plan || planPayload.plan;
    const steps = plan?.steps || [];
    const agentIds = [...new Set(steps.map((step) => step.agent_id))];
    let content =
      snapshot.final_answer ||
      (snapshot.status === "failed"
        ? "The engine run failed."
        : "Task completed.");
    if (snapshot.error && !content.includes(snapshot.error)) {
      content += `\n\n${snapshot.error}`;
    }

    setTrace(buildEngineTrace(planPayload, snapshot));
    setActiveAgents(agentIds);
    setMessages((prev) => [
      ...prev,
      {
        id: Date.now(),
        role: "assistant",
        content,
        tasks: buildPlanTasks(plan),
      },
    ]);
    setEnginePhase("");
  };

  const startExecution = async (prompt, currentMessages = messages) => {
    setIsExecuting(true);
    setTrace([]);
    setActiveAgents([]);
    setEnginePhase("");

    if (ENGINE_ORCHESTRATION_ENABLED) {
      try {
        await runEngineExecution(prompt);
      } catch (error) {
        setMessages((prev) => [
          ...prev,
          {
            id: Date.now(),
            role: "assistant",
            content: `Engine execution failed: ${error.message}`,
            tasks: null,
          },
        ]);
      } finally {
        setIsExecuting(false);
        setIsPreviewing(false);
        setEnginePhase("");
      }
      return;
    }

    await runToolPreview(prompt);

    try {
      const response = await fetch(apiUrl("/api/orchestrate/"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prompt,
          messages: currentMessages.map(m => ({ role: m.role, content: m.content }))
        }),
      });

      const data = await response.json();

      if (!response.ok || data.error) throw new Error(data.error || `HTTP ${response.status}`);

      setTrace(data.trace || []);
      setActiveAgents(data.agents_used || []);

      setMessages(prev => [...prev, {
        id: Date.now(),
        role: "assistant",
        content: data.response || "Task completed.",
        tasks: data.tasks || null,
      }]);

    } catch (error) {
      setMessages(prev => [...prev, {
        id: Date.now(),
        role: "assistant",
        content: `An error occurred: ${error.message}`,
        tasks: null,
      }]);
    } finally {
      setIsExecuting(false);
    }
  };

  const hasTrace = trace.length > 0;

  return (
    <div className="flex h-screen bg-[#000000] text-white overflow-hidden selection:bg-white/20">
      <div className="absolute inset-0 bg-[radial-gradient(circle_at_top,rgba(255,255,255,0.02),transparent_50%)] pointer-events-none" />

      {/* ── MAIN CHAT AREA ───────────────────────────────────────────── */}
      <div className="flex-1 flex flex-col relative z-10 border-r border-white/[0.08] min-w-0">

        {/* Header */}
        <header className="h-16 flex items-center justify-between px-8 border-b border-white/[0.08] bg-[#000000]/80 backdrop-blur-md shrink-0">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-[#111] flex items-center justify-center border border-white/10 shadow-inner">
              <Bot className="w-4 h-4 text-white" />
            </div>
            <div>
              <h1 className="font-semibold text-[13px] tracking-tight text-gray-100">Automa Orchestrator</h1>
              <p className="text-[11px] text-gray-500 mt-0.5">Gemini 3.5 Flash · Multi-Agent Neuro-Symbolic Engine</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {activeAgents.length > 0 && activeAgents.map(a => <AgentChip key={a} nodeKey={a} />)}
            <div className="px-3 py-1.5 rounded-md bg-[#0a0a0a] border border-white/[0.08] flex items-center gap-2 text-[11px] font-medium text-gray-400">
              <Cpu className="w-3.5 h-3.5 text-gray-300" />
              <span>Network: Online</span>
            </div>
          </div>
        </header>

        {/* Chat Messages */}
        <div className="flex-1 overflow-y-auto p-8 space-y-6 scrollbar-hide">
          {messages.map((msg) => (
            <div key={msg.id} className={`flex gap-4 max-w-4xl mx-auto ${msg.role === "user" ? "flex-row-reverse" : ""}`}>
              <div className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 border ${msg.role === "assistant" ? "bg-[#111] border-white/10 text-white" : "bg-[#1a1a1a] border-white/[0.08] text-gray-300"}`}>
                {msg.role === "assistant" ? <Bot className="w-4 h-4" /> : <User className="w-4 h-4" />}
              </div>
              <div className={`flex flex-col gap-1.5 ${msg.role === "user" ? "items-end" : "items-start"} max-w-[80%]`}>
                <span className="text-[11px] text-gray-500 font-medium px-1 uppercase tracking-wider">
                  {msg.role === "assistant" ? "Automa" : "You"}
                </span>
                <div className={`px-4 py-3 rounded-xl text-[13px] leading-relaxed shadow-sm whitespace-pre-wrap ${
                  msg.role === "user"
                    ? "bg-white text-black font-medium rounded-tr-none"
                    : "bg-[#0a0a0a] border border-white/[0.12] text-gray-300 rounded-tl-none"
                }`}>
                  {msg.content}
                </div>
                {msg.role === "assistant" && msg.tasks && <PlanBadge tasks={msg.tasks} />}
              </div>
            </div>
          ))}

          {isExecuting && (
            <div className="flex gap-4 max-w-4xl mx-auto">
              <div className="w-8 h-8 rounded-full bg-[#111] border border-white/10 text-white flex items-center justify-center shrink-0">
                <Bot className="w-4 h-4" />
              </div>
              <div className="flex flex-col gap-1.5 items-start">
                <span className="text-[11px] text-gray-500 font-medium px-1 uppercase tracking-wider">Automa</span>
                <div className="px-4 py-3 rounded-xl bg-[#0a0a0a] border border-white/[0.12] rounded-tl-none flex items-center gap-3 shadow-sm">
                  <Loader2 className="w-3.5 h-3.5 text-amber-400 animate-spin" />
                  <span className="text-[12px] text-gray-400">
                    {ENGINE_ORCHESTRATION_ENABLED
                      ? enginePhase || "Preparing engine run..."
                      : "Orchestrating agents..."}
                  </span>
                </div>
              </div>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>

        {/* Input Area */}
        <div className="p-6 bg-gradient-to-t from-[#000000] via-[#000000]/90 to-transparent pt-6 shrink-0">
          <div className="max-w-4xl mx-auto mb-2 flex flex-wrap items-center gap-2 text-[11px]">
            <Wrench className="w-3.5 h-3.5 text-gray-500" />
            {ENGINE_ORCHESTRATION_ENABLED ? (
              <>
                <span className="rounded border border-emerald-500/20 bg-emerald-500/[0.06] px-2 py-0.5 font-medium text-emerald-300">
                  Engine path
                </span>
                <span className="text-gray-600">
                  The planner selects agents and tools for each run.
                </span>
              </>
            ) : (
              <>
                <span className="text-gray-500">Preview agent</span>
                <select
                  value={previewAgent}
                  onChange={(event) => setPreviewAgent(event.target.value)}
                  disabled={isExecuting}
                  className="bg-[#0a0a0a] border border-white/[0.1] rounded-md px-2 py-1 text-[11px] text-gray-300 focus:outline-none focus:ring-1 focus:ring-white/20 disabled:opacity-50"
                >
                  {PREVIEW_AGENT_IDS.map((agentId) => (
                    <option key={agentId} value={agentId}>
                      {AGENT_META[agentId]?.label || agentId}
                    </option>
                  ))}
                </select>
                <span className="text-gray-600">Preview only; routing still uses the orchestrator.</span>
              </>
            )}
          </div>

          {/* Quick tool prompt suggestions */}
          <div className="max-w-4xl mx-auto mb-3 flex items-center gap-2 overflow-x-auto no-scrollbar">
            <span className="text-[11px] text-gray-500 uppercase tracking-wider font-semibold shrink-0">Try Tools:</span>
            {[
              "Draft a LinkedIn post with Canva creative banner & notify Slack",
              "Log new enterprise lead in HubSpot and append to Google Sheets",
              "Create a Google Doc for project specs and alert team on WhatsApp",
              "Create GitHub repo 'automa-cluster' and save architecture in Notion"
            ].map((suggestion, i) => (
              <button
                key={i}
                type="button"
                onClick={() => setInput(suggestion)}
                className="text-[11px] bg-white/[0.04] hover:bg-white/[0.08] border border-white/[0.08] text-gray-400 hover:text-white px-2.5 py-1 rounded-md transition-colors shrink-0 truncate max-w-xs"
              >
                {suggestion}
              </button>
            ))}
          </div>

          <form onSubmit={handleSubmit} className="max-w-4xl mx-auto relative group">
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); handleSubmit(e); } }}
              placeholder="e.g. Create a Google Doc for our Q4 strategy, post an update to Slack, and log the deal in HubSpot..."
              className="w-full bg-[#0a0a0a] border border-white/[0.12] rounded-xl pl-4 pr-12 py-3.5 text-[13px] text-white placeholder-gray-600 focus:outline-none focus:ring-1 focus:ring-white/20 resize-none min-h-[50px] max-h-[200px] shadow-lg transition-all"
              rows={1}
            />
            <button
              type="submit"
              disabled={!input.trim() || isExecuting}
              className="absolute right-2 bottom-2 p-2 rounded-lg bg-white text-black disabled:opacity-30 disabled:bg-white/10 disabled:text-white transition-all shadow-[0_1px_2px_rgba(255,255,255,0.2)_inset]"
            >
              {isExecuting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
            </button>
          </form>
          <div className="text-center mt-3 text-[11px] text-gray-600">
            Routes tasks across Slack · Gmail · WhatsApp · Google Sheets · HubSpot · Google Drive · M365 · Canva · Notion · Google Docs · LinkedIn · GitHub
          </div>
        </div>
      </div>

      {/* ── RIGHT SIDEBAR — EXECUTION TRACE ──────────────────────────── */}
      <div className="w-[340px] bg-[#050505] flex flex-col relative z-10 shrink-0">
        <header className="h-16 flex items-center justify-between px-6 border-b border-white/[0.08] shrink-0">
          <div className="flex items-center gap-2">
            <Terminal className="w-4 h-4 text-gray-400" />
            <h2 className="font-semibold text-[13px] tracking-tight text-gray-100">Execution Trace</h2>
          </div>
          {hasTrace && (
            <span className="text-[10px] text-gray-500 bg-white/[0.04] px-2 py-1 rounded-md border border-white/[0.06]">
              {trace.length} steps
            </span>
          )}
        </header>

        <div className="border-b border-white/[0.08] p-4 shrink-0">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Wrench className="w-3.5 h-3.5 text-gray-400" />
              <h3 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-gray-400">
                Tool selection preview
              </h3>
            </div>
            {isPreviewing && <Loader2 className="w-3.5 h-3.5 text-amber-400 animate-spin" />}
          </div>

          {previewError ? (
            <div className="mt-3 rounded-lg border border-amber-500/20 bg-amber-500/[0.06] p-2.5 text-[11px] text-amber-200">
              <span className="flex items-center gap-1.5 font-medium">
                <AlertTriangle className="w-3.5 h-3.5" />
                Preview unavailable
              </span>
              <p className="mt-1 text-amber-300/80">{previewError}</p>
            </div>
          ) : toolPreview ? (
            <div className="mt-3 space-y-2.5">
              <div className="flex items-start justify-between gap-2 text-[11px]">
                <span className="text-gray-500">
                  {ENGINE_ORCHESTRATION_ENABLED ? "Selected agents" : "Agent"}
                </span>
                <span className="flex flex-wrap justify-end gap-1">
                  {toolPreview.selected_agents?.length > 0 ? (
                    toolPreview.selected_agents.map((agent) => (
                      <AgentChip key={agent.agent_id} nodeKey={agent.agent_id} />
                    ))
                  ) : (
                    <AgentChip nodeKey={toolPreview.agent_id} />
                  )}
                </span>
              </div>

              <div>
                <div className="flex items-center justify-between text-[11px]">
                  <span className="text-gray-500">Selected scope</span>
                  <span className="text-gray-400">
                    {toolPreview.selected_toolkit_slugs?.length || 0} toolkits ·{" "}
                    {toolPreview.selected_tool_ids?.length || 0} tools
                  </span>
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {(toolPreview.selected_toolkit_slugs || []).length > 0 ? (
                    toolPreview.selected_toolkit_slugs.map((slug) => (
                      <span
                        key={slug}
                        className="rounded-md border border-white/[0.08] bg-white/[0.04] px-1.5 py-0.5 text-[10px] text-gray-300"
                      >
                        {slug}
                      </span>
                    ))
                  ) : (
                    <span className="text-[11px] text-gray-600">No toolkits selected.</span>
                  )}
                </div>
              </div>

              {(toolPreview.unavailable_tool_ids || []).length > 0 && (
                <div className="rounded-md border border-rose-500/20 bg-rose-500/[0.06] p-2 text-[10px] text-rose-200">
                  <span className="font-medium">Unavailable requested tools</span>
                  <p className="mt-1 text-rose-300/80">
                    {toolPreview.unavailable_tool_ids.join(", ")}
                  </p>
                </div>
              )}

              {(toolPreview.missing_toolkits || []).length > 0 && (
                <div className="rounded-md border border-amber-500/20 bg-amber-500/[0.06] p-2 text-[10px] text-amber-200">
                  <span className="font-medium">Missing toolkit assignments</span>
                  <p className="mt-1 text-amber-300/80">
                    {toolPreview.missing_toolkits.join(", ")}
                  </p>
                </div>
              )}

              {previewConnectionError && (
                <div className="rounded-md border border-amber-500/20 bg-amber-500/[0.06] p-2 text-[10px] text-amber-200">
                  {previewConnectionError}
                </div>
              )}

              {(toolPreview.connections || []).some((item) => !item.connected) && (
                <div className="rounded-md border border-amber-500/20 bg-amber-500/[0.06] p-2 text-[10px] text-amber-200">
                  <span className="flex items-center gap-1.5 font-medium">
                    <PlugZap className="w-3 h-3" />
                    Missing app connections
                  </span>
                  <div className="mt-1 space-y-1">
                    {(toolPreview.connections || [])
                      .filter((item) => !item.connected)
                      .map((item) => (
                        <p key={item.toolkit_slug} className="text-amber-300/80">
                          <span className="font-mono">{item.toolkit_slug}</span>
                          {item.message ? ` — ${item.message}` : ""}
                        </p>
                      ))}
                  </div>
                </div>
              )}

              <p className="text-[10px] text-gray-600">
                {ENGINE_ORCHESTRATION_ENABLED
                  ? "Engine preview. This plan runs through the database-backed plan-run endpoint."
                  : "Preview only. Execution still uses the existing orchestrate endpoint."}
              </p>
            </div>
          ) : (
            <p className="mt-3 text-[11px] leading-relaxed text-gray-600">
              {ENGINE_ORCHESTRATION_ENABLED
                ? "Submit a task to create a validated engine plan with selected agents, tools, and connection warnings."
                : "Submit a task to preview the agent, toolkit scope, and connection warnings before the orchestrator runs."}
            </p>
          )}
        </div>

        <div className="flex-1 overflow-y-auto p-4">
          {!isExecuting && !hasTrace ? (
            <div className="h-full flex flex-col items-center justify-center text-center text-gray-500 space-y-4">
              <div className="w-12 h-12 rounded-xl bg-[#111] flex items-center justify-center border border-white/10 shadow-inner">
                <Layers className="w-5 h-5 text-gray-400" />
              </div>
              <div>
                <p className="text-[13px] font-medium text-gray-300">Pipeline is idle</p>
                <p className="text-[11px] mt-1.5 max-w-[200px] mx-auto text-gray-500">
                  Submit a task to see the supervisor routing decisions and agent execution steps.
                </p>
              </div>
            </div>
          ) : isExecuting && !hasTrace ? (
            <div className="h-full flex flex-col items-center justify-center text-center text-gray-500 space-y-3">
              <Loader2 className="w-6 h-6 text-amber-400 animate-spin" />
              <p className="text-[12px] text-gray-400">Supervisor is planning...</p>
            </div>
          ) : (
            <div className="relative">
              {/* Vertical timeline line */}
              <div className="absolute left-[18px] top-0 bottom-0 w-px bg-white/[0.06]" />
              <div className="space-y-0">
                {trace.map((entry, i) => (
                  <TraceEntry key={i} entry={entry} index={i} />
                ))}
              </div>
              <div ref={traceEndRef} />
            </div>
          )}
        </div>

        {/* Footer status */}
        <div className="p-4 border-t border-white/[0.08] shrink-0">
          <div className="flex items-center justify-between text-[11px] p-2.5 rounded-lg bg-[#111] border border-white/[0.08] shadow-inner">
            <div className="flex items-center gap-2 text-gray-400 font-medium">
              <Code className="w-3.5 h-3.5" />
              <span>
                {ENGINE_ORCHESTRATION_ENABLED
                  ? "Database engine active"
                  : "3 agents registered"}
              </span>
            </div>
            <div className="flex items-center gap-1.5">
              <div className={`w-1.5 h-1.5 rounded-full ${isExecuting ? "bg-amber-500 animate-pulse shadow-[0_0_5px_rgba(234,179,8,0.5)]" : "bg-emerald-500 shadow-[0_0_5px_rgba(16,185,129,0.5)]"}`} />
              <span className={isExecuting ? "text-amber-400" : "text-emerald-400"}>
                {isExecuting ? "Orchestrating" : "Ready"}
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
