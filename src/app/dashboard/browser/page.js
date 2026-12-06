"use client";

import { useEffect, useRef, useState } from "react";
import { engineRequest } from "@/lib/api";
import {
  Globe,
  Play,
  Square,
  Loader2,
  CheckCircle2,
  XCircle,
  ShieldAlert,
  MousePointerClick,
  Keyboard,
  Brain,
  Navigation,
  AlertTriangle,
  ExternalLink,
} from "lucide-react";

const EXAMPLES = [
  {
    task: "Find the top 3 stories on Hacker News right now with their points.",
    url: "news.ycombinator.com",
  },
  {
    task: "Search Wikipedia for the Eiffel Tower and tell me its height and when it was built.",
    url: "wikipedia.org",
  },
  {
    task: "Find the current price of Bitcoin in USD.",
    url: "",
  },
];

const ACTIVE = new Set(["queued", "running"]);

const KIND_STYLE = {
  navigate: { icon: Navigation, color: "text-sky-400" },
  thinking: { icon: Brain, color: "text-gray-500" },
  action: { icon: MousePointerClick, color: "text-white" },
  blocked: { icon: ShieldAlert, color: "text-amber-400" },
  error: { icon: AlertTriangle, color: "text-rose-400" },
  done: { icon: CheckCircle2, color: "text-emerald-400" },
  fail: { icon: XCircle, color: "text-rose-400" },
};

