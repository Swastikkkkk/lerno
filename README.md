# ExplAInr

Type a concept, get a short animated explainer back. ExplAInr plans the lesson as a storyboard, writes a Manim scene for each frame, renders them to video and plays them with narration. A chat tutor sits next to the video for follow-up questions.

**Live:** [lerno-peach.vercel.app](https://lerno-peach.vercel.app) · **Backend:** [Hugging Face Space](https://huggingface.co/spaces/swastik23423/lerno-backend) (FastAPI + Manim, Docker). No paid keys: it uses a free LLM, or your own Gemini key if you add one.

![ExplAInr landing page](.github/assets/screenshot.jpg)

Won first place at Google Codeclash 2.0 (Gurugram, 1,000+ teams). First built at HackoWasp 7.0 by team Ctrl-Alt-Defeat ([Suryansh Pratap Singh](https://github.com/suryansh04) @suryansh04, [Tejas Mehra](https://github.com/TejasMehra) @TejasMehra, [Swastik Dutt](https://github.com/Swastikkkkk) @Swastikkkkk). [Pitch deck](https://www.figma.com/slides/2P1pYfOLMtQcbQfyhlG9fi/lerno.ai-CTRL-ALT-DEFEAT?node-id=0-239).

## How it works

```
React app ──> FastAPI + Manim (Hugging Face Space)
                │
                ├─ plan: one LLM call outlines the lesson
                │    concept  -> context, explain + worked example pairs, numericals, recap
                │    LeetCode -> problem, brute force, key insight, dry run, code, complexity
                │    syllabus -> a chapter per topic (explain, example, numerical), up to 45 scenes
                ├─ write: scenes in small batches; each one is a JSON spec, never Manim code
                ├─ voice: narration is synthesized first, so every video is cut to the real audio length
                └─ render: scene_engine.py draws each spec at 720p, in order, while later scenes are still being written
```

You pick the length (Auto, 3, 6, 10, 20, 40 scenes). Playback starts as soon as scene 1 is ready, the rest stream in,
and scenes autoplay one after another like a single long video.

**Scene engine.** `backend/scene_engine.py` computes every position itself (title, diagram zone, note line, and a clear
band for captions), so nothing overlaps. Visuals: arrays with named pointers and sliding windows, linked lists, stacks,
trees, graphs, grids / DP tables, icon scenes for real-world systems (150 Lucide icons: person, server, database...),
plots, bars, equations, comparisons. Any diagram can carry a side panel: code with the current line highlighted, a hash
map, live variables, or a stack. Each animation step is timed to the sentence that talks about it.

**No paid keys.** LLM calls go to NVIDIA's free API or Pollinations' free anonymous API; visitors can paste their own
free Gemini key. Accounts, saved lessons and saved videos use [InstantDB](https://github.com/instantdb/instant)
(open source, free): passwordless email-code sign-in, per-user permissions in `instant.perms.ts`.

## Stack

| Layer | Tech |
| --- | --- |
| Frontend | React, TypeScript, Vite, Tailwind, Aceternity UI components, Framer Motion |
| Generation | FastAPI, Pollinations (free, no key) or your own free Gemini key |
| Animation | Manim Community, Cairo |
| Accounts, DB, storage | InstantDB (open source) |

## Run it locally

You need Node 18+, Python 3.10+, and Manim's system deps (Cairo, Pango, ffmpeg).

```bash
cd Lerno.ai-main
npm install
npm run dev                         # frontend on :5173

cd backend
npm install && node server.js       # proxy on :3001

pip install -r requirements.txt
uvicorn main:app --port 8000        # generator on :8000
```

Create `Lerno.ai-main/backend/.env`:

```
# all optional, ExplAInr runs with no keys
GEMINI_API_KEY=...        # faster lessons, free from aistudio.google.com
POLLINATIONS_TOKEN=...     # higher free rate limits
```

Firebase Storage needs a service account JSON in `backend/` (see `main.py`).

## Layout

```
Lerno.ai-main/
  src/components/   LandingPage, LearningPage, AIChatbot, input
  src/ui/           animated UI pieces
  backend/main.py   storyboard, scene specs, render, upload
  backend/scene_engine.py   JSON spec -> Manim, deterministic layout
  backend/server.js proxy from the frontend to FastAPI
```
