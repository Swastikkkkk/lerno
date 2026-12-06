import gsap from "gsap";
import { SplitText } from "gsap/SplitText";
import { useGSAP } from "@gsap/react";
import React, { useEffect, useRef, useState } from "react";
import { PlaceholdersAndVanishInput } from "./PlaceholdersAndVanishInput";
import { SparklesCore } from "../ui/sparkles";
import { useLocation, useNavigate } from "react-router-dom";
import { askVoice, clarifyPrompt, startLesson, waitForFirstScene } from "@/lib/api";
import ClarifyDialog from "./ClarifyDialog";
import VoicePicker from "./VoicePicker";
import LanguagePicker from "./LanguagePicker";
import { MultiStepLoader } from "@/ui/multi-step-loader";
gsap.registerPlugin(SplitText, useGSAP);

const LENGTHS = [
  { value: 0, label: "Auto", hint: "Picks the length: a full walkthrough for one topic, every topic for a syllabus" },
  { value: 3, label: "3 scenes", hint: "Quick overview, about a minute" },
  { value: 6, label: "6", hint: "Explanation plus worked examples" },
  { value: 10, label: "10", hint: "Deep dive with examples and numericals" },
  { value: 20, label: "20", hint: "Long lesson, around 10 minutes" },
  { value: 40, label: "40", hint: "One-shot for a full syllabus, around 20 minutes" },
];

const EXAMPLES = ["LeetCode 1: Two Sum", "Linked list insertion", "Dijkstra's algorithm", "Ohm's law with numericals"];

export default function PlaceholdersAndVanishInputDemo() {
  const navigate = useNavigate();
  const [length, setLength] = useState(0);
  const [inputValue, setInputValue] = React.useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [stage, setStage] = useState("");
  const [error, setError] = useState("");

  const placeholders = [
    "LeetCode 3: Longest Substring Without Repeating Characters",
    "Explain linked lists with examples",
    "Paste your whole syllabus for a one-shot lesson",
    "Ohm's law with solved numericals",
    "How does a binary search tree find a number?",
  ];
  const loadingStates = [
    { text: "Planning the lesson" },
    { text: "Writing the first scenes" },
    { text: "Animating scene 1" },
    { text: "The rest keep rendering while you watch" },
  ];

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setInputValue(e.target.value);
  };

  const [clar, setClar] = useState<{ prompt: string; question?: string; options: string[] } | null>(null);
  const pick = useRef<((t: string) => void) | null>(null);

  const generate = async (text: string) => {
    if (!text.trim() || isLoading) return;
    setInputValue(text);
    await askVoice();
    setIsLoading(true);
    setError("");
    setStage("Understanding your request");
    const c = await clarifyPrompt(text);
    if (!c.specific && c.options?.length) {
      text = await new Promise<string>((resolve) => {
        pick.current = resolve;
        setClar({ prompt: text, question: c.question, options: c.options || [] });
      });
      setClar(null);
      setInputValue(text);
    }
    setStage("Writing the lesson");

    try {
      const jobId = await startLesson(text, length);
      const job = await waitForFirstScene(jobId, (j) => setStage(j.stage));
      navigate("/learning", { state: { query: text, topic: job.topic, responseData: job.scenes, jobId } });
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: { message?: string } | string } } })?.response?.data?.detail;
      const msg = typeof detail === "string" ? detail : detail?.message;
      setError(msg || (err instanceof Error ? err.message : "Something went wrong. Try again."));
      setIsLoading(false);
    }
  };

  const onSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    generate(inputValue);
  };

  // a prompt typed on the landing page starts right away
  const location = useLocation();
  useEffect(() => {
    const p = (location.state as { prompt?: string } | null)?.prompt;
    if (p) {
      window.history.replaceState({}, "");
      generate(p);
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const heading = useRef<HTMLHeadingElement>(null);
  useGSAP(() => {
    const split = SplitText.create(heading.current, { type: "chars" });
    gsap.from(split.chars, { yPercent: 100, opacity: 0, stagger: 0.02, duration: 0.7, ease: "power3.out" });
    gsap.from(".chat-fade", { y: 14, opacity: 0, duration: 0.6, delay: 0.35, stagger: 0.08, ease: "power3.out" });
    return () => split.revert();
  });

  return (
    <div className="h-full min-h-screen relative w-full bg-black flex flex-col items-center justify-center overflow-hidden rounded-md">
      <div className="absolute top-5 right-5 z-[60]">
        <LanguagePicker />
      </div>
      <div className="w-full absolute inset-0 h-screen">
        <SparklesCore
          id="tsparticlesfullpage"
          background="transparent"
          minSize={0.6}
          maxSize={1.4}
          particleDensity={60}
          className="w-full h-full"
          particleColor="#FFFFFF"
        />
      </div>
      <h2 ref={heading} className="relative z-10 mb-3 px-4 text-center text-4xl font-semibold tracking-tight text-white sm:text-6xl">
        What do you want to learn?
      </h2>
      <p className="chat-fade relative z-10 mb-9 px-4 text-center text-base text-white/50">
        A concept, a LeetCode problem, or paste a whole syllabus.
      </p>
      <div className="chat-fade relative z-10 w-full">
        <PlaceholdersAndVanishInput
          placeholders={placeholders}
          onChange={handleChange}
          onSubmit={onSubmit}
        />
      </div>
      <div className="chat-fade relative z-10 mt-4 flex max-w-xl flex-wrap justify-center gap-2 px-4">
        {EXAMPLES.map((ex) => (
          <button key={ex} type="button" onClick={() => generate(ex)} className="rounded-full border border-white/10 px-3 py-1 text-sm text-white/55 transition-colors hover:border-white/25 hover:text-white">
            {ex}
          </button>
        ))}
      </div>

      <div className="chat-fade relative z-10 mt-7 flex flex-wrap items-center justify-center gap-1 rounded-full border border-white/10 bg-white/[0.04] p-1 backdrop-blur">
        {LENGTHS.map((o) => (
          <button
            key={o.value}
            type="button"
            onClick={() => setLength(o.value)}
            title={o.hint}
            className={`rounded-full px-3.5 py-1.5 text-sm transition-colors ${length === o.value ? "bg-white text-black" : "text-white/60 hover:text-white"}`}
          >
            {o.label}
          </button>
        ))}
      </div>
      <p className="relative z-10 mt-2 text-xs text-white/40">{LENGTHS.find((o) => o.value === length)?.hint}</p>
      <div className="relative z-10 mt-4">
        <VoicePicker label listen />
      </div>

      <ClarifyDialog
        open={!!clar}
        prompt={clar?.prompt || ""}
        question={clar?.question}
        options={clar?.options || []}
        onPick={(t) => pick.current?.(t)}
      />

      {error && !isLoading && (
        <p className="mt-6 text-sm text-red-300/90 max-w-md text-center">{error}</p>
      )}
      {isLoading && stage && (
        <p className="fixed bottom-8 left-1/2 -translate-x-1/2 z-[110] text-sm text-white/70">{stage}</p>
      )}
      {isLoading && (
        // <div className="mt-6 flex flex-col items-center">
        //   <l-ring-2
        //     size="40"
        //     stroke="5"
        //     stroke-length="0.25"
        //     bg-opacity="0.1"
        //     speed="0.8"
        //     color="white"
        //   ></l-ring-2>
        //   <p className="mt-2 text-white">
        //     Generating your learning experience...
        //   </p>
        // </div>
        <MultiStepLoader
          loadingStates={loadingStates}
          loading={isLoading}
          duration={12000}
          loop={false}
        />
      )}
    </div>
  );
}
