import { useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { SplitText } from "gsap/SplitText";
import { useGSAP } from "@gsap/react";
import { ArrowRight, Volume2, VolumeX } from "lucide-react";
import {
  TbArrowsRightLeft, TbBinaryTree2, TbBooks, TbCode, TbKey, TbWaveSine,
} from "react-icons/tb";
import { SparklesCore } from "@/ui/sparkles";
import { ContainerScroll } from "@/ui/container-scroll-animation";
import Brand from "./Brand";

gsap.registerPlugin(ScrollTrigger, SplitText, useGSAP);

const FEATURES = [
  {
    icon: TbArrowsRightLeft,
    title: "Explanation, then a worked example",
    body: "Every idea is drawn first, then walked through with real values, so you see it work instead of reading a definition.",
  },
  {
    icon: TbCode,
    title: "LeetCode, the way a mentor explains it",
    body: "Problem, brute force, the key insight, a dry run with every pointer and variable, the code with lines highlighted, then complexity.",
  },
  {
    icon: TbBooks,
    title: "A whole syllabus in one go",
    body: "Paste your unit or exam syllabus. You get a chapter per topic with examples and solved numericals, up to around 20 minutes.",
  },
  {
    icon: TbBinaryTree2,
    title: "Diagrams that fit the idea",
    body: "Arrays with pointers and sliding windows, DP tables, trees, graphs, stacks, plots, equations and real-world icon scenes.",
  },
  {
    icon: TbWaveSine,
    title: "Narration that matches the picture",
    body: "The voice is recorded first and each animation step lands on the sentence that talks about it. Scenes autoplay like one video.",
  },
  {
    icon: TbKey,
    title: "Free, no API keys",
    body: "Runs on free open models. Sign in to keep every lesson and your notes; otherwise just start typing.",
  },
];

const STEPS = [
  { n: "01", title: "Ask", body: "A concept, a LeetCode problem, or a full syllabus. Pick a length from 3 to 40 scenes." },
  { n: "02", title: "It plans the lesson", body: "Context, explanation and example pairs, numericals or a dry run, then a recap." },
  { n: "03", title: "Watch while it renders", body: "Scene one plays in under a minute. The rest stream in behind it." },
];

const EXAMPLES = ["Two Sum", "How a linked list insert works", "Ohm's law with numericals", "Dijkstra's algorithm"];

export default function LandingPage() {
  const navigate = useNavigate();
  const root = useRef<HTMLDivElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const [prompt, setPrompt] = useState("");
  const [muted, setMuted] = useState(true);

  const start = (e?: FormEvent, text?: string) => {
    e?.preventDefault();
    const p = (text ?? prompt).trim();
    navigate("/chat", { state: p ? { prompt: p } : undefined });
  };

  useGSAP(() => {
    const split = SplitText.create(".hero-title", { type: "words,chars" });
    gsap.timeline({ defaults: { ease: "power3.out" } })
      .from(split.chars, { yPercent: 110, opacity: 0, stagger: 0.018, duration: 0.8 })
      .from(".hero-sub", { y: 16, opacity: 0, duration: 0.7 }, "-=0.45")
      .from(".hero-cta", { y: 16, opacity: 0, duration: 0.6, stagger: 0.08 }, "-=0.45");
    gsap.utils.toArray<HTMLElement>(".reveal").forEach((el) => {
      gsap.from(el, { y: 28, opacity: 0, duration: 0.8, ease: "power3.out", scrollTrigger: { trigger: el, start: "top 85%" } });
    });
    gsap.from(".feature", {
      y: 24, opacity: 0, duration: 0.7, stagger: 0.08, ease: "power3.out",
      scrollTrigger: { trigger: ".features", start: "top 80%" },
    });
    return () => split.revert();
  }, { scope: root });

  const toggleSound = () => {
    const v = video.current;
    if (!v) return;
    v.muted = !v.muted;
    if (!v.muted) v.currentTime = 0;
    setMuted(v.muted);
  };

  return (
    <div ref={root} className="relative min-h-screen bg-black text-white">
      <div className="pointer-events-none fixed inset-0">
        <SparklesCore id="landing-stars" background="transparent" minSize={0.4} maxSize={1.1} particleDensity={60} particleColor="#FFFFFF" className="h-full w-full" />
      </div>

      <header className="fixed inset-x-0 top-0 z-50 border-b border-white/[0.06] bg-black/60 backdrop-blur-xl">
        <nav className="mx-auto flex h-14 max-w-6xl items-center justify-between px-5">
          <Link to="/"><Brand size={26} /></Link>
          <div className="hidden items-center gap-7 text-sm text-white/60 md:flex">
            <a href="#demo" className="transition-colors hover:text-white">Demo</a>
            <a href="#features" className="transition-colors hover:text-white">Features</a>
            <a href="#how" className="transition-colors hover:text-white">How it works</a>
          </div>
          <div className="flex items-center gap-2">
            <Link to="/login" className="rounded-full px-3.5 py-1.5 text-sm text-white/70 transition-colors hover:text-white">Sign in</Link>
            <Link to="/chat" className="rounded-full bg-white px-4 py-1.5 text-sm font-medium text-black transition-colors hover:bg-neutral-200">Start learning</Link>
          </div>
        </nav>
      </header>

      <main className="relative">
        <section className="mx-auto flex min-h-[92vh] max-w-4xl flex-col items-center justify-center px-5 pt-24 text-center">
          <h1 className="hero-title text-balance text-5xl font-semibold leading-[1.05] tracking-tight md:text-7xl">
            Type a topic.<br />Watch it explained.
          </h1>
          <p className="hero-sub mt-6 max-w-2xl text-balance text-lg text-white/60 md:text-xl">
            Xplainr turns any concept, LeetCode problem or full syllabus into narrated, animated lessons with worked examples.
          </p>

          <form onSubmit={start} className="hero-cta mt-10 flex w-full max-w-xl items-center gap-2 rounded-full border border-white/10 bg-white/[0.04] p-1.5 pl-5 backdrop-blur transition-colors focus-within:border-white/25">
            <input
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder="What do you want to learn?"
              className="min-w-0 flex-1 bg-transparent text-base text-white placeholder-white/35 outline-none"
            />
            <button type="submit" className="flex shrink-0 items-center gap-1.5 rounded-full bg-white px-4 py-2 text-sm font-medium text-black transition-colors hover:bg-neutral-200">
              Explain <ArrowRight className="h-4 w-4" />
            </button>
          </form>
          <div className="hero-cta mt-4 flex flex-wrap justify-center gap-2">
            {EXAMPLES.map((ex) => (
              <button key={ex} onClick={() => start(undefined, ex)} className="rounded-full border border-white/10 px-3 py-1 text-sm text-white/55 transition-colors hover:border-white/25 hover:text-white">
                {ex}
              </button>
            ))}
          </div>
        </section>

        <section id="demo" className="scroll-mt-16 -mt-24 overflow-hidden">
          <ContainerScroll
            titleComponent={
              <div className="mb-6">
                <p className="text-sm font-medium uppercase tracking-[0.2em] text-white/40">A real lesson</p>
                <h2 className="mt-3 text-3xl font-semibold tracking-tight md:text-5xl">"LeetCode 1: Two Sum", 3 scenes</h2>
              </div>
            }
          >
            <div className="relative h-full w-full overflow-hidden rounded-2xl bg-black">
              <video
                ref={video}
                src="/demo.mp4"
                poster="/demo-poster.jpg"
                autoPlay
                muted
                loop
                playsInline
                className="h-full w-full object-contain"
              />
              <button
                onClick={toggleSound}
                className="absolute bottom-4 right-4 flex items-center gap-2 rounded-full border border-white/15 bg-black/70 px-3.5 py-2 text-sm text-white/85 backdrop-blur transition-colors hover:bg-black"
              >
                {muted ? <VolumeX className="h-4 w-4" /> : <Volume2 className="h-4 w-4" />}
                {muted ? "Play with narration" : "Mute"}
              </button>
            </div>
          </ContainerScroll>
        </section>

        <section id="features" className="mx-auto max-w-6xl scroll-mt-20 px-5 py-24">
          <div className="reveal mx-auto max-w-2xl text-center">
            <h2 className="text-3xl font-semibold tracking-tight md:text-5xl">Built to actually teach</h2>
            <p className="mt-4 text-lg text-white/55">Not a one-line definition with a stock animation. Context, the idea, a worked example, every time.</p>
          </div>
          <div className="features mt-14 grid gap-px overflow-hidden rounded-3xl border border-white/[0.08] bg-white/[0.08] sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map(({ icon: Icon, title, body }) => (
              <div key={title} className="feature group bg-black p-7 transition-colors hover:bg-[#0c0c0d]">
                <Icon className="h-6 w-6 text-white/80 transition-transform duration-300 group-hover:-translate-y-0.5" />
                <h3 className="mt-5 text-lg font-medium tracking-tight">{title}</h3>
                <p className="mt-2 text-[15px] leading-relaxed text-white/55">{body}</p>
              </div>
            ))}
          </div>
        </section>

        <section id="how" className="mx-auto max-w-6xl scroll-mt-20 px-5 pb-28">
          <h2 className="reveal text-center text-3xl font-semibold tracking-tight md:text-5xl">How it works</h2>
          <div className="mt-14 grid gap-5 md:grid-cols-3">
            {STEPS.map((s) => (
              <div key={s.n} className="reveal rounded-3xl border border-white/[0.08] bg-white/[0.02] p-7">
                <span className="font-mono text-sm text-white/35">{s.n}</span>
                <h3 className="mt-4 text-xl font-medium tracking-tight">{s.title}</h3>
                <p className="mt-2 text-[15px] leading-relaxed text-white/55">{s.body}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="reveal mx-auto max-w-4xl px-5 pb-28 text-center">
          <h2 className="text-balance text-4xl font-semibold tracking-tight md:text-6xl">What do you want to understand today?</h2>
          <Link to="/chat" className="mt-9 inline-flex items-center gap-2 rounded-full bg-white px-6 py-3 font-medium text-black transition-colors hover:bg-neutral-200">
            Start learning <ArrowRight className="h-4 w-4" />
          </Link>
        </section>
      </main>

      <footer className="relative border-t border-white/[0.06]">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-3 px-5 py-8 text-sm text-white/40 md:flex-row">
          <Brand size={22} textClass="text-[15px]" />
          <p>Animated with Manim. Free and open source.</p>
          <a href="https://github.com/Swastikkkkk/lerno" target="_blank" rel="noreferrer" className="transition-colors hover:text-white">GitHub</a>
        </div>
      </footer>
    </div>
  );
}
