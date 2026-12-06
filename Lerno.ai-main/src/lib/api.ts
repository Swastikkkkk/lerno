import axios from "axios";

// Set VITE_API_URL to the backend (Hugging Face Space). Falls back to a local dev server.
export const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:7860").replace(/\/$/, "");

export const api = axios.create({ baseURL: API_URL, timeout: 30000 });

// ---- bring-your-own Gemini key -------------------------------------------------
const STORE = "lerno_gemini_key";
export const KEY_EVENT = "lerno:need-key";

export const getKey = () => {
  try { return localStorage.getItem(STORE) || ""; } catch { return ""; }
};
export const setKey = (k: string) => {
  try { k ? localStorage.setItem(STORE, k) : localStorage.removeItem(STORE); } catch { /* private mode */ }
};
export const askForKey = (reason = "") => window.dispatchEvent(new CustomEvent(KEY_EVENT, { detail: reason }));

api.interceptors.request.use((cfg) => {
  const k = getKey();
  if (k) cfg.headers.set("X-Gemini-Key", k);
  return cfg;
});

export type Scene = {
  scene_number: number;
  title: string;
  narration: string;
  video_url: string | null;
  audio_url?: string | null;
  voice?: string;
  chapter?: string;
  role?: string;
  status?: "writing" | "rendering" | "ready" | "failed";
  assessment: {
    multiple_choice: { question: string; choices: string[]; correct_index: number };
  };
};

export type Job = {
  id: string;
  status: "queued" | "running" | "done" | "error";
  stage: string;
  progress: number;
  scenes: Scene[];
  total?: number;
  topic?: string;
  error?: string;
};

export const mediaUrl = (path: string | null) => (path ? (/^https?:/.test(path) ? path : `${API_URL}${path}`) : null);

/** Start a lesson. scenes = 0 lets the planner pick the length. */
export type Clarify = { specific: boolean; question?: string; options?: string[] };
/** Vague requests ("Taj Mahal", "Ramayana") come back with a question and 2-3 specific lesson ideas. */
export async function clarifyPrompt(prompt: string): Promise<Clarify> {
  try {
    const { data } = await api.post<Clarify>("/clarify", { prompt }, { timeout: 20000 });
    return data;
  } catch {
    return { specific: true };
  }
}

export async function startLesson(prompt: string, scenes = 0): Promise<string> {
  const { data } = await api.post<{ job_id: string }>("/generate", { prompt, scenes, voice: getVoice() });
  return data.job_id;
}

export async function getJob(id: string): Promise<Job> {
  const { data } = await api.get<Job>(`/jobs/${id}`);
  return data;
}

const sceneReady = (s?: Scene) => !!s && (s.status === "ready" || s.status === "failed" || !!s.video_url);

/** Poll until the first scene can be watched (the rest keep rendering) or the job ends. */
export async function waitForFirstScene(id: string, onUpdate?: (j: Job) => void): Promise<Job> {
  const started = Date.now();
  while (true) {
    await new Promise((r) => setTimeout(r, 2500));
    let job: Job;
    try {
      job = await getJob(id);
    } catch (e) {
      if (Date.now() - started > 10 * 60 * 1000) throw e;
      continue; // transient network error, keep polling
    }
    onUpdate?.(job);
    if (job.status === "error") throw new Error(job.error || "Generation failed");
    if (job.status === "done" || sceneReady(job.scenes[0])) return job;
    if (Date.now() - started > 10 * 60 * 1000) throw new Error("This is taking too long. Try again in a minute.");
  }
}

export const isSceneReady = sceneReady;

