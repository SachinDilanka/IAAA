"""Build a de-duplicated 16 kHz corpus with *provenance groups*.

The supplied dataset contains an exact second copy of itself plus many augmented versions of
few recordings. A random split therefore tests on recordings already seen in training. Here
exact duplicates are dropped (MD5) and related clips are linked into groups; every split is
made on groups, never on files.
"""
import hashlib
import re
import sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
from .config import CACHE, DATASET, EXTERNAL, KEYWORDS, SR

FOLDERS = {"ambulance": "ambulance", "firetruck": "firetruck", "vehicle horns": "horn",
           "baby crying": "baby_cry", "dog_bark_dataset": "dog_bark", "traffic": "traffic",
           "road": "road"}
FOLDERS |= {f"sinhala_{k}_": k for k in KEYWORDS}
# One base recording each: usable for training variety, never for reported scores.
SINGLE_TAKE = {"amarui": "amarui", "ane": "ane", "budu_ammo": "budu_ammo", "doctor": "doctor",
               "ikmanta": "ikmanta", "meheta_enna": "meheta_enna"}
MAXS = 10


def _load(a):
    import librosa
    path, src = a
    y, _ = librosa.load(path, sr=SR, duration=MAXS)
    return hashlib.md5(open(path, "rb").read()).hexdigest(), (np.clip(y, -1, 1) * 32767).astype(np.int16)


def listing(src):
    rows = []
    if src == "local":
        for folder, lab in (FOLDERS | SINGLE_TAKE).items():
            for p in sorted((DATASET / folder).rglob("*.wav")):
                m = re.search(r"_(soft|normal|loud|shouting)\.wav$", p.name)
                rows.append(dict(path=str(p), label=lab, style=m[1] if m else "", src="local", group=""))
        meta = pd.read_csv(DATASET / "dog_bark_dataset" / "metadata.csv").set_index("filename").source_clip
        for r in rows:
            if r["label"] == "dog_bark":
                r["group"] = "dog_" + meta.get(r["path"].replace("\\", "/").split("/")[-1], "x")
            if r["label"] in SINGLE_TAKE:
                r["group"] = "single_" + r["label"]
    if src == "slr52":
        from .fetch_sinhala import table
        t = table().set_index("utt")
        for p in sorted((EXTERNAL / "slr52").glob("*.flac")):
            u = t.loc[p.stem]
            rows.append(dict(path=str(p), label="speech_si", style="calm_hard" if u.hard else "calm",
                             src="slr52", group="spk_" + u.spk))
    if src == "ravdess":
        for p in sorted((EXTERNAL / "ravdess").glob("*-spk_*.wav")):
            emo, spk, inten, *_ = p.stem.split("-")
            rows.append(dict(path=str(p), label="speech_en", style=emo + ("+" if inten.endswith("02") else ""),
                             src="ravdess", group="act_" + spk[4:]))
    if src == "esc50":
        t = pd.read_csv(next((EXTERNAL / "esc50").rglob("esc50.csv")))
        base = next((EXTERNAL / "esc50").rglob("audio"))
        for r in t.itertuples():
            if (base / r.filename).exists():
                rows.append(dict(path=str(base / r.filename), label="esc_" + r.category, style="",
                                 src="esc50", group=f"esc_{r.src_file}"))
    return rows


def build(src):
    rows = listing(src)
    seen, keep, audio, pos = set(), [], [], 0
    with ProcessPoolExecutor(5) as ex:
        for r, (h, y) in zip(rows, ex.map(_load, [(r["path"], src) for r in rows], chunksize=24)):
            if h in seen or len(y) < 4000:
                continue
            seen.add(h)
            keep.append(r | dict(start=pos, n=len(y)))
            audio.append(y)
            pos += len(y)
    CACHE.mkdir(exist_ok=True)
    np.save(CACHE / f"{src}_audio.npy", np.concatenate(audio))
    d = pd.DataFrame(keep)
    d.to_csv(CACHE / f"{src}_index.csv", index=False)
    print(src, "files", len(rows), "unique", len(d), "minutes", round(pos / SR / 60, 1))


if __name__ == "__main__":
    for s in sys.argv[1:]:
        build(s)
