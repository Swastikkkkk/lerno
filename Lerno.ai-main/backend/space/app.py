"""HF Space entry (Gradio SDK, ZeroGPU free tier).
On boot it pulls main.py, scene_engine.py and icons.json (plus the Inter font) from GitHub (EXPLAINR_REF, default
main), so deploying the backend is just restarting the Space. Gradio owns the server there, so ExplAInr's FastAPI
routes are added to the app Gradio creates, plus open CORS for the Vercel frontend."""
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

_REF = os.getenv("EXPLAINR_REF", "main")
_RAW = f"https://raw.githubusercontent.com/Swastikkkkk/lerno/{_REF}/Lerno.ai-main/backend/"
_HERE = Path(__file__).resolve().parent


def _fetch(name: str, dest: Path):
    try:
        data = urllib.request.urlopen(_RAW + name, timeout=30).read()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        print(f"fetched {name} @ {_REF} ({len(data)} bytes)", flush=True)
    except Exception as e:  # keep whatever copy is already there
        print(f"could not fetch {name}: {e}", flush=True)


for _f in ("main.py", "scene_engine.py", "icons.json"):
    _fetch(_f, _HERE / _f)
for _f in ("Inter-Regular.otf", "Inter-Medium.otf", "Inter-SemiBold.otf", "Inter-Bold.otf"):
    _fetch(f"fonts/{_f}", Path.home() / ".fonts" / _f)
subprocess.run(["fc-cache", "-f"], capture_output=True)
try:
    import json_repair  # noqa: F401
except ImportError:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "json-repair"], capture_output=True)

os.environ.setdefault("GRADIO_SSR_MODE", "false")

import spaces
import gradio as gr
import gradio.routes as gr_routes
from fastapi.middleware.cors import CORSMiddleware
from main import app as lerno


@spaces.GPU(duration=1)
def _noop():
    return "ok"  # ZeroGPU needs one GPU function; ExplAInr itself runs on CPU


_create = gr_routes.App.create_app


def _create_with_lerno(*args, **kwargs):
    gapp = _create(*args, **kwargs)
    for route in reversed([r for r in lerno.routes if getattr(r, "path", "") not in ("/docs", "/openapi.json", "/redoc", "/docs/oauth2-redirect")]):
        gapp.router.routes.insert(0, route)
    gapp.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
    return gapp


gr_routes.App.create_app = staticmethod(_create_with_lerno)

with gr.Blocks(title="ExplAInr backend") as demo:
    gr.Markdown("ExplAInr backend is running. API: /health, /generate, /jobs/{id}, /chat")

if __name__ == "__main__":
    demo.launch(ssr_mode=False)
