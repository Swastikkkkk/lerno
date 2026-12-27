"""Xplainr backend.

POST /generate {prompt, scenes}  -> {job_id}      scenes = 0 lets the planner pick (up to 45 for a syllabus)
GET  /jobs/{job_id}              -> status, stage, progress, scenes (each gets video_url as soon as it renders)
POST /chat {lesson, question, message, history}
POST /tts {text}                 -> {audio_url} via Murf, or 503 so the browser falls back to speechSynthesis
GET  /health

Pipeline: one planner call outlines the lesson (context, explain + worked example pairs, numericals, or for coding
problems: problem, brute force, insight, dry run, code, complexity). Scenes are then written in small batches; each
scene is a JSON spec (visual, optional side panel, narration beats with the steps to animate during each sentence).
The narration is voiced first so the video is rendered to the exact audio length, and scene_engine.py draws it with a
fixed layout. Scenes render in order while later ones are still being written, so playback starts early.

No paid keys: NVIDIA's free API or Pollinations' free anonymous API by default, or the visitor's own Gemini key.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import types
from pydantic import BaseModel

GEMINI_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
FREE_URL = os.getenv("FREE_LLM_URL", "https://text.pollinations.ai/openai")
FREE_MODEL = os.getenv("FREE_LLM_MODEL", "openai")
FREE_TOKEN = os.getenv("POLLINATIONS_TOKEN")  # optional, raises rate limits
NVIDIA_KEY = os.getenv("NVIDIA_API_KEY")  # free key from build.nvidia.com; used for every visitor when set
NVIDIA_URL = os.getenv("NVIDIA_URL", "https://integrate.api.nvidia.com/v1/chat/completions")
NVIDIA_MODEL = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
# tried in order when the main model is down (NVIDIA takes hosted models offline without notice)
NVIDIA_BACKUPS = [m.strip() for m in os.getenv(
    "NVIDIA_BACKUP_MODELS", "nvidia/nemotron-3.5-super-vl-120b-a12b,nvidia/nemotron-3.5-lightning-30b-a3b").split(",") if m.strip()]
MURF_KEY = (os.getenv("MURF_API_KEY") or "").strip().strip('"').strip("'") or None
MURF_VOICE = os.getenv("MURF_VOICE", "en-IN-nikhil")
MURF_MODEL = os.getenv("MURF_MODEL", "FALCON")
# narration voices people can pick (English); anything else falls back to MURF_VOICE
VOICES = {"nikhil": "en-IN-nikhil", "aarav": "en-IN-aarav", "priya": "en-IN-priya", "anisha": "en-IN-anisha"}


def voice_id(voice: str | None, lang: str = "en-IN") -> str:
    if lang == "en-IN" and voice in VOICES:
        return VOICES[voice]
    return LANGS.get(lang, LANGS["en-IN"])[2]


# language code -> (English name, native name, Murf Falcon voice)
LANGS = {
    "en-IN": ("English", "English", MURF_VOICE),
    "hi-IN": ("Hindi", "हिन्दी", "hi-IN-karan"),
    "bn-IN": ("Bengali", "বাংলা", "bn-IN-arnab"),
    "ta-IN": ("Tamil", "தமிழ்", "ta-IN-sarvesh"),
    "mr-IN": ("Marathi", "मराठी", "mr-IN-vaibhav"),
    "gu-IN": ("Gujarati", "ગુજરાતી", "gu-IN-hardik"),
    "kn-IN": ("Kannada", "ಕನ್ನಡ", "kn-IN-harshitha"),
    "ml-IN": ("Malayalam", "മലയാളം", "ml-IN-madhavan"),
    "pa-IN": ("Punjabi", "ਪੰਜਾਬੀ", "pa-IN-harman"),
    "es-ES": ("Spanish", "Español", "es-ES-javier"),
    "fr-FR": ("French", "Français", "fr-FR-axel"),
    "de-DE": ("German", "Deutsch", "de-DE-ralf"),
    "pt-BR": ("Portuguese", "Português", "pt-BR-yago"),
    "it-IT": ("Italian", "Italiano", "it-IT-vincenzo"),
    "ja-JP": ("Japanese", "日本語", "ja-JP-denki"),
    "ko-KR": ("Korean", "한국어", "ko-KR-hwan"),
    "zh-CN": ("Chinese", "中文", "zh-CN-tao"),
}
_translations: dict[tuple[str, str], str] = {}
MEDIA = Path(os.getenv("MEDIA_DIR", "/tmp/lerno-media"))
MEDIA.mkdir(parents=True, exist_ok=True)
JOB_TTL = 3 * 60 * 60          # forget jobs and their videos after 3 hours
RENDER_TIMEOUT = 480           # seconds per manim run (long scenes)
MAX_SCENES = 45

_clients: dict[str, genai.Client] = {}
free_slots = threading.Semaphore(int(os.getenv("FREE_LLM_SLOTS", "1")))  # anonymous tier allows ~1 request at a time


def client_for(key: str | None) -> genai.Client:
    key = (key or GEMINI_KEY or "").strip()
    if not key:
        raise NeedKey()
    if key not in _clients:
        if len(_clients) > 200:
            _clients.clear()
        _clients[key] = genai.Client(api_key=key)
    return _clients[key]


class NeedKey(Exception):
    pass


class BadKey(Exception):
    pass


class FreeQuota(Exception):
    pass
RENDER_SLOTS = int(os.getenv("RENDER_SLOTS", "3"))
render_pool = ThreadPoolExecutor(max_workers=RENDER_SLOTS)   # FIFO: earlier scenes render first
writer_pool = ThreadPoolExecutor(max_workers=int(os.getenv("LLM_PARALLEL", "3")))
pool = ThreadPoolExecutor(max_workers=8)
jobs: dict[str, dict] = {}
recent: dict[str, str] = {}  # same request again -> reuse the finished lesson while its videos still exist
jobs_lock = threading.Lock()

app = FastAPI(title="Xplainr")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.mount("/media", StaticFiles(directory=str(MEDIA)), name="media")


# ----------------------------------------------------------------------------- llm
def ask_free(prompt: str, as_json: bool, temperature: float, max_tokens: int = 4096) -> str:
    """Pollinations: free, no signup, OpenAI-compatible."""
    msgs = [{"role": "user", "content": prompt + ("\n\nReply with only the JSON object." if as_json else "")}]
    # the free model reasons before answering; cap reasoning so it doesn't eat the token budget
    body = {"model": FREE_MODEL, "messages": msgs, "temperature": temperature, "private": True,
            "max_tokens": max(max_tokens, 6000) + 2000, "reasoning_effort": "low"}
    if as_json:
        body["response_format"] = {"type": "json_object"}
    headers = {"Content-Type": "application/json"}
    if FREE_TOKEN:
        headers["Authorization"] = f"Bearer {FREE_TOKEN}"
    last = None
    for attempt in range(4):
        try:
            with free_slots:
                r = requests.post(FREE_URL, json=body, headers=headers, timeout=150)
            if r.status_code == 402:
                raise FreeQuota("Xplainr is busy right now. Try again in a minute.")
            if r.status_code in (400, 429) or r.status_code >= 500:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
            r.raise_for_status()
            return (r.json()["choices"][0]["message"].get("content") or "").strip()
        except FreeQuota:
            raise
        except Exception as e:
            last = e
            print(f"free llm attempt {attempt + 1} failed: {e}", flush=True)
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"Free model failed: {last}")


_model_down: dict[str, float] = {}  # model -> time until which it is skipped


def ask_nvidia(prompt: str, as_json: bool, temperature: float, max_tokens: int = 4096) -> str:
    """NVIDIA's free API (Nemotron). OpenAI-compatible; thinking off so the answer comes back fast.
    A model that is down or overloaded is skipped for ten minutes and the next Nemotron model answers instead."""
    msgs = [{"role": "user", "content": prompt + ("\n\nReply with only the JSON object." if as_json else "")}]
    models = list(dict.fromkeys([NVIDIA_MODEL, *NVIDIA_BACKUPS]))
    up = [m for m in models if _model_down.get(m, 0) <= time.time()] or models
    last = None
    for model in up:
        body = {"model": model, "messages": msgs, "temperature": temperature,
                "max_tokens": min(max(max_tokens, 6000) + 2000, 32768), "chat_template_kwargs": {"enable_thinking": False}}
        for attempt in range(2):
            try:
                r = requests.post(NVIDIA_URL, json=body, headers={"Authorization": f"Bearer {NVIDIA_KEY}"}, timeout=180)
                if r.status_code in (401, 403):
                    raise BadKey(f"NVIDIA refused the server key: HTTP {r.status_code}")
                if r.status_code >= 400:
                    raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
                text = (r.json()["choices"][0]["message"].get("content") or "").strip()
                if not text:
                    raise RuntimeError("empty answer")
                _model_down.pop(model, None)
                return text
            except BadKey as e:
                raise RuntimeError(str(e))
            except Exception as e:
                last = e
                print(f"{model} attempt {attempt + 1} failed: {e}", flush=True)
                if re.match(r"HTTP 4(?!29)", str(e)):
                    break  # offline or retired: asking again won't help
                if attempt == 0:
                    time.sleep(4)
        _model_down[model] = time.time() + 600
    raise RuntimeError(f"NVIDIA failed: {last}")


def ask(prompt: str, key: str | None, as_json: bool = False, temperature: float = 0.6, max_tokens: int = 4096) -> str:
    key = (key or GEMINI_KEY or "").strip()
    if not key:
        if NVIDIA_KEY:
            try:
                return ask_nvidia(prompt, as_json, temperature, max_tokens)
            except Exception as e:
                print(f"nvidia unavailable, trying the free model: {e}", flush=True)
        return ask_free(prompt, as_json, temperature, max_tokens)
    client = client_for(key)
    cfg = types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=max_tokens,
        response_mime_type="application/json" if as_json else "text/plain",
        thinking_config=types.ThinkingConfig(thinking_budget=0),
    )
    for attempt in range(2):
        try:
            r = client.models.generate_content(model=MODEL, contents=prompt, config=cfg)
            return (r.text or "").strip()
        except Exception as e:
            msg = str(e)
            if "API_KEY_INVALID" in msg or "API key not valid" in msg or "PERMISSION_DENIED" in msg:
                raise BadKey("That Gemini key was rejected. Check it in Google AI Studio, or remove it to use the free model.")
            if "RESOURCE_EXHAUSTED" in msg or "429" in msg:
                break  # free quota used up, go keyless
            time.sleep(3 * (attempt + 1))
    return ask_free(prompt, as_json, temperature, max_tokens)


def _loads(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    body = m.group(0) if m else text
    # \frac, \text, \times... are valid-looking JSON escapes (\f, \t, \b, \r) that would eat the LaTeX
    body = re.sub(r"(?<!\\)\\(?=(?:frac|tfrac|dfrac|text|times|theta|tau|top|beta|bmod|binom|bar|rightarrow|rho|rangle|bf)(?![a-z]))",
                  r"\\\\", body)
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        pass
    # LaTeX like \frac inside a JSON string is an invalid escape; double any lone backslash
    fixed = re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", body)
    try:
        return json.loads(fixed)
    except json.JSONDecodeError:
        from json_repair import repair_json  # missing commas, trailing commas, cut-off replies
        out = repair_json(fixed, return_objects=True)
        if isinstance(out, dict):
            return out
        raise


def ask_json(prompt: str, key: str | None, **kw) -> dict:
    return _loads(ask(prompt, key, as_json=True, **kw))


# ----------------------------------------------------------------------------- prompts
PLAN = """You plan animated video lessons that teach properly, not one-liners. Learner request:
\"\"\"{req}\"\"\"

