import React, { useEffect, useRef, useState } from 'react';
import { Terminal, Shield, Zap, Sparkles, ChevronRight, Github, Command, Cpu, Play } from 'lucide-react';
import gsap from 'gsap';

export default function App() {
  const heroRef = useRef<HTMLDivElement>(null);
  const [typedText, setTypedText] = useState('');
  const fullText = 'omni "update my system and fix broken packages"';

  useEffect(() => {
    // GSAP animations
    const ctx = gsap.context(() => {
      gsap.from('.stagger-fade', {
        y: 40,
        opacity: 0,
        duration: 1,
        stagger: 0.15,
        ease: 'power3.out',
        delay: 0.2
      });
      
      gsap.from('.glow-orb', {
        scale: 0.5,
        opacity: 0,
        duration: 2,
        stagger: 0.3,
        ease: 'elastic.out(1, 0.3)'
      });
    }, heroRef);

    // Typing effect for the terminal
    let i = 0;
    const interval = setInterval(() => {
      if (i < fullText.length) {
        setTypedText(fullText.slice(0, i + 1));
        i++;
      } else {
        clearInterval(interval);
        setTimeout(() => {
          setTypedText('');
          i = 0;
          // Restart animation logic would go here if we wanted it to loop
        }, 3000);
      }
    }, 100);

    return () => {
      ctx.revert();
      clearInterval(interval);
    };
  }, []);

  return (
    <div className="min-h-screen bg-[#030014] text-white overflow-hidden selection:bg-indigo-500/30">
      {/* Background Orbs */}
      <div className="fixed inset-0 z-0 overflow-hidden pointer-events-none">
        <div className="glow-orb absolute top-[-10%] left-[-10%] w-[40rem] h-[40rem] bg-indigo-600/20 rounded-full blur-[120px] mix-blend-screen" />
        <div className="glow-orb absolute bottom-[-10%] right-[-5%] w-[35rem] h-[35rem] bg-purple-600/20 rounded-full blur-[100px] mix-blend-screen" />
        <div className="glow-orb absolute top-[40%] left-[50%] w-[30rem] h-[30rem] bg-blue-600/10 rounded-full blur-[100px] mix-blend-screen" />
        <div className="absolute inset-0 bg-[url('https://grainy-gradients.vercel.app/noise.svg')] opacity-20 mix-blend-overlay"></div>
      </div>

      {/* Navigation */}
      <nav className="relative z-50 flex items-center justify-between px-8 py-6 max-w-7xl mx-auto">
        <div className="flex items-center gap-2">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-500 to-purple-600 flex items-center justify-center shadow-lg shadow-indigo-500/20">
            <Terminal className="w-5 h-5 text-white" />
          </div>
          <span className="text-xl font-bold tracking-tight text-transparent bg-clip-text bg-gradient-to-r from-white to-white/70">
            OmniShell
          </span>
        </div>
        <div className="flex items-center gap-6">
          <a href="#features" className="text-sm font-medium text-white/70 hover:text-white transition-colors">Features</a>
          <a href="#demo" className="text-sm font-medium text-white/70 hover:text-white transition-colors">Demo</a>
          <a href="#docs" className="text-sm font-medium text-white/70 hover:text-white transition-colors">Documentation</a>
          <a href="https://github.com/sfaz01/Omnishell-V3" target="_blank" rel="noreferrer" className="flex items-center gap-2 text-sm font-medium bg-white/5 hover:bg-white/10 border border-white/10 px-4 py-2 rounded-full transition-all">
            <Github className="w-4 h-4" />
            GitHub
          </a>
        </div>
      </nav>

      <main className="relative z-10" ref={heroRef}>
        {/* Hero Section */}
        <section className="pt-24 pb-32 px-4 text-center max-w-5xl mx-auto">
          <div className="stagger-fade inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white/5 border border-white/10 text-sm font-medium text-indigo-300 mb-8 backdrop-blur-md">
            <Sparkles className="w-4 h-4" />
            <span>OmniShell v3 is now available</span>
          </div>
          
          <h1 className="stagger-fade text-6xl md:text-8xl font-extrabold tracking-tight mb-8 leading-tight">
            The Terminal, <br />
            <span className="text-transparent bg-clip-text bg-gradient-to-r from-indigo-400 via-purple-400 to-pink-400 animate-pulse-glow">
              Reimagined with AI.
            </span>
          </h1>
          
          <p className="stagger-fade text-xl text-white/60 max-w-2xl mx-auto mb-12 leading-relaxed">
            A self-healing, distro-agnostic AI terminal assistant for Linux. Describe what you want in plain English, and watch OmniShell execute, diagnose, and fix errors automatically.
          </p>

          <div className="stagger-fade flex flex-col sm:flex-row items-center justify-center gap-4">
            <button className="flex items-center gap-2 bg-white text-black px-8 py-4 rounded-full font-bold hover:scale-105 hover:shadow-[0_0_40px_rgba(255,255,255,0.3)] transition-all duration-300">
              <Play className="w-5 h-5 fill-current" />
              Get Started
            </button>
            <button className="flex items-center gap-2 bg-white/5 border border-white/10 text-white px-8 py-4 rounded-full font-bold hover:bg-white/10 transition-all duration-300 backdrop-blur-md">
              <Command className="w-5 h-5 text-indigo-400" />
              pip install omnishell
            </button>
          </div>
        </section>

        {/* Floating Terminal Mockup */}
        <section className="max-w-4xl mx-auto px-4 relative z-20 pb-32 stagger-fade">
          <div className="animate-float glass rounded-2xl overflow-hidden shadow-2xl shadow-indigo-500/20">
            {/* Window Header */}
            <div className="bg-white/5 border-b border-white/10 px-4 py-3 flex items-center gap-2">
              <div className="flex gap-1.5">
                <div className="w-3 h-3 rounded-full bg-red-500/80"></div>
                <div className="w-3 h-3 rounded-full bg-yellow-500/80"></div>
                <div className="w-3 h-3 rounded-full bg-green-500/80"></div>
              </div>
              <div className="mx-auto flex items-center gap-2 text-xs font-medium text-white/40">
                <Terminal className="w-3 h-3" />
                sarfa@omnishell:~
              </div>
            </div>
            
            {/* Window Body */}
            <div className="p-6 font-mono text-sm md:text-base leading-relaxed bg-[#0a0a0a]/80 backdrop-blur-xl h-[300px] flex flex-col">
              <div className="flex gap-3 text-white/50 mb-4">
                <span>$</span>
                <span className="text-white">omni --mode pro</span>
              </div>
              
              <div className="text-indigo-400 font-bold mb-2">🧠 OmniShell v3.0.0</div>
              <div className="text-white/70 mb-4">System: Ubuntu 24.04 (apt) • Mode: PRO</div>
              
              <div className="flex gap-3 text-cyan-400">
                <span>USER &gt;</span>
                <span className="text-white relative">
                  {typedText}
                  <span className="absolute ml-1 w-2 h-5 bg-white/80 animate-caret-blink inline-block top-[2px]"></span>
                </span>
              </div>
            </div>
          </div>
        </section>

        {/* Feature Grid */}
        <section id="features" className="max-w-6xl mx-auto px-4 py-24 border-t border-white/10 relative z-10">
          <div className="text-center mb-16">
            <h2 className="text-3xl md:text-5xl font-bold mb-6">Built for Power Users</h2>
            <p className="text-white/60 max-w-2xl mx-auto text-lg">OmniShell seamlessly blends the power of LLMs with native Linux system management.</p>
          </div>

          <div className="grid md:grid-cols-3 gap-6">
            <FeatureCard 
              icon={<Shield className="w-8 h-8 text-emerald-400" />}
              title="Self-Healing Loop"
              desc="When a command fails, OmniShell automatically analyzes the stderr, reads system context, and proposes a fix before you even ask."
            />
            <FeatureCard 
              icon={<Cpu className="w-8 h-8 text-indigo-400" />}
              title="Distro Agnostic"
              desc="Whether you use apt, pacman, dnf, or zypper, OmniShell detects your environment and adapts its commands automatically."
            />
            <FeatureCard 
              icon={<Zap className="w-8 h-8 text-amber-400" />}
              title="3 Safety Modes"
              desc="Newbie (verbose warnings), Pro (fast & safe), and God Mode (auto-execute). You remain in total control of your system."
            />
          </div>
        </section>

      </main>
      
      {/* Footer */}
      <footer className="border-t border-white/10 py-12 relative z-10 text-center">
        <div className="flex items-center justify-center gap-2 mb-4">
          <Terminal className="w-6 h-6 text-white/40" />
          <span className="text-lg font-bold text-white/40">OmniShell</span>
        </div>
        <p className="text-white/40 text-sm">Designed & built for high-tier Linux sysadmins.</p>
      </footer>
    </div>
  );
}

function FeatureCard({ icon, title, desc }: { icon: React.ReactNode, title: string, desc: string }) {
  return (
    <div className="glass p-8 rounded-3xl hover:bg-white/[0.08] transition-all duration-300 group">
      <div className="w-16 h-16 rounded-2xl bg-white/5 border border-white/10 flex items-center justify-center mb-6 group-hover:scale-110 transition-transform duration-300">
        {icon}
      </div>
      <h3 className="text-xl font-bold mb-3">{title}</h3>
      <p className="text-white/60 leading-relaxed">
        {desc}
      </p>
    </div>
  );
}
