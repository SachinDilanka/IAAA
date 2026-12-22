"""Vocal-effort transform for Sinhala speech.

The dataset's "shouting" clips turned out to be close to amplified normal speech: with level removed,
pitch and spectral tilt do not separate them (AUC ~0.5). Real stressed voices (RAVDESS, same actor,
strong fear/anger vs neutral) raise F0, widen it and flatten the spectrum. Those within-actor changes
are measured on TRAINING actors only, then applied to Sinhala clips.
"""
import json
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
from .config import CACHE, KEYWORDS, RESULTS, SEED, SR


def measure():
    from .data import Store
    st = Store(); t = st.t = pd.read_csv(CACHE / "table.csv", keep_default_na=False)
    r = t[(t.src == "ravdess") & t.fold.isin([2, 3, 4])]
    def stat(i):
        p = st.steps(i, "pros"); w = np.maximum(p[:, 4], 1e-3)
        return np.r_[(p[:, 5] * w).sum() / w.sum(), (p[:, 11] * w).sum() / w.sum() * 3 * 10 / np.log(10)]
    d = []
    for _, g in r.groupby("group"):
        a = [stat(i) for i in g.index if g["style"][i] in ("neutral", "calm")]
        b = [stat(i) for i in g.index if g["style"][i] in ("angry+", "fearful+")]
        if a and b: d.append(np.mean(b, 0) - np.mean(a, 0))
    d = np.array(d)
    m = dict(actors=len(d), f0_semitones=[float(12 * d[:, 0].mean()), float(12 * d[:, 0].std())], tilt_db=[float(d[:, 1].mean()), float(d[:, 1].std())])
    (RESULTS / "vocal_effort.json").write_text(json.dumps(m, indent=1))
    return m


def transform(a):
    import librosa
    src, s, n, seed, m = a
    r = np.random.default_rng(seed)
    y = np.array(np.load(CACHE / f"{src}_audio.npy", mmap_mode="r")[s:s + n], np.float32) / 32767
    st = np.clip(r.normal(*m["f0_semitones"]), 2, 12)
    y = librosa.effects.pitch_shift(y, sr=SR, n_steps=float(st), res_type="soxr_mq", n_fft=1024)
    Y = np.fft.rfft(y); f = np.fft.rfftfreq(len(y), 1 / SR)
    g = np.clip(r.normal(*m["tilt_db"]), 2, 18)                            # flatter spectrum above 1 kHz
    Y *= 10 ** (g / 20 * np.clip(np.log2(np.maximum(f, 1) / 500) / 2, 0, 1))
    y = np.fft.irfft(Y, len(y)).astype("f")
    y /= np.abs(y).max() + 1e-6
    y = np.tanh(y * r.uniform(1, 2.5))                                     # compressed, strained peaks
    y = np.interp(np.arange(0, len(y), v := r.uniform(.92, 1.15)), np.arange(len(y)), y) if r.random() < .5 else y
    return (y / (np.abs(y).max() + 1e-6) * 20000).astype(np.int16)


def main():
    t = pd.read_csv(CACHE / "table.csv", keep_default_na=False)
    t = t[t.src != "effort"]
    m = measure(); print(m)
    r = np.random.default_rng(SEED)
    kw = np.flatnonzero(t.label.isin(KEYWORDS) & t["style"].isin(["loud", "shouting"]))
    sl = r.permutation(np.flatnonzero(t.src == "slr52"))[:500]
    ids = np.r_[kw, sl]
    with ProcessPoolExecutor(5) as ex:
        A = list(ex.map(transform, [(t.src[i], t.start[i], t.n[i], int(i), m) for i in ids], chunksize=16))
    d = t.iloc[ids].copy()
    d["n"] = [len(a) for a in A]; d["start"] = np.r_[0, np.cumsum(d.n)[:-1]]
    d["src"], d["event"], d["style"], d["row"] = "effort", "", "effort", np.arange(len(d))
    np.save(CACHE / "effort_audio.npy", np.concatenate(A))
    d.to_csv(CACHE / "effort_index.csv", index=False)          # lets features.py process them too
    pd.concat([t, d]).to_csv(CACHE / "table.csv", index=False)
    print("clips", len(d))


if __name__ == "__main__":
    main()
