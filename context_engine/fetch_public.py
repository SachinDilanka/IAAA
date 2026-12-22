"""Targeted range/HTTP fetch of RAVDESS speech (CC BY-NC-SA) and ESC-50 (CC BY-NC).

Only what the study needs is transferred: RAVDESS repetition 1 of every actor/emotion/intensity,
and the ESC-50 categories relevant to homes, streets and emergencies.
"""
import io
import sys
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import requests
from .config import EXTERNAL

ESC = ["crying_baby", "dog", "siren", "car_horn", "engine", "train", "glass_breaking",
       "door_wood_knock", "clock_alarm", "crackling_fire", "rain", "wind", "thunderstorm",
       "coughing", "laughing", "footsteps", "vacuum_cleaner", "keyboard_typing", "church_bells",
       "clapping", "washing_machine", "crow", "helicopter", "fireworks"]
EMOTIONS = ["neutral", "calm", "happy", "sad", "angry", "fearful", "disgust", "surprised"]
RAW = "https://raw.githubusercontent.com/karolpiczak/ESC-50/master/"


def esc(per_class=14):
    out = EXTERNAL / "esc50" / "audio"
    out.mkdir(parents=True, exist_ok=True)
    t = requests.get(RAW + "meta/esc50.csv", timeout=60).text
    (EXTERNAL / "esc50" / "esc50.csv").write_text(t)
    d = pd.read_csv(io.StringIO(t))
    d = d[d.category.isin(ESC)].groupby("category").sample(per_class, random_state=3)

    def get(f):
        p = out / f
        if not p.exists():
            r = requests.get(RAW + "audio/" + f, timeout=120)
            r.raise_for_status()
            p.write_bytes(r.content)
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(get, d.filename))
    print("esc", len(list(out.iterdir())))


def ravdess():
    """16 kHz mirror on Hugging Face; Zenodo's range endpoint times out."""
    base = "https://huggingface.co/datasets/Codec-SUPERB/RAVDESS/resolve/main/ravdess/"
    out = EXTERNAL / "ravdess"
    out.mkdir(parents=True, exist_ok=True)
    names = [f"{e}-spk_{a:02d}-intensity_{i:02d}-statement_{s:02d}-repetition_01.wav"
             for e in EMOTIONS for a in range(1, 25) for i in (1, 2) for s in (1, 2) if not (e == "neutral" and i == 2)]

    def get(f):
        p = out / f
        for _ in range(4):
            if p.exists():
                return 1
            try:
                r = requests.get(base + f, timeout=60)
                if r.status_code == 404:
                    return 0
                r.raise_for_status()
                p.write_bytes(r.content)
            except requests.RequestException:
                pass
        return 0
    with ThreadPoolExecutor(8) as ex:
        print("ravdess", sum(ex.map(get, names)), "of", len(names))


if __name__ == "__main__":
    esc() if sys.argv[1] == "esc" else ravdess()
