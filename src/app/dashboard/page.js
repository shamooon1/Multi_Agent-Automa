"use client";

import { useState, useRef, useEffect } from "react";
import {
  Send, Bot, User, Users, CheckCircle2, CircleDashed, Loader2,
  Code, Terminal, Cpu, Layers, GitBranch, Mail, TrendingUp,
  ShieldCheck, AlertTriangle, XCircle, RotateCcw
} from "lucide-react";

// --- Agent display config ---
const AGENT_META = {
  it_agent:    { label: "IT & Engineering",   icon: GitBranch, color: "text-sky-400",    bg: "bg-sky-500/10",    border: "border-sky-500/25" },
  crm_agent:   { label: "CRM & Relations",    icon: Users,     color: "text-amber-400",  bg: "bg-amber-500/10",  border: "border-amber-500/25" },
  hr_agent:    { label: "HR & Admin",          icon: User,      color: "text-violet-400", bg: "bg-violet-500/10", border: "border-violet-500/25" },
  sales_agent: { label: "Sales & Marketing",   icon: TrendingUp,color: "text-emerald-400",bg: "bg-emerald-500/10",border: "border-emerald-500/25" },
  supervisor:  { label: "Supervisor",          icon: ShieldCheck,color:"text-indigo-400", bg: "bg-indigo-500/10", border: "border-indigo-500/25" },
  clarification:{ label: "Clarification",     icon: AlertTriangle,color:"text-rose-400", bg: "bg-rose-500/10",   border: "border-rose-500/25" },
};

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
  const { node, action, verdict, reasoning, task, tools_called = [] } = entry;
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
  const messagesEndRef = useRef(null);
  const traceEndRef = useRef(null);

  useEffect(() => { messagesEndRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages]);
  useEffect(() => { traceEndRef.current?.scrollIntoView({ behavior: "smooth" }); }, [trace]);

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!input.trim() || isExecuting) return;
    const userPrompt = input;
    setMessages(prev => [...prev, { id: Date.now(), role: "user", content: userPrompt, tasks: null }]);
    setInput("");
    startExecution(userPrompt);
  };

  const startExecution = async (prompt) => {
    setIsExecuting(true);
    setTrace([]);
    setActiveAgents([]);

    try {
      const response = await fetch("http://127.0.0.1:8000/api/orchestrate/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt }),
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
              <p className="text-[11px] text-gray-500 mt-0.5">Gemini 2.0 Flash · Multi-Agent Neuro-Symbolic Engine</p>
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
                  <span className="text-[12px] text-gray-400">Orchestrating agents...</span>
                </div>
              </div>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>

        {/* Input Area */}
        <div className="p-6 bg-gradient-to-t from-[#000000] via-[#000000]/90 to-transparent pt-10 shrink-0">
          <form onSubmit={handleSubmit} className="max-w-4xl mx-auto relative group">
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); handleSubmit(e); } }}
              placeholder="e.g. Create a GitHub repo called automa-v2 and send an email to team@company.com notifying them..."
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
            Routes tasks to IT · HR · Sales agents automatically. Press Enter to orchestrate.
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
              <span>3 agents registered</span>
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
