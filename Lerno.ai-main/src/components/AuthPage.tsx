import { useEffect, useState, type FormEvent } from "react";
import { LogoMark, Wordmark } from "./Brand";
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, ArrowRight, KeyRound, Mail, User } from "lucide-react";
import { SparklesCore } from "@/ui/sparkles";
import { db } from "@/lib/db";
import { useAuth } from "@/lib/auth";

const input =
  "w-full rounded-2xl border border-[#333] bg-[#191919]/80 py-3.5 pl-12 pr-4 text-white placeholder-gray-500 transition focus:border-gray-600 focus:outline-none focus:ring-2 focus:ring-gray-600";

const errMsg = (err: unknown) =>
  (err as { body?: { message?: string } })?.body?.message || (err instanceof Error ? err.message : "Something went wrong.");

/** Passwordless sign-in: we email a 6-digit code (InstantDB), the user types it in. */
export default function AuthPage({ mode }: { mode: "login" | "signup" }) {
  const navigate = useNavigate();
  const { user } = useAuth();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [sentTo, setSentTo] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const signup = mode === "signup";

  useEffect(() => {
    if (user) navigate("/chat", { replace: true });
  }, [user, navigate]);

  const sendCode = async (e?: FormEvent) => {
    e?.preventDefault();
    setError("");
    setBusy(true);
    try {
      const addr = email.trim().toLowerCase();
      await db.auth.sendMagicCode({ email: addr });
      setSentTo(addr);
      setCode("");
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  const verify = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const nm = name.trim();
      await db.auth.signInWithMagicCode({ email: sentTo, code: code.trim(), ...(nm ? { extraFields: { name: nm } } : {}) });
    } catch (err) {
      const msg = errMsg(err);
      setError(/invalid|expired/i.test(msg) ? "That code didn't work. Check it or send a new one." : msg);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-black p-4">
      <div className="absolute inset-0">
        <SparklesCore id="auth-sparkles" background="transparent" minSize={0.4} maxSize={1.2} particleDensity={80} className="h-full w-full" particleColor="#FFFFFF" />
      </div>

      <div className="relative z-10 w-full max-w-md">
        <div className="absolute inset-0 rounded-3xl border border-[#232323] bg-black/90 shadow-2xl backdrop-blur-sm" />
        <div className="relative p-8">
          <Link to="/" className="mx-auto mb-6 flex w-fit items-center gap-2 text-white">
            <LogoMark size={30} />
            <Wordmark className="text-lg" />
          </Link>
          <div className="mb-8 text-center">
            <h1 className="mb-2 text-3xl font-bold text-white">{signup ? "Create your account" : "Welcome back"}</h1>
            <p className="text-gray-400">{signup ? "Your lessons and notes, saved everywhere." : "Pick up where you left off."}</p>
          </div>

          {!sentTo ? (
            <form onSubmit={sendCode} className="space-y-5">
              {signup && (
                <div className="relative">
                  <User className="pointer-events-none absolute left-4 top-1/2 h-5 w-5 -translate-y-1/2 text-gray-500" />
                  <input value={name} onChange={(e) => setName(e.target.value)} className={input} placeholder="Your name" autoComplete="name" />
                </div>
              )}
              <div className="relative">
                <Mail className="pointer-events-none absolute left-4 top-1/2 h-5 w-5 -translate-y-1/2 text-gray-500" />
                <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} className={input} placeholder="Email address" autoComplete="email" autoFocus />
              </div>
              {error && <div className="rounded-xl border border-white/10 bg-white/[0.04] p-3 text-sm text-neutral-200">{error}</div>}
              <button type="submit" disabled={busy} className="flex w-full items-center justify-center gap-2 rounded-2xl bg-white py-3 font-semibold text-black transition hover:bg-neutral-200 disabled:opacity-50">
                {busy ? <span className="h-5 w-5 animate-spin rounded-full border-2 border-black/30 border-t-black" /> : <>Email me a code<ArrowRight className="h-5 w-5" /></>}
              </button>
              <p className="text-center text-xs text-gray-500">No password. We send a 6-digit code to your inbox.</p>
            </form>
          ) : (
            <form onSubmit={verify} className="space-y-5">
              <p className="text-center text-sm text-gray-400">Code sent to <span className="text-white">{sentTo}</span></p>
              <div className="relative">
                <KeyRound className="pointer-events-none absolute left-4 top-1/2 h-5 w-5 -translate-y-1/2 text-gray-500" />
                <input
                  required
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  autoFocus
                  value={code}
                  onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                  className={`${input} tracking-[0.4em]`}
                  placeholder="123456"
                />
              </div>
              {error && <div className="rounded-xl border border-white/10 bg-white/[0.04] p-3 text-sm text-neutral-200">{error}</div>}
              <button type="submit" disabled={busy || code.length < 6} className="flex w-full items-center justify-center gap-2 rounded-2xl bg-white py-3 font-semibold text-black transition hover:bg-neutral-200 disabled:opacity-50">
                {busy ? <span className="h-5 w-5 animate-spin rounded-full border-2 border-black/30 border-t-black" /> : <>{signup ? "Create account" : "Sign in"}<ArrowRight className="h-5 w-5" /></>}
              </button>
              <div className="flex items-center justify-between text-sm">
                <button type="button" onClick={() => { setSentTo(""); setError(""); }} className="flex items-center gap-1 text-gray-500 hover:text-gray-300">
                  <ArrowLeft className="h-4 w-4" /> Change email
                </button>
                <button type="button" disabled={busy} onClick={() => sendCode()} className="text-gray-400 underline hover:text-white disabled:opacity-50">Resend code</button>
              </div>
            </form>
          )}

          <p className="mt-8 text-center text-gray-400">
            {signup ? "Already have an account? " : "Don't have an account? "}
            <Link to={signup ? "/login" : "/signup"} className="text-gray-200 underline hover:text-white">
              {signup ? "Sign in" : "Sign up"}
            </Link>
          </p>
          <p className="mt-3 text-center">
            <Link to="/chat" className="text-sm text-gray-500 hover:text-gray-300">Continue without an account</Link>
          </p>
        </div>
      </div>
    </div>
  );
}
