"use client";

import { Bot, Plus, Search, CheckCircle2, Activity, Shield, Cpu, MoreVertical } from "lucide-react";

export default function AgentsPage() {
  const agents = [
    {
      id: "supervisor",
      name: "Supervisor Agent",
      role: "Cognitive Planner & Orchestrator",
      status: "online",
      model: "Gemini 2.5 Flash",
      tasksCompleted: 312,
      lastActive: "Active",
      skills: ["Task Decomposition", "Dynamic DAG Routing", "Cyclic Quality Review", "Ambiguity Clarification"],
      domain: "System Brain"
    },
    {
      id: "it_agent",
      name: "IT & Engineering Agent",
      role: "DevOps & Issue Tracking",
      status: "online",
      model: "Gemini 2.5 Flash",
      tasksCompleted: 148,
      lastActive: "Just now",
      skills: ["GitHub Repositories", "Jira Bug Issues", "Code Commits", "Live Tech Research"],
      domain: "IT & Engineering"
    },
    {
      id: "crm_agent",
      name: "CRM & Customer Relations Agent",
      role: "Lead Management & Sales Pipeline",
      status: "online",
      model: "Gemini 2.5 Flash",
      tasksCompleted: 94,
      lastActive: "Just now",
      skills: ["HubSpot Contacts", "Salesforce Leads", "Deal Stage Tracking", "Interaction Logging"],
      domain: "CRM & Pipeline"
    },
    {
      id: "sales_agent",
      name: "Sales, Marketing & Social Agent",
      role: "Outreach & Social Media",
      status: "online",
      model: "Gemini 2.5 Flash",
      tasksCompleted: 121,
      lastActive: "Just now",
      skills: ["LinkedIn Posts", "Live Web Research", "Slack Notifications", "Gmail Outreach"],
      domain: "Sales, Marketing & Social"
    },
    {
      id: "hr_agent",
      name: "HR & Administrative Agent",
      role: "Personnel & Internal Comms",
      status: "online",
      model: "Gemini 2.5 Flash",
      tasksCompleted: 56,
      lastActive: "1h ago",
      skills: ["Internal Announcements", "Team Scheduling", "Employee Inquiries", "Policy Emails"],
      domain: "Human Resources"
    }
  ];

  return (
    <div className="flex h-full flex-col bg-[#000000] text-white overflow-hidden selection:bg-white/20">
      <div className="absolute inset-0 bg-[radial-gradient(circle_at_top,rgba(255,255,255,0.02),transparent_50%)] pointer-events-none" />

      {/* Header */}
      <header className="h-20 flex items-center justify-between px-8 border-b border-white/[0.08] bg-[#000000]/80 backdrop-blur-md shrink-0 relative z-10">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-white flex items-center gap-2">
            <Bot className="w-5 h-5 text-gray-400" />
            Agent Fleet
          </h1>
          <p className="text-[13px] text-gray-500 mt-1">Manage and monitor your specialized AI workers</p>
        </div>
        <div className="flex items-center gap-3">
          <div className="relative">
            <Search className="w-4 h-4 text-gray-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input 
              type="text" 
              placeholder="Search agents..." 
              className="bg-[#0a0a0a] border border-white/[0.12] rounded-lg pl-9 pr-4 py-2 text-[13px] text-white placeholder-gray-600 focus:outline-none focus:ring-1 focus:ring-white/20 w-64 shadow-inner"
            />
          </div>
          <button className="flex items-center gap-2 bg-white text-black px-4 py-2 rounded-lg text-[13px] font-medium hover:bg-gray-100 transition-colors shadow-[0_1px_2px_rgba(255,255,255,0.2)_inset]">
            <Plus className="w-4 h-4" />
            New Agent
          </button>
        </div>
      </header>

      {/* Main Content */}
      <div className="flex-1 overflow-y-auto p-8 relative z-10">
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6 max-w-7xl mx-auto">
          {agents.map((agent) => (
            <div key={agent.id} className="bg-[#0a0a0a] border border-white/[0.08] rounded-xl p-5 hover:border-white/[0.15] transition-all group shadow-sm flex flex-col">
              <div className="flex justify-between items-start mb-4">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-lg bg-[#111] border border-white/[0.1] flex items-center justify-center shadow-inner">
                    <Bot className="w-5 h-5 text-gray-300 group-hover:text-white transition-colors" />
                  </div>
                  <div>
                    <h3 className="font-semibold text-[14px] text-white tracking-tight">{agent.name}</h3>
                    <p className="text-[12px] text-gray-500">{agent.role}</p>
                  </div>
                </div>
                <button className="text-gray-600 hover:text-white transition-colors">
                  <MoreVertical className="w-4 h-4" />
                </button>
              </div>

              <div className="flex items-center gap-4 mb-5 text-[12px]">
                <div className="flex items-center gap-1.5 bg-[#111] px-2 py-1 rounded-md border border-white/[0.05]">
                  <div className={`w-1.5 h-1.5 rounded-full ${agent.status === 'online' ? 'bg-emerald-500 shadow-[0_0_5px_rgba(16,185,129,0.5)]' : agent.status === 'idle' ? 'bg-yellow-500' : 'bg-red-500'}`} />
                  <span className="text-gray-400 capitalize">{agent.status}</span>
                </div>
                <div className="flex items-center gap-1.5 bg-[#111] px-2 py-1 rounded-md border border-white/[0.05]">
                  <Cpu className="w-3.5 h-3.5 text-gray-500" />
                  <span className="text-gray-400">{agent.model}</span>
                </div>
              </div>

              <div className="mt-auto pt-4 border-t border-white/[0.05]">
                <div className="mb-3">
                  <p className="text-[11px] text-gray-500 mb-1.5 uppercase tracking-wider font-semibold">Capabilities</p>
                  <div className="flex flex-wrap gap-1.5">
                    {agent.skills.map((skill, i) => (
                      <span key={i} className="text-[11px] bg-white/[0.04] border border-white/[0.08] text-gray-300 px-2 py-0.5 rounded-md">
                        {skill}
                      </span>
                    ))}
                  </div>
                </div>
                
                <div className="flex justify-between items-center text-[11px] text-gray-500 mt-4">
                  <span className="flex items-center gap-1"><CheckCircle2 className="w-3.5 h-3.5" /> {agent.tasksCompleted} tasks</span>
                  <span className="flex items-center gap-1"><Activity className="w-3.5 h-3.5" /> {agent.lastActive}</span>
                </div>
              </div>
            </div>
          ))}
          
          {/* Add New Card */}
          <div className="bg-transparent border border-dashed border-white/[0.15] rounded-xl p-5 hover:bg-white/[0.02] hover:border-white/[0.3] transition-all cursor-pointer flex flex-col items-center justify-center min-h-[260px] text-gray-500 hover:text-white">
            <div className="w-12 h-12 rounded-full bg-[#111] border border-white/[0.1] flex items-center justify-center mb-3 shadow-inner">
              <Plus className="w-5 h-5" />
            </div>
            <p className="text-[14px] font-medium">Create Custom Agent</p>
            <p className="text-[12px] text-gray-600 mt-1">Define new roles and capabilities</p>
          </div>
        </div>
      </div>
    </div>
  );
}