// ---- language -------------------------------------------------------------------
export type Lang = { code: string; name: string; native: string };
export const LANGS: Lang[] = [
  { code: "en-IN", name: "English", native: "English" },
  { code: "hi-IN", name: "Hindi", native: "हिन्दी" },
  { code: "bn-IN", name: "Bengali", native: "বাংলা" },
  { code: "ta-IN", name: "Tamil", native: "தமிழ்" },
  { code: "mr-IN", name: "Marathi", native: "मराठी" },
  { code: "gu-IN", name: "Gujarati", native: "ગુજરાતી" },
  { code: "kn-IN", name: "Kannada", native: "ಕನ್ನಡ" },
  { code: "ml-IN", name: "Malayalam", native: "മലയാളം" },
  { code: "pa-IN", name: "Punjabi", native: "ਪੰਜਾਬੀ" },
  { code: "es-ES", name: "Spanish", native: "Español" },
  { code: "fr-FR", name: "French", native: "Français" },
  { code: "de-DE", name: "German", native: "Deutsch" },
  { code: "pt-BR", name: "Portuguese", native: "Português" },
  { code: "it-IT", name: "Italian", native: "Italiano" },
  { code: "ja-JP", name: "Japanese", native: "日本語" },
  { code: "ko-KR", name: "Korean", native: "한국어" },
  { code: "zh-CN", name: "Chinese", native: "中文" },
];
const LANG_STORE = "lerno_lang";
// ---- narration voice
export const VOICES = [
  { id: "priya", name: "Priya", gender: "Female", note: "Warm and clear" },
  { id: "anisha", name: "Anisha", gender: "Female", note: "Bright and upbeat" },
  { id: "nikhil", name: "Nikhil", gender: "Male", note: "Calm and steady" },
  { id: "aarav", name: "Aarav", gender: "Male", note: "Friendly and energetic" },
] as const;
export const VOICE_EVENT = "xplainr:voice";
export const getVoice = () => {
  try {
    const v = localStorage.getItem("xplainr:voice");
    return VOICES.some((x) => x.id === v) ? (v as string) : "nikhil";
  } catch {
    return "nikhil";
  }
};
export const VOICE_ASK_EVENT = "xplainr:ask-voice";
export const VOICE_CLOSED_EVENT = "xplainr:voice-closed";
export const voiceChosen = () => {
  try { return !!localStorage.getItem("xplainr:voice"); } catch { return true; }
};
/** First lesson ever: open the narrator popup and wait until it is closed. */
export const askVoice = () =>
  new Promise<void>((resolve) => {
    if (voiceChosen()) return resolve();
    const done = () => {
      window.removeEventListener(VOICE_CLOSED_EVENT, done);
      if (!voiceChosen()) setVoice(getVoice());
      resolve();
    };
    window.addEventListener(VOICE_CLOSED_EVENT, done);
    window.dispatchEvent(new CustomEvent(VOICE_ASK_EVENT));
  });
export const setVoice = (id: string) => {
  try { localStorage.setItem("xplainr:voice", id); } catch { /* private mode */ }
  window.dispatchEvent(new CustomEvent(VOICE_EVENT, { detail: id }));
};

export const LANG_EVENT = "lerno:lang";
export const getLang = () => {
  try { return localStorage.getItem(LANG_STORE) || "en-IN"; } catch { return "en-IN"; }
};
export const setLang = (code: string) => {
  try { localStorage.setItem(LANG_STORE, code); } catch { /* private mode */ }
  window.dispatchEvent(new CustomEvent(LANG_EVENT, { detail: code }));
};

const tCache = new Map<string, string>();
/** Translate lesson text with Murf (through the backend). Returns the originals on failure. */
export async function translate(texts: string[], lang: string): Promise<string[]> {
  if (lang === "en-IN") return texts;
  const missing = texts.filter((t) => t && !tCache.has(`${lang}|${t}`));
  if (missing.length) {
    try {
      const { data } = await api.post<{ texts: string[] }>("/translate", { texts: missing, lang }, { timeout: 60000 });
      missing.forEach((t, i) => tCache.set(`${lang}|${t}`, data.texts[i] ?? t));
    } catch {
      return texts;
    }
  }
  return texts.map((t) => tCache.get(`${lang}|${t}`) ?? t);
}

/** Speak text with Murf through the backend; fall back to the browser's own voice. */
function browserVoice(text: string, lang: string) {
  if (!("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = lang;
  u.rate = 0.88; // calm pace for learning
  window.speechSynthesis.speak(u);
}

export async function speak(text: string, signal: { cancelled: boolean }, lang = "en-IN", preset?: string | null, presetVoice?: string): Promise<HTMLAudioElement | null> {
  try {
    const voice = getVoice();
    // the scene's own narration (the exact audio its animation was timed to) when language and voice match
    const data = preset && lang === "en-IN" && (presetVoice || "nikhil") === voice
      ? { audio_url: preset }
      : (await api.post<{ audio_url: string }>("/tts", { text, lang, voice }, { timeout: 45000 })).data;
    if (signal.cancelled) return null;
    const audio = new Audio(data.audio_url.startsWith("/") ? `${API_URL}${data.audio_url}` : data.audio_url);
    // the file couldn't load: read it with the browser voice instead of staying silent
    audio.addEventListener("error", () => { if (!signal.cancelled) browserVoice(text, lang); }, { once: true });
    await audio.play().catch((e: DOMException) => {
      if (e?.name !== "NotAllowedError") return; // load errors are handled above
      const resume = () => { audio.play().catch(() => browserVoice(text, lang)); };
      window.addEventListener("click", resume, { once: true });
      window.addEventListener("keydown", resume, { once: true });
    });
    return audio;
  } catch {
    if (!signal.cancelled) browserVoice(text, lang);
    return null;
  }
}

export function stopSpeaking(audio: HTMLAudioElement | null) {
  if (audio) {
    audio.pause();
    audio.currentTime = 0;
  }
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
}
