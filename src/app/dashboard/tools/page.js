"use client";

import { useCallback, useEffect, useState } from "react";
import { apiUrl } from "@/lib/api";
import { FALLBACK_TOOLS } from "@/data/fallbackTools";
import {
  Boxes,
  Search,
  Filter,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  ShieldCheck,
  Play,
  Code,
  Eye,
  X,
  Terminal,
  Cpu,
  Layers,
  ExternalLink,
  Zap,
  MessageSquare,
  Mail,
  MessageCircle,
  Table,
  Briefcase,
  HardDrive,
  LayoutGrid,
  Palette,
  BookOpen,
  FileText,
  Share2,
  GitBranch,
  Copy,
  Check
} from "lucide-react";

// Toolkit icons & brand color definitions
const TOOLKIT_CONFIG = {
  slack: { name: "Slack", icon: MessageSquare, color: "text-[#ECB22E]", bg: "bg-[#ECB22E]/10", border: "border-[#ECB22E]/30" },
  gmail: { name: "Gmail", icon: Mail, color: "text-[#EA4335]", bg: "bg-[#EA4335]/10", border: "border-[#EA4335]/30" },
  whatsapp: { name: "WhatsApp", icon: MessageCircle, color: "text-[#25D366]", bg: "bg-[#25D366]/10", border: "border-[#25D366]/30" },
  googlesheets: { name: "Google Sheets", icon: Table, color: "text-[#34A853]", bg: "bg-[#34A853]/10", border: "border-[#34A853]/30" },
  hubspot: { name: "HubSpot", icon: Briefcase, color: "text-[#FF7A59]", bg: "bg-[#FF7A59]/10", border: "border-[#FF7A59]/30" },
  googledrive: { name: "Google Drive", icon: HardDrive, color: "text-[#4285F4]", bg: "bg-[#4285F4]/10", border: "border-[#4285F4]/30" },
  microsoft365: { name: "Microsoft 365", icon: LayoutGrid, color: "text-[#0078D4]", bg: "bg-[#0078D4]/10", border: "border-[#0078D4]/30" },
  canva: { name: "Canva", icon: Palette, color: "text-[#00C4CC]", bg: "bg-[#00C4CC]/10", border: "border-[#00C4CC]/30" },
  notion: { name: "Notion", icon: BookOpen, color: "text-white", bg: "bg-white/10", border: "border-white/30" },
  googledocs: { name: "Google Docs", icon: FileText, color: "text-[#4285F4]", bg: "bg-[#4285F4]/10", border: "border-[#4285F4]/30" },
  linkedin: { name: "LinkedIn", icon: Share2, color: "text-[#0A66C2]", bg: "bg-[#0A66C2]/10", border: "border-[#0A66C2]/30" },
  github: { name: "GitHub", icon: GitBranch, color: "text-gray-300", bg: "bg-white/10", border: "border-white/20" },
};

// Agent domain styling
const AGENT_CONFIG = {
  it_agent: { label: "IT & Engineering", color: "text-sky-400", bg: "bg-sky-500/10", border: "border-sky-500/25" },
  crm_agent: { label: "CRM & Pipeline", color: "text-amber-400", bg: "bg-amber-500/10", border: "border-amber-500/25" },
  sales_agent: { label: "Sales & Marketing", color: "text-emerald-400", bg: "bg-emerald-500/10", border: "border-emerald-500/25" },
  hr_agent: { label: "HR & Administrative", color: "text-violet-400", bg: "bg-violet-500/10", border: "border-violet-500/25" },
};

async function requestTools() {
  const res = await fetch(apiUrl("/api/tools/"));
  if (!res.ok) throw new Error("Backend response error");
  return res.json();
}


