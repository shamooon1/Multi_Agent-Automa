"use client";

import { GitMerge, Plus, Play, MoreHorizontal, CheckCircle, Clock, AlertCircle } from "lucide-react";

export default function WorkflowsPage() {
  const workflows = [
    {
      id: "wf_1",
      name: "Automated PR Review",
      description: "Triggers on new PR, analyzes code diff, and posts review comments.",
      status: "active",
      lastRun: "10 mins ago",
      successRate: "98%",
      nodes: 4
    },
    {
      id: "wf_2",
      name: "Daily Issue Triage",
      description: "Sorts and labels incoming issues based on content analysis.",
      status: "paused",
      lastRun: "2 days ago",
      successRate: "92%",
      nodes: 3
    },
    {
      id: "wf_3",
      name: "Customer Support Escalation",
      description: "Classifies email sentiment and drafts initial responses.",
      status: "active",
      lastRun: "1 hour ago",
      successRate: "85%",
      nodes: 5
    }
  ];

  return (
    <div className="flex h-full flex-col bg-[#000000] text-white overflow-hidden selection:bg-white/20">
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_bottom_right,rgba(255,255,255,0.02),transparent_50%)] pointer-events-none" />

      {/* Header */}
      <header className="h-20 flex items-center justify-between px-8 border-b border-white/[0.08] bg-[#000000]/80 backdrop-blur-md shrink-0 relative z-10">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-white flex items-center gap-2">
            <GitMerge className="w-5 h-5 text-gray-400" />
            Workflows
          </h1>
          <p className="text-[13px] text-gray-500 mt-1">Design and manage multi-agent orchestration pipelines</p>
        </div>
        <button className="flex items-center gap-2 bg-white text-black px-4 py-2 rounded-lg text-[13px] font-medium hover:bg-gray-100 transition-colors shadow-[0_1px_2px_rgba(255,255,255,0.2)_inset]">
          <Plus className="w-4 h-4" />
          Create Workflow
        </button>
      </header>

      {/* Main Content */}
      <div className="flex-1 overflow-y-auto p-8 relative z-10">
        <div className="max-w-5xl mx-auto space-y-4">
          {workflows.map((wf) => (
            <div key={wf.id} className="bg-[#0a0a0a] border border-white/[0.08] rounded-xl p-5 hover:border-white/[0.15] transition-all group flex items-center shadow-sm">
              <div className="flex-1 flex items-center gap-5">
                <div className={`w-12 h-12 rounded-lg border flex items-center justify-center shrink-0 shadow-inner ${wf.status === 'active' ? 'bg-[#111] border-emerald-500/30' : 'bg-[#111] border-white/[0.1]'}`}>
                  <GitMerge className={`w-6 h-6 ${wf.status === 'active' ? 'text-emerald-400' : 'text-gray-500'}`} />
                </div>
                <div>
                  <div className="flex items-center gap-3">
                    <h3 className="font-semibold text-[15px] text-white tracking-tight">{wf.name}</h3>
                    <span className={`text-[10px] px-2 py-0.5 rounded-full border uppercase tracking-wider font-semibold ${wf.status === 'active' ? 'bg-emerald-500/10 border-emerald-500/20 text-emerald-400' : 'bg-white/[0.05] border-white/[0.1] text-gray-400'}`}>
                      {wf.status}
                    </span>
                  </div>
                  <p className="text-[13px] text-gray-500 mt-1">{wf.description}</p>
                </div>
              </div>

              <div className="flex items-center gap-8 ml-8 mr-4">
                <div className="flex flex-col items-end">
                  <span className="text-[11px] text-gray-500 uppercase tracking-wider font-medium mb-1">Nodes</span>
                  <span className="text-[14px] text-white font-mono">{wf.nodes}</span>
                </div>
                <div className="flex flex-col items-end">
                  <span className="text-[11px] text-gray-500 uppercase tracking-wider font-medium mb-1">Success</span>
                  <span className="text-[14px] text-white font-mono flex items-center gap-1">
                    <CheckCircle className="w-3.5 h-3.5 text-emerald-500" />
                    {wf.successRate}
                  </span>
                </div>
                <div className="flex flex-col items-end min-w-[80px]">
                  <span className="text-[11px] text-gray-500 uppercase tracking-wider font-medium mb-1">Last Run</span>
                  <span className="text-[13px] text-gray-300 flex items-center gap-1">
                    <Clock className="w-3 h-3 text-gray-500" />
                    {wf.lastRun}
                  </span>
                </div>
              </div>

              <div className="flex items-center gap-2 pl-6 border-l border-white/[0.08]">
                <button className="p-2 text-gray-400 hover:text-white hover:bg-white/[0.08] rounded-lg transition-colors">
                  <Play className="w-4 h-4" />
                </button>
                <button className="p-2 text-gray-400 hover:text-white hover:bg-white/[0.08] rounded-lg transition-colors">
                  <MoreHorizontal className="w-4 h-4" />
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
