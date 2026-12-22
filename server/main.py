"""Optional online second opinion: an ensemble of context networks too heavy to run every 0.48 s on
a phone. Audio is analysed in memory and never stored.

run: uvicorn server.main:app --host 0.0.0.0 --port 8000     (from the repository root)
"""
from pathlib import Path
from threading import Lock

import numpy as np
from fastapi import FastAPI, HTTPException, Request

from context_engine.config import MODELS, SR
from context_engine.pipeline import Net, memory, perceive

app = FastAPI(title="Sound Aware server")
_lock = Lock()                                   # TFLite interpreters are not thread-safe
_nets = {}


def nets():
    if not _nets:
        _nets["p"] = Net(MODELS / "perception.tflite")
        _nets["c"] = [Net(f) for f in sorted((Path(__file__).parent / "models").glob("*.tflite"))]
    return _nets


@app.get("/health")
def health():
    return {"ok": True, "ensemble": len(nets()["c"])}


def _analyse(y):
    with _lock:
        n = nets()
        emb, pros, _ = perceive(n["p"], y)
        r = [c(memory(emb), memory(pros)) for c in n["c"]]
    return np.mean([x[8] for x in r], 0), np.mean([x[4] for x in r], 0)


@app.post("/analyse")
async def analyse(request: Request):
    """Body: raw little-endian PCM16 mono 16 kHz, 1 to 12 s."""
    from fastapi.concurrency import run_in_threadpool
    raw = await request.body()
    if len(raw) % 2 or not SR * 2 <= len(raw) <= SR * 2 * 12:
        raise HTTPException(422, "Send 1 to 12 seconds of 16 kHz mono PCM16.")
    s, u = await run_in_threadpool(_analyse, np.frombuffer(raw, "<i2").astype(np.float32) / 32767)
    return {"situation": s.tolist(), "urgency": u.tolist()}