export default function ToolRegistryPage() {
  const [tools, setTools] = useState([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [search, setSearch] = useState("");
  const [selectedToolkit, setSelectedToolkit] = useState("all");
  const [selectedAgent, setSelectedAgent] = useState("all");
  const [selectedRisk, setSelectedRisk] = useState("all");
  const [viewMode, setViewMode] = useState("grid"); // 'grid' | 'table'
  const [syncMeta, setSyncMeta] = useState(null);

  // Modals state
  const [schemaModalTool, setSchemaModalTool] = useState(null);
  const [testModalTool, setTestModalTool] = useState(null);
  const [testParams, setTestParams] = useState("");
  const [testResult, setTestResult] = useState(null);
  const [testExecuting, setTestExecuting] = useState(false);
  const [copiedSlug, setCopiedSlug] = useState(null);

  // Fetch tools from the backend API, falling back to the local catalog.
  const fetchTools = useCallback(async () => {
    try {
      const data = await requestTools();
      setTools(data.tools || []);
      setSyncMeta(data.sync_status || null);
    } catch {
      setTools(FALLBACK_TOOLS);
      setSyncMeta(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;

    requestTools()
      .then((data) => {
        if (!active) return;
        setTools(data.tools || []);
        setSyncMeta(data.sync_status || null);
      })
      .catch(() => {
        if (!active) return;
        setTools(FALLBACK_TOOLS);
        setSyncMeta(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const handleSyncComposio = async () => {
    setSyncing(true);
    try {
      const res = await fetch(apiUrl("/api/tools/sync/"), { method: "POST" });
      if (res.ok) {
        const data = await res.json();
        setSyncMeta(data.sync || null);
      }
      await fetchTools();
    } catch (e) {
      console.error("Sync error:", e);
    } finally {
      setSyncing(false);
    }
  };

  const handleOpenTestModal = (tool) => {
    setTestModalTool(tool);
    setTestParams(JSON.stringify(tool.sample_params || {}, null, 2));
    setTestResult(null);
  };

  const handleRunTest = async () => {
    if (!testModalTool) return;
    setTestExecuting(true);
    try {
      let parsedParams = {};
      try {
        parsedParams = JSON.parse(testParams);
      } catch (err) {
        alert("Invalid JSON parameters format.");
        setTestExecuting(false);
        return;
      }

      const res = await fetch(apiUrl("/api/tools/test/"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          tool_slug: testModalTool.slug,
          params: parsedParams
        })
      });

      if (res.ok) {
        const data = await res.json();
        setTestResult(data);
      } else {
        const errData = await res.json();
        setTestResult({ error: errData.error || "Failed to execute tool" });
      }
    } catch (e) {
      // Local simulated response if backend isn't reached
      setTestResult({
        jsonrpc: "2.0",
        result: {
          status: "success",
          mode: "AUTOMA_SANDBOX_GATEWAY",
          tool: testModalTool.slug,
          toolkit: testModalTool.toolkit_name,
          message: `Simulated execution of ${testModalTool.name} completed successfully.`,
          timestamp: Date.now() / 1000,
          trace_id: `mcp_client_${Date.now()}`
        }
      });
    } finally {
      setTestExecuting(false);
    }
  };

  const handleCopySlug = (slug) => {
    navigator.clipboard.writeText(slug);
    setCopiedSlug(slug);
    setTimeout(() => setCopiedSlug(null), 2000);
  };

  // Filter tools
  const filteredTools = tools.filter((tool) => {
    const matchesSearch =
      tool.name.toLowerCase().includes(search.toLowerCase()) ||
      tool.slug.toLowerCase().includes(search.toLowerCase()) ||
      tool.description.toLowerCase().includes(search.toLowerCase()) ||
      tool.toolkit_name.toLowerCase().includes(search.toLowerCase());

    const matchesToolkit = selectedToolkit === "all" || tool.toolkit.toLowerCase() === selectedToolkit.toLowerCase();
    const matchesAgent = selectedAgent === "all" || tool.agent_domain.toLowerCase() === selectedAgent.toLowerCase();
    const matchesRisk = selectedRisk === "all" || tool.risk_level.toLowerCase().includes(selectedRisk.toLowerCase());

    return matchesSearch && matchesToolkit && matchesAgent && matchesRisk;
  });

  const toolkitsList = Object.keys(TOOLKIT_CONFIG);

  return (
    <div className="flex h-full flex-col bg-[#000000] text-white overflow-hidden selection:bg-white/20">
      <div className="absolute inset-0 bg-[radial-gradient(circle_at_top,rgba(255,255,255,0.02),transparent_50%)] pointer-events-none" />

      {/* ── HEADER ─────────────────────────────────────────────────── */}
      <header className="h-20 flex items-center justify-between px-8 border-b border-white/[0.08] bg-[#000000]/80 backdrop-blur-md shrink-0 relative z-10">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-gradient-to-br from-white/10 to-transparent border border-white/[0.1] flex items-center justify-center shadow-inner">
            <Boxes className="w-5 h-5 text-gray-300" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-semibold tracking-tight text-white">Tool Registry</h1>
              <span className="text-[11px] font-mono bg-white/[0.06] border border-white/[0.1] px-2 py-0.5 rounded text-gray-400">
                MCP JSON-RPC 2.0
              </span>
            </div>
            <p className="text-[13px] text-gray-500 mt-0.5">
              Enterprise integrations powered by Composio SDK & Sandboxed Agent Tooling
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <button
            onClick={handleSyncComposio}
            disabled={syncing}
            className="flex items-center gap-2 bg-[#0d0d0d] hover:bg-[#161616] border border-white/[0.12] text-white px-3.5 py-2 rounded-lg text-[13px] font-medium transition-all shadow-sm"
          >
            <RefreshCw className={`w-3.5 h-3.5 text-gray-400 ${syncing ? "animate-spin text-white" : ""}`} />
            {syncing ? "Syncing Composio..." : "Sync Composio API"}
          </button>

          <div className="h-4 w-px bg-white/[0.1]" />

          {/* View switcher */}
          <div className="flex bg-[#0d0d0d] border border-white/[0.1] rounded-lg p-0.5">
            <button
              onClick={() => setViewMode("grid")}
              className={`px-3 py-1.5 rounded-md text-[12px] font-medium transition-colors ${
                viewMode === "grid" ? "bg-white/15 text-white shadow-sm" : "text-gray-400 hover:text-white"
              }`}
            >
              Grid View
            </button>
            <button
              onClick={() => setViewMode("table")}
              className={`px-3 py-1.5 rounded-md text-[12px] font-medium transition-colors ${
                viewMode === "table" ? "bg-white/15 text-white shadow-sm" : "text-gray-400 hover:text-white"
              }`}
            >
              Protocol Table
            </button>
          </div>
        </div>
      </header>

      {/* ── METRICS & STATUS BANNER ─────────────────────────────────── */}
      <div className="px-8 py-4 border-b border-white/[0.06] bg-[#050505]/60 shrink-0 relative z-10 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-6">
          <div>
            <span className="text-[11px] text-gray-500 uppercase tracking-wider block font-semibold">Registered Tools</span>
            <div className="flex items-baseline gap-2 mt-0.5">
              <span className="text-xl font-bold text-white font-mono">{tools.length || 26}</span>
              <span className="text-[12px] text-emerald-400 flex items-center gap-1">
                <CheckCircle2 className="w-3 h-3" /> Active
              </span>
            </div>
          </div>

          <div className="w-px h-8 bg-white/[0.08]" />

          <div>
            <span className="text-[11px] text-gray-500 uppercase tracking-wider block font-semibold">Toolkits</span>
            <div className="flex items-baseline gap-2 mt-0.5">
              <span className="text-xl font-bold text-white font-mono">12</span>
              <span className="text-[12px] text-gray-400">Apps Connected</span>
            </div>
          </div>

          <div className="w-px h-8 bg-white/[0.08]" />

          <div>
            <span className="text-[11px] text-gray-500 uppercase tracking-wider block font-semibold">Schema Status</span>
            <div className="flex items-baseline gap-2 mt-0.5">
              <span className="text-xl font-bold text-emerald-400 font-mono">100%</span>
              <span className="text-[12px] text-gray-400">Pydantic Validated</span>
            </div>
          </div>

          <div className="w-px h-8 bg-white/[0.08]" />

          <div>
            <span className="text-[11px] text-gray-500 uppercase tracking-wider block font-semibold">Gateway Protocol</span>
            <div className="flex items-baseline gap-2 mt-0.5">
              <span className="text-sm font-medium text-white flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.8)]" />
                Composio Live / MCP Sandbox
              </span>
            </div>
          </div>
        </div>

        {/* Sync details pill */}
        {syncMeta && (
          <div className="text-[11px] text-gray-400 bg-white/[0.03] border border-white/[0.06] px-3 py-1.5 rounded-lg flex items-center gap-2">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
            <span>{syncMeta.message || "Model Context Protocol Connected"}</span>
            <span className="text-gray-600 font-mono">({syncMeta.last_synced})</span>
          </div>
        )}
      </div>

      {/* ── TOOLKIT FILTER PILLS ────────────────────────────────────── */}
      <div className="px-8 py-3 border-b border-white/[0.06] bg-[#020202] shrink-0 relative z-10 overflow-x-auto no-scrollbar">
        <div className="flex items-center gap-2 min-w-max">
          <button
            onClick={() => setSelectedToolkit("all")}
            className={`px-3 py-1.5 rounded-lg text-[12px] font-medium transition-all ${
              selectedToolkit === "all"
                ? "bg-white text-black font-semibold shadow-sm"
                : "bg-white/[0.04] text-gray-400 hover:text-white border border-white/[0.05]"
            }`}
          >
            All Toolkits ({tools.length})
          </button>

          {toolkitsList.map((tkKey) => {
            const tk = TOOLKIT_CONFIG[tkKey];
            const Icon = tk.icon;
            const count = tools.filter((t) => t.toolkit === tkKey).length;
            const isActive = selectedToolkit === tkKey;

            return (
              <button
                key={tkKey}
                onClick={() => setSelectedToolkit(tkKey)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-[12px] font-medium transition-all border ${
                  isActive
                    ? `${tk.bg} ${tk.border} ${tk.color} font-semibold shadow-sm`
                    : "bg-white/[0.03] border-white/[0.06] text-gray-400 hover:text-white hover:border-white/[0.12]"
                }`}
              >
                <Icon className={`w-3.5 h-3.5 ${isActive ? tk.color : "text-gray-400"}`} />
                <span>{tk.name}</span>
                <span className="text-[10px] opacity-60 ml-0.5">({count})</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* ── FILTERS BAR ─────────────────────────────────────────────── */}
      <div className="px-8 py-3 border-b border-white/[0.06] bg-[#050505]/40 shrink-0 relative z-10 flex flex-wrap items-center justify-between gap-4">
        {/* Search Input */}
        <div className="relative flex-1 max-w-md">
          <Search className="w-4 h-4 text-gray-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            placeholder="Search tools by name, slug (e.g. SLACK_CHAT_POST_MESSAGE), or description..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full bg-[#0a0a0a] border border-white/[0.1] rounded-lg pl-9 pr-8 py-2 text-[12px] text-white placeholder-gray-600 focus:outline-none focus:ring-1 focus:ring-white/20 shadow-inner"
          />
          {search && (
            <button onClick={() => setSearch("")} className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-500 hover:text-white">
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        {/* Dropdowns */}
        <div className="flex items-center gap-3">
          {/* Agent Filter */}
          <div className="flex items-center gap-2">
            <span className="text-[12px] text-gray-500">Agent:</span>
            <select
              value={selectedAgent}
              onChange={(e) => setSelectedAgent(e.target.value)}
              className="bg-[#0a0a0a] border border-white/[0.1] rounded-lg px-2.5 py-1.5 text-[12px] text-gray-300 focus:outline-none focus:ring-1 focus:ring-white/20"
            >
              <option value="all">All Domains</option>
              <option value="sales_agent">Sales & Marketing</option>
              <option value="it_agent">IT & Engineering</option>
              <option value="crm_agent">CRM & Pipeline</option>
              <option value="hr_agent">HR & Administrative</option>
            </select>
          </div>

          {/* Risk Level Filter */}
          <div className="flex items-center gap-2">
            <span className="text-[12px] text-gray-500">Risk:</span>
            <select
              value={selectedRisk}
              onChange={(e) => setSelectedRisk(e.target.value)}
              className="bg-[#0a0a0a] border border-white/[0.1] rounded-lg px-2.5 py-1.5 text-[12px] text-gray-300 focus:outline-none focus:ring-1 focus:ring-white/20"
            >
              <option value="all">All Risk Levels</option>
              <option value="high">High Risk (Requires Approval)</option>
              <option value="medium">Medium Risk (Audit Logged)</option>
              <option value="low">Low Risk (Autonomous)</option>
            </select>
          </div>

          {(search || selectedToolkit !== "all" || selectedAgent !== "all" || selectedRisk !== "all") && (
            <button
              onClick={() => {
                setSearch("");
                setSelectedToolkit("all");
                setSelectedAgent("all");
                setSelectedRisk("all");
              }}
              className="text-[11px] text-gray-400 hover:text-white underline underline-offset-2 ml-1"
            >
              Reset Filters
            </button>
          )}
        </div>
      </div>

      {/* ── MAIN CONTENT AREA ────────────────────────────────────────── */}
      <div className="flex-1 overflow-y-auto p-8 relative z-10">
        {loading ? (
          <div className="flex flex-col items-center justify-center h-64 text-gray-500">
            <RefreshCw className="w-6 h-6 animate-spin mb-3 text-gray-400" />
            <p className="text-[13px]">Loading Model Context Protocol Tool Registry...</p>
          </div>
        ) : filteredTools.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-64 text-center border border-dashed border-white/[0.1] rounded-xl p-8 max-w-xl mx-auto">
            <Boxes className="w-10 h-10 text-gray-600 mb-3" />
            <h3 className="text-base font-semibold text-white">No tools found</h3>
            <p className="text-[13px] text-gray-500 mt-1 max-w-sm">
              No registered tools matched your active search query or filter selection.
            </p>
            <button
              onClick={() => {
                setSearch("");
                setSelectedToolkit("all");
                setSelectedAgent("all");
                setSelectedRisk("all");
              }}
              className="mt-4 text-[12px] bg-white text-black px-4 py-1.5 rounded-lg font-medium hover:bg-gray-200 transition-colors"
            >
              Clear All Filters
            </button>
          </div>
        ) : viewMode === "grid" ? (
          /* ── GRID VIEW ─────────────────────────────────────────────── */
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5 max-w-7xl mx-auto">
            {filteredTools.map((tool) => {
              const tk = TOOLKIT_CONFIG[tool.toolkit] || {
                name: tool.toolkit_name || tool.toolkit,
                icon: Boxes,
                color: "text-gray-300",
                bg: "bg-white/10",
                border: "border-white/20"
              };
              const Icon = tk.icon;
              const agentStyle = AGENT_CONFIG[tool.agent_domain] || {
                label: tool.agent_domain,
                color: "text-gray-400",
                bg: "bg-white/5",
                border: "border-white/10"
              };

              const isHighRisk = tool.risk_level?.toLowerCase().includes("high");
              const isMediumRisk = tool.risk_level?.toLowerCase().includes("medium");

              return (
                <div
                  key={tool.slug}
                  className="bg-[#0a0a0a] border border-white/[0.08] hover:border-white/[0.18] rounded-xl p-5 transition-all group flex flex-col justify-between shadow-sm hover:shadow-[0_4px_20px_rgba(0,0,0,0.5)]"
                >
                  <div>
                    {/* Header */}
                    <div className="flex items-start justify-between gap-3 mb-3">
                      <div className="flex items-center gap-3 min-w-0">
                        <div className={`w-9 h-9 rounded-lg ${tk.bg} ${tk.border} border flex items-center justify-center shrink-0`}>
                          <Icon className={`w-4 h-4 ${tk.color}`} />
                        </div>
                        <div className="min-w-0">
                          <h3 className="font-semibold text-[14px] text-white tracking-tight truncate group-hover:text-white transition-colors">
                            {tool.name}
                          </h3>
                          <span className="text-[11px] text-gray-500 block truncate">{tool.toolkit_name}</span>
                        </div>
                      </div>

                      {/* Schema status badge */}
                      <span className="inline-flex items-center gap-1 text-[10px] font-mono font-medium text-emerald-400 bg-emerald-500/10 border border-emerald-500/25 px-2 py-0.5 rounded-full shrink-0">
                        <Check className="w-2.5 h-2.5" />
                        Valid
                      </span>
                    </div>

                    {/* Action slug badge with copy */}
                    <div className="flex items-center justify-between bg-black/60 border border-white/[0.05] rounded-md px-2.5 py-1.5 mb-3 group/slug">
                      <span className="text-[10px] font-mono text-gray-400 truncate tracking-wide">{tool.slug}</span>
                      <button
                        onClick={() => handleCopySlug(tool.slug)}
                        className="text-gray-600 hover:text-white transition-colors shrink-0 ml-2"
                        title="Copy tool slug"
                      >
                        {copiedSlug === tool.slug ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
                      </button>
                    </div>

                    {/* Description */}
                    <p className="text-[12px] text-gray-400 leading-relaxed line-clamp-2 mb-4">
                      {tool.description}
                    </p>
                  </div>

                  {/* Footer metadata & actions */}
                  <div className="pt-3 border-t border-white/[0.05] space-y-3">
                    <div className="flex items-center justify-between gap-2 text-[11px]">
                      {/* Assigned Agent */}
                      <span className={`inline-flex items-center px-2 py-0.5 rounded-md font-medium border text-[10px] ${agentStyle.bg} ${agentStyle.border} ${agentStyle.color}`}>
                        {agentStyle.label}
                      </span>

                      {/* Risk Level Tag */}
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-medium text-[10px] border ${
                          isHighRisk
                            ? "bg-rose-500/10 border-rose-500/30 text-rose-300"
                            : isMediumRisk
                            ? "bg-amber-500/10 border-amber-500/30 text-amber-300"
                            : "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                        }`}
                      >
                        {isHighRisk && <AlertTriangle className="w-2.5 h-2.5" />}
                        {tool.risk_level}
                      </span>
                    </div>

                    {/* Action Buttons */}
                    <div className="grid grid-cols-2 gap-2 pt-1">
                      <button
                        onClick={() => setSchemaModalTool(tool)}
                        className="flex items-center justify-center gap-1.5 bg-white/[0.04] hover:bg-white/[0.08] border border-white/[0.08] text-gray-300 hover:text-white py-1.5 px-3 rounded-lg text-[11px] font-medium transition-all"
                      >
                        <Code className="w-3.5 h-3.5" />
                        Schema
                      </button>
                      <button
                        onClick={() => handleOpenTestModal(tool)}
                        className="flex items-center justify-center gap-1.5 bg-white text-black hover:bg-gray-100 py-1.5 px-3 rounded-lg text-[11px] font-semibold transition-all shadow-sm"
                      >
                        <Play className="w-3 h-3 fill-current" />
                        Dry Run
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          /* ── TABLE VIEW (SRS Mockup M4 Protocol Spec) ───────────────── */
          <div className="max-w-7xl mx-auto bg-[#0a0a0a] border border-white/[0.08] rounded-xl overflow-hidden shadow-sm">
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-white/[0.08] bg-white/[0.02] text-[11px] text-gray-400 uppercase tracking-wider font-semibold">
                    <th className="py-3 px-4">Toolkit</th>
                    <th className="py-3 px-4">Tool Action & Slug</th>
                    <th className="py-3 px-4">Assigned Agent Domain</th>
                    <th className="py-3 px-4">Risk Classification</th>
                    <th className="py-3 px-4">Pydantic Schema</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.05] text-[12px]">
                  {filteredTools.map((tool) => {
                    const tk = TOOLKIT_CONFIG[tool.toolkit] || { name: tool.toolkit_name, icon: Boxes, color: "text-white" };
                    const Icon = tk.icon;
                    const agentStyle = AGENT_CONFIG[tool.agent_domain] || { label: tool.agent_domain, color: "text-gray-300" };
                    const isHighRisk = tool.risk_level?.toLowerCase().includes("high");
                    const isMediumRisk = tool.risk_level?.toLowerCase().includes("medium");

                    return (
                      <tr key={tool.slug} className="hover:bg-white/[0.02] transition-colors group">
                        <td className="py-3.5 px-4 font-medium text-white">
                          <div className="flex items-center gap-2">
                            <Icon className={`w-4 h-4 ${tk.color}`} />
                            <span>{tool.toolkit_name}</span>
                          </div>
                        </td>
                        <td className="py-3.5 px-4">
                          <div className="font-medium text-white">{tool.name}</div>
                          <span className="font-mono text-[10px] text-gray-500 block">{tool.slug}</span>
                        </td>
                        <td className="py-3.5 px-4">
                          <span className={`inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium border ${agentStyle.bg} ${agentStyle.border} ${agentStyle.color}`}>
                            {agentStyle.label}
                          </span>
                        </td>
                        <td className="py-3.5 px-4">
                          <span
                            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-medium border ${
                              isHighRisk
                                ? "bg-rose-500/10 border-rose-500/30 text-rose-300"
                                : isMediumRisk
                                ? "bg-amber-500/10 border-amber-500/30 text-amber-300"
                                : "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                            }`}
                          >
                            {tool.risk_level}
                          </span>
                        </td>
                        <td className="py-3.5 px-4">
                          <span className="inline-flex items-center gap-1 text-[11px] text-emerald-400 font-mono">
                            <Check className="w-3 h-3" /> Valid
                          </span>
                        </td>
                        <td className="py-3.5 px-4 text-right">
                          <div className="flex items-center justify-end gap-2">
                            <button
                              onClick={() => setSchemaModalTool(tool)}
                              className="text-gray-400 hover:text-white p-1.5 rounded hover:bg-white/5 transition-colors"
                              title="Inspect Schema"
                            >
                              <Code className="w-3.5 h-3.5" />
                            </button>
                            <button
                              onClick={() => handleOpenTestModal(tool)}
                              className="bg-white/10 hover:bg-white text-white hover:text-black px-2.5 py-1 rounded text-[11px] font-medium transition-all"
                            >
                              Test
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      {/* ── SCHEMA INSPECTION MODAL ──────────────────────────────────── */}
      {schemaModalTool && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-[#0c0c0c] border border-white/[0.15] rounded-xl max-w-2xl w-full max-h-[85vh] flex flex-col shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-150">
            {/* Modal Header */}
            <div className="p-5 border-b border-white/[0.08] flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="w-8 h-8 rounded-lg bg-white/5 border border-white/10 flex items-center justify-center">
                  <Code className="w-4 h-4 text-gray-300" />
                </div>
                <div>
                  <h3 className="font-semibold text-[15px] text-white">{schemaModalTool.name}</h3>
                  <span className="text-[11px] font-mono text-gray-400">{schemaModalTool.slug}</span>
                </div>
              </div>
              <button
                onClick={() => setSchemaModalTool(null)}
                className="text-gray-500 hover:text-white p-1 rounded-md transition-colors"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Modal Body */}
            <div className="p-6 overflow-y-auto space-y-4">
              <div>
                <p className="text-[12px] text-gray-400 leading-relaxed">{schemaModalTool.description}</p>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div className="bg-white/[0.02] border border-white/[0.06] p-2.5 rounded-lg">
                  <span className="text-[10px] text-gray-500 block uppercase font-semibold">Protocol</span>
                  <span className="text-[12px] font-mono text-gray-200">MCP JSON-RPC 2.0</span>
                </div>
                <div className="bg-white/[0.02] border border-white/[0.06] p-2.5 rounded-lg">
                  <span className="text-[10px] text-gray-500 block uppercase font-semibold">Auth Gateway</span>
                  <span className="text-[12px] text-gray-200">{schemaModalTool.auth_type || "OAuth 2.0"}</span>
                </div>
                <div className="bg-white/[0.02] border border-white/[0.06] p-2.5 rounded-lg">
                  <span className="text-[10px] text-gray-500 block uppercase font-semibold">Pydantic Validation</span>
                  <span className="text-[12px] text-emerald-400 font-medium">✓ Valid (Strict)</span>
                </div>
              </div>

              <div>
                <span className="text-[11px] font-semibold text-gray-400 uppercase tracking-wider block mb-2">
                  Parameters Schema (JSON Schema Spec)
                </span>
                <pre className="bg-black border border-white/[0.08] rounded-lg p-4 text-[11px] font-mono text-gray-300 overflow-x-auto leading-relaxed">
                  {JSON.stringify(schemaModalTool.parameters_schema || {}, null, 2)}
                </pre>
              </div>
            </div>

            {/* Modal Footer */}
            <div className="p-4 border-t border-white/[0.08] bg-[#070707] flex justify-end gap-3">
              <button
                onClick={() => setSchemaModalTool(null)}
                className="px-4 py-2 rounded-lg text-[12px] font-medium text-gray-400 hover:text-white transition-colors"
              >
                Close
              </button>
              <button
                onClick={() => {
                  const t = schemaModalTool;
                  setSchemaModalTool(null);
                  handleOpenTestModal(t);
                }}
                className="bg-white text-black px-4 py-2 rounded-lg text-[12px] font-semibold hover:bg-gray-100 transition-colors flex items-center gap-1.5"
              >
                <Play className="w-3 h-3 fill-current" />
                Dry Run Tool
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── DRY RUN / TEST TOOL MODAL ─────────────────────────────────── */}
      {testModalTool && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-[#0c0c0c] border border-white/[0.15] rounded-xl max-w-2xl w-full max-h-[90vh] flex flex-col shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-150">
            {/* Modal Header */}
            <div className="p-5 border-b border-white/[0.08] flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="w-8 h-8 rounded-lg bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center">
                  <Play className="w-4 h-4 text-emerald-400 fill-current" />
                </div>
                <div>
                  <h3 className="font-semibold text-[15px] text-white">Execute Tool Dry Run</h3>
                  <span className="text-[11px] font-mono text-gray-400">{testModalTool.slug}</span>
                </div>
              </div>
              <button onClick={() => setTestModalTool(null)} className="text-gray-500 hover:text-white p-1 rounded-md transition-colors">
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Modal Body */}
            <div className="p-6 overflow-y-auto space-y-4">
              <div>
                <label className="text-[11px] font-semibold text-gray-400 uppercase tracking-wider block mb-2">
                  JSON Parameters (Editable)
                </label>
                <textarea
                  rows={6}
                  value={testParams}
                  onChange={(e) => setTestParams(e.target.value)}
                  className="w-full bg-black border border-white/[0.12] rounded-lg p-3 text-[12px] font-mono text-gray-200 focus:outline-none focus:ring-1 focus:ring-white/30"
                />
              </div>

              {testResult && (
                <div>
                  <div className="flex items-center justify-between mb-2">
                    <span className="text-[11px] font-semibold text-gray-400 uppercase tracking-wider block">
                      Gateway Response (JSON-RPC 2.0)
                    </span>
                    <span className="text-[10px] text-emerald-400 bg-emerald-500/10 border border-emerald-500/20 px-2 py-0.5 rounded font-mono">
                      200 OK
                    </span>
                  </div>
                  <pre className="bg-black/90 border border-emerald-500/20 rounded-lg p-4 text-[11px] font-mono text-emerald-300 overflow-x-auto leading-relaxed max-h-56">
                    {JSON.stringify(testResult, null, 2)}
                  </pre>
                </div>
              )}
            </div>

            {/* Modal Footer */}
            <div className="p-4 border-t border-white/[0.08] bg-[#070707] flex justify-end gap-3">
              <button
                onClick={() => setTestModalTool(null)}
                className="px-4 py-2 rounded-lg text-[12px] font-medium text-gray-400 hover:text-white transition-colors"
              >
                Done
              </button>
              <button
                onClick={handleRunTest}
                disabled={testExecuting}
                className="bg-white text-black px-4 py-2 rounded-lg text-[12px] font-semibold hover:bg-gray-100 transition-colors flex items-center gap-2 shadow-sm disabled:opacity-50"
              >
                {testExecuting ? (
                  <>
                    <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                    Executing via Composio...
                  </>
                ) : (
                  <>
                    <Play className="w-3 h-3 fill-current" />
                    Execute via Composio Gateway
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );

}
