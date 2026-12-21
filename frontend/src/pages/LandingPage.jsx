import { useState } from "react";
import { Link } from "react-router-dom";
import {
  Bot, Box, SearchCheck, GitFork, GitBranch, Check, LoaderCircle, Menu, X,
  ArrowRight, Terminal, Repeat, Workflow, FlaskConical, UserCheck, Sparkles,
} from "lucide-react";
import {useNavigate} from "react-router-dom";

const NAV = [
  ["Features", "#features"],
  ["How It Works", "#how-it-works"],
  ["About", "#about"],
];
const FEATURES = [
  [Bot, "Autonomous AI Agents", "AI agents plan, write, review, and test code to complete development tasks."],
  [Box, "Isolated Docker Sandbox", "Execute applications and code in isolated environments without affecting the original repository."],
  [SearchCheck, "Automated Code Review", "Review changes, identify issues, and verify implementations before delivery."],
  [GitFork, "GitHub Integration", "Connect repositories and turn completed engineering tasks into pull requests."],
];
const STEPS = [
  ["Connect Repository", "Connect GitHub and select a repository."],
  ["Describe Your Task", "Explain what you want HandOver to build, fix, or improve."],
  ["Let AI Take Over", "Agents plan, code, execute, and test inside Docker."],
  ["Review & Deliver", "Inspect changes and review the generated pull request."],
];
const BENEFITS = [
  [Repeat, "Less repetitive development work"],
  [Workflow, "Autonomous coding workflows"],
  [Box, "Isolated execution environments"],
  [FlaskConical, "Automated testing and validation"],
  [UserCheck, "Human review before delivery"],
];
const AGENTS = [
  ["Planner Agent", "Split the task into 4 steps", true],
  ["Coder Agent", "Updated 3 files", true],
  ["Reviewer Agent", "Checking changes…", false],
];
const LOGS = [
  ["$ npm install", "text-white"],
  ["✓ Dependencies installed", "text-green-400"],
  ["$ npm run dev", "text-white"],
  ["✓ Application started in sandbox", "text-green-400"],
  ["$ npm test", "text-white"],
  ["✓ 18 of 24 tests passed, 6 running…", "text-[#FF9A45]"],
];

const FOCUS = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FF9A45]";
const PRIMARY = `inline-flex items-center justify-center gap-2 rounded-lg bg-[#FF7A1A] px-5 py-3 font-semibold text-[#0B0B0B] transition hover:bg-[#FF9A45] hover:shadow-lg hover:shadow-[#FF7A1A]/25 ${FOCUS}`;
const SECONDARY = `inline-flex items-center justify-center rounded-lg border border-[#2A2A2A] px-5 py-3 font-medium transition hover:border-[#FF7A1A]/60 ${FOCUS}`;
const LINK = `rounded text-[#A1A1AA] transition hover:text-[#FF7A1A] ${FOCUS}`;
const CARD = "rounded-2xl border border-[#2A2A2A] bg-[#1A1A1A]";
const WRAP = "mx-auto max-w-6xl px-5";
const H2 = "text-center text-3xl font-semibold tracking-tight sm:text-4xl";

function Brand() {
  // Placeholder mark: replace with your existing HandOver logo.
  return (
    <Link to="/" className={`flex items-center gap-2 rounded ${FOCUS}`}>
      <span className="grid h-9 w-9 place-items-center rounded-lg bg-[#FF7A1A] font-bold text-[#0B0B0B]">H</span>
      <span className="text-lg font-semibold">HandOver</span>
    </Link>
  );
}