Decide what the request is:
(a) one concept (e.g. "linked list", "photosynthesis", "Ohm's law")
(b) a coding / LeetCode-style problem (e.g. "two sum", "longest substring without repeating characters", a pasted problem)
(c) a syllabus, chapter or list of several topics (teach every topic, in the given order, none skipped)
(d) a story, not a lesson: an epic, myth, legend, historical event, biography, a place or monument tour, "how X was built"
    (e.g. "Ramayana: Ravana's defeat", "the fall of Rome", "how the Taj Mahal was built", "life of Ashoka")

Then plan the scenes. Every scene is one short animated video (20 to 60 seconds) with narration.
Scene roles:
- roadmap: ALWAYS the first scene. Why this topic matters, then a flowchart of the parts coming next, saying in one line
  what each part adds and how they connect ("first the problem, then why the obvious way is slow, then the trick...")
- context: why this exists, the problem it solves, where it is used in the real world, a bit of history if useful
- explain: one sub-idea or operation, drawn as a diagram
- example: a worked example with concrete values that walks through the idea just explained, step by step
- numerical: a solved numerical / calculation (given, formula, substitution, answer) when the subject has them
- problem: (coding) the problem statement with a concrete input and expected output
- brute: (coding) the obvious approach and why it is slow
- insight: (coding) the key observation / pattern (two pointers, sliding window, hash map, stack, BFS/DFS, binary search, DP, greedy, heap...)
- dryrun: (coding) the optimal approach executed on the example, step by step, showing every variable change
- code: (coding) the solution code with the lines that matter highlighted
- complexity: time and space complexity, with why; plus edge cases
- recap: the 3 or 4 things to remember

Rules:
- (d) STORY MODE: no roadmap, no recap, no context/explain/example labels, no teaching voice. It plays like a short
  cinematic documentary: scene 1 is a hook that sets the time and place, then the events in order, each scene one moment
  (role "moment"), ending on the outcome and why it is remembered. Every scene's visual is "photo" (real paintings, photos
  of places and portraits, and AI-painted moments). Goals describe what we SEE: characters, how they look, the action, the place.
- Scene 1 is always the roadmap (except (d)). Every later goal must say how it builds on the previous scene and what it sets up next.
- The lesson is one story, not separate lectures: each idea is introduced only after the idea it depends on.
- Assume a beginner. Any key idea (e.g. "complement", "hashing", "recursion") gets its own explain scene with tiny numbers
  before it is used inside a bigger walkthrough.
- An explain scene is always followed by an example scene for the same idea. Never leave an idea without a concrete example.
- (a) context -> explain/example pairs for each core idea and operation -> numerical or complexity -> recap.
- (b) roadmap -> problem -> brute -> insight (the key idea alone, e.g. the complement, with small numbers) -> the data
  structure that makes it fast (e.g. hash map), with a flowchart of the algorithm -> dryrun (1 to 3 scenes) -> code ->
  complexity and edge cases.
- (c) one chapter per topic: explain + example for each topic, plus numerical for topics that have important numericals; add a context scene for the first chapter and a recap at the end.
- Go beyond the textbook definition: cover how it works inside, operations, trade-offs, common mistakes.
- (c) Every listed topic gets its own chapter, in order. Never drop or merge a topic, even if the list is long.
- Keep each goal under 25 words so the plan stays compact.
- Use the problem's own example values exactly (e.g. Two Sum: nums = [2, 7, 11, 15], target = 9) and work every number out
  before writing it: every sum, index and output in the goals must be correct.
- Give every scene a "visual": the drawing that shows the real thing. Never a generic template when a real picture exists:
  electricity, Ohm's law, current, resistors, bulbs, series/parallel -> circuit | trees, BST, heaps, tries, recursion -> tree |
  arrays, strings, pointers, windows -> array | graphs, networks, BFS/DFS -> network | DP tables, matrices -> grid |
  history, monuments, places, empires -> picture (the monument or place) and timeline (dates) | systems, people, real-world
  processes -> icons | functions, motion, growth -> plot | numericals -> equation | algorithms, decisions, the roadmap -> flow |
  a real person (scientist, ruler, author) when they are introduced -> photo (their real portrait) | what a real place or object
  actually looks like -> photo | a story, myth, epic or historical event scene (Ramayana, a battle, a discovery moment) -> photo
  with an AI-painted scene described in detail.
- Show the thing itself. "How was X built" -> picture scenes that build the monument part by part in construction order, plus a
  photo of the real thing; never answer it with a timeline. A timeline is only for a question about dates, at most one per lesson.
- Story topics (epics, myths, historical events): tell the story scene by scene, each scene a painted moment with the characters,
  their look and the action (e.g. "Rama on his chariot shooting a glowing arrow at ten-headed Ravana on the battlefield of Lanka").
  Use at least 3 different visuals across a lesson; code only appears in the code scene's side panel.
{budget}

Return JSON only:
{{"topic": "short name", "kind": "concept|coding|syllabus|story", "audience": "who this is for",
  "chapters": [{{"title": "chapter name", "scenes": [{{"role": "explain", "title": "2 to 5 words", "visual": "circuit", "goal": "exactly what this scene shows, with the concrete values to use"}}]}}]}}"""

SCENES = """You write scenes for an animated lesson about "{topic}" (audience: {audience}).
Full lesson outline, for continuity: {outline}

Write ONLY these {count} scenes, in this order (chapter: "{chapter}"):
{todo}

You do NOT write code for the animation: describe each scene as JSON and a layout engine draws it, so keep all
on-screen text short. Narration is spoken while the scene plays: write it as beats, one sentence each, and attach the
animation steps that should happen while that sentence is spoken. Teach like a great tutor: concrete, specific,
no filler, no "in this video". Examples use real values and show every intermediate state. Numericals show given
values, the formula, the substitution and the answer (use an equation visual).

How to teach (this matters most):
- Every number must be right. Work each sum, index, comparison and output out step by step before writing it, and keep
  values consistent across narration, notes, the panel and the drawing (if target is 9, every mention says 9).
- Slow and clear for a beginner. Short sentences (8 to 16 words), plain words, one idea per sentence.
- Define every term the first time it appears, with a tiny example ("the complement is target minus the number: 9 - 2 = 7").
- First beat: connect to the previous scene ("We saw the slow way checks every pair. Now we fix that.") and say why this
  scene matters. The roadmap scene instead explains why the topic matters and walks the flowchart of what is coming.
- Last beat: a one-line recap of this scene and what comes next ("Next, we store numbers in a hash map to find 7 instantly.").
- Show, then say: every important claim gets a step on screen. Walk examples value by value; never skip a state.
- Use a flowchart ("flow") for algorithms, decisions, processes and the roadmap.

Return JSON only: {{"scenes": [{{
  "title": "2 to 5 word title",
  "kicker": "short tag shown above the title, e.g. Example, Context, Dry run, Numerical, Step 2",
  "visual": {{ ...exactly one visual, see below... }},
  "panel": {{ ...optional side panel, see below... }},
  "beats": [{{"say": "one spoken sentence", "do": [ ...0 to 3 steps... ]}}],
  "takeaway": "optional final on-screen line, max 9 words",
  "question": "one multiple choice question that checks this scene",
  "choices": ["4 short options", "plain text", "no letters", "in front"],
  "correct_index": 0
}}]}}
Beats: 7 to 12 per scene, one sentence each. Total steps per scene: up to 16. Aim for 45 to 90 seconds of narration.

