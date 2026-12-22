"""Experiment D: the shipped TFLite pipeline, streamed as on the phone, on real unmixed recordings.

usage: exp_real tune   (fold 1: sets the emergency threshold) | exp_real test   (fold 0: reported)

- calm speech that *contains emergency words*  -> must not raise an emergency
- shouted Sinhala emergency words              -> should
- sirens / horns / babies / dogs from ESC-50   -> another dataset, other microphones
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
from .config import CACHE, KEYWORDS, RESULTS, SR
from .scenes import SITUATIONS

_S = None


def _run(a):
    global _S
    from .pipeline import Stream
    _S = _S or Stream()
    src, s, n, tune = a
    y = np.array(np.load(CACHE / f"{src}_audio.npy", mmap_mode="r")[s:s + n], np.float32) / 32767
    y = y * min(4, .5 / (np.abs(y).max() + 1e-4))
    y = np.pad(y, (SR, SR)) + np.random.default_rng(0).normal(0, 3e-4, len(y) + 2 * SR).astype("f")
    r = _S.run(y)
    u = [x[1] for x in r]
    # The app alerts on two consecutive readings.
    alert = max((min(a, b) for a, b in zip(u, u[1:])), default=0)
    if tune:                                                   # highest threshold that would still alert
        c = [x[3][3] for x in r]
        return max((min(a, b) for a, b in zip(c, c[1:])), default=0.), 0
    best = max(r, key=lambda x: x[3][3] if alert == 3 else x[2].max())
    return alert, best[0]


def main(mode="test"):
    tune = mode == "tune"
    t = pd.read_csv(CACHE / "table.csv", keep_default_na=False)
    f0 = t.fold == (1 if tune else 0)
    kw = t.label.isin(KEYWORDS[:5])
    G = {"calm_sentence_with_emergency_word": f0 & (t["style"] == "calm_hard"), "calm_sentence": f0 & (t["style"] == "calm"),
         "sinhala_word_soft_normal": f0 & kw & t["style"].isin(["soft", "normal"]), "sinhala_word_labelled_loud": f0 & kw & t["style"].isin(["loud", "shouting"]),
         "english_calm": f0 & (t.src == "ravdess") & t["style"].isin(["neutral", "calm", "calm+"]),
         "english_fear_anger_strong": f0 & t["style"].isin(["fearful+", "angry+"]),
         "sinhala_word_stressed_simulated": f0 & kw & (t["style"] == "effort"),
         "esc50_siren": t.label == "esc_siren", "esc50_horn": t.label == "esc_car_horn", "esc50_baby": t.label == "esc_crying_baby", "esc50_dog": t.label == "esc_dog"}
    if tune:
        from .export import update
        S = {}
        with ProcessPoolExecutor(3) as ex:
            for k in ("calm_sentence_with_emergency_word", "calm_sentence", "english_calm", "english_fear_anger_strong", "sinhala_word_stressed_simulated"):
                d = t[G[k]].head(60)
                S[k] = np.array([x[0] for x in ex.map(_run, zip(d.src, d.start, d.n, [True] * len(d)), chunksize=6)])
        calm = np.concatenate([S[k] for k in list(S)[:3]]); hot = np.concatenate([S[k] for k in list(S)[3:]])
        th = next(x for x in np.arange(.2, .96, .01) if (calm >= x).mean() <= .05)
        update(critical_threshold=round(float(th), 2))
        print("threshold", round(float(th), 2), "false", (calm >= th).mean(), "caught", (hot >= th).mean())
        return
    out = {}
    with ProcessPoolExecutor(3) as ex:
        for k, m in G.items():
            d = t[m].head(90)
            R = list(ex.map(_run, zip(d.src, d.start, d.n, [False] * len(d)), chunksize=6))
            a = np.array([r[0] for r in R])
            s = pd.Series([SITUATIONS[r[1]] for r in R]).value_counts().head(3).to_dict()
            out[k] = dict(n=len(d), emergency=float((a == 3).mean()), any_alert=float((a > 0).mean()), situations={x: int(v) for x, v in s.items()})
            print(k, out[k], flush=True)
    (RESULTS / "real_clips.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
