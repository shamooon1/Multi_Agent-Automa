import Link from "next/link";
import { ArrowRight, Zap, BrainCircuit, ShieldCheck, ChevronRight } from "lucide-react";

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-[#000000] overflow-hidden relative selection:bg-white/20">
      {/* Background radial gradient instead of colored glows */}
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_top,rgba(255,255,255,0.05),transparent_50%)] pointer-events-none" />
      
      {/* Very subtle grid */}
      <div className="absolute inset-0 bg-[linear-gradient(to_right,#ffffff03_1px,transparent_1px),linear-gradient(to_bottom,#ffffff03_1px,transparent_1px)] bg-[size:4rem_4rem] [mask-image:radial-gradient(ellipse_60%_50%_at_50%_0%,#000_70%,transparent_100%)] pointer-events-none" />

      {/* Navbar */}
      <nav className="relative z-10 max-w-7xl mx-auto px-6 py-6 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-b from-[#333] to-[#111] border border-white/10 flex items-center justify-center font-bold text-white shadow-lg font-mono text-lg">
            λ
          </div>
          <span className="text-lg font-medium tracking-tight text-white">Automa</span>
        </div>
        <div className="hidden md:flex items-center gap-8 text-[13px] font-medium text-gray-400">
          <Link href="#features" className="hover:text-white transition-colors">Features</Link>
          <Link href="#architecture" className="hover:text-white transition-colors">Architecture</Link>
          <Link href="#security" className="hover:text-white transition-colors">Security</Link>
        </div>
        <div>
          <Link 
            href="/login"
            className="text-[13px] font-medium text-white px-4 py-2 rounded-lg border border-white/10 hover:bg-white/5 transition-all flex items-center gap-2 shadow-[0_1px_2px_rgba(255,255,255,0.05)_inset]"
          >
            Sign in
          </Link>
        </div>
      </nav>

      {/* Hero Section */}
      <main className="relative z-10 max-w-7xl mx-auto px-6 pt-32 pb-24 text-center">
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full border border-white/[0.08] bg-white/[0.02] text-gray-300 text-[11px] font-medium uppercase tracking-wider mb-12 shadow-sm relative z-20">
          <span className="flex h-1.5 w-1.5 rounded-full bg-white animate-pulse"></span>
          Automa 2.0 is now live
        </div>
        
        {/* Massive Glowing Title */}
        <div className="relative mb-8 mt-4 w-full h-full flex justify-center items-center">
          {/* Main Simmering Glow */}
          <div className="absolute top-1/2 left-1/2 w-[350px] md:w-[700px] h-[150px] md:h-[250px] bg-white/[0.12] rounded-[100%] pointer-events-none animate-simmer origin-center" />
          
          {/* Secondary Drifting Lights */}
          <div className="absolute top-1/2 left-1/2 w-[250px] md:w-[500px] h-[80px] md:h-[150px] bg-indigo-500/[0.15] blur-[80px] rounded-[100%] pointer-events-none animate-drift-slow mix-blend-screen origin-center" />
          <div className="absolute top-1/2 left-1/2 w-[200px] md:w-[400px] h-[60px] md:h-[120px] bg-purple-500/[0.1] blur-[70px] rounded-[100%] pointer-events-none animate-drift-fast mix-blend-screen origin-center" />

          {/* Floating Light Speckles */}
          <div className="absolute top-[60%] left-[30%] w-2 h-2 bg-white/40 blur-[2px] rounded-full animate-float-1 pointer-events-none" />
          <div className="absolute top-[70%] left-[60%] w-3 h-3 bg-indigo-400/30 blur-[3px] rounded-full animate-float-2 pointer-events-none" />
          <div className="absolute top-[50%] left-[45%] w-1.5 h-1.5 bg-white/50 blur-[1px] rounded-full animate-float-3 pointer-events-none" />
          <div className="absolute top-[80%] left-[70%] w-2.5 h-2.5 bg-cyan-300/30 blur-[2px] rounded-full animate-float-1 pointer-events-none" style={{animationDelay: '1s'}} />
          <div className="absolute top-[65%] left-[20%] w-1.5 h-1.5 bg-white/40 blur-[1px] rounded-full animate-float-2 pointer-events-none" style={{animationDelay: '3s'}} />

          <h1 className="text-[5rem] md:text-[12rem] font-bold tracking-tighter text-transparent bg-clip-text bg-gradient-to-b from-white via-white to-white/40 leading-none relative z-10 select-none drop-shadow-[0_0_40px_rgba(255,255,255,0.2)]">
            AUTOMA
          </h1>
        </div>
        
        <h2 className="text-2xl md:text-4xl font-medium tracking-tight text-white mb-6 leading-tight max-w-3xl mx-auto relative z-20">
          Transforms standard automation into <span className="text-gray-400">intelligent action.</span>
        </h2>
        
        <p className="text-lg text-gray-400 max-w-2xl mx-auto mb-10 leading-relaxed font-light relative z-20">
          A multi-agent orchestration system that constructs optimal execution paths at runtime, combining LLM reasoning with deterministic reliability.
        </p>
        
        <div className="flex flex-col sm:flex-row items-center justify-center gap-3 relative z-20">
          <Link 
            href="/login"
            className="w-full sm:w-auto px-6 py-3 rounded-lg bg-white text-black text-sm font-medium hover:bg-gray-200 transition-colors flex items-center justify-center gap-2 shadow-[0_1px_2px_rgba(255,255,255,0.2)_inset]"
          >
            Get Started
            <ArrowRight className="w-4 h-4" />
          </Link>
          <Link 
            href="#features"
            className="w-full sm:w-auto px-6 py-3 rounded-lg border border-white/[0.12] bg-[#0a0a0a] text-white text-sm font-medium hover:bg-[#111] transition-colors flex items-center justify-center gap-2"
          >
            Documentation
          </Link>
        </div>
      </main>

      {/* Features Section */}
      <section id="features" className="relative z-10 max-w-7xl mx-auto px-6 py-24">
        <div className="grid md:grid-cols-3 gap-6">
          {/* Feature 1 */}
          <div className="bg-[#0a0a0a] p-8 rounded-2xl border border-white/[0.08] hover:border-white/[0.15] transition-colors duration-300 group shadow-lg">
            <div className="w-10 h-10 rounded-xl bg-[#111] border border-white/[0.08] flex items-center justify-center mb-6 shadow-inner">
              <Zap className="w-5 h-5 text-gray-300" />
            </div>
            <h3 className="text-base font-medium text-white mb-2 tracking-tight">Dynamic Generation</h3>
            <p className="text-gray-500 leading-relaxed text-[13px]">
              Moving away from static scripts so the AI can construct optimal execution paths at runtime, adapting to new constraints instantly.
            </p>
          </div>

          {/* Feature 2 */}
          <div className="bg-[#0a0a0a] p-8 rounded-2xl border border-white/[0.08] hover:border-white/[0.15] transition-colors duration-300 group shadow-lg">
            <div className="w-10 h-10 rounded-xl bg-[#111] border border-white/[0.08] flex items-center justify-center mb-6 shadow-inner">
              <BrainCircuit className="w-5 h-5 text-gray-300" />
            </div>
            <h3 className="text-base font-medium text-white mb-2 tracking-tight">Neuro-Symbolic Arch</h3>
            <p className="text-gray-500 leading-relaxed text-[13px]">
              Combining the fluid reasoning capabilities of Large Language Models with reliable, deterministic execution engines.
            </p>
          </div>

          {/* Feature 3 */}
          <div className="bg-[#0a0a0a] p-8 rounded-2xl border border-white/[0.08] hover:border-white/[0.15] transition-colors duration-300 group shadow-lg">
            <div className="w-10 h-10 rounded-xl bg-[#111] border border-white/[0.08] flex items-center justify-center mb-6 shadow-inner">
              <ShieldCheck className="w-5 h-5 text-gray-300" />
            </div>
            <h3 className="text-base font-medium text-white mb-2 tracking-tight">Human-in-the-Loop</h3>
            <p className="text-gray-500 leading-relaxed text-[13px]">
              Secure, paused execution for critical actions. Maintain complete oversight while letting autonomous agents do the heavy lifting.
            </p>
          </div>
        </div>
      </section>

      {/* CTA Section */}
      <section className="relative z-10 max-w-5xl mx-auto px-6 py-24 mb-20 text-center">
        <div className="bg-gradient-to-b from-[#111] to-[#050505] p-12 md:p-20 rounded-[2rem] border border-white/[0.08] relative overflow-hidden shadow-2xl">
          <div className="absolute inset-0 bg-[radial-gradient(circle_at_center,rgba(255,255,255,0.03),transparent_70%)] pointer-events-none" />
          <h2 className="text-3xl md:text-4xl font-semibold text-white mb-4 relative z-10 tracking-tight">Ready to automate intelligently?</h2>
          <p className="text-gray-400 mb-8 max-w-md mx-auto relative z-10 text-[15px]">
            Join the top enterprises using Automa to build resilient, multi-agent systems.
          </p>
          <Link 
            href="/login"
            className="inline-flex items-center gap-2 px-6 py-3 rounded-lg bg-white text-black text-sm font-medium hover:bg-gray-100 transition-colors relative z-10 shadow-[0_1px_2px_rgba(255,255,255,0.2)_inset]"
          >
            Start Building Now
            <ChevronRight className="w-4 h-4" />
          </Link>
        </div>
      </section>
    </div>
  );
}
