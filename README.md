# Xplainr

Type a topic, a LeetCode problem or a whole syllabus, and get back a narrated, animated lesson. Xplainr plans the lesson, writes each scene, records the voice, draws the animation with Manim and plays the scenes one after another. A tutor sits next to the video for follow-up questions.

**Live:** [lerno-peach.vercel.app](https://lerno-peach.vercel.app) · **Backend:** [Hugging Face Space](https://huggingface.co/spaces/swastik23423/lerno-backend) (FastAPI + Manim)

![A dry run scene from a real Two Sum lesson](.github/assets/lesson.gif)

*Part of a real lesson for "LeetCode 1: Two Sum". [Watch it with narration](Lerno.ai-main/public/demo.mp4).*

Won first place at Google Codeclash 2.0 (Gurugram, 1,000+ teams). First built at HackoWasp 7.0 by team Ctrl-Alt-Defeat: [Suryansh Pratap Singh](https://github.com/suryansh04), [Tejas Mehra](https://github.com/TejasMehra) and [Swastik Dutt](https://github.com/Swastikkkkk). [Pitch deck](https://www.figma.com/slides/2P1pYfOLMtQcbQfyhlG9fi/lerno.ai-CTRL-ALT-DEFEAT?node-id=0-239).

![Xplainr home page](.github/assets/screenshot.jpg)

## How it works

```
React app ──> FastAPI + Manim
                │
                ├─ plan: one LLM call outlines the lesson
                │    concept  -> context, explain + worked example pairs, numericals, recap
                │    LeetCode -> problem, brute force, key insight, dry run, code, complexity
                │    syllabus -> a chapter per topic (explain, example, numerical), up to 45 scenes
                │    story    -> painted scenes, pictures and timelines instead of a lesson
                ├─ write: scenes in small batches; each one is a JSON spec, never Manim code
                ├─ voice: narration is recorded first, so every video is cut to the real audio length
                └─ render: scene_engine.py draws each spec at 720p, in order, while later scenes are still being written
```

You pick the length (Auto, 3, 6, 10, 20 or 40 scenes). Playback starts as soon as scene 1 is ready and the rest stream in behind it.

**The LLM never writes Manim code.** It returns a small JSON spec, and [`scene_engine.py`](Lerno.ai-main/backend/scene_engine.py) computes every position itself: title, diagram, note line and a clear band for captions. Labels are checked against everything on screen before they appear, so nothing overlaps.

**What it can draw.** Arrays with pointers and sliding windows, linked lists, stacks, trees, graphs, grids and DP tables, circuits, plots, bars, equations, timelines, comparisons, and icon scenes for real-world systems. Any diagram can carry a side panel: code with the current line highlighted, a hash map, live variables or a stack.

**No paid keys.** LLM calls go to NVIDIA's free API or to Pollinations' anonymous API. Visitors can paste their own free Gemini key.

**17 languages.** With a Murf key set, lesson text and voice can switch between English, Hindi and 15 more.

**Accounts.** Supabase handles email sign-in, saved lessons, notes and saved videos. You can use the app without signing in.

## Stack

| Layer | Tech |
| --- | --- |
| Frontend | React 18, TypeScript, Vite, Tailwind CSS 4, Aceternity UI components, Framer Motion |
| Backend | FastAPI, Python |
| Animation | Manim Community 0.19, LaTeX |
| LLM | NVIDIA Nemotron or Pollinations (free), or your own Gemini key |
| Voice | Murf, with the browser's own voice as the fallback |
| Accounts, database, storage | Supabase |

## Run it locally

You need Node 22, and Docker for the backend.

**Backend**, on port 7860. Manim's image already has Cairo, Pango, ffmpeg and LaTeX:

```bash
git clone https://github.com/Swastikkkkk/lerno.git
cd lerno/Lerno.ai-main/backend
docker build -t xplainr .
docker run -p 7860:7860 xplainr
```

**Frontend**, in a second terminal. It looks for the backend at `http://localhost:7860`:

```bash
cd lerno/Lerno.ai-main
npm install
npm run dev
```

<details>
<summary>Backend without Docker</summary>

Install Cairo, Pango, ffmpeg, a LaTeX distribution and the Inter font first ([Debian package list](Lerno.ai-main/backend/space/packages.txt)). Then:

```bash
cd Lerno.ai-main/backend
pip install -r space/requirements.txt     # same as requirements.txt, plus Manim
uvicorn main:app --port 7860
```

</details>

### Settings

All optional. The backend runs with no keys at all.

| Backend variable | What it does |
| --- | --- |
| `NVIDIA_API_KEY` | Uses Nemotron for every lesson. Free key from [build.nvidia.com](https://build.nvidia.com) |
| `NVIDIA_BACKUP_MODELS` | Models to try, in order, when the main Nemotron model is down. Defaults to Nemotron 3.5 Super VL, then Lightning |
| `GEMINI_API_KEY` | Uses Gemini for every lesson instead |
| `POLLINATIONS_TOKEN` | Higher limits on the free model |
| `MURF_API_KEY` | Recorded narration and translation. Without it the browser reads the lesson aloud |

Pass them to Docker with `-e NAME=value`.

| Frontend variable | What it does |
| --- | --- |
| `VITE_API_URL` | Backend address, if it isn't `http://localhost:7860` |
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_KEY` | Your own Supabase project for accounts and saved lessons |

## Layout

```
Lerno.ai-main/
  src/components/           landing page, prompt box, lesson player, tutor, sign-in
  src/lib/                  API client, Supabase auth, saved lessons
  src/ui/                   animated UI pieces
  backend/main.py           planning, scene specs, voice, render jobs
  backend/scene_engine.py   JSON spec -> Manim, with a computed layout
  backend/space/            entry point for the Hugging Face Space
```

The folder is still called `Lerno.ai-main` from the project's first name.
