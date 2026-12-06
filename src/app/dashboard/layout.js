"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useSession, signOut } from "next-auth/react";
import {
  LayoutDashboard,
  Bot,
  Boxes,
  GitMerge,
  BarChart2,
  ShieldAlert,
  Settings,
  Bell,
  LogOut,
  Wrench,
  Globe
} from "lucide-react";

export default function DashboardLayout({ children }) {
  const pathname = usePathname();
  const { data: session } = useSession();

  const navItems = [
    { name: "Dashboard", href: "/dashboard", icon: LayoutDashboard },
    { name: "Agents", href: "/dashboard/agents", icon: Bot },
    { name: "Agentic Browsing", href: "/dashboard/browser", icon: Globe },
    { name: "Toolkits", href: "/dashboard/toolkits", icon: Wrench },
    { name: "Tool Registry", href: "/dashboard/tools", icon: Boxes },
    { name: "Workflows", href: "/dashboard/workflows", icon: GitMerge },
    { name: "Analytics", href: "/dashboard/analytics", icon: BarChart2 },
    { name: "Governance", href: "/dashboard/governance", icon: ShieldAlert },
  ];

  return (
    <div className="min-h-screen bg-[#000000] flex flex-col md:flex-row text-gray-100 selection:bg-white/20">
      {/* Sidebar */}
      <aside className="w-full md:w-[260px] border-b md:border-b-0 md:border-r border-white/[0.08] bg-[#0a0a0a] flex flex-col z-20">
        <div className="h-16 px-6 flex items-center gap-3 border-b border-white/[0.08]">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-b from-[#333] to-[#111] flex items-center justify-center font-bold text-white shadow-sm border border-white/10 font-mono text-lg">
            λ
          </div>
          <span className="text-base font-semibold tracking-tight text-white">Automa</span>
        </div>

        <nav className="flex-1 p-3 space-y-0.5 overflow-y-auto">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = pathname === item.href;

            return (
              <Link
                key={item.name}
                href={item.href}
                className={`flex items-center gap-3 px-3 py-2 rounded-md transition-colors text-[13px] font-medium ${isActive
                    ? "bg-white/[0.08] text-white"
                    : "text-gray-400 hover:bg-white/[0.04] hover:text-white"
                  }`}
              >
                <Icon className="w-4 h-4" />
                {item.name}
              </Link>
            );
          })}
        </nav>

        <div className="p-3 border-t border-white/[0.08] mt-auto">
          <div className="flex items-center gap-3 px-3 py-2 rounded-md hover:bg-white/[0.04] transition-colors cursor-pointer">
            <div className="w-8 h-8 rounded-full bg-[#111] flex items-center justify-center border border-white/10 shadow-inner">
              <span className="text-[10px] font-medium text-gray-300">
                {session?.user?.name ? session.user.name.substring(0, 2).toUpperCase() : 'EU'}
              </span>
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-[13px] font-medium text-white truncate">{session?.user?.name || "End User"}</p>
              <p className="text-[11px] text-gray-500 truncate">{session?.user?.email || "user@company.com"}</p>
            </div>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 flex flex-col h-screen overflow-hidden bg-[#000000]">
        {/* Header */}
        <header className="h-16 border-b border-white/[0.08] flex items-center justify-between px-8 shrink-0 bg-[#000000]/80 backdrop-blur-md z-10">
          <div className="flex items-center gap-2">
            <div className="h-1.5 w-1.5 rounded-full bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.5)]"></div>
            <span className="text-[13px] font-medium text-gray-400">System Online</span>
          </div>

          <div className="flex items-center gap-3">
            <button className="text-gray-500 hover:text-white transition-colors p-1.5 rounded-md hover:bg-white/[0.04]">
              <Bell className="w-4 h-4" />
            </button>
            <button className="text-gray-500 hover:text-white transition-colors p-1.5 rounded-md hover:bg-white/[0.04]">
              <Settings className="w-4 h-4" />
            </button>
            <div className="w-px h-4 bg-white/[0.08] mx-1"></div>
            <button 
              onClick={() => signOut({ callbackUrl: '/login' })}
              className="text-gray-500 hover:text-red-400 transition-colors flex items-center p-1.5 rounded-md hover:bg-white/[0.04]"
              title="Sign out"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </header>

        {/* Page Content */}
        <div className="flex-1 overflow-hidden relative">
          {/* subtle background noise for content area */}
          <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_top,rgba(255,255,255,0.03),transparent_50%)] pointer-events-none" />
          {children}
        </div>
      </main>
    </div>
  );
}
