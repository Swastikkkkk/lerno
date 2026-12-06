import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Check, Pause, Play, X } from "lucide-react";
import { TbMicrophone } from "react-icons/tb";
import { API_URL, VOICES, VOICE_ASK_EVENT, VOICE_CLOSED_EVENT, VOICE_EVENT, getVoice, setVoice } from "@/lib/api";

/** Pill showing the narrator; opens a dialog with 2 female and 2 male voices, each with a short preview. */
export default function VoicePicker({ className = "", label = false, listen = false }: { className?: string; label?: boolean; listen?: boolean }) {
  const [open, setOpenState] = useState(false);
  const [first, setFirst] = useState(false);
  const setOpen = (v: boolean) => {
    setOpenState(v);
    if (!v) {
      setFirst(false);
      window.dispatchEvent(new CustomEvent(VOICE_CLOSED_EVENT));
    }
  };
  useEffect(() => {
    if (!listen) return;
    const on = () => { setFirst(true); setOpenState(true); };
    window.addEventListener(VOICE_ASK_EVENT, on);
    return () => window.removeEventListener(VOICE_ASK_EVENT, on);
  }, [listen]);
  const [voice, setVoiceState] = useState(getVoice());
  const [playing, setPlaying] = useState<string | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    const on = (e: Event) => setVoiceState((e as CustomEvent<string>).detail);
    window.addEventListener(VOICE_EVENT, on);
    return () => window.removeEventListener(VOICE_EVENT, on);
  }, []);
  useEffect(() => {
    if (!open) {
      audio.current?.pause();
      setPlaying(null);
      return;
    }
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  const preview = async (id: string, name: string) => {
    audio.current?.pause();
    if (playing === id) return setPlaying(null);
    setPlaying(id);
    try {
      const r = await fetch(`${API_URL}/tts`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: `Hi, I'm ${name}. Let's understand this one step at a time.`, lang: "en-IN", voice: id }),
      });
      const { audio_url } = await r.json();
      const a = new Audio(/^https?:/.test(audio_url) ? audio_url : `${API_URL}${audio_url}`);
      audio.current = a;
      a.onended = () => setPlaying(null);
      await a.play();
    } catch {
      setPlaying(null);
    }
  };

  const current = VOICES.find((v) => v.id === voice) ?? VOICES[2];

  return (
    <>
      <button
        onClick={() => setOpen(true)}
        className={`flex items-center gap-2 rounded-full border border-white/10 bg-neutral-900 px-4 py-2 text-sm text-neutral-200 transition-colors hover:border-white/25 hover:text-white ${className}`}
        title="Narrator voice"
      >
        <TbMicrophone className="h-4 w-4" />
        {label ? `Voice: ${current.name}` : <><span className="hidden sm:inline">Voice:&nbsp;</span>{current.name}</>}
      </button>

      <AnimatePresence>
        {open && (
          <motion.div
            className="fixed inset-0 z-[200] flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            onClick={() => setOpen(false)}
          >
            <motion.div
              initial={{ opacity: 0, y: 16, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 8, scale: 0.98 }}
              transition={{ type: "spring", stiffness: 380, damping: 32 }}
              className="w-full max-w-md rounded-2xl border border-white/10 bg-neutral-950 p-6 text-white shadow-2xl"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex items-start justify-between">
                <div>
                  <h3 className="text-lg font-semibold">{first ? "Pick a voice for your lesson" : "Choose your narrator"}</h3>
                  <p className="mt-1 text-sm text-neutral-400">
                    {first ? "Tap play to hear each one. You can change it anytime from the Voice button." : "Used for new lessons and for playback. Tap play to hear each one."}
                  </p>
                </div>
                <button onClick={() => setOpen(false)} className="text-neutral-400 hover:text-white" aria-label="Close">
                  <X className="h-5 w-5" />
                </button>
              </div>
              {(["Female", "Male"] as const).map((g) => (
                <div key={g} className="mt-5">
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-white/35">{g}</p>
                  <div className="grid grid-cols-2 gap-2">
                    {VOICES.filter((v) => v.gender === g).map((v) => {
                      const active = v.id === voice;
                      return (
                        <div
                          key={v.id}
                          className={`flex items-center justify-between rounded-xl border px-3 py-3 transition-colors ${
                            active ? "border-white/40 bg-white/10" : "border-white/[0.08] bg-white/[0.02] hover:border-white/20"
                          }`}
                        >
                          <button onClick={() => { setVoice(v.id); setOpen(false); }} className="min-w-0 flex-1 text-left">
                            <span className="flex items-center gap-1.5 text-[15px] font-medium">
                              {v.name} {active && <Check className="h-3.5 w-3.5" />}
                            </span>
                            <span className="block truncate text-xs text-neutral-500">{v.note}</span>
                          </button>
                          <button
                            onClick={() => preview(v.id, v.name)}
                            className="ml-2 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-white/10 text-white/70 transition-colors hover:bg-white/10 hover:text-white"
                            aria-label={`Preview ${v.name}`}
                          >
                            {playing === v.id ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
                          </button>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