VISUALS (use the scene's planned visual; draw the real thing, never a generic template when a real picture exists):
- {{"kind":"circuit","parts":[{{"id":"b","type":"battery","label":"9 V"}},{{"id":"s","type":"switch"}},{{"id":"r","type":"resistor","label":"3 Ω"}},{{"id":"l","type":"bulb"}},{{"id":"a","type":"ammeter","label":"I = ?"}},{{"id":"v","type":"voltmeter","across":"r","label":"V = ?"}}]}}
    REAL circuit diagrams for anything electrical (Ohm's law, current, resistance, power, series and parallel, Kirchhoff, capacitors, LEDs).
    types: battery, ac, resistor, bulb, switch, ammeter, voltmeter, capacitor, diode, led, inductor, fuse, motor. Parts go round
    the loop in order (max 6). Parallel: give parts "branch": 1, "branch": 2 ... (one column each). "across": a voltmeter across a part.
    steps: {{"op":"close","target":"s"}} (current starts flowing, bulbs light) / {{"op":"open","target":"s"}} / {{"op":"flow","speed":1}} /
    {{"op":"change","target":"a","text":"I = 3 A"}} (meter readings and values; add "speed": 0.5 to slow the current) /
    {{"op":"speed","speed":2}} (more current, brighter bulb) / {{"op":"highlight","target":"r"}} / {{"op":"trace"}} (follow one charge round).
    Pair it with a "vars" side panel for V, I, R when doing numbers.
- {{"kind":"picture","subject":"Taj Mahal","style":"taj"}}  a drawn illustration of a real monument or place, for history,
    geography and culture. styles: taj (Taj Mahal, Mughal tombs, mosques), pyramids, eiffel, greek (Parthenon, Greek/Roman temples),
    castle, fort (Red Fort, Indian forts, palaces), colosseum, pagoda, hindu_temple (shikhara temples), stupa (Sanchi, Buddhist),
    minar (Qutub Minar, towers), gate (India Gate, triumphal arches), bridge, skyline (cities).
    Parts you can target: taj: plinth, building, dome, chhatris, minarets, garden | pyramids: great pyramid, khafre, menkaure, sun |
    eiffel: base, first floor, second floor, top | greek: steps, columns, roof | castle: walls, towers, keep, gate |
    fort: walls, towers, gate, domes | colosseum: tiers, arches, windows, ruins | pagoda: base, tiers, roofs, spire |
    hindu_temple: platform, mandapa, shikhara, amalaka, door | stupa: platform, dome, harmika, chhatra, torana |
    minar: tower, balconies, top | gate: base, arch, attic | bridge: deck, towers, cables.
    steps: {{"op":"highlight","target":"dome"}} (the camera moves in) / {{"op":"label","target":"minarets","text":"4 minarets"}} (callout) /
    {{"op":"build","target":"dome"}} (draw that part now, e.g. telling how it was built, in order).
- {{"kind":"photo","source":"wiki","query":"Georg Ohm","caption":"Georg Simon Ohm","sub":"German physicist, 1789 to 1854","points":["Schoolteacher","1827: published his law"]}}
    a REAL photo or portrait from Wikipedia: people when they are introduced, real places, objects, artworks. query = the exact
    Wikipedia article name. caption = name card; sub = one line under it; points = up to 4 facts revealed with {{"op":"next"}}.
- {{"kind":"photo","source":"ai","query":"Rama Ravana battle painting","prompt":"Rama in golden armour on a chariot drawing a great bow, a glowing arrow flying at ten-headed Ravana, battlefield of Lanka at dusk","caption":"The final battle"}}
    an AI-painted scene for stories, myths, epics, historical moments and settings. Describe characters, how they look, the
    action, the place and the light in one detailed sentence. Never use "ai" for a real person's face. Also give "query": a
    Wikipedia search for a real painting of the same moment (e.g. "Rama Ravana battle painting"), used if the AI image fails.
    photo steps: {{"op":"zoom","x":0.6,"y":0.3,"amount":1.8}} (camera moves into that spot: x,y from 0 to 1, left/top first) /
    {{"op":"wide"}} (back out) / {{"op":"next"}} (next fact) / {{"op":"highlight","target":1}}.
- {{"kind":"timeline","events":[{{"year":"1632","text":"Construction begins","icon":"building"}}]}}  dates in order (history, discoveries,
    a person's life, versions), max 6, text max 5 words; {{"op":"highlight","target":"1632"}} reveals that event and moves the marker there.
    Only when the dates themselves are the point; never instead of showing the thing.
- {{"kind":"array","items":["2","7","11","15"]}}  ALWAYS use this for arrays, strings (one char per cell) and lists of numbers: cells with indices (two pointers, sliding window, binary search, prefix sums, sorting walkthroughs). Max 10 items.
- {{"kind":"row","style":"boxes|nodes|circles","items":["A","B","C"],"arrows":true,"terminal":"null"}}
    nodes = linked-list nodes with a pointer cell (add "terminal":"null"); boxes with arrows = pipeline / process / timeline. Max 7 items, 12 chars each.
- {{"kind":"stack","items":["top","...","bottom"]}}  stacks, layers, call stacks (items may start empty [] and fill with push)
- {{"kind":"row","style":"boxes","items":[],"arrows":false}}  a queue (front first); fills with enqueue
- {{"kind":"tree","items":[{{"id":"a","text":"8"}},{{"id":"b","text":"3","parent":"a","side":"left"}},{{"id":"c","text":"10","parent":"a","side":"right"}}]}}
    the ACTUAL tree from the problem: BST, heap ("type":"heap"), binary tree, trie, recursion tree (max 15 nodes). Give "side" for
    every child of a binary tree. Use the real values; draw the tree in the input example. add: {{"op":"add","text":"12","parent":"c","side":"left"}}
- {{"kind":"network","items":[{{"id":"A","text":"A"}}],"edges":[["A","B"]],"arrows":false}}  graphs (max 8 nodes)
- {{"kind":"grid","rows":[["1","1"],["1",""]],"row_labels":["0","1"],"col_labels":["0","1"]}}  matrices, DP tables, grids, boards (max 8x10, cells max 5 chars; use "" for empty)
- {{"kind":"icons","items":[{{"id":"u","icon":"person","text":"Client"}},{{"id":"s","icon":"server","text":"Server"}}],"edges":[["u","s"]]}}
    real-world systems, people and stories, max 8. icon names: person, people, student, teacher, doctor, server, database, cloud, laptop, computer,
    phone, browser, globe, lock, key, shield, file, folder, mail, message, bell, clock, calendar, cart, card, bank, money, chart, cpu, memory,
    disk, wifi, router, satellite, car, bus, train, plane, rocket, ship, home, building, factory, hospital, school, sun, moon, rain, water,
    fire, wind, leaf, tree, sprout, mountain, heart, brain, dna, atom, flask, microscope, pill, virus, book, idea, gear, code, terminal, bug,
    robot, search, camera, music, video, mic, speaker, pin, map, truck, package, store, game, energy, battery, magnet, thermometer, scale,
    hourglass, check, cross, warning, question, eye, hand, trophy, target, puzzle, layers, network, link, api, queue, list, table, wallet,
    gift, tag, star, planet, printer, keyboard, plug, download, upload, refresh, filter, sort, shuffle, box, dollar, percent, calculator,
    ruler, image, flag, crown, dog, cat, fish, bird, coffee, apple, pizza
- {{"kind":"flow","items":[{{"id":"s","text":"Start","shape":"start"}},{{"id":"q","text":"need in map?","shape":"decision"}},{{"id":"r","text":"Return","shape":"end"}},{{"id":"a","text":"Store x"}}],"edges":[["s","q"],["q","r","yes"],["q","a","no"],["a","q"]]}}
    flowcharts and roadmaps: shapes start | end | step | decision | io; edges [from, to, optional "yes"/"no" label];
    max 9 nodes, 24 chars each. Without edges, items form a chain (good for a roadmap of the lesson's parts).
- {{"kind":"cycle","items":["Stage 1","Stage 2","Stage 3"]}}  3 to 6 stages that loop
- {{"kind":"plot","x":[-3,3],"functions":[{{"expr":"x^2","label":"y = x^2"}}],"x_label":"x","y_label":"y"}}  (expr: x, numbers, + - * / ^ ( ), sin cos tan exp log sqrt abs pi; max 3)
- {{"kind":"bars","items":[{{"label":"A","value":5}}]}}  values, comparisons, sorting by height (max 8)
- {{"kind":"equation","lines":["F = m a","F = 5 \\\\times 2","F = 10\\\\,N"]}}  derivations and numericals, LaTeX, max 5 lines, revealed one per "next"
- {{"kind":"compare","left":{{"title":"X","points":["..."]}},"right":{{"title":"Y","points":["..."]}}}}  trade-offs (max 4 points each, 5 words each)
- {{"kind":"bullets","points":["..."]}}  only for recaps (max 4 points, 6 words each)

SIDE PANEL (optional, shown on the right of the visual; great for coding scenes):
- {{"kind":"code","items":["def two_sum(nums, t):","    seen = {{}}","    for i, x in enumerate(nums):"]}}  max 12 lines, 44 chars each
- {{"kind":"map","title":"seen (value -> index)","items":[]}}  hash map / dictionary / counts
- {{"kind":"vars","items":[["left","0"],["best","0"]]}}  variables that change during a dry run
- {{"kind":"stack","items":[]}}  explicit stack / call stack / queue contents

STEPS (target = item index from 0, or the item's id/text; indexes shift after add/remove):
- {{"op":"highlight","target":1}} (or "targets":[...]) colour items, others go back to normal ("color": good|bad|accent)
- {{"op":"mark","targets":[0,1],"color":"good"}}   array/grid: colour that stays (done / visited / answer)
- {{"op":"trace","targets":[0,1,2]}}               walk along items one by one (traversal, search, a path through a flowchart)
- {{"op":"pointer","name":"i","target":2}}          array: named pointer under a cell; same name again moves it (i, j, left, right, mid, slow, fast)
- {{"op":"window","from":1,"to":3}}                 array: sliding window box; again to move it
- {{"op":"label","target":0,"text":"head"}}         1 to 3 words next to an item (max 4 labels per scene)
- {{"op":"change","target":2,"text":"25"}}          change an item's value (bars: "value": 25)
- {{"op":"add","text":"15","at":1}} / {{"op":"remove","target":1}} / {{"op":"swap","targets":[0,1]}}   row, stack, array, bars ("parent":"id" to add in a tree)
    "at" is the index the new item will have afterwards: inserting 20 between 10 and 30 in [10, 30] is "at": 1.
    Double-check that the picture after each step matches what the narration says.
- {{"op":"push","text":"30"}} / {{"op":"pop"}}         stack visual (top), or row as a queue; also {{"op":"enqueue","text":"5"}} / {{"op":"dequeue"}}
- {{"op":"connect","from":"A","to":"B"}}            network or tree
- {{"op":"set","cell":[1,2],"text":"3"}} / {{"op":"arrow","from":[0,1],"to":[1,1]}}   grid: fill a cell / show a dependency
- {{"op":"send","from":"u","to":"s","text":"request"}}   icons: a packet travels along a link
- {{"op":"draw","f":0}} / {{"op":"dot","f":0,"x":2,"text":"(2, 4)"}} / {{"op":"area","f":0,"from":0,"to":2}}   plot
- {{"op":"next"}}                                   equation, compare, bullets: reveal the next line
- {{"op":"line","target":3}}                         code panel: highlight line 3 (1-based); any step may also carry "line": n
- {{"op":"put","key":"7","value":"1"}} / {{"op":"get","key":"7"}} / {{"op":"del","key":"7"}}   map panel
- {{"op":"var","name":"best","value":"16"}}          vars panel
- {{"op":"push","text":"(1,2)"}} / {{"op":"pop"}}    stack panel
- {{"op":"note","text":"need 9 - 7 = 2"}}            one short line under the diagram (max 10 words or one formula); any step may carry "note"
Notes and labels state the idea or the value ("sum = 16, new best"), never describe the animation."""


def budget_text(n: int) -> str:
    if n > 0:
        return f"- Plan EXACTLY {n} scenes in total (the roadmap counts as one)."
    return ("- Choose the number of scenes yourself: one concept 5 to 7, a coding problem 6 to 8, a syllabus about 3 per topic "
            "(up to 45 in total). Depth matters more than brevity.")


def safe_scene(n: int, title: str, narration: str) -> str:
    """Plain Manim that always renders: title plus the narration split into short lines."""
    words = re.sub(r"[^A-Za-z0-9 ,.?!'\-]", "", narration).split()
    lines, cur = [], ""
    for w in words:
        if len(cur) + len(w) > 46:
            lines.append(cur.strip())
            cur = ""
        cur += w + " "
        if len(lines) == 4:
            break
    if cur.strip() and len(lines) < 4:
        lines.append(cur.strip())
    t = re.sub(r"[^A-Za-z0-9 ,.?!'\-]", "", title)[:40] or f"Part {n}"
    body = ",\n            ".join(f'Text("{l}", font_size=30)' for l in lines) or 'Text("", font_size=30)'
    return f'''from manim import *

class Lesson(Scene):
    def construct(self):
        title = Text("{t}", font_size=40, weight=BOLD).move_to(UP * 3.3)
        body = VGroup(
            {body}
        ).arrange(DOWN, buff=0.35).move_to(UP * 0.6)
        self.play(Write(title))
        for row in body:
            self.play(FadeIn(row, shift=UP * 0.2), run_time=0.8)
        self.wait(2)
'''


# ----------------------------------------------------------------------------- render
HERE = Path(__file__).resolve().parent
ENGINE = (HERE / "scene_engine.py").read_text(encoding="utf-8")
KINDS = {"row", "stack", "tree", "cycle", "network", "plot", "bars", "equation", "compare", "bullets", "array", "grid", "icons", "flow",
         "circuit", "picture", "timeline", "photo"}
CIRCUIT_PARTS = {"battery", "cell", "source", "dc", "ac", "generator", "bulb", "lamp", "light", "switch", "key", "ammeter", "voltmeter",
                 "galvanometer", "motor", "meter", "capacitor", "diode", "led", "inductor", "coil", "fuse", "resistor"}


def render(code: str, out_path: Path, cls: str = "Lesson") -> tuple[bool, str]:
    work = Path(tempfile.mkdtemp(prefix="lerno-"))
    try:
        (work / "scene.py").write_text(code, encoding="utf-8")
        p = subprocess.run(
            ["manim", "--resolution", "1280,720", "--frame_rate", "24", "--disable_caching", "--progress_bar", "none",
             "--media_dir", str(work / "media"), "scene.py", cls],
            cwd=work, capture_output=True, text=True, timeout=RENDER_TIMEOUT,
            env={**os.environ, "EXPLAINR_ICONS": str(HERE / "icons.json")},
        )
        mp4s = list((work / "media").rglob(f"{cls}.mp4"))
        if p.returncode == 0 and mp4s:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(mp4s[0]), out_path)
            return True, ""
        return False, (p.stderr or p.stdout)[-2500:]
    except subprocess.TimeoutExpired:
        return False, f"Render took longer than {RENDER_TIMEOUT}s."
    finally:
        shutil.rmtree(work, ignore_errors=True)


def spec_code(spec: dict) -> str:
    return ENGINE + "\nimport json as _json\nSPEC = _json.loads(" + repr(json.dumps(spec)) + ")\n"


def estimate_seconds(text: str) -> float:
    # browser voices read ~2.4 words a second
    return max(6.0, len(text.split()) / 2.4 + 0.6)


def audio_seconds(path: Path) -> float | None:
    try:
        out = subprocess.run(["ffprobe", "-v", "0", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, timeout=20).stdout.strip()
        return float(out) if out else None
    except Exception:
        return None


MURF_RATE = int(os.getenv("MURF_RATE", "-14"))   # a little slower than default: lessons are for learning
BEAT_GAP = 0.6                                    # seconds of silence between narration sentences


def murf_file(text: str, lang: str = "en-IN", voice_name: str | None = None) -> tuple[Path, str]:
    """Synthesize with Murf (cached on disk by voice + rate + text). Returns (path, public url)."""
    text = text.strip()[:2500]
    voice = voice_id(voice_name, lang)
    name = hashlib.sha1(f"{voice}|{MURF_RATE}|{text}".encode()).hexdigest()[:16] + ".mp3"
    out = MEDIA / "tts" / name
    if not out.exists():
        r = requests.post("https://api.murf.ai/v1/speech/stream",
                          headers={"api-key": MURF_KEY, "Content-Type": "application/json"},
                          json={"text": text, "voiceId": voice, "model": MURF_MODEL, "format": "MP3", "rate": MURF_RATE},
                          timeout=90)
        if r.status_code != 200 and voice != voice_id(None, lang):  # a voice Murf rejects: use the default one
            print(f"murf voice {voice} failed ({r.status_code}), using default", flush=True)
            return murf_file(text, lang, None)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
        if "audio" not in r.headers.get("content-type", "") or not r.content:
            raise ValueError("no audio")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(r.content)
    return out, f"/media/tts/{name}"


def narration_audio(says: list[str], voice: str | None = None) -> tuple[float, list[float], str | None]:
    """Voice each sentence separately and join them with short pauses, so the pace is calm and every animation step
    can start exactly when its sentence starts. Returns (total seconds, start time of each sentence, audio url)."""
    if MURF_KEY and says:
        try:
            paths = [murf_file(t, "en-IN", voice)[0] for t in says]
            lens = [audio_seconds(p_) or 0 for p_ in paths]
            if all(lens):
                name = hashlib.sha1(("|".join(says) + f"|{MURF_RATE}|{voice_id(voice)}").encode()).hexdigest()[:16] + "-n.mp3"
                out = MEDIA / "tts" / name
                if not out.exists():
                    inputs, parts = [], []
                    for i, p_ in enumerate(paths):
                        inputs += ["-i", str(p_)]
                        parts.append(f"[{i}:a]aresample=24000,apad=pad_dur={BEAT_GAP}[a{i}]")
                    cat = "".join(f"[a{i}]" for i in range(len(paths)))
                    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex",
                                    ";".join(parts) + f";{cat}concat=n={len(paths)}:v=0:a=1[out]", "-map", "[out]",
                                    "-c:a", "libmp3lame", "-b:a", "96k", str(out)], check=True, timeout=120)
                starts, t = [], 0.0
                for L in lens:
                    starts.append(round(t, 2))
                    t += L + BEAT_GAP
                return audio_seconds(out) or t, starts, f"/media/tts/{name}"
        except Exception as e:
            print(f"murf narration failed: {e}", flush=True)
    # browser voice fallback: estimate at a calm pace
    starts, t = [], 0.0
    for say in says:
        starts.append(round(t, 2))
        t += len(say.split()) / 2.3 + BEAT_GAP
    return max(6.0, t), starts, None


def _short(v, n=40):
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:n]


def _label(v, n=44):
    """Like _short, but cuts between words. For text people read, not for ids, which must match exactly."""
    s = re.sub(r"\s+", " ", str(v if v is not None else "")).strip()
    if len(s) <= n:
        return s
    cut = s[:n]
    return (cut if s[n] == " " or " " not in cut else cut.rsplit(" ", 1)[0]).rstrip(" ,;:")


def normalize_spec(d: dict, title: str, narration: str) -> dict:
    """Clamp whatever the LLM sent into something the engine can always draw."""
    v = d.get("visual") if isinstance(d.get("visual"), dict) else {}
    kind = str(v.get("kind", "")).lower().strip()
    kind = {"list": "row", "array": "row", "linkedlist": "row", "linked_list": "row", "pipeline": "row",
            "flow": "row", "graph": "network", "chart": "bars", "math": "equation",
            "comparison": "compare", "text": "bullets", "circuit_diagram": "circuit", "electric_circuit": "circuit", "schematic": "circuit",
            "illustration": "picture", "monument": "picture", "drawing": "picture", "place": "picture",
            "image": "photo", "portrait": "photo", "person": "photo", "art": "photo", "painting": "photo", "scene": "photo",
            "history": "timeline", "dates": "timeline", "binary_tree": "tree", "bst": "tree", "heap": "tree"}.get(kind, kind)
    if kind == "flowchart":
        kind = "flow"
    if v.get("kind") == "flow" or kind == "flow":
        kind = "flow"
    if kind not in KINDS:
        kind = "bullets"
    # a long chain of boxes (roadmaps, processes) reads better as a flowchart that snakes onto two rows
    if kind == "row" and v.get("arrows", True) and str(v.get("style", "boxes")).lower() == "boxes" and len(v.get("items") or []) >= 3 \
            and not v.get("terminal"):
        texts = [str(x.get("text") if isinstance(x, dict) else x) for x in (v.get("items") or [])]
        if any(len(t) > 10 for t in texts):
            v = {"kind": "flow", "items": [{"id": f"n{i}", "text": t, "shape": "start" if i == 0 else "end" if i == len(texts) - 1 else "step"}
                                           for i, t in enumerate(texts)]}
            kind = "flow"
    # a row of plain values is an array: give it indices so pointers and windows work
    if kind == "row" and str(v.get("style", "boxes")).lower() in ("boxes", "cells") and not v.get("terminal"):
        vals = [str(x.get("text") if isinstance(x, dict) else x).strip() for x in (v.get("items") or [])]
        if vals and all(re.fullmatch(r"-?\d+(\.\d+)?|[A-Za-z]|'.'|\".\"", x) for x in vals):
            kind = "array"
    out = {"kind": kind}
    if kind == "array":
        items = [_short(x.get("text") if isinstance(x, dict) else x, 6) for x in (v.get("items") or [])][:10]
        out["items"] = [x for x in items if x != ""] or [x for x in items]
        if "indices" in v:
            out["indices"] = bool(v["indices"])
    elif kind == "grid":
        rows = [[_short(c, 5) for c in (r if isinstance(r, list) else [r])][:10] for r in (v.get("rows") or [])][:8]
        if not rows and isinstance(v.get("size"), list):
            out["size"] = [max(1, min(8, int(v["size"][0]))), max(1, min(10, int(v["size"][1])))]
        out["rows"] = rows
        out["row_labels"] = [_short(x, 6) for x in (v.get("row_labels") or [])][:8]
        out["col_labels"] = [_short(x, 6) for x in (v.get("col_labels") or [])][:10]
        if not rows and "size" not in out:
            out["size"] = [3, 3]
    elif kind == "flow":
        items = []
        for i, x in enumerate((v.get("items") or [])[:10]):
            if isinstance(x, dict):
                sh = str(x.get("shape") or "step").lower()
                items.append({"id": _short(x.get("id") or x.get("text") or f"n{i}", 24), "text": _label(x.get("text") or x.get("id")),
                              "shape": sh if sh in ("start", "end", "step", "decision", "io") else "step"})
            elif x:
                items.append({"id": _short(x, 24), "text": _label(x), "shape": "step"})
        out["items"] = items or [{"id": "a", "text": title[:24], "shape": "step"}]
        out["edges"] = [[_short(e[0], 24), _short(e[1], 24)] + ([_short(e[2], 8)] if len(e) > 2 and e[2] else [])
                        for e in (v.get("edges") or []) if isinstance(e, (list, tuple)) and len(e) >= 2][:16]
    elif kind == "icons":
        items = []
        for x in (v.get("items") or [])[:8]:
            if isinstance(x, dict):
                items.append({"id": _short(x.get("id") or x.get("text"), 20), "icon": _short(x.get("icon"), 20),
                              "text": _short(x.get("text") or x.get("id"), 16)})
            elif x:
                items.append({"id": _short(x, 20), "icon": _short(x, 20), "text": _short(x, 16)})
        out["items"] = items or [{"id": "a", "icon": "idea", "text": title[:16]}]
        out["edges"] = [[_short(e[0], 20), _short(e[1], 20)] for e in (v.get("edges") or [])
                        if isinstance(e, (list, tuple)) and len(e) >= 2][:10]
        if "arrows" in v:
            out["arrows"] = bool(v["arrows"])
    elif kind in ("row", "stack", "cycle"):
        items = [_short(x.get("text") if isinstance(x, dict) else x, 14) for x in (v.get("items") or [])][:7]
        out["items"] = [x for x in items if x] or ([] if kind in ("stack", "row") else [title[:14]])
        if kind == "cycle" and len(out["items"]) < 3:
            kind = out["kind"] = "row"
        out["style"] = str(v.get("style", "boxes")).lower()
        for k in ("arrows", "indices"):
            if k in v:
                out[k] = bool(v[k])
        if v.get("terminal") and kind == "row" and out["style"] == "nodes":
            out["terminal"] = _short(v["terminal"], 8)
    elif kind in ("tree", "network"):
        items = []
        for x in (v.get("items") or [])[:15 if kind == "tree" else 8]:
            if isinstance(x, dict):
                items.append({"id": _short(x.get("id") or x.get("text"), 20), "text": _short(x.get("text") or x.get("id"), 10),
                              "parent": _short(x.get("parent"), 20) or None, "side": _short(x.get("side"), 6)})
            elif x is not None:
                items.append({"id": _short(x, 20), "text": _short(x, 10)})
        out["items"] = items or [{"id": "a", "text": title[:10]}]
        out["edges"] = [[_short(e[0], 20), _short(e[1], 20)] for e in (v.get("edges") or [])
                        if isinstance(e, (list, tuple)) and len(e) >= 2][:12]
        if "arrows" in v:
            out["arrows"] = bool(v["arrows"])
        out["style"] = str(v.get("style", "circles")).lower()
        if kind == "tree" and v.get("type"):
            out["type"] = _short(v.get("type"), 12)
    elif kind == "plot":
        fns = [{"expr": _short(f.get("expr"), 60), "label": _short(f.get("label") or f.get("expr"), 30)}
               for f in (v.get("functions") or []) if isinstance(f, dict) and f.get("expr")][:3]
        if not fns:
            kind, out = "bullets", {"kind": "bullets"}
        else:
            out["functions"] = fns
            try:
                x = [float(a) for a in v.get("x", [-5, 5])][:2]
                out["x"] = x if x[0] < x[1] else [-5, 5]
            except Exception:
                out["x"] = [-5, 5]
            try:
                y = [float(a) for a in v["y"]][:2]
                if y[0] < y[1]:
                    out["y"] = y
            except Exception:
                pass
            out["x_label"], out["y_label"] = _short(v.get("x_label", "x"), 12), _short(v.get("y_label", "y"), 12)
    elif kind == "bars":
        items = []
        for x in (v.get("items") or [])[:8]:
            if isinstance(x, dict):
                try:
                    items.append({"label": _short(x.get("label"), 12), "value": float(x.get("value", 0))})
                except Exception:
                    pass
        if items:
            out["items"] = items
        else:
            kind, out = "bullets", {"kind": "bullets"}
    elif kind == "equation":
        out["lines"] = [_short(x, 80) for x in (v.get("lines") or []) if str(x).strip()][:5] or [title]
    elif kind == "circuit":
        parts = []
        for i, x in enumerate((v.get("parts") or v.get("items") or [])[:10]):
            x = x if isinstance(x, dict) else {"type": str(x)}
            t = str(x.get("type") or x.get("kind") or "resistor").lower().strip()
            t = t if t in CIRCUIT_PARTS else next((c for c in CIRCUIT_PARTS if c in t), "resistor")
            q = {"id": _short(x.get("id") or f"{t}{i}", 16), "type": t, "label": _short(x.get("label") or x.get("value"), 14)}
            if str(x.get("branch", "")).strip().isdigit():
                q["branch"] = int(str(x["branch"]).strip())
            if x.get("across"):
                q["across"] = _short(x["across"], 16)
            if x.get("closed"):
                q["closed"] = True
            parts.append(q)
        out["parts"] = parts or [{"id": "b", "type": "battery", "label": ""}, {"id": "r", "type": "resistor", "label": "R"}]
    elif kind == "photo":
        def shot(x):
            src = str(x.get("source") or "").lower()
            o = {"source": "ai" if src in ("ai", "art", "generate", "generated", "illustration", "painting_ai") else "wiki",
                 "query": _short(x.get("query") or x.get("subject"), 60), "prompt": _short(x.get("prompt") or x.get("scene"), 320),
                 "caption": _short(x.get("caption") or x.get("name"), 40), "sub": _short(x.get("sub") or x.get("subtitle"), 50)}
            if o["source"] == "wiki" and not o["query"]:
                o["query"] = o["prompt"][:60] or title
            if o["source"] == "ai" and not o["prompt"]:
                o["prompt"] = o["query"] or title
            return o
        raw = [x for x in (v.get("shots") or []) if isinstance(x, dict)][:4] or [v]
        out["shots"] = [shot(x) for x in raw]
        out["points"] = [_short(p, 70) for p in (v.get("points") or []) if str(p).strip()][:4]
    elif kind == "picture":
        out["subject"] = _short(v.get("subject") or title, 40)
        out["style"] = _short(v.get("style"), 20)
        if v.get("sky"):
            out["sky"] = _short(v["sky"], 8)
    elif kind == "timeline":
        evs = []
        for x in (v.get("events") or v.get("items") or [])[:6]:
            if isinstance(x, dict):
                evs.append({"year": _short(x.get("year") or x.get("date") or x.get("label"), 12), "text": _short(x.get("text") or x.get("event"), 40),
                            "icon": _short(x.get("icon"), 20)})
            elif x:
                evs.append({"year": "", "text": _short(x, 40), "icon": ""})
        out["events"] = evs or [{"year": "", "text": title[:40], "icon": ""}]
    elif kind == "compare":
        for side in ("left", "right"):
            c = v.get(side) if isinstance(v.get(side), dict) else {}
            out[side] = {"title": _short(c.get("title"), 22), "points": [_short(p, 64) for p in (c.get("points") or [])][:4]}
    if out["kind"] == "bullets":
        pts = [_short(p, 90) for p in (v.get("points") or []) if str(p).strip()][:4]
        if not pts:
            pts = [_short(s_, 44) for s_ in re.split(r"(?<=[.!?])\s+", narration) if s_.strip()][:4]
        out["points"] = pts or [title]
    spec = {"title": _short(title, 48), "kicker": _short(d.get("kicker"), 36), "visual": out,
            "takeaway": _short(d.get("takeaway"), 60)}
    p = d.get("panel") if isinstance(d.get("panel"), dict) else None
    if p and str(p.get("kind")) in ("code", "map", "vars", "stack") and out["kind"] != "compare":
        pk = str(p["kind"])
        items = p.get("items") or []
        if pk == "code":
            items = [str(x)[:46] for x in items if isinstance(x, (str, int, float))][:12]
        elif pk in ("map", "vars"):
            items = [[_short(x[0], 12), _short(x[1], 14)] for x in items if isinstance(x, (list, tuple)) and len(x) >= 2][:8]
        else:
            items = [_short(x, 12) for x in items][:7]
        spec["panel"] = {"kind": pk, "title": _short(p.get("title"), 30), "items": items}
    return spec


# ----------------------------------------------------------------------------- jobs
def update(job_id: str, **kw):
    with jobs_lock:
        jobs[job_id].update(kw)


def beats_of(d: dict) -> list[dict]:
    beats = [b for b in (d.get("beats") or []) if isinstance(b, dict) and str(b.get("say") or "").strip()]
    if beats:
        return [{"say": str(b["say"]).strip(), "do": [x for x in (b.get("do") or []) if isinstance(x, dict) and x.get("op")]}
                for b in beats[:14]]
    # older shape: narration + steps, spread the steps over the sentences
    sents = [x for x in re.split(r"(?<=[.!?])\s+", str(d.get("narration") or d.get("title") or "")) if x.strip()] or ["."]
    steps = [x for x in (d.get("steps") or []) if isinstance(x, dict) and x.get("op")]
    out = [{"say": t, "do": []} for t in sents]
    for i, st in enumerate(steps):
        out[min(len(out) - 1, i * len(out) // max(len(steps), 1))]["do"].append(st)
    return out


def timed_steps(beats: list[dict], starts: list[float], seconds: float) -> list[dict]:
    """Each step starts while its own sentence is being spoken."""
    steps = []
    for i, b in enumerate(beats):
        start = starts[i] if i < len(starts) else seconds
        end = starts[i + 1] if i + 1 < len(starts) else seconds
        for k, st in enumerate(b["do"][:4]):
            steps.append({**st, "at": round(min(max(start, end - 0.4), start + 0.3 + k * 1.2), 2)})
    return steps[:18]


# ----------------------------------------------------------------------------- images (free: Wikipedia + Pollinations)
IMG_DIR = MEDIA / "img"
IMG_DIR.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "Xplainr/1.0 (https://github.com/Swastikkkkk/lerno)"}


def _save_image(content: bytes, key: str) -> str | None:
    from io import BytesIO
    from PIL import Image
    try:
        im = Image.open(BytesIO(content)).convert("RGB")
        if im.width < 200 or im.height < 200:
            return None
        im.thumbnail((1600, 1600))
        out = IMG_DIR / (hashlib.sha1(key.encode()).hexdigest()[:16] + ".jpg")
        im.save(out, "JPEG", quality=90)
        return str(out)
    except Exception as e:
        print("image decode failed:", e, flush=True)
        return None


def wiki_image(query: str) -> tuple[str | None, str]:
    """Lead image of the best-matching Wikipedia article (pageimages only returns freely licensed files)."""
    try:
        r = requests.get("https://en.wikipedia.org/w/api.php", headers=UA, timeout=15, params={
            "action": "query", "format": "json", "generator": "search", "gsrsearch": query, "gsrlimit": 3,
            "prop": "pageimages", "piprop": "thumbnail|name", "pithumbsize": 1400, "pilicense": "free", "redirects": 1})
        pages = sorted((r.json().get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
        for pg in pages:
            url = (pg.get("thumbnail") or {}).get("source")
            if not url:
                continue
            img = requests.get(url, headers=UA, timeout=20)
            if img.status_code == 200:
                path = _save_image(img.content, url)
                if path:
                    return path, f"Image: Wikimedia Commons ({pg.get('title', '')})"
    except Exception as e:
        print("wiki image failed:", e, flush=True)
    return None, ""


_media_log: list[str] = []
_ai_lock = threading.Lock()
_ai_last = [0.0]
POLL_TOKEN = os.getenv("POLLINATIONS_TOKEN", "")


def ai_image(prompt: str, seed: int = 7) -> tuple[str | None, str]:
    """Free text-to-image (Pollinations) for story scenes, objects and settings. Never used for real people.
    The anonymous tier allows one request per ~15 s per server, so calls are queued and retried."""
    from urllib.parse import quote
    style = ", cinematic digital painting, dramatic lighting, rich detail, 16:9, no text, no watermark"
    url = f"https://image.pollinations.ai/prompt/{quote(prompt[:400] + style)}"
    key = url + str(seed)
    cached = IMG_DIR / (hashlib.sha1(key.encode()).hexdigest()[:16] + ".jpg")
    if cached.exists():
        return str(cached), "AI illustration"
    headers = dict(UA, **({"Authorization": f"Bearer {POLL_TOKEN}"} if POLL_TOKEN else {}))
    for attempt in range(3):
        with _ai_lock:
            wait = 46 - (time.time() - _ai_last[0])
            if wait > 0 and not POLL_TOKEN:
                time.sleep(wait)
            try:
                r = requests.get(url, params={"width": 1280, "height": 720, "nologo": "true", "seed": seed, "model": "flux",
                                              "referrer": "lerno-peach.vercel.app"}, headers=headers, timeout=120)
            except Exception as e:
                r = None
                print("ai image failed:", e, flush=True)
            _ai_last[0] = time.time()
        if r is not None and r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
            path = _save_image(r.content, key)
            if path:
                return path, "AI illustration"
        print("ai image http", getattr(r, "status_code", None), "attempt", attempt + 1, flush=True)
        _media_log.append(f"ai {getattr(r, 'status_code', 'err')} {(getattr(r, 'text', '') or '')[:120]!r}")
        time.sleep(8 * (attempt + 1))
    return None, ""


def _gclient(space: str):
    """gradio_client renamed hf_token to token; connect with whichever this version takes (anonymous if no token)."""
    from gradio_client import Client
    tok = os.getenv("HF_TOKEN") or None
    if tok:
        for kw in ("token", "hf_token"):
            try:
                return Client(space, verbose=False, **{kw: tok})
            except TypeError:
                continue
    return Client(space, verbose=False)


def flux_space_image(prompt: str, seed: int = 7) -> tuple[str | None, str]:
    """Second free lane: FLUX.1-schnell on its public Hugging Face Space (ZeroGPU quota), used when Pollinations is busy."""
    try:
        c = _gclient("black-forest-labs/FLUX.1-schnell")
        res = c.predict(prompt[:400] + ", cinematic digital painting, dramatic lighting, rich detail", seed, False, 1280, 720, 4,
                        api_name="/infer")
        img = res[0] if isinstance(res, (list, tuple)) else res
        img = img.get("path") if isinstance(img, dict) else img
        if img and os.path.exists(img):
            path = _save_image(Path(img).read_bytes(), "flux|" + prompt + str(seed))
            if path:
                return path, "AI illustration"
    except Exception as e:
        msg = str(e)
        _media_log.append(f"flux space: {msg[:160]}")
        if "quota" in msg.lower():  # out of free GPU time for now: stop trying for 30 min
            _flux_ok[0] = False
            threading.Timer(1800, lambda: _flux_ok.__setitem__(0, True)).start()
    return None, ""


_flux_ok = [True]


def painted(prompt: str, seed: int = 7) -> tuple[str | None, str]:
    """AI image from the free lanes: the FLUX Space first (GPU quota), then Pollinations (1 image / 45 s anonymous)."""
    if POLL_TOKEN:
        p, c = ai_image(prompt, seed)
        if p:
            return p, c
    if _flux_ok[0]:
        p, c = flux_space_image(prompt, seed)
        if p:
            return p, c
    return ai_image(prompt, seed) if not POLL_TOKEN else (None, "")


def fetch_shot(sh: dict, seed: int) -> dict | None:
    if sh.get("source") == "ai":
        path, credit = painted(sh.get("prompt") or sh.get("query") or "", seed)
        if not path and sh.get("query"):
            path, credit = wiki_image(sh["query"])
    else:
        path, credit = wiki_image(sh.get("query") or "")
        if not path and sh.get("prompt"):
            path, credit = painted(sh["prompt"], seed)
    return {**sh, "path": path, "credit": credit} if path else None


_shot_pool = ThreadPoolExecutor(max_workers=4)


CLIP_BUDGET = int(os.getenv("CLIP_BUDGET", "12"))   # moving clips per server run (free GPU time is limited)
_clip_budget: list[str] = []
_clip_ok = [True]


def animate_still(image_path: str, prompt: str) -> str | None:
    """Free image-to-video: LTX-Video distilled on its public Hugging Face Space. Returns a folder of 1280x720 frames."""
    if not _clip_ok[0]:
        return None
    key = hashlib.sha1(f"{image_path}|{prompt}".encode()).hexdigest()[:16]
    out = IMG_DIR / f"clip-{key}"
    if out.exists() and len(list(out.glob("*.jpg"))) > 20:
        return str(out)
    try:
        from gradio_client import handle_file
        c = _gclient("Lightricks/ltx-video-distilled")
        motion = (prompt[:300] + ". Slow cinematic camera push in, gentle natural motion, wind, flickering light, "
                  "characters breathe and move slightly, film look")
        res = c.predict(motion, "worst quality, blurry, distorted, jittery, text, watermark", handle_file(image_path), None,
                        512, 896, "image-to-video", 4.0, 9, 42, True, 1.0, True, api_name="/image_to_video")
        vid = res[0] if isinstance(res, (list, tuple)) else res
        vid = vid.get("video") if isinstance(vid, dict) and "video" in vid else vid
        vid = vid.get("path") if isinstance(vid, dict) else vid
        if not vid or not os.path.exists(vid):
            raise RuntimeError(f"no video in {str(res)[:120]}")
        out.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", vid, "-vf",
                        "fps=24,scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720", "-q:v", "3",
                        str(out / "f%04d.jpg")], check=True, timeout=120)
        _clip_budget.append(key)
        return str(out) if len(list(out.glob("*.jpg"))) > 20 else None
    except Exception as e:
        msg = str(e)
        _media_log.append(f"ltx clip: {msg[:160]}")
        if "quota" in msg.lower():
            _clip_ok[0] = False
            threading.Timer(3600, lambda: _clip_ok.__setitem__(0, True)).start()
        return None


def resolve_media(spec: dict) -> dict:
    """Fetch every shot a photo visual needs before rendering; fall back to a drawn visual if none can be had."""
    v = spec.get("visual") or {}
    if v.get("kind") != "photo":
        return spec
    shots = v.get("shots") or []
    got = [f.result() for f in [_shot_pool.submit(fetch_shot, sh, 7 + i) for i, sh in enumerate(shots)]]
    seen, uniq = set(), []
    for g in got:
        if g and g["path"] not in seen:
            seen.add(g["path"])
            uniq.append(g)
    got = uniq
    if got:
        v["shots"] = got
        if spec.get("_story") and len(_clip_budget) < CLIP_BUDGET:
            first = got[0]
            clip = animate_still(first["path"], first.get("prompt") or first.get("caption") or spec.get("title", ""))
            if clip:
                first["clip"] = clip
        return spec
    _media_log.append(f"photo fallback: {[(s.get('source'), s.get('query')) for s in shots]}")
    text = " ".join(str(x) for s_ in shots for x in (s_.get("query"), s_.get("prompt"))) + " " + str(spec.get("title"))
    if any(w in text.lower() for w in ("taj", "fort", "pyramid", "eiffel", "temple", "stupa", "minar", "castle", "colosseum", "pagoda", "bridge")):
        spec["visual"] = {"kind": "picture", "subject": text[:60]}
    else:
        pts = [p for p in (v.get("points") or []) if p][:4] or [s_.get("caption") for s_ in shots if s_.get("caption")][:4] or [spec.get("title", "")]
        spec["visual"] = {"kind": "bullets", "points": pts}
    return spec


# ----------------------------------------------------------------------------- arithmetic check
_NUM = r"-?\d+(?:\.\d+)?"
_SYM_EQ = re.compile(rf"(?<![\w.])({_NUM}(?:\s*[-+−×x*/÷%^]\s*{_NUM})+)\s*=\s*({_NUM})(?!\w|\.\d)")
_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
          "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"]
_WN = rf"(?:{_NUM}|{'|'.join(_WORDS)})"
_WORD_EQ = re.compile(rf"(?<![\w.])({_WN})\s+(plus|minus|times|multiplied by|divided by)\s+({_WN})\s+(equals|is|makes|gives)\s+({_WN})(?!\w|\.\d)", re.I)


def _num(w: str) -> str:
    return str(_WORDS.index(w.lower())) if w.lower() in _WORDS else w


def _calc(expr: str) -> float | None:
    e = expr.replace("−", "-").replace("×", "*").replace("÷", "/").replace("^", "**")
    e = re.sub(r"(?<=\d)\s*x\s*(?=\d|-)", "*", e)
    if not re.fullmatch(r"[\d\s.+\-*/%()]+", e):
        return None
    try:
        return float(eval(e, {"__builtins__": {}}, {}))  # digits and operators only, checked above
    except Exception:
        return None


def _fmt(v: float, like: str) -> str:
    dec = len(like.split(".")[1]) if "." in like else 0
    return f"{v:.{dec}f}" if dec else (str(int(round(v))) if abs(v - round(v)) < 1e-9 else f"{v:.2f}".rstrip("0").rstrip("."))


def fix_math(text: str, fixes: dict) -> str:
    """Correct written arithmetic like '2 + 7 = 8' (the model sometimes slips) before it is narrated or drawn."""
    def sym(m):
        lhs, rhs = m.group(1), m.group(2)
        v = _calc(lhs)
        if v is None:
            return m.group(0)
        if "/" in lhs or "÷" in lhs:
            if abs(float(rhs) - int(v)) < 1e-9:  # integer division in code is fine
                return m.group(0)
        if abs(v - float(rhs)) < 1e-6 or ("." in rhs and abs(v - float(rhs)) < 0.5 * 10 ** -len(rhs.split(".")[1])):
            return m.group(0)
        good = _fmt(v, rhs)
        fixes[rhs] = good
        return m.group(0)[: m.start(2) - m.start(0)] + good + m.group(0)[m.end(2) - m.start(0):]

    def word(m):
        a_, op, b_, verb, rhs_w = m.groups()
        rhs = _num(rhs_w)
        sym_op = {"plus": "+", "minus": "-", "times": "*", "multiplied by": "*", "divided by": "/"}[op.lower()]
        v = _calc(f"{_num(a_)}{sym_op}{_num(b_)}")
        if v is None or abs(v - float(rhs)) < 1e-6 or (sym_op == "/" and abs(float(rhs) - int(v)) < 1e-9):
            return m.group(0)
        good = _fmt(v, rhs)
        fixes[rhs] = good
        return f"{a_} {op} {b_} {verb} {good}"
    return _WORD_EQ.sub(word, _SYM_EQ.sub(sym, text))


def _walk(o, fn):
    if isinstance(o, str):
        return fn(o)
    if isinstance(o, list):
        return [_walk(x, fn) for x in o]
    if isinstance(o, dict):
        return {k: _walk(v, fn) for k, v in o.items()}
    return o


def check_scene_math(d: dict) -> dict:
    fixes: dict = {}
    d = _walk(d, lambda t: fix_math(t, fixes))
    if fixes:
        _media_log.append(f"math fixed: {fixes}")
        # a "target"/"sum" that was built on the wrong total follows the correction
        keys = ("target", "sum", "total", "result", "answer")

        def follow(o):
            if isinstance(o, dict):
                out = {}
                for k, v in o.items():
                    if isinstance(v, (str, int, float)) and any(w in str(k).lower() for w in keys) and str(v).strip() in fixes:
                        v = fixes[str(v).strip()]
                    elif isinstance(v, dict) and any(w in str(v.get("name", v.get("label", ""))).lower() for w in keys) \
                            and str(v.get("value", "")).strip() in fixes:
                        v = {**v, "value": fixes[str(v["value"]).strip()]}
                    out[k] = follow(v)
                return out
            if isinstance(o, list):
                return [follow(x) for x in o]
            return o
        d = follow(d)
        for wrong, good in fixes.items():
            pat = re.compile(rf"\b(target|sum|total)(\s+(?:of|is|=|equals|value))?\s+{re.escape(wrong)}(?![\w.])", re.I)
            d = _walk(d, lambda t, pat=pat, good=good: pat.sub(lambda m: m.group(0)[: len(m.group(0)) - len(wrong)] + good, t))
    return d


def write_scene(job_id: str, slot: int, d: dict) -> tuple[dict, dict]:
    """Narration, quiz and the render spec for one scene (runs in the writer thread, includes the TTS call)."""
    d = check_scene_math(d)
    title = _short(d.get("title"), 48) or f"Part {slot + 1}"
    beats = beats_of(d)
    narration = " ".join(b["say"] for b in beats)
    with jobs_lock:
        voice = (jobs.get(job_id) or {}).get("voice")
    seconds, starts, audio_url = narration_audio([b["say"] for b in beats], voice)
    choices = [str(c) for c in (d.get("choices") or [])][:4]
    if len(choices) < 2:
        choices = ["I understand this part", "I need to see it again"]
    ci = d.get("correct_index", 0)
    spec = normalize_spec(d, title, narration)
    with jobs_lock:
        jk, topic = (jobs.get(job_id) or {}).get("kind"), (jobs.get(job_id) or {}).get("topic", "")
    if jk == "story":
        spec["_story"] = True
    if jk == "story" and spec["visual"]["kind"] not in ("photo", "picture"):
        first = beats[0]["say"] if beats else title
        spec["visual"] = {"kind": "photo", "points": [], "shots": [
            {"source": "ai", "prompt": f"{topic}: {title}. {first}"[:320], "query": f"{topic} {title} painting"[:60], "caption": title[:40], "sub": ""},
            {"source": "wiki", "query": f"{topic} {title}"[:60], "prompt": f"{topic}, {title}"[:320], "caption": "", "sub": ""}]}
    spec = resolve_media(spec)
    spec["steps"] = timed_steps(beats, starts, seconds)
    spec["duration"] = round(seconds + 0.9, 2)
    info = {
        "title": title, "narration": narration, "audio_url": audio_url, "voice": voice or "nikhil",
        "visual": (spec.get("visual") or {}).get("kind"), "asked": str((d.get("visual") or {}).get("kind", ""))[:20],
        "assessment": {"multiple_choice": {
            "question": d.get("question") or f"Did this explain {title.lower()}?",
            "choices": choices,
            "correct_index": int(ci) if str(ci).isdigit() and int(ci) < len(choices) else 0,
        }},
    }
    return info, spec


def render_scene(job_id: str, slot: int, spec: dict, narration: str):
    n = slot + 1
    out = MEDIA / job_id / f"Scene{n}.mp4"
    ok, err = render(spec_code(spec), out)
    if not ok:  # the engine skips bad steps itself; this catches anything else: no steps, then plain text
        print(f"scene {n} render failed: {err[-600:]}", flush=True)
        ok, err = render(spec_code({**spec, "steps": [], "panel": None}), out)
    if not ok:
        ok, _ = render(safe_scene(n, spec.get("title", ""), narration), out)
    with jobs_lock:
        j = jobs.get(job_id)
        if not j:
            return
        sc = j["scenes"][slot]
        sc["video_url"] = f"/media/{job_id}/Scene{n}.mp4" if ok else None
        sc["status"] = "ready" if ok else "failed"
        j["done_scenes"] += 1
        done, total = j["done_scenes"], len(j["scenes"])
        j["stage"] = f"Animated {done} of {total} scenes"
        j["progress"] = 0.15 + 0.85 * done / total
        if done >= total:
            j["status"], j["stage"], j["progress"] = "done", "Ready", 1.0
            recent[j["cache"]] = job_id


def write_chunk(job_id: str, key: str | None, plan: dict, chunk: list[tuple[int, dict]]):
    outline = "; ".join(f"{c.get('title')}: " + ", ".join(x.get("title", "") for x in c.get("scenes", []))
                        for c in plan.get("chapters", []))[:2500]
    todo = "\n".join(f"{k + 1}. [{x.get('role', 'explain')}] {x.get('title', '')} (visual: {x.get('visual') or 'best fit'}): {x.get('goal', '')}"
                     for k, (_, x) in enumerate(chunk))
    prompt = SCENES.format(topic=plan.get("topic", ""), audience=plan.get("audience", "curious student"),
                           outline=outline, count=len(chunk), chapter=chunk[0][1].get("chapter", ""), todo=todo)
    if plan.get("kind") == "story":
        prompt += STORY_MODE
    got = []
    for attempt in range(4):
        try:
            got = [x for x in ask_json(prompt, key, max_tokens=3200 * len(chunk) + 1500,
                                       temperature=0.6 + 0.1 * attempt).get("scenes", []) if isinstance(x, dict)]
        except BadKey:
            key = None  # a broken visitor key should not sink a long lesson; go keyless
        except (FreeQuota, NeedKey) as e:
            print(f"scene batch rate limited, waiting: {e}", flush=True)
            time.sleep(20 * (attempt + 1))
        except Exception as e:
            print(f"scene batch unusable: {e}", flush=True)
        if got:
            break
    for k, (slot, plan_scene) in enumerate(chunk):
        thin = k >= len(got) or len([b for b in (got[k].get("beats") or []) if isinstance(b, dict) and b.get("say")]) < 4
        if thin and len(chunk) > 1:  # cut off by the output limit: write this one scene on its own
            one = (STORY_MODE if plan.get("kind") == "story" else "") + SCENES.format(topic=plan.get("topic", ""), audience=plan.get("audience", "curious student"), outline=outline,
                                count=1, chapter=plan_scene.get("chapter", ""),
                                todo=f"1. [{plan_scene.get('role', 'explain')}] {plan_scene.get('title', '')} (visual: {plan_scene.get('visual') or 'best fit'}): {plan_scene.get('goal', '')}")
            try:
                again = [x for x in ask_json(one, key, max_tokens=4500).get("scenes", []) if isinstance(x, dict)]
                if again:
                    got = got + [{}] * (k + 1 - len(got)) if k >= len(got) else got
                    got[k] = again[0]
            except Exception as e:
                print(f"single scene retry failed: {e}", flush=True)
        d = got[k] if k < len(got) and got[k] else {"title": plan_scene.get("title"), "narration": plan_scene.get("goal"),
                                         "visual": {"kind": "bullets", "points": []}}
        d.setdefault("title", plan_scene.get("title"))
        if plan.get("kind") == "story":  # stories are not lessons: no "Context" / "Step 2" labels
            d["kicker"] = _short(plan.get("topic"), 36)
        elif not d.get("kicker"):
            d["kicker"] = plan_scene.get("chapter") if plan.get("kind") == "syllabus" else str(plan_scene.get("role", "")).title()
        info, spec = write_scene(job_id, slot, d)
        with jobs_lock:
            if job_id in jobs:
                jobs[job_id]["scenes"][slot].update(info, status="rendering")
        render_pool.submit(render_scene, job_id, slot, spec, info["narration"])


def run_job(job_id: str, req: str, key: str | None, want: int):
    try:
        update(job_id, status="running", stage="Planning the lesson", progress=0.04)
        plan = {}
        for _ in range(2):
            try:
                plan = ask_json(PLAN.format(req=req.replace('"""', "'")[:6000], budget=budget_text(want)), key, max_tokens=9000)
            except (FreeQuota, BadKey, NeedKey):
                raise
            except Exception as e:
                print(f"plan unusable: {e}", flush=True)
            if any(isinstance(c, dict) and c.get("scenes") for c in plan.get("chapters", [])):
                break
        flat = []
        for c in plan.get("chapters", []):
            if not isinstance(c, dict):
                continue
            for x in c.get("scenes", []):
                if isinstance(x, dict) and x.get("title"):
                    flat.append({**x, "chapter": _short(c.get("title"), 40)})
        flat = flat[: (want or MAX_SCENES)]
        if flat and str(flat[0].get("role", "")).lower() != "roadmap" and len(flat) > 2 and plan.get("kind") != "story":
            flat[0]["goal"] = "Start with why this matters and a flowchart roadmap of the lesson, then: " + str(flat[0].get("goal", ""))
        if not flat:
            raise RuntimeError("Could not plan a lesson for that request. Try rephrasing it.")
        scenes = [{"scene_number": i + 1, "title": _short(x.get("title"), 48), "chapter": x["chapter"], "role": x.get("role", ""),
                   "narration": "", "video_url": None, "audio_url": None, "status": "writing",
                   "assessment": {"multiple_choice": {"question": "", "choices": [], "correct_index": 0}}}
                  for i, x in enumerate(flat)]
        update(job_id, topic=plan.get("topic", req[:80]), audience=plan.get("audience", ""), kind=plan.get("kind", ""),
               scenes=scenes, total=len(scenes), stage=f"Writing {len(scenes)} scenes", progress=0.15)
        # chunks never cross chapters and hold at most 2 long scenes, so replies stay within the model's output limit
        chunks, cur = [], []
        for i, x in enumerate(flat):
            if cur and (len(cur) >= 2 or cur[-1][1]["chapter"] != x["chapter"]):
                chunks.append(cur)
                cur = []
            cur.append((i, x))
        if cur:
            chunks.append(cur)
        futs = [writer_pool.submit(write_chunk, job_id, key, plan, ch) for ch in chunks]
        for f in futs:
            f.result()
    except NeedKey:
        update(job_id, status="error", stage="Failed", error="Add your Gemini API key to generate lessons.", code="NEED_KEY")
    except FreeQuota as e:
        update(job_id, status="error", stage="Failed", error=str(e), code="NEED_KEY")
    except BadKey as e:
        update(job_id, status="error", stage="Failed", error=str(e), code="BAD_KEY")
    except Exception as e:
        print(f"job {job_id} failed: {e}", flush=True)
        update(job_id, status="error", stage="Failed", error=str(e))


def cache_key(req: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", req.lower()).strip()


def sweep():
    while True:
        cutoff = time.time() - JOB_TTL
        with jobs_lock:
            old = [k for k, v in jobs.items() if v["created"] < cutoff]
            for k in old:
                jobs.pop(k, None)
        for k in old:
            shutil.rmtree(MEDIA / k, ignore_errors=True)
        time.sleep(600)


threading.Thread(target=sweep, daemon=True).start()


# ----------------------------------------------------------------------------- routes
class GenerateIn(BaseModel):
    prompt: str
    scenes: int = 0   # 0 = let the planner decide
    voice: str = "nikhil"


class ChatIn(BaseModel):
    lang: str = "en-IN"
    message: str
    lesson: str = ""
    content: str = ""
    question: str = ""
    history: list[dict] = []


class TtsIn(BaseModel):
    text: str
    lang: str = "en-IN"
    voice: str | None = None


class TranslateIn(BaseModel):
    texts: list[str]
    lang: str = "en-IN"


@app.get("/debug/media")
def debug_media(q: str = "Rama Ravana painting"):
    """Status of the free image sources from this server (no secrets)."""
    out = {"log": _media_log[-12:]}
    p, c = wiki_image(q)
    out["wiki"] = bool(p)
    try:
        r = requests.get("https://image.pollinations.ai/prompt/test%20red%20apple", params={"width": 256, "height": 256, "nologo": "true"},
                         headers=UA, timeout=60)
        out["pollinations"] = [r.status_code, r.headers.get("content-type"), r.text[:160] if not r.headers.get("content-type", "").startswith("image") else ""]
    except Exception as e:
        out["pollinations"] = str(e)[:160]
    return out


@app.get("/health")
def health():
    return {"ok": True, "server_key": bool(GEMINI_KEY), "nvidia": bool(NVIDIA_KEY), "free_llm": FREE_URL, "murf": bool(MURF_KEY), "jobs": len(jobs)}


CLARIFY = """A learner typed this into an app that turns a request into an animated video lesson:
<<{req}>>

Is it specific enough to make a great lesson? It is NOT specific when it is just a broad name that could mean very different
videos (e.g. "Taj Mahal": its history, how it was built, its architecture? "Ramayana": the whole story, one episode like Ravana's
defeat, the characters?). Coding problems, clear questions, named concepts with an obvious lesson ("binary search", "Ohm's law",
"photosynthesis") and anything already detailed ARE specific.

Return JSON only: {{"specific": true}} or
{{"specific": false, "question": "short question, max 9 words", "options": ["3 specific, vivid lesson requests the learner might want, each max 12 words"]}}"""


STORY_MODE = """

STORY MODE (this overrides the teaching rules above): this is a cinematic documentary, not a lesson.
- Narrate like a documentary narrator: vivid, concrete, present tense, sensory detail, names, places. No "in this lesson",
  no "let's learn", no definitions, no recap of what we learned. Each scene's first beat flows on from the previous scene.
- EVERY scene uses this visual (3 or 4 shots, one per 2 or 3 beats, in story order):
  {"kind":"photo","shots":[
     {"source":"wiki","query":"Wikipedia article or painting to show (real place, real person, famous painting)","caption":"short name card","sub":"one line"},
     {"source":"ai","prompt":"one detailed sentence: who, how they look, what they do, where, light and mood","query":"Wikipedia search for a real painting of the same moment","caption":"..."}]}
  Use "wiki" for real places, monuments, real people and well-known paintings; "ai" for story moments nobody photographed.
  Characters must look consistent across shots (repeat their key look in every prompt, e.g. "blue-skinned Rama in golden armour").
- Steps: {"op":"shot","target":1} switches to that shot (the camera keeps drifting; transitions are automatic). Put one shot
  step on the beat where the narration reaches that moment. Do not use zoom/wide.
- "question" and "choices" may be about the story (what happened, who did it)."""


class ClarifyIn(BaseModel):
    prompt: str


_clarify_cache: dict[str, dict] = {}


@app.post("/clarify")
def clarify(body: ClarifyIn):
    req = body.prompt.strip()[:400]
    if not req or len(req.split()) > 8 or "\n" in req:
        return {"specific": True}
    if req.lower() in _clarify_cache:
        return _clarify_cache[req.lower()]
    try:
        d = ask_json(CLARIFY.format(req=req), None, temperature=0.4, max_tokens=400)
        opts = [str(o).strip()[:90] for o in (d.get("options") or []) if str(o).strip()][:3]
        out = {"specific": True} if d.get("specific", True) or len(opts) < 2 else \
            {"specific": False, "question": str(d.get("question") or "What should the lesson focus on?")[:80], "options": opts}
    except Exception as e:
        print("clarify failed:", e, flush=True)
        out = {"specific": True}
    _clarify_cache[req.lower()] = out
    return out


@app.post("/generate")
def generate(body: GenerateIn, x_gemini_key: str | None = Header(default=None)):
    req = body.prompt.strip()[:6000]
    if not req:
        raise HTTPException(400, "Tell me what you want to learn.")
    want = max(0, min(MAX_SCENES, int(body.scenes or 0)))
    voice = body.voice if body.voice in VOICES else "nikhil"
    ck = f"{want}|{voice}|{cache_key(req)}"
    with jobs_lock:
        prev = jobs.get(recent.get(ck, ""))
        if prev and prev["status"] == "done":
            return {"job_id": prev["id"]}
    job_id = uuid.uuid4().hex[:12]
    with jobs_lock:
        jobs[job_id] = {"id": job_id, "status": "queued", "stage": "Queued", "progress": 0.0,
                        "prompt": req, "scenes": [], "done_scenes": 0, "created": time.time(), "cache": ck, "voice": voice}
    pool.submit(run_job, job_id, req, x_gemini_key, want)
    return {"job_id": job_id}


@app.get("/jobs/{job_id}")
def job(job_id: str):
    with jobs_lock:
        j = jobs.get(job_id)
        if not j:
            raise HTTPException(404, "That lesson has expired. Generate it again.")
        return {k: v for k, v in j.items() if k not in ("created", "cache")}


@app.post("/chat")
def chat(body: ChatIn, x_gemini_key: str | None = Header(default=None)):
    history = "\n".join(f"{'Student' if h.get('role') == 'user' else 'Tutor'}: {h.get('text', '')}"
                        for h in body.history[-8:])
    prompt = (f"You are a friendly tutor. Lesson: \"{body.lesson}\". Lesson text: \"{body.content}\". "
              f"Current quiz question: \"{body.question}\".\n{history}\nStudent: {body.message}\n"
              "Answer in 2 to 4 short sentences. Don't give away the quiz answer directly; guide them."
              + (f" Reply in {LANGS[body.lang][0]}." if body.lang in LANGS and body.lang != "en-IN" else ""))
    try:
        return {"reply": ask(prompt, x_gemini_key, temperature=0.7, max_tokens=400)}
    except (NeedKey, FreeQuota):
        raise HTTPException(401, {"code": "NEED_KEY", "message": "The tutor is busy right now. Try again in a minute."})
    except BadKey as e:
        raise HTTPException(401, {"code": "BAD_KEY", "message": str(e)})
    except Exception:
        raise HTTPException(502, "The tutor is busy, try again in a moment.")


def llm_translate(texts: list[str], language: str) -> list[str]:
    prompt = (f"Translate each string in this JSON array into {language}. Keep numbers, code and technical "
              f"terms like node, head, tail as they are. Return JSON {{\"texts\": [...]}} with the same order "
              f"and length.\n{json.dumps(texts, ensure_ascii=False)}")
    out = ask_json(prompt, None, temperature=0.2, max_tokens=3000).get("texts") or []
    return [str(o) for o in out][:len(texts)] + texts[len(out):]


@app.get("/languages")
def languages():
    return [{"code": k, "name": v[0], "native": v[1]} for k, v in LANGS.items()]


@app.post("/translate")
def translate(body: TranslateIn):
    """Translate lesson text with Murf. English (or no key) returns the text unchanged."""
    texts = [t if isinstance(t, str) else "" for t in body.texts][:40]
    if body.lang not in LANGS or body.lang == "en-IN" or not MURF_KEY:
        return {"texts": texts}
    todo = [t for t in dict.fromkeys(texts) if t.strip() and (body.lang, t) not in _translations]
    if todo:
        try:
            r = requests.post("https://api.murf.ai/v1/text/translate",
                              headers={"api-key": MURF_KEY, "Content-Type": "application/json"},
                              json={"targetLanguage": body.lang, "texts": todo}, timeout=60)
            if r.status_code == 400:  # Murf can't translate into this language; use the LLM instead
                out = llm_translate(todo, LANGS[body.lang][0])
            else:
                r.raise_for_status()
                out = [item.get("translated_text") or src for src, item in zip(todo, r.json().get("translations", []))]
            for src, t in zip(todo, out):
                _translations[(body.lang, src)] = t or src
        except Exception as e:
            print(f"translate failed: {e}", flush=True)
            raise HTTPException(503, "Translation unavailable right now")
    if len(_translations) > 5000:
        _translations.clear()
    return {"texts": [_translations.get((body.lang, t), t) for t in texts]}


@app.post("/tts")
def tts(body: TtsIn):
    if not MURF_KEY:
        raise HTTPException(503, "No TTS key, use the browser voice")
    try:
        _, url = murf_file(body.text, body.lang, body.voice)
        return {"audio_url": url}
    except Exception as e:
        print(f"murf failed: {e}", flush=True)
        raise HTTPException(503, "TTS unavailable, use the browser voice")
