"""Add real human voices to the corpus (fetch_human.py), in the same leakage-free folds: by speaker, and by
sentence for the one-speaker Sinhala set. Existing clips keep their folds.

`bright` = calm Sinhala raised in pitch and slightly brighter, but NOT strained. The stressed Sinhala clips
(effort.py) are pitch-shifted too, so without this twin the network can learn "high pitch = emergency".

usage: python -m context_engine.human corpus | bright | table      (then features.py on each new source)
"""
import hashlib
import sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
from .config import CACHE, EXTERNAL, KEYWORDS, SEED, SR

NEW = ["sinemo", "vocal", "crema", "bright"]
EMO = {"HAP": "happy", "FEA": "fearful", "ANG": "angry", "NEU": "neutral"}


def fold_of(group):
    return int(hashlib.md5(group.encode()).hexdigest(), 16) % 5


def rows(src):
    out = []
    for p in sorted((EXTERNAL / src).glob("*.wav")):
        s = p.stem
        if src == "sinemo":
            emo, name = s.split("__")
            spk, sent, *_ = name.split("_")
            style, lab, g = emo.lower(), "speech_si_acted", f"sinemo_{sent}"
        elif src == "vocal":
            spk, _, kind = s.split("_")[0], *s.split("_")[1:3]
            style, lab, g = "", "body_" + kind, "voc_" + spk
        else:
            spk, _, emo, lvl = s.split("_")
            style, lab, g = EMO[emo] + ("+" if lvl == "HI" else ""), "speech_en", "crema_" + spk
        out.append(dict(path=str(p), label=lab, style=style, src=src, group=g))
    return out


def corpus(src):
    from .corpus import _load
    keep, audio, pos = [], [], 0
    R = rows(src)
    with ProcessPoolExecutor(4) as ex:
        for r, (_, y) in zip(R, ex.map(_load, [(r["path"], src) for r in R], chunksize=24)):
            if len(y) < 4000 or np.abs(y).max() < 200:
                continue
            keep.append(r | dict(start=pos, n=len(y))); audio.append(y); pos += len(y)
    save(src, keep, audio)


def save(src, keep, audio):
    np.save(CACHE / f"{src}_audio.npy", np.concatenate(audio))
    pd.DataFrame(keep).to_csv(CACHE / f"{src}_index.csv", index=False)
    print(src, len(keep), "clips", round(sum(map(len, audio)) / SR / 60, 1), "min")


def _bright(a):
    import librosa
    src, s, n, seed = a
    r = np.random.default_rng(seed)
    y = np.array(np.load(CACHE / f"{src}_audio.npy", mmap_mode="r")[s:s + n], np.float32) / 32767
    y = librosa.effects.pitch_shift(y, sr=SR, n_steps=float(r.uniform(1, 8)), res_type="soxr_mq", n_fft=1024)
    Y = np.fft.rfft(y); f = np.fft.rfftfreq(len(y), 1 / SR)
    Y *= 10 ** (r.uniform(0, 3) / 20 * np.clip(np.log2(np.maximum(f, 1) / 500) / 2, 0, 1))
    y = np.fft.irfft(Y, len(y)).astype("f")
    return (y / (np.abs(y).max() + 1e-6) * 20000).astype(np.int16)


def bright():
    t = pd.read_csv(CACHE / "table.csv", keep_default_na=False)
    r = np.random.default_rng(SEED + 1)
    kw = np.flatnonzero(t.label.isin(KEYWORDS) & (t.src == "local") & t["style"].isin(["soft", "normal"]))
    ids = np.r_[r.permutation(kw)[:480], r.permutation(np.flatnonzero(t.src == "slr52"))[:700]]
    with ProcessPoolExecutor(4) as ex:
        A = list(ex.map(_bright, [(t.src[i], t.start[i], t.n[i], int(i)) for i in ids], chunksize=16))
    pos = np.r_[0, np.cumsum([len(a) for a in A])]
    save("bright", [dict(path=t.path[i], label=t.label[i], style="bright", src="bright", group=t.group[i], fold=t.fold[i], start=int(p), n=len(a))
                    for i, a, p in zip(ids, A, pos)], A)


def table():
    t = pd.read_csv(CACHE / "table.csv", keep_default_na=False)
    L = [t[~t.src.isin(NEW)]]
    for s in NEW:
        d = pd.read_csv(CACHE / f"{s}_index.csv", keep_default_na=False)
        d["row"], d["event"] = np.arange(len(d)), ""
        if "fold" not in d:
            d["fold"] = [fold_of(g) for g in d.group]
        L.append(d)
    t = pd.concat(L, ignore_index=True)
    t.to_csv(CACHE / "table.csv", index=False)
    print(t[t.src.isin(NEW)].groupby(["src", "label", "style", "fold"]).size().unstack(fill_value=0).to_string())


if __name__ == "__main__":
    w = sys.argv[1]
    [corpus(s) for s in NEW[:3]] if w == "corpus" else globals()[w]()
