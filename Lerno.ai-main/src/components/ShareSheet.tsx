import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Link } from "react-router-dom";
import { Check, Copy, Mail, Share2, X } from "lucide-react";
import { FaWhatsapp } from "react-icons/fa";
import { SiGmail, SiTelegram, SiX } from "react-icons/si";
import { setShared } from "@/lib/lessons";

type Props = { open: boolean; onClose: () => void; lessonId: string | null; title: string; signedIn: boolean; scenes: number };

/** Share a whole lesson series: turns on its public link, then WhatsApp, Gmail, email, Telegram, X or copy. */
export default function ShareSheet({ open, onClose, lessonId, title, signedIn, scenes }: Props) {
  const [state, setState] = useState<"idle" | "busy" | "ready" | "error">("idle");
  const [copied, setCopied] = useState(false);
  const url = lessonId ? `${window.location.origin}/s/${lessonId}` : "";
  const text = `${title}: a ${scenes}-part animated lesson on Xplainr`;

  useEffect(() => {
    if (!open || !lessonId || state === "ready") return;
    setState("busy");
    setShared(lessonId, true).then(() => setState("ready")).catch(() => setState("error"));
  }, [open, lessonId]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const copy = async () => {
    await navigator.clipboard.writeText(url).catch(() => {});
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  };
  const enc = encodeURIComponent;
  const targets = [
    { name: "WhatsApp", icon: FaWhatsapp, href: `https://wa.me/?text=${enc(`${text}\n${url}`)}` },
    { name: "Gmail", icon: SiGmail, href: `https://mail.google.com/mail/?view=cm&fs=1&su=${enc(title)}&body=${enc(`${text}\n\n${url}`)}` },
    { name: "Email", icon: Mail, href: `mailto:?subject=${enc(title)}&body=${enc(`${text}\n\n${url}`)}` },
    { name: "Telegram", icon: SiTelegram, href: `https://t.me/share/url?url=${enc(url)}&text=${enc(text)}` },
    { name: "X", icon: SiX, href: `https://x.com/intent/post?text=${enc(text)}&url=${enc(url)}` },
  ];
  const canNative = typeof navigator !== "undefined" && !!navigator.share;

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="fixed inset-0 z-[200] flex items-end justify-center bg-black/70 p-4 backdrop-blur-sm sm:items-center"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
          onClick={onClose}
        >
          <motion.div
            className="w-full max-w-md rounded-3xl border border-white/10 bg-[#0c0c0d] p-6 text-white shadow-2xl"
            initial={{ y: 24, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: 24, opacity: 0 }}
            transition={{ type: "spring", stiffness: 380, damping: 32 }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4">
              <div>
                <h3 className="text-lg font-semibold tracking-tight">Share this lesson</h3>
                <p className="mt-1 text-sm text-white/50">All {scenes} parts, playable by anyone with the link. Your notes stay private.</p>
              </div>
              <button onClick={onClose} className="rounded-full p-1.5 text-white/50 transition-colors hover:bg-white/10 hover:text-white" aria-label="Close">
                <X className="h-4 w-4" />
              </button>
            </div>

            {!signedIn || !lessonId ? (
              <div className="mt-6 rounded-2xl border border-white/10 bg-white/[0.03] p-4 text-sm text-white/70">
                {signedIn ? "Saving this lesson, try again in a moment." : "Sign in to save this lesson and get a link you can send."}
                {!signedIn && (
                  <Link to="/login" className="mt-3 block rounded-full bg-white py-2 text-center font-medium text-black transition-colors hover:bg-neutral-200">Sign in</Link>
                )}
              </div>
            ) : (
              <>
                <div className="mt-6 flex items-center gap-2 rounded-full border border-white/10 bg-black p-1.5 pl-4">
                  <span className="min-w-0 flex-1 truncate text-sm text-white/70">{state === "busy" ? "Creating link..." : url}</span>
                  <button
                    onClick={copy}
                    disabled={state !== "ready"}
                    className="flex shrink-0 items-center gap-1.5 rounded-full bg-white px-3.5 py-1.5 text-sm font-medium text-black transition-colors hover:bg-neutral-200 disabled:opacity-40"
                  >
                    {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                    {copied ? "Copied" : "Copy"}
                  </button>
                </div>
                {state === "error" && <p className="mt-2 text-sm text-white/60">Couldn't create the link. Check your connection and try again.</p>}
                <div className={`mt-5 grid grid-cols-5 gap-2 ${state !== "ready" ? "pointer-events-none opacity-40" : ""}`}>
                  {targets.map(({ name, icon: Icon, href }) => (
                    <a key={name} href={href} target="_blank" rel="noreferrer"
                       className="flex flex-col items-center gap-2 rounded-2xl border border-white/[0.08] py-3 text-xs text-white/70 transition-colors hover:border-white/20 hover:bg-white/[0.04] hover:text-white">
                      <Icon className="h-5 w-5" />
                      {name}
                    </a>
                  ))}
                </div>
                {canNative && (
                  <button
                    onClick={() => navigator.share({ title, text, url }).catch(() => {})}
                    disabled={state !== "ready"}
                    className="mt-3 flex w-full items-center justify-center gap-2 rounded-full border border-white/10 py-2.5 text-sm text-white/80 transition-colors hover:bg-white/[0.04] disabled:opacity-40"
                  >
                    <Share2 className="h-4 w-4" /> More options
                  </button>
                )}
              </>
            )}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
