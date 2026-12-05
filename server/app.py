"""ChordLogic-XAI back end (FastAPI, run with Uvicorn).

    cd server
    .venv/Scripts/python -m uvicorn app:app --port 8000          (Windows; Linux: .venv/bin/python)

Endpoints (README.md has the full contract):
  GET    /api/health                  which model answers: mock or real, the adapter and whether it is Run 3's
  POST   /api/generate                the paper's main endpoint (schemas.GenerateRequest -> GenerateResponse)
  POST   /api/generate/stream         the same answer, with a draft of the explanation first (newline-delimited JSON)
  GET    /api/session/{session_id}    that session's memory records (for the learner's own view and the tests)
  DELETE /api/session/{session_id}    deletes that session's memory (after the user study: Data Privacy Act)
"""

import collections
import json
import logging
import queue
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

import settings
import tutor
from engine import load_engine
from memory import SessionMemory, valid_session_id
from schemas import GenerateRequest, GenerateResponse, HealthResponse

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("chordlogic")
STATE = {}


@asynccontextmanager
async def lifespan(app):
    t = time.perf_counter()
    engine = load_engine()  # the real model loads once here (about 20 s on a T4 once the files are on disk)
    STATE["engine"] = engine
    STATE["memory"] = SessionMemory(settings.SESSION_DIR, settings.MAX_PROMPT_TOKENS, engine.count_tokens)
    log.info("model %s ready in %.1f s", engine.name, time.perf_counter() - t)
    yield
    if hasattr(engine, "close"):  # llamacpp mode: stop the llama.cpp server too
        engine.close()
    STATE.clear()


app = FastAPI(title="ChordLogic-XAI API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.ALLOWED_ORIGINS, allow_methods=["GET", "POST", "DELETE"],
                   allow_headers=["Content-Type"])


@app.exception_handler(RequestValidationError)
async def bad_request(request, exc):
    """400 with the field names only (the guide's rule: safe error messages, never the input back)."""
    fields = sorted({".".join(str(x) for x in e["loc"][1:]) or "body" for e in exc.errors()})
    return JSONResponse(status_code=400, content={"error": "invalid request", "fields": fields})


class RateLimit:
    """At most N requests a minute per session and per client address (one learner must not block the GPU)."""

    def __init__(self, per_minute):
        self.per_minute, self.hits, self.lock = per_minute, collections.defaultdict(collections.deque), threading.Lock()

    def allow(self, *names):
        now = time.time()
        with self.lock:
            for name in names:
                q = self.hits[name]
                while q and now - q[0] > 60:
                    q.popleft()
                if len(q) >= self.per_minute:
                    return False
            for name in names:
                self.hits[name].append(now)
        return True


LIMIT = RateLimit(settings.RATE_LIMIT_PER_MINUTE)


@app.get("/api/health", response_model=HealthResponse)
def health():
    engine = STATE.get("engine")
    return {"ok": engine is not None, "model": settings.MODEL_MODE, "model_ready": engine is not None,
            "version": "v2" if settings.V2 else "evaluated", **(engine.info if engine else {})}


def check_request(body, request):
    if body.session_id is not None and not valid_session_id(body.session_id):
        raise HTTPException(status_code=400, detail="invalid session_id")
    client = request.client.host if request.client else "unknown"
    if not LIMIT.allow(f"ip:{client}", f"session:{body.session_id or client}"):
        raise HTTPException(status_code=429, detail="too many requests, wait a minute")
    if "engine" not in STATE:
        raise HTTPException(status_code=503, detail="the model is still loading")


@app.post("/api/generate", response_model=GenerateResponse)
def generate(body: GenerateRequest, request: Request):
    check_request(body, request)
    return tutor.answer(body, STATE["engine"], STATE["memory"])


@app.post("/api/generate/stream")
def generate_stream(body: GenerateRequest, request: Request):
    """The same answer as /api/generate, sent as lines of JSON:
      {"type": "draft", "text": ...}   the explanation so far, NOT checked yet (the web page shows it faded)
      {"type": "retry"}                the first try was rejected; FretBot is checking another answer
      {"type": "final", "answer": ...} the checked answer, exactly what /api/generate returns
      {"type": "error"}                something failed; nothing else follows
    Only the final answer has passed the guardrail. The draft is shown as "checking" and is always replaced."""
    check_request(body, request)
    events = queue.Queue()
    engine, memory = STATE["engine"], STATE["memory"]

    def work():
        try:
            out = GenerateResponse(**tutor.answer(body, engine, memory, on_event=events.put))
            events.put({"type": "final", "answer": out.model_dump(mode="json")})
        except Exception:  # noqa: BLE001  (the learner gets a short error, the log gets the details)
            log.exception("stream answer failed")
            events.put({"type": "error"})

    threading.Thread(target=work, daemon=True).start()

    def lines():
        while True:
            event = events.get()
            yield json.dumps(event, ensure_ascii=False) + "\n"
            if event["type"] in ("final", "error"):
                return

    return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-cache"})


if settings.DEBUG:
    @app.post("/api/debug/raw")
    def debug_raw(body: dict):
        """Debug only (CHORDLOGIC_DEBUG=1, never on a public host): the model's raw explanation for a question, with
        an optional system prompt and answer prefix. Used to tune FretBot's teacher prompt."""
        engine = STATE["engine"]
        question = {"instruction": body["instruction"], "input": body["input"], "output": ""}
        if body.get("prefix") and hasattr(engine, "_generate"):
            text = engine._generate(question, engine.expl_gen, body["prefix"], "", body.get("system"))
            return {"text": body["prefix"] + text}
        return {"text": engine.explanation(question, "", body.get("system"), plain_text=bool(body.get("plain_text")))}


@app.get("/api/session/{session_id}")
def session_memory(session_id: str):
    if not valid_session_id(session_id):
        raise HTTPException(status_code=400, detail="invalid session_id")
    return {"session_id": session_id, "records": STATE["memory"].load_session_memory(session_id)}


@app.delete("/api/session/{session_id}")
def delete_session(session_id: str):
    if not valid_session_id(session_id):
        raise HTTPException(status_code=400, detail="invalid session_id")
    return {"session_id": session_id, "deleted": STATE["memory"].delete(session_id)}
