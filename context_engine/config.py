"""Shared constants. The TFLite graphs embed every DSP step, so the phone never
re-implements feature extraction and cannot drift from training."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKSPACE = ROOT.parent
DATASET = Path(os.environ.get("SOUND_DATASET", WORKSPACE / "dataset"))
EXTERNAL = Path(os.environ.get("SOUND_EXTERNAL", WORKSPACE / "external"))
CACHE = Path(os.environ.get("SOUND_CACHE", WORKSPACE / "work"))
RESULTS = ROOT / "context_engine" / "results"
MODELS = ROOT / "context_engine" / "models"

SR = 16000
WIN = 15600          # 0.975 s perception window (YAMNet patch)
HOP = 7680           # 0.48 s between perception steps
SEQ = 20             # context memory: 20 steps = 9.6 s hop span (about 10 s of audio)
KWS_WIN = 32000      # 2 s keyword window

KEYWORDS = ["udaw", "beraganna", "ginnak", "anathurak", "karadarayak",
            "balagena", "ehata_wenna", "parissamin"]
SEED = 23218758 % 100000
