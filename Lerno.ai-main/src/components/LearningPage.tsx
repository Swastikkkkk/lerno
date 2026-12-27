import React, { useState, useEffect, useRef } from "react";
import AIChatbot from "./AIChatbot";
import { HoverBorderGradient } from "@/ui/hover-border-gradient";
import { AnimatedShinyText } from "@/ui/animated-shiny-text";
import { cn } from "@/lib/utils";
import { useLocation, useParams, useSearchParams } from "react-router-dom";
import { createLesson, getLesson, getSharedLesson, persistVideos, updateLesson } from "@/lib/lessons";
import { useAuth } from "@/lib/auth";
import { Link } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import { mediaUrl, speak, stopSpeaking, translate, getLang, getJob, getVoice, isSceneReady, LANG_EVENT, VOICE_EVENT, type Scene } from "@/lib/api";
import LanguagePicker from "./LanguagePicker";
import ShareSheet from "./ShareSheet";
import VoicePicker from "./VoicePicker";
import { Share2 } from "lucide-react";
import LessonPlayer from "./LessonPlayer";

type PageProps = { scenes?: Scene[]; lessonId?: string | null; initialNotes?: string; live?: boolean; shared?: boolean; title?: string };

const LearningPage = ({ scenes, lessonId = null, initialNotes = "", live = false, shared = false, title = "" }: PageProps) => {
  const { user: me } = useAuth();
  const [shareOpen, setShareOpen] = useState(false);
  const location = useLocation();
  const { user } = useAuth();
  const [tab, setTab] = useState<"narration" | "scenes" | "notes">("narration");
  const [autoNext, setAutoNext] = useState(true);
  const [notes, setNotes] = useState(initialNotes);
  const [saved, setSaved] = useState<"idle" | "saving" | "saved">("idle");
  useEffect(() => {
    if (!lessonId || notes === initialNotes) return;
    setSaved("saving");
    const t = window.setTimeout(() => {
      updateLesson(lessonId, { notes }).then(() => setSaved("saved")).catch(() => setSaved("idle"));
    }, 700);
    return () => window.clearTimeout(t);
  }, [notes]); // eslint-disable-line react-hooks/exhaustive-deps
  const [murfError] = useState<string | null>(null);

  const FetchData: Scene[] = scenes || location.state?.responseData || [
    {
      scene_number: 1,
      video_url: null,
      title: "Introduction to Vectors",
      assessment: {
        multiple_choice: {
          question: "What is the primary purpose of vectors in computing?",
          choices: [
            "A. Data storage only",
            "B. Mathematical operations and graphics",
            "C. Text processing",
            "D. Audio manipulation",
          ],
          correct_index: 1,
        },
      },
      narration:
        "Vectors are a fundamental concept in computing, especially in graphics programming and mathematical operations.",
    },
  ];

  const [selectedAnswerIndex, setSelectedAnswerIndex] = useState<number | null>(
    null
  );
  const [hasAnswered, setHasAnswered] = useState(false);
  const [currentSlideIndex, setCurrentSlideIndex] = useState(0);

  const currentSlide = FetchData[currentSlideIndex] || FetchData[0];
  const [lang, setLangState] = useState(getLang());
  const [voice, setVoiceState] = useState(getVoice());
  useEffect(() => {
    const on = (e: Event) => setVoiceState((e as CustomEvent<string>).detail);
    window.addEventListener(VOICE_EVENT, on);
    return () => window.removeEventListener(VOICE_EVENT, on);
  }, []);
  useEffect(() => {
    const on = (e: Event) => setLangState((e as CustomEvent<string>).detail);
    window.addEventListener(LANG_EVENT, on);
    return () => window.removeEventListener(LANG_EVENT, on);
  }, []);

  // Text for the current slide in the chosen language (Murf translate, English passes through).
  const mc = currentSlide.assessment.multiple_choice;
  const [shown, setShown] = useState({ key: "", title: currentSlide.title, narration: currentSlide.narration, question: mc.question, choices: mc.choices });
  const ready = isSceneReady(currentSlide) || !live;
  const slideKey = `${lang}|${voice}|${currentSlideIndex}|${currentSlide.title}|${currentSlide.narration?.length || 0}|${ready}`;
  useEffect(() => {
    let live = true;
    const src = [currentSlide.title, currentSlide.narration, mc.question, ...mc.choices];
    translate(src, lang).then((t) => {
      if (live) setShown({ key: slideKey, title: t[0], narration: t[1], question: t[2], choices: t.slice(3) });
    });
    return () => { live = false; };
  }, [slideKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const answer = shown.choices;
  const question = shown.question;
  const correctAnswerIndex =
    currentSlide.assessment.multiple_choice.correct_index;

  function handleAnswerClick(currIndex: number) {
    setSelectedAnswerIndex(currIndex);
    setHasAnswered(true);
  }

  const total = FetchData.length;
  const nextReady = currentSlideIndex < total - 1 && isSceneReady(FetchData[currentSlideIndex + 1]);
  const atEnd = currentSlideIndex >= total - 1 && !live;

  function goTo(i: number) {
    if (i < 0 || i >= total || i === currentSlideIndex) return;
    setDirection(i > currentSlideIndex ? 1 : -1);
    setCurrentSlideIndex(i);
    setSelectedAnswerIndex(null);
    setHasAnswered(false);
  }

  function handleNextSlide() {
    if (currentSlideIndex < total - 1) goTo(currentSlideIndex + 1);
  }

  const slideVariants = {
    hidden: (direction: number) => ({
      x: direction > 0 ? 300 : -300,
      opacity: 0,
    }),
    visible: {
      x: 0,
      opacity: 1,
      transition: {
        type: "spring",
        stiffness: 300,
        damping: 30,
      },
    },
    exit: (direction: number) => ({
      x: direction > 0 ? -300 : 300,
      opacity: 0,
      transition: {
        duration: 0.2,
      },
    }),
  };

  const [direction, setDirection] = useState(1);

  function animatedNextSlide() {
    handleNextSlide();
  }

  const [narration, setNarration] = useState<HTMLAudioElement | null>(null);
  // Narration: Murf through the backend, browser voice as a fallback.
  useEffect(() => {
    const signal = { cancelled: false };
    let audio: HTMLAudioElement | null = null;
    setNarration(null);
    if (shown.key === slideKey && shown.narration && ready) {
      speak(shown.narration, signal, lang, currentSlide.audio_url, currentSlide.voice).then((a) => {
        if (signal.cancelled) stopSpeaking(a);
        else { audio = a; setNarration(a); }
      });
    }
    return () => {
      signal.cancelled = true;
      stopSpeaking(audio);
    };
  }, [shown.key, shown.narration]); // eslint-disable-line react-hooks/exhaustive-deps

  // one continuous lesson: when the narration ends, move on to the next scene once it is ready
  const [waitingNext, setWaitingNext] = useState(false);
  useEffect(() => {
    setWaitingNext(false);
    if (!narration || !autoNext) return;
    const onEnd = () => setWaitingNext(true);
    narration.addEventListener("ended", onEnd);
    return () => narration.removeEventListener("ended", onEnd);
  }, [narration, autoNext]);
  useEffect(() => {
    if (waitingNext && nextReady) {
      const t = window.setTimeout(() => { setWaitingNext(false); handleNextSlide(); }, 1200);
      return () => window.clearTimeout(t);
    }
  }, [waitingNext, nextReady]); // eslint-disable-line react-hooks/exhaustive-deps

  const chapters = FetchData.reduce<{ name: string; items: { s: Scene; i: number }[] }[]>((acc, s, i) => {
    const name = s.chapter || "";
    if (!acc.length || acc[acc.length - 1].name !== name) acc.push({ name, items: [] });
    acc[acc.length - 1].items.push({ s, i });
    return acc;
  }, []);

  return (
    <div className="flex flex-col items-center w-full min-h-screen md:h-screen md:overflow-hidden bg-black p-4 md:p-6">
      <div className="z-10 flex flex-col md:flex-row items-center gap-3 mb-4 md:mb-5 shrink-0 w-full max-w-6xl justify-center relative">
        <div
          className={cn(
            "group rounded-full border border-black/5 bg-neutral-900 text-base transition-all ease-in hover:cursor-pointer hover:bg-neutral-800 shadow-lg max-w-[calc(100%-6rem)] md:max-w-[55%]"
          )}
        >
          <AnimatedShinyText className="inline-flex items-center justify-center px-5 md:px-6 py-2.5 font-medium text-base md:text-lg text-center transition ease-out">
            <AnimatePresence mode="wait">
              <motion.span
                key={currentSlideIndex}
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -20 }}
                transition={{ duration: 0.3 }}
              >
                <span className="mr-2 text-white/40">{currentSlideIndex + 1}/{total}</span>{shown.title}
              </motion.span>
            </AnimatePresence>
          </AnimatedShinyText>
        </div>
        <div className="flex items-center gap-2 md:absolute md:right-0">
          {!shared && (
            <button
              onClick={() => setShareOpen(true)}
              className="flex items-center gap-1.5 rounded-full border border-white/10 bg-neutral-900 px-3.5 py-2 text-sm text-white/80 transition-colors hover:bg-neutral-800 hover:text-white"
            >
              <Share2 className="h-4 w-4" /> Share
            </button>
          )}
          <VoicePicker />
          <LanguagePicker />
        </div>
      </div>
      <ShareSheet
        open={shareOpen}
        onClose={() => setShareOpen(false)}
        lessonId={lessonId}
        title={title || FetchData[0]?.title || "Lesson"}
        signedIn={!!me}
        scenes={FetchData.length}
      />
      <AnimatePresence mode="wait" custom={direction}>
        <motion.div
          key={currentSlideIndex}
          custom={direction}
          variants={slideVariants}
          initial="hidden"
          animate="visible"
          exit="exit"
          className="grid grid-cols-1 md:grid-cols-3 md:grid-rows-[minmax(0,3fr)_minmax(0,2fr)] gap-4 md:gap-5 w-full max-w-6xl md:flex-1 md:min-h-0"
        >
          {/* Box 1: Video */}
          <div className="relative group overflow-hidden rounded-xl border border-white/10 md:col-span-2 h-72 md:h-full md:min-h-0 bg-zinc-900/50 backdrop-blur-sm transition-all duration-300 hover:border-white/30 hover:bg-zinc-900/70">

            <div className="absolute inset-0 bg-grid-white/[0.02] bg-[size:20px_20px]"></div>
            <div className="h-full w-full flex items-center justify-center p-2">
              <LessonPlayer
                src={mediaUrl(currentSlide.video_url)}
                audio={narration}
                captions={shown.narration}
                emptyText={!isSceneReady(currentSlide) && live
                  ? "Rendering this scene. It will appear here in a moment."
                  : location.state?.responseData || scenes
                  ? "This scene's animation couldn't be rendered, but the narration and quiz still work."
                  : "Start from the home page to generate a lesson."}
              />
            </div>
            <div className="absolute inset-0 pointer-events-none border border-white/5 rounded-xl"></div>
          </div>

          {/* Narration Box */}
          <div className="relative group overflow-hidden rounded-xl border border-white/10 p-6 h-72 md:h-full md:min-h-0 bg-zinc-900/50 backdrop-blur-sm transition-all duration-300 hover:border-white/30 hover:bg-zinc-900/70">
            <div className="absolute inset-0 bg-white/[0.02] opacity-0 group-hover:opacity-100 transition-opacity duration-500"></div>
            <div className="absolute inset-0 bg-grid-white/[0.02] bg-[size:20px_20px]"></div>
            <div className="relative z-10 h-full flex flex-col">
              <div className="flex items-center gap-2 mb-3">
                <div className="w-8 h-8 rounded-full bg-white/10 flex items-center justify-center">
                  <svg
                    xmlns="http://www.w3.org/2000/svg"
                    fill="none"
                    viewBox="0 0 24 24"
                    strokeWidth={1.5}
                    stroke="currentColor"
                    className="w-4 h-4"
                  >
                    <path
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      d="M19.114 5.636a9 9 0 0 1 0 12.728M16.463 8.288a5.25 5.25 0 0 1 0 7.424M6.75 8.25l4.72-4.72a.75.75 0 0 1 1.28.53v15.88a.75.75 0 0 1-1.28.53l-4.72-4.72H4.51c-.88 0-1.704-.507-1.938-1.354A9.009 9.009 0 0 1 2.25 12c0-.83.112-1.633.322-2.396C2.806 8.756 3.63 8.25 4.51 8.25H6.75Z"
                    />
                  </svg>
                </div>
                <div className="flex items-center gap-1 rounded-full bg-white/[0.05] p-0.5">
                  {(shared ? (["narration", "scenes"] as const) : (["narration", "scenes", "notes"] as const)).map((t) => (
                    <button
                      key={t}
                      onClick={() => setTab(t)}
                      className={`rounded-full px-3 py-1 text-sm capitalize transition-colors ${tab === t ? "bg-white text-black" : "text-white/70 hover:text-white"}`}
                    >
                      {t}
                    </button>
                  ))}
                </div>
                {tab === "notes" && lessonId && (
                  <span className="ml-auto text-xs text-white/40">{saved === "saving" ? "Saving..." : saved === "saved" ? "Saved" : ""}</span>
                )}
              </div>
              {tab === "notes" ? (
                lessonId ? (
                  <textarea
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="Write your notes for this lesson. They save automatically."
                    className="flex-grow resize-none rounded-lg border border-white/10 bg-black/30 p-3 text-sm leading-relaxed text-white/90 placeholder-white/30 focus:outline-none focus:ring-1 focus:ring-white/20"
                  />
                ) : (
                  <div className="flex flex-grow flex-col items-center justify-center gap-3 text-center text-sm text-white/60">
                    {user ? "Notes are available on lessons you create while signed in." : "Sign in to take notes and keep this lesson in your sidebar."}
                    {!user && <Link to="/login" className="rounded-full bg-white px-4 py-1.5 font-medium text-black hover:bg-neutral-200">Sign in</Link>}
                  </div>
                )
              ) : tab === "scenes" ? (
                <div className="flex-grow overflow-y-auto pr-1 text-sm">
                  {chapters.map((c, ci) => (
                    <div key={ci} className="mb-3">
                      {c.name && <p className="mb-1 px-2 text-[11px] font-semibold uppercase tracking-wide text-white/35">{c.name}</p>}
                      {c.items.map(({ s: sc, i }) => {
                        const ready = isSceneReady(sc);
                        return (
                          <button
                            key={i}
                            onClick={() => goTo(i)}
                            className={`flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left transition-colors ${i === currentSlideIndex ? "bg-white/10 text-white" : "text-white/65 hover:bg-white/[0.05] hover:text-white"}`}
                          >
                            <span className="w-5 shrink-0 text-right text-xs text-white/35">{i + 1}</span>
                            <span className="truncate">{sc.title}</span>
                            {!ready && <span className="ml-auto h-3 w-3 shrink-0 animate-spin rounded-full border border-white/20 border-t-white/70" />}
                          </button>
                        );
                      })}
                    </div>
                  ))}
                </div>
              ) : (<>
              <motion.div
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                transition={{ duration: 0.5, delay: 0.2 }}
                className="flex-grow overflow-y-auto pr-2 text-white/70 [scrollbar-color:rgba(255,255,255,0.18)_transparent] [scrollbar-width:thin]"
              >
                <p>{shown.narration}</p>
                {murfError && (
                  <div style={{ color: "#F87171", marginTop: "8px" }}>
                    {murfError}
                  </div>
                )}
              </motion.div>
              </>)}
              <div className="pt-4 flex items-center justify-between gap-3 shrink-0">
              <label className="flex cursor-pointer items-center gap-2 text-xs text-white/50">
                <input type="checkbox" checked={autoNext} onChange={(e) => setAutoNext(e.target.checked)} className="accent-white" />
                Autoplay next
              </label>
              <HoverBorderGradient
                containerClassName={`rounded-full ${
                  (!nextReady || atEnd) && "opacity-50 pointer-events-none"
                }`}
                as="button"
                className="bg-black text-white flex items-center space-x-2 px-6 py-3"
                onClick={animatedNextSlide}
              >
                <span>{atEnd ? "Lesson complete" : nextReady ? "Next scene" : currentSlideIndex < total - 1 ? "Rendering next..." : "Next scene"}</span>
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  fill="none"
                  viewBox="0 0 24 24"
                  strokeWidth={1.5}
                  stroke="currentColor"
                  className="w-5 h-5"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M13.5 4.5 21 12m0 0-7.5 7.5M21 12H3"
                  />
                </svg>
              </HoverBorderGradient>
              </div>
            </div>
            <div className="absolute -inset-px bg-white/[0.03] rounded-xl opacity-0 group-hover:opacity-100 blur-xl transition-opacity duration-500"></div>
          </div>
          {/* Box 2: MCQ Question & Answers */}
          <div className="relative group overflow-hidden rounded-xl border border-white/10 md:col-span-2 p-5 min-h-[18rem] md:min-h-0 md:h-full bg-zinc-900/50 backdrop-blur-sm transition-all duration-300 hover:border-white/30 hover:bg-zinc-900/70">
            <div className="absolute inset-0 bg-white/[0.02] opacity-0 group-hover:opacity-100 transition-opacity duration-500"></div>
            <div className="absolute inset-0 bg-grid-white/[0.02] bg-[size:20px_20px]"></div>
            <div className="relative z-10 flex flex-col h-full">
              <h3 className="text-lg font-medium text-white mb-2">Question</h3>
              <p className="text-white/80 mb-4">{question}</p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 content-start flex-grow min-h-0 overflow-y-auto pr-1">
                {answer.map((info: string, index: number) => (
                  <motion.button
                    initial={{ opacity: 0, y: 20 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{
                      duration: 0.3,
                      delay: index * 0.1,
                    }}
                    className={`w-full h-full text-left px-4 py-3 text-sm rounded-lg border ${
                      selectedAnswerIndex === index &&
                      correctAnswerIndex === index
                        ? "bg-green-500/30 border-green-500/50 text-white"
                        : selectedAnswerIndex === index
                        ? "bg-red-500/30 border-red-500/50 text-white"
                        : "bg-white/5 border-white/10 text-white/70 hover:bg-white/10 hover:border-white/20"
                    } transition-all duration-200 ${
                      hasAnswered && "cursor-default"
                    }`}
                    onClick={() => !hasAnswered && handleAnswerClick(index)}
                    key={index}
                    disabled={hasAnswered}
                  >
                    {info}
                  </motion.button>
                ))}
              </div>
            </div>
            <div className="absolute -inset-px bg-white/[0.03] rounded-xl opacity-0 group-hover:opacity-100 blur-xl transition-opacity duration-500"></div>
          </div>
          {/* Box 3: AI Chatbot */}
          <div className="md:col-span-1 h-96 md:h-full md:min-h-0">
            <AIChatbot
              lessonTitle={currentSlide.title}
              lessonContent={currentSlide.narration}
              currentQuestion={mc.question}
            />
          </div>
        </motion.div>
      </AnimatePresence>
    </div>
  );
};

/** /learning?id=... loads a saved lesson; /learning with router state shows a fresh one and keeps polling it
 * while the remaining scenes render, then saves it for signed-in users. */
export default function LearningRoute() {
  const [params] = useSearchParams();
  const location = useLocation();
  const { user } = useAuth();
  const jobId = location.state?.jobId as string | undefined;
  const [savedId, setSavedId] = useState<string | null>(null);
  const id = params.get("id") || location.state?.lessonId || savedId || null;
  const fresh = location.state?.responseData as Scene[] | undefined;
  const [liveScenes, setLiveScenes] = useState<Scene[] | undefined>(fresh);
  const [live, setLive] = useState(!!jobId);
  const [data, setData] = useState<{ scenes: Scene[]; notes: string } | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!jobId) return;
    let stop = false;
    (async () => {
      while (!stop) {
        try {
          const j = await getJob(jobId);
          if (stop) return;
          setLiveScenes(j.scenes);
          if (j.status === "done" || j.status === "error") {
            setLive(false);
            if (j.status === "done" && user) {
              try {
                const topic = j.topic || location.state?.query || j.scenes[0]?.title || "Lesson";
                const lid = await createLesson(location.state?.query || topic, topic, j.scenes, getLang(), user.id);
                setSavedId(lid);
                window.history.replaceState(window.history.state, "", `/learning?id=${lid}`);
                persistVideos(lid, user.id, j.scenes).catch(() => {});
              } catch { /* still playable without saving */ }
            }
            return;
          }
        } catch { /* keep polling through network blips */ }
        await new Promise((r) => setTimeout(r, 3000));
      }
    })();
    return () => { stop = true; };
  }, [jobId]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    setData(null);
    setFailed(false);
    if (!id || fresh || jobId) return;
    getLesson(id).then((l) => (l ? setData({ scenes: l.scenes, notes: l.notes }) : setFailed(true))).catch(() => setFailed(true));
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (jobId || fresh) {
    return <LearningPage key={jobId || "fresh"} scenes={liveScenes} lessonId={savedId} live={live} title={location.state?.topic} />;
  }
  if (id && !data) {
    return (
      <div className="flex h-screen items-center justify-center bg-black text-white/60">
        {failed ? "This lesson isn't available. Sign in with the account that made it." : <span className="h-6 w-6 animate-spin rounded-full border-2 border-white/20 border-t-white" />}
      </div>
    );
  }
  return <LearningPage key={id || "fresh"} scenes={data?.scenes} lessonId={id} initialNotes={data?.notes || ""} />;
}


