import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, Sparkles, X } from "lucide-react";

type Props = {
  open: boolean;
  prompt: string;
  question?: string;
  options: string[];
  onPick: (text: string) => void;
};

/** Shown when a request is too broad: pick one of the suggested angles, write your own, or go with what you typed. */
export default function ClarifyDialog({ open, prompt, question, options, onPick }: Props) {
  const [own, setOwn] = useState("");
  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="fixed inset-0 z-[210] flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
        >
          <motion.div
            initial={{ opacity: 0, y: 16, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 8, scale: 0.98 }}
            transition={{ type: "spring", stiffness: 380, damping: 32 }}
            className="w-full max-w-lg rounded-2xl border border-white/10 bg-neutral-950 p-6 text-white shadow-2xl"
          >
            <div className="flex items-start justify-between gap-4">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-white/35">“{prompt}”</p>
                <h3 className="mt-1 text-lg font-semibold">{question || "What should the lesson focus on?"}</h3>
              </div>
              <button onClick={() => onPick(prompt)} className="text-neutral-400 hover:text-white" aria-label="Close">
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="mt-5 space-y-2">
              {options.map((o) => (
                <button
                  key={o}
                  onClick={() => onPick(o)}
                  className="group flex w-full items-center justify-between gap-3 rounded-xl border border-white/[0.08] bg-white/[0.02] px-4 py-3 text-left text-[15px] transition-colors hover:border-white/25 hover:bg-white/[0.06]"
                >
                  <span className="flex items-center gap-2.5">
                    <Sparkles className="h-4 w-4 shrink-0 text-white/40 group-hover:text-white" />
                    {o}
                  </span>
                  <ArrowRight className="h-4 w-4 shrink-0 text-white/30 group-hover:text-white" />
                </button>
              ))}
            </div>
            <form
              className="mt-3 flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (own.trim()) onPick(own.trim());
              }}
            >
              <input
                value={own}
                onChange={(e) => setOwn(e.target.value)}
                placeholder="Or describe exactly what you want to see"
                className="min-w-0 flex-1 rounded-xl border border-white/10 bg-neutral-900 px-4 py-2.5 text-sm text-white outline-none placeholder:text-white/30 focus:border-white/30"
              />
              <button type="submit" className="rounded-xl bg-white px-4 text-sm font-medium text-black disabled:opacity-40" disabled={!own.trim()}>
                Go
              </button>
            </form>
            <button onClick={() => onPick(prompt)} className="mt-4 w-full text-center text-sm text-white/45 hover:text-white">
              Just make it as typed
            </button>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
