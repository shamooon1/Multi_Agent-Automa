"use client";

import { ShieldAlert, Key, Lock, Search, AlertTriangle, CheckCircle2, XCircle } from "lucide-react";

export default function GovernancePage() {
  const auditLogs = [
    { id: 1, action: "API Key Created", user: "admin@automa.ai", time: "10 mins ago", status: "success", ip: "192.168.1.1" },
    { id: 2, action: "Failed Login Attempt", user: "unknown", time: "1 hour ago", status: "failure", ip: "203.0.113.42" },
    { id: 3, action: "Workflow 'PR Review' modified", user: "dev@automa.ai", time: "3 hours ago", status: "success", ip: "192.168.1.5" },
    { id: 4, action: "Agent Role Updated", user: "admin@automa.ai", time: "1 day ago", status: "success", ip: "192.168.1.1" },
    { id: 5, action: "Database Backup Triggered", user: "system", time: "1 day ago", status: "success", ip: "localhost" },
  ];

  return (
    <div className="flex h-full flex-col bg-[#000000] text-white overflow-hidden selection:bg-white/20">
      <div className="absolute inset-0 bg-[radial-gradient(circle_at_center,rgba(255,255,255,0.015),transparent_60%)] pointer-events-none" />

      {/* Header */}
      <header className="h-20 flex items-center justify-between px-8 border-b border-white/[0.08] bg-[#000000]/80 backdrop-blur-md shrink-0 relative z-10">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-white flex items-center gap-2">
            <ShieldAlert className="w-5 h-5 text-gray-400" />
            Security & Governance
          </h1>
          <p className="text-[13px] text-gray-500 mt-1">Manage access control, API keys, and view audit logs</p>
        </div>
      </header>

      {/* Main Content */}
      <div className="flex-1 overflow-y-auto p-8 relative z-10">
        <div className="max-w-6xl mx-auto space-y-8">
          
          {/* Top Cards */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* API Keys */}
            <div className="bg-[#0a0a0a] border border-white/[0.08] rounded-xl p-6 shadow-sm">
              <div className="flex items-center gap-3 mb-6">
                <div className="w-10 h-10 rounded-lg bg-[#111] border border-white/[0.1] flex items-center justify-center shadow-inner">
                  <Key className="w-5 h-5 text-gray-400" />
                </div>
                <div>
                  <h3 className="font-semibold text-[15px] text-white">API Keys</h3>
                  <p className="text-[12px] text-gray-500">Manage external access to your orchestration API</p>
                </div>
              </div>
              <div className="space-y-3">
                <div className="flex items-center justify-between p-3 rounded-lg bg-white/[0.02] border border-white/[0.05]">
                  <div>
                    <div className="text-[13px] font-medium text-white">Production Key</div>
                    <div className="text-[11px] text-gray-500 font-mono mt-1">sk_live_*******************89ab</div>
                  </div>
                  <button className="text-[12px] bg-white text-black px-3 py-1.5 rounded-md font-medium hover:bg-gray-200 transition-colors">Revoke</button>
                </div>
                <div className="flex items-center justify-between p-3 rounded-lg bg-white/[0.02] border border-white/[0.05]">
                  <div>
                    <div className="text-[13px] font-medium text-white">Development Key</div>
                    <div className="text-[11px] text-gray-500 font-mono mt-1">sk_test_*******************cd34</div>
                  </div>
                  <button className="text-[12px] bg-white text-black px-3 py-1.5 rounded-md font-medium hover:bg-gray-200 transition-colors">Revoke</button>
                </div>
              </div>
              <button className="w-full mt-4 py-2 border border-dashed border-white/[0.15] rounded-lg text-[13px] text-gray-400 hover:text-white hover:border-white/[0.3] hover:bg-white/[0.02] transition-all flex items-center justify-center gap-2">
                <Key className="w-3.5 h-3.5" /> Generate New Key
              </button>
            </div>

            {/* Access Control */}
            <div className="bg-[#0a0a0a] border border-white/[0.08] rounded-xl p-6 shadow-sm">
              <div className="flex items-center gap-3 mb-6">
                <div className="w-10 h-10 rounded-lg bg-[#111] border border-white/[0.1] flex items-center justify-center shadow-inner">
                  <Lock className="w-5 h-5 text-gray-400" />
                </div>
                <div>
                  <h3 className="font-semibold text-[15px] text-white">Role-Based Access</h3>
                  <p className="text-[12px] text-gray-500">Configure permissions for team members</p>
                </div>
              </div>
              <div className="space-y-3">
                {['Admin', 'Developer', 'Viewer'].map((role, i) => (
                  <div key={i} className="flex items-center justify-between p-3 rounded-lg bg-white/[0.02] border border-white/[0.05]">
                    <span className="text-[13px] font-medium text-white">{role}</span>
                    <span className="text-[11px] text-gray-500">{i === 0 ? 'Full Access' : i === 1 ? 'Edit Workflows' : 'Read Only'}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Audit Logs */}
          <div className="bg-[#0a0a0a] border border-white/[0.08] rounded-xl shadow-sm overflow-hidden">
            <div className="p-6 border-b border-white/[0.08] flex items-center justify-between">
              <div>
                <h3 className="font-semibold text-[15px] text-white">System Audit Logs</h3>
                <p className="text-[12px] text-gray-500 mt-1">Immutable record of all system and user activities</p>
              </div>
              <div className="relative">
                <Search className="w-4 h-4 text-gray-500 absolute left-3 top-1/2 -translate-y-1/2" />
                <input 
                  type="text" 
                  placeholder="Search logs..." 
                  className="bg-[#111] border border-white/[0.1] rounded-lg pl-9 pr-4 py-1.5 text-[12px] text-white placeholder-gray-600 focus:outline-none focus:ring-1 focus:ring-white/20 w-64"
                />
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="bg-[#111] text-[11px] uppercase tracking-wider text-gray-500 border-b border-white/[0.08]">
                    <th className="px-6 py-3 font-medium">Event</th>
                    <th className="px-6 py-3 font-medium">Actor</th>
                    <th className="px-6 py-3 font-medium">IP Address</th>
                    <th className="px-6 py-3 font-medium">Time</th>
                    <th className="px-6 py-3 font-medium text-right">Status</th>
                  </tr>
                </thead>
                <tbody className="text-[13px]">
                  {auditLogs.map((log) => (
                    <tr key={log.id} className="border-b border-white/[0.04] hover:bg-white/[0.02] transition-colors group">
                      <td className="px-6 py-4 text-gray-300 font-medium">{log.action}</td>
                      <td className="px-6 py-4 text-gray-500">{log.user}</td>
                      <td className="px-6 py-4 text-gray-500 font-mono text-[11px]">{log.ip}</td>
                      <td className="px-6 py-4 text-gray-500">{log.time}</td>
                      <td className="px-6 py-4 text-right">
                        {log.status === 'success' ? (
                          <span className="inline-flex items-center gap-1.5 text-[11px] px-2 py-1 rounded-md bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                            <CheckCircle2 className="w-3.5 h-3.5" /> Success
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 text-[11px] px-2 py-1 rounded-md bg-red-500/10 text-red-400 border border-red-500/20">
                            <AlertTriangle className="w-3.5 h-3.5" /> Failure
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="p-4 border-t border-white/[0.08] bg-[#111]/50 text-center">
              <button className="text-[12px] text-gray-400 hover:text-white transition-colors">Load More Logs</button>
            </div>
          </div>

        </div>
      </div>
    </div>
  );
}