function Preview() {
  return (
    <figure className={`${WRAP} relative`}>
      <div className={`${CARD} overflow-hidden text-sm shadow-2xl shadow-[#FF7A1A]/10`}>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-[#2A2A2A] p-4">
          <span className="flex items-center gap-2 font-medium"><GitFork className="h-4 w-4" />acme/storefront</span>
          <span className="flex items-center gap-2 text-[#A1A1AA]"><GitBranch className="h-4 w-4" />fix/cart-total</span>
          <span className="ml-auto rounded-full bg-[#FF7A1A]/15 px-3 py-1 text-xs text-[#FF9A45]">In progress</span>
        </div>
        <div className="grid md:grid-cols-5">
          <div className="space-y-3 border-b border-[#2A2A2A] p-4 md:col-span-2 md:border-b-0 md:border-r">
            <p className="font-medium">Agent activity</p>
            {AGENTS.map(([name, note, done]) => (
              <div key={name} className="flex items-center gap-3 rounded-lg bg-[#141414] p-3">
                {done
                  ? <Check aria-label="Done" className="h-4 w-4 text-green-400" />
                  : <LoaderCircle aria-label="Running" className="h-4 w-4 animate-spin text-[#FF7A1A] motion-reduce:animate-none" />}
                <div><p>{name}</p><p className="text-xs text-[#A1A1AA]">{note}</p></div>
              </div>
            ))}
          </div>
          <div className="bg-[#0B0B0B] p-4 font-mono text-xs md:col-span-3 sm:text-sm">
            <p className="mb-4 flex items-center gap-2 text-[#A1A1AA]"><Terminal className="h-4 w-4" />Sandbox terminal</p>
            {LOGS.map(([line, color]) => <p key={line} className={`break-words py-1 ${color}`}>{line}</p>)}
            <div role="progressbar" aria-label="Test progress" aria-valuenow={75} aria-valuemin={0} aria-valuemax={100} className="mt-5 h-1.5 rounded-full bg-[#2A2A2A]">
              <div className="h-full w-3/4 rounded-full bg-[#FF7A1A]" />
            </div>
          </div>
        </div>
      </div>
      <figcaption className="mt-3 text-center text-xs text-[#A1A1AA]">Illustrative preview with sample data, not a live execution.</figcaption>
    </figure>
  );
}

export default function LandingPage() {
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  const navigate = useNavigate();

  return (
    <div className="min-h-screen overflow-x-clip bg-[#0B0B0B] text-white">
      <header className="sticky top-0 z-20 border-b border-[#2A2A2A] bg-[#0B0B0B]/80 backdrop-blur">
        <nav className={`${WRAP} flex h-16 items-center justify-between`}>
          <Brand />
          <div className="hidden gap-8 text-sm md:flex">
            {NAV.map(([label, href]) => <a key={href} href={href} className={LINK}>{label}</a>)}
          </div>
          <div className="hidden items-center gap-4 text-sm md:flex">
            <button className={LINK} onClick={() => navigate("/login")}>
              Login
            </button>
            <button className={`${PRIMARY} !py-2`} onClick={() => navigate("/signup")}>
              Get Started
            </button>
          </div>
          <button type="button" className={`rounded p-2 md:hidden ${FOCUS}`} onClick={() => setOpen(!open)}
            aria-expanded={open} aria-controls="mobile-menu" aria-label={open ? "Close menu" : "Open menu"}>
            {open ? <X /> : <Menu />}
          </button>
        </nav>
        {open && (
          <div id="mobile-menu" className="flex flex-col gap-4 border-t border-[#2A2A2A] p-5 md:hidden">
            {NAV.map(([label, href]) => <a key={href} href={href} onClick={close} className={LINK}>{label}</a>)}
            <Link to="/login" onClick={close} className={SECONDARY}>Login</Link>
            <Link to="/signup" onClick={close} className={PRIMARY}>Get Started</Link>
          </div>
        )}
      </header>

      <main>
        <section className="relative px-5 pb-16 pt-20 text-center sm:pt-28">
          <div aria-hidden="true" className="pointer-events-none absolute left-1/2 top-0 h-96 w-[40rem] -translate-x-1/2 rounded-full bg-[#FF7A1A]/15 blur-3xl" />
          <div className="relative mx-auto max-w-4xl">
            <p className="inline-flex items-center gap-2 rounded-full border border-[#FF7A1A]/30 bg-[#141414] px-4 py-1.5 text-xs text-[#FF9A45] sm:text-sm">
              <Sparkles className="h-4 w-4" />Meet your autonomous AI engineering team
            </p>
            <h1 className="mt-6 text-4xl font-bold leading-tight tracking-tight sm:text-6xl">
              Your Ideas. Your Repositories. <span className="text-[#FF7A1A]">Our AI Takes Over.</span>
            </h1>
            <p className="mx-auto mt-6 max-w-2xl text-lg text-[#A1A1AA]">
              Delegate coding tasks, execute applications, test implementations, and deliver better software with intelligent AI agents.
            </p>
            <div className="mt-8 flex flex-col justify-center gap-3 sm:flex-row">
              <Link to="/signup" className={PRIMARY}>Start Building<ArrowRight className="h-4 w-4" /></Link>
              <Link to="/login" className={SECONDARY}>Sign In</Link>
            </div>
          </div>
        </section>

        <Preview />

        <section id="features" className={`${WRAP} scroll-mt-16 py-24`}>
          <h2 className={H2}>Development, Reimagined.</h2>
          <div className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {FEATURES.map(([Icon, title, text]) => (
              <article key={title} className={`${CARD} p-6 transition hover:-translate-y-1 hover:border-[#FF7A1A]/60`}>
                <Icon className="h-6 w-6 text-[#FF7A1A]" />
                <h3 className="mt-5 font-semibold">{title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-[#A1A1AA]">{text}</p>
              </article>
            ))}
          </div>
        </section>

        <section id="how-it-works" className="scroll-mt-16 bg-[#141414] py-24">
          <div className={WRAP}>
            <h2 className={H2}>Four Steps. One AI Engineering Team.</h2>
            <ol className="mt-12 grid gap-8 sm:grid-cols-2 lg:grid-cols-4">
              {STEPS.map(([title, text], i) => (
                <li key={title} className="border-t border-[#2A2A2A] pt-6">
                  <span className="grid h-10 w-10 place-items-center rounded-full border border-[#FF7A1A] font-semibold text-[#FF7A1A]">{i + 1}</span>
                  <h3 className="mt-4 font-semibold">{title}</h3>
                  <p className="mt-2 text-sm text-[#A1A1AA]">{text}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="about" className={`${WRAP} grid scroll-mt-16 items-center gap-10 py-24 lg:grid-cols-2`}>
          <div>
            <h2 className="text-3xl font-semibold tracking-tight sm:text-4xl">Why HandOver</h2>
            <p className="mt-4 max-w-md text-[#A1A1AA]">Hand off the routine work and keep the final decision.</p>
          </div>
          <ul className="space-y-3">
            {BENEFITS.map(([Icon, text]) => (
              <li key={text} className={`${CARD} flex items-center gap-4 p-4`}>
                <Icon className="h-5 w-5 shrink-0 text-[#FF7A1A]" />{text}
              </li>
            ))}
          </ul>
        </section>

        <section className={`${WRAP} pb-24`}>
          <div className="rounded-3xl border border-[#FF7A1A]/30 bg-gradient-to-b from-[#1A1A1A] to-[#FF7A1A]/15 px-6 py-16 text-center shadow-2xl shadow-[#FF7A1A]/10">
            <h2 className={H2}>Ready to Hand Over the Engineering Work?</h2>
            <p className="mx-auto mt-4 max-w-xl text-[#A1A1AA]">Give your ideas to an AI engineering team that can plan, implement, execute, and test software.</p>
            <Link to="/signup" className={`${PRIMARY} mt-8`}>Get Started Now</Link>
          </div>
        </section>
      </main>

      <footer className="border-t border-[#2A2A2A] py-10">
        <div className={`${WRAP} flex flex-col gap-6 md:flex-row md:items-center md:justify-between`}>
          <div>
            <Brand />
            <p className="mt-3 text-sm text-[#A1A1AA]">An autonomous AI software engineering platform.</p>
          </div>
          <div className="flex flex-wrap gap-6 text-sm">
            <Link to="/login" className={LINK}>Login</Link>
            <Link to="/signup" className={LINK}>Sign Up</Link>
            <a href="#features" className={LINK}>Features</a>
            <a href="#how-it-works" className={LINK}>How It Works</a>
          </div>
        </div>
        <p className={`${WRAP} mt-8 text-sm text-[#A1A1AA]`}>© 2026 HandOver</p>
      </footer>
    </div>
  );
}