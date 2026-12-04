import React, { useState } from "react";
import { PlaceholdersAndVanishInput } from "./PlaceholdersAndVanishInput";
import { SparklesCore } from "../ui/sparkles";
import { useNavigate } from "react-router-dom";
import { startLesson, waitForFirstScene } from "@/lib/api";
import LanguagePicker from "./LanguagePicker";
import { MultiStepLoader } from "@/ui/multi-step-loader";

const LENGTHS = [
  { value: 0, label: "Auto", hint: "Picks the length: a full walkthrough for one topic, every topic for a syllabus" },
  { value: 3, label: "3 scenes", hint: "Quick overview, about a minute" },
  { value: 6, label: "6", hint: "Explanation plus worked examples" },
  { value: 10, label: "10", hint: "Deep dive with examples and numericals" },
  { value: 20, label: "20", hint: "Long lesson, around 10 minutes" },
  { value: 40, label: "40", hint: "One-shot for a full syllabus, around 20 minutes" },
];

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

  const onSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!inputValue.trim()) return;
    setIsLoading(true);
    setError("");
    setStage("Writing the lesson");

    try {
      const jobId = await startLesson(inputValue, length);
      const job = await waitForFirstScene(jobId, (j) => setStage(j.stage));
      navigate("/learning", { state: { query: inputValue, topic: job.topic, responseData: job.scenes, jobId } });
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: { message?: string } | string } } })?.response?.data?.detail;
      const msg = typeof detail === "string" ? detail : detail?.message;
      setError(msg || (err instanceof Error ? err.message : "Something went wrong. Try again."));
      setIsLoading(false);
    }
  };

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
          particleDensity={100}
          className="w-full h-full"
          particleColor="#FFFFFF"
        />
      </div>
      <h2 className="mb-10 text-md text-center sm:text-5xl text-white ">
        What do you want to learn?
      </h2>
      <PlaceholdersAndVanishInput
        placeholders={placeholders}
        onChange={handleChange}
        onSubmit={onSubmit}
      />

      <div className="relative z-10 mt-5 flex flex-wrap items-center justify-center gap-1 rounded-full border border-white/10 bg-white/[0.04] p-1 backdrop-blur">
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