/** /s/:id: a lesson someone shared. Anyone can watch it; notes are not included. */
export function SharedLessonRoute() {
  const { id } = useParams();
  const [data, setData] = useState<{ scenes: Scene[]; title: string } | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!id) return;
    getSharedLesson(id).then((l) => (l ? setData({ scenes: l.scenes, title: l.title }) : setFailed(true))).catch(() => setFailed(true));
  }, [id]);
  if (!data) {
    return (
      <div className="flex h-screen flex-col items-center justify-center gap-4 bg-black px-6 text-center text-white/60">
        {failed ? (
          <>
            <p>This lesson isn't shared, or the link is wrong.</p>
            <Link to="/chat" className="rounded-full bg-white px-5 py-2 text-sm font-medium text-black">Make your own lesson</Link>
          </>
        ) : (
          <span className="h-6 w-6 animate-spin rounded-full border-2 border-white/20 border-t-white" />
        )}
      </div>
    );
  }
  return (
    <div className="relative">
      <LearningPage key={id} scenes={data.scenes} shared title={data.title} />
      <Link to="/chat" className="fixed bottom-5 left-1/2 z-50 -translate-x-1/2 rounded-full border border-white/10 bg-black/80 px-4 py-2 text-sm text-white/80 backdrop-blur transition-colors hover:text-white">
        Shared with Xplainr. Make your own lesson
      </Link>
    </div>
  );
}
