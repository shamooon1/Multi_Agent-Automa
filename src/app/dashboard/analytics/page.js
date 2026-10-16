"use client";

import { BarChart2, TrendingUp, Users, Zap, Clock, Activity, ArrowUpRight } from "lucide-react";

export default function AnalyticsPage() {
  const stats = [
    { label: "Total Tasks Executed", value: "24,592", change: "+14.5%", icon: Activity, trend: "up" },
    { label: "Active Agents", value: "12", change: "+2", icon: Users, trend: "up" },
    { label: "Avg Execution Time", value: "1.4s", change: "-0.2s", icon: Clock, trend: "down" },
    { label: "Token Usage (30d)", value: "4.2M", change: "+12%", icon: Zap, trend: "up" },
  ];

  return (
    <div className="flex h-full flex-col bg-[#000000] text-white overflow-hidden selection:bg-white/20">
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_top,rgba(255,255,255,0.02),transparent_50%)] pointer-events-none" />

      {/* Header */}
      <header className="h-20 flex items-center justify-between px-8 border-b border-white/[0.08] bg-[#000000]/80 backdrop-blur-md shrink-0 relative z-10">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-white flex items-center gap-2">
            <BarChart2 className="w-5 h-5 text-gray-400" />
            System Analytics
          </h1>
          <p className="text-[13px] text-gray-500 mt-1">Monitor performance, usage, and system health</p>
        </div>
        <div className="flex gap-2">
          <select className="bg-[#0a0a0a] border border-white/[0.12] rounded-lg px-3 py-2 text-[13px] text-white focus:outline-none focus:ring-1 focus:ring-white/20 shadow-inner">
            <option>Last 7 Days</option>
            <option>Last 30 Days</option>
            <option>All Time</option>
          </select>
        </div>
      </header>

      {/* Main Content */}
      <div className="flex-1 overflow-y-auto p-8 relative z-10">
        <div className="max-w-7xl mx-auto space-y-6">
          
          {/* Stats Grid */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
            {stats.map((stat, i) => (
              <div key={i} className="bg-[#0a0a0a] border border-white/[0.08] rounded-xl p-5 shadow-sm">
                <div className="flex justify-between items-start mb-4">
                  <div className="w-10 h-10 rounded-lg bg-[#111] border border-white/[0.1] flex items-center justify-center shadow-inner">
                    <stat.icon className="w-5 h-5 text-gray-400" />
                  </div>
                  <div className={`flex items-center gap-1 text-[12px] font-medium px-2 py-1 rounded-md bg-white/[0.03] border border-white/[0.05] ${stat.trend === 'up' ? 'text-emerald-400' : 'text-emerald-400'}`}>
                    <TrendingUp className="w-3 h-3" />
                    {stat.change}
                  </div>
                </div>
                <div>
                  <h3 className="text-[13px] text-gray-500 font-medium mb-1">{stat.label}</h3>
                  <div className="text-2xl font-semibold text-white tracking-tight">{stat.value}</div>
                </div>
              </div>
            ))}
          </div>

          {/* Charts Area (Simulated) */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="lg:col-span-2 bg-[#0a0a0a] border border-white/[0.08] rounded-xl p-6 shadow-sm min-h-[300px] flex flex-col">
              <div className="flex justify-between items-center mb-6">
                <h3 className="text-[14px] font-semibold text-white">Task Execution Volume</h3>
                <button className="text-[12px] text-gray-400 hover:text-white flex items-center gap-1">
                  Export Report <ArrowUpRight className="w-3 h-3" />
                </button>
              </div>
              <div className="flex-1 flex items-end gap-2 pt-4">
                {/* Simulated Bar Chart */}
                {[40, 60, 30, 80, 50, 90, 70, 45, 65, 85, 55, 75].map((h, i) => (
                  <div key={i} className="flex-1 flex flex-col justify-end group">
                    <div 
                      className="w-full bg-white/[0.05] border border-white/[0.1] rounded-t-sm group-hover:bg-white/[0.1] transition-all relative"
                      style={{ height: `${h}%` }}
                    >
                      <div className="absolute -top-8 left-1/2 -translate-x-1/2 bg-white text-black text-[10px] px-2 py-1 rounded opacity-0 group-hover:opacity-100 transition-opacity font-mono">
                        {h * 12}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
              <div className="flex justify-between text-[11px] text-gray-500 mt-4 pt-4 border-t border-white/[0.08]">
                <span>Jan</span>
                <span>Feb</span>
                <span>Mar</span>
                <span>Apr</span>
                <span>May</span>
                <span>Jun</span>
                <span>Jul</span>
                <span>Aug</span>
                <span>Sep</span>
                <span>Oct</span>
                <span>Nov</span>
                <span>Dec</span>
              </div>
            </div>

            <div className="bg-[#0a0a0a] border border-white/[0.08] rounded-xl p-6 shadow-sm min-h-[300px]">
              <h3 className="text-[14px] font-semibold text-white mb-6">Agent Utilization</h3>
              <div className="space-y-4">
                {[
                  { name: 'System Supervisor', usage: 45, color: 'bg-indigo-500' },
                  { name: 'GitHub Automator', usage: 30, color: 'bg-emerald-500' },
                  { name: 'Data Analyst', usage: 15, color: 'bg-blue-500' },
                  { name: 'Other', usage: 10, color: 'bg-gray-500' },
                ].map((agent, i) => (
                  <div key={i}>
                    <div className="flex justify-between text-[12px] mb-1.5">
                      <span className="text-gray-300">{agent.name}</span>
                      <span className="text-gray-500 font-mono">{agent.usage}%</span>
                    </div>
                    <div className="w-full h-2 bg-[#111] rounded-full overflow-hidden border border-white/[0.05]">
                      <div className={`h-full ${agent.color}`} style={{ width: `${agent.usage}%` }} />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>

        </div>
      </div>
    </div>
  );
}