function StatusBadge({ status }) {
  const styles = {
    queued: "bg-white/[0.06] text-gray-300",
    running: "bg-sky-500/10 text-sky-300 border-sky-500/20",
    success: "bg-emerald-500/10 text-emerald-300 border-emerald-500/20",
    failed: "bg-rose-500/10 text-rose-300 border-rose-500/20",
    stopped: "bg-amber-500/10 text-amber-300 border-amber-500/20",
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border border-white/[0.08] px-2.5 py-0.5 text-[11px] font-medium ${styles[status] || styles.queued}`}
    >
      {ACTIVE.has(status) && <Loader2 className="w-3 h-3 animate-spin" />}
      {status}
    </span>
  );
}

export default function AgenticBrowsingPage() {
  const [task, setTask] = useState("");
  const [startUrl, setStartUrl] = useState("");
  const [run, setRun] = useState(null);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);
  const logEnd = useRef(null);

  const runId = run?.run_id;
  const isActive = run ? ACTIVE.has(run.status) : false;

  useEffect(() => {
    if (!runId || !isActive) return undefined;
    let cancelled = false;
    const timer = window.setInterval(async () => {
      try {
        const data = await engineRequest(`/browser-runs/${runId}/`);
        if (!cancelled) setRun(data);
      } catch (pollError) {
        if (!cancelled) setError(pollError.message || "Lost contact with the browser run.");
      }
    }, 1000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [runId, isActive]);

  useEffect(() => {
    logEnd.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [run?.log?.length]);

  async function start(event) {
    event?.preventDefault();
    if (!task.trim()) return;
    setStarting(true);
    setError("");
    try {
      const data = await engineRequest("/browser-runs/", {
        method: "POST",
        body: { task: task.trim(), start_url: startUrl.trim() || undefined },
      });
      setRun({ ...data, log: [], screenshot: null });
    } catch (startError) {
      setError(startError.message || "Could not start the browser.");
    } finally {
      setStarting(false);
    }
  }

  async function stop() {
    if (!runId) return;
    try {
      await engineRequest(`/browser-runs/${runId}/stop/`, { method: "POST" });
    } catch (stopError) {
      setError(stopError.message || "Could not stop the run.");
    }
  }

  // Show only the latest "thinking" line, and none once the run has ended.
  const log = (run?.log || []).filter(
    (entry) =>
      entry.kind !== "thinking" || (isActive && entry === run.log[run.log.length - 1]),
  );

  return (
    <div className="flex h-full flex-col bg-[#000000] text-white overflow-hidden">
      <header className="h-16 shrink-0 flex items-center gap-3 border-b border-white/[0.08] px-6">
        <Globe className="w-5 h-5 text-sky-400" />
        <div>
          <h1 className="text-[15px] font-semibold tracking-tight">Agentic Browsing</h1>
          <p className="text-[11px] text-gray-500">
            An AI agent drives a real browser to complete web tasks. It never signs in, pays or buys.
          </p>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto p-6">
        <div className="mx-auto grid max-w-[1400px] gap-6 xl:grid-cols-[380px_1fr]">
          {/* Left: task + log */}
          <div className="space-y-4">
            <form onSubmit={start} className="space-y-3 rounded-xl border border-white/[0.08] bg-[#0a0a0a] p-4">
              <label className="block text-[12px] font-medium text-gray-400">Task</label>
              <textarea
                value={task}
                onChange={(event) => setTask(event.target.value)}
                rows={4}
                placeholder="e.g. Find the opening hours of the British Museum"
                className="w-full resize-none rounded-lg border border-white/[0.08] bg-black px-3 py-2 text-[13px] text-white placeholder:text-gray-600 focus:border-white/25 focus:outline-none"
              />
              <label className="block text-[12px] font-medium text-gray-400">
                Start website <span className="text-gray-600">(optional)</span>
              </label>
              <input
                value={startUrl}
                onChange={(event) => setStartUrl(event.target.value)}
                placeholder="example.com — leave empty to start from a search engine"
                className="w-full rounded-lg border border-white/[0.08] bg-black px-3 py-2 text-[13px] text-white placeholder:text-gray-600 focus:border-white/25 focus:outline-none"
              />
              <div className="flex gap-2 pt-1">
                <button
                  type="submit"
                  disabled={!task.trim() || starting || isActive}
                  className="flex flex-1 items-center justify-center gap-2 rounded-lg bg-white px-3 py-2 text-[13px] font-semibold text-black transition-colors hover:bg-gray-200 disabled:bg-white/10 disabled:text-white/40"
                >
                  {starting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
                  Run
                </button>
                <button
                  type="button"
                  onClick={stop}
                  disabled={!isActive}
                  className="flex items-center justify-center gap-2 rounded-lg border border-white/[0.12] px-3 py-2 text-[13px] font-semibold text-white transition-colors hover:bg-white/[0.06] disabled:opacity-40"
                >
                  <Square className="w-3.5 h-3.5" />
                  Stop
                </button>
              </div>
            </form>

            {!run && (
              <div className="space-y-2">
                <p className="text-[11px] font-medium uppercase tracking-wide text-gray-500">Try one</p>
                {EXAMPLES.map((example) => (
                  <button
                    key={example.task}
                    type="button"
                    onClick={() => {
                      setTask(example.task);
                      setStartUrl(example.url);
                    }}
                    className="block w-full rounded-lg border border-white/[0.06] bg-white/[0.02] p-3 text-left text-[12px] text-gray-300 transition-colors hover:border-white/15 hover:bg-white/[0.04]"
                  >
                    {example.task}
                  </button>
                ))}
              </div>
            )}

            {error && (
              <div className="flex items-start gap-2 rounded-xl border border-rose-500/20 bg-rose-500/[0.06] p-3 text-[12px] text-rose-200">
                <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            {run && (
              <div className="rounded-xl border border-white/[0.08] bg-[#0a0a0a]">
                <div className="flex items-center justify-between border-b border-white/[0.08] px-4 py-3">
                  <span className="text-[12px] font-medium text-gray-300">Steps</span>
                  <StatusBadge status={run.status} />
                </div>
                <ol className="max-h-[420px] space-y-2 overflow-y-auto p-4">
                  {log.length === 0 && (
                    <li className="text-[12px] text-gray-500">Launching browser…</li>
                  )}
                  {log.map((entry, index) => {
                    const style = KIND_STYLE[entry.kind] || KIND_STYLE.action;
                    const Icon = entry.kind === "action" && entry.message?.startsWith("type") ? Keyboard : style.icon;
                    return (
                      <li key={`${entry.at}-${index}`} className="flex gap-2.5 text-[12px] leading-relaxed">
                        <Icon className={`w-3.5 h-3.5 mt-0.5 shrink-0 ${style.color} ${entry.kind === "thinking" && isActive ? "animate-pulse" : ""}`} />
                        <div className="min-w-0">
                          <p className={style.color}>{entry.message}</p>
                          {entry.reasoning && <p className="text-gray-500">{entry.reasoning}</p>}
                        </div>
                      </li>
                    );
                  })}
                  <li ref={logEnd} />
                </ol>
              </div>
            )}
          </div>

          {/* Right: live browser + answer */}
          <div className="space-y-4">
            <div className="overflow-hidden rounded-xl border border-white/[0.08] bg-[#0a0a0a]">
              <div className="flex items-center gap-2 border-b border-white/[0.08] px-4 py-2.5">
                <div className="flex gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-white/10" />
                  <span className="h-2.5 w-2.5 rounded-full bg-white/10" />
                  <span className="h-2.5 w-2.5 rounded-full bg-white/10" />
                </div>
                <div className="ml-2 flex-1 truncate rounded-md bg-black px-3 py-1 font-mono text-[11px] text-gray-400">
                  {run?.current_url || "about:blank"}
                </div>
                {isActive && (
                  <span className="flex items-center gap-1.5 text-[11px] text-sky-300">
                    <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-sky-400" />
                    Live
                  </span>
                )}
              </div>
              <div className="relative aspect-[16/10] bg-black">
                {run?.screenshot ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={`data:image/jpeg;base64,${run.screenshot}`}
                    alt="Live view of the agent's browser"
                    className="h-full w-full object-contain"
                  />
                ) : (
                  <div className="flex h-full flex-col items-center justify-center gap-2 text-gray-600">
                    {isActive ? <Loader2 className="w-6 h-6 animate-spin" /> : <Globe className="w-8 h-8" />}
                    <p className="text-[12px]">
                      {isActive ? "Starting the browser…" : "The live browser view appears here when a task runs."}
                    </p>
                  </div>
                )}
              </div>
            </div>

            {run && !isActive && (run.final_answer || run.error) && (
              <div
                className={`rounded-xl border p-4 ${run.status === "success" ? "border-emerald-500/20 bg-emerald-500/[0.04]" : "border-amber-500/20 bg-amber-500/[0.04]"}`}
              >
                <div className="mb-2 flex items-center gap-2 text-[12px] font-semibold">
                  {run.status === "success" ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                  ) : (
                    <XCircle className="w-4 h-4 text-amber-400" />
                  )}
                  {run.status === "success" ? "Result" : run.status === "stopped" ? "Stopped" : "Could not finish"}
                  <span className="ml-auto font-normal text-gray-500">{run.steps} steps</span>
                </div>
                <p className="whitespace-pre-wrap text-[13px] leading-relaxed text-gray-200">
                  {run.final_answer || run.error}
                </p>
                {run.current_url && (
                  <a
                    href={run.current_url}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-3 inline-flex items-center gap-1 text-[11px] text-gray-400 hover:text-white"
                  >
                    <ExternalLink className="w-3 h-3" />
                    {run.current_url}
                  </a>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
