"""Choose the shipped context model on VALIDATION scenes and pairs only; test data is not opened.
Also records the shortcut-learning study (generator before/after balancing)."""
import json
import sys
import keras
import numpy as np
from .config import CACHE, RESULTS
from .exp_context import load, metrics, pair_scores


def predict(m, d):
    return m.predict([d["emb"].astype("f"), d["pros"].astype("f")], verbose=0, batch_size=128)


def main():
    va, vp, f = load("val"), load("valpairs"), np.load(CACHE / "valpairs_factor.npy")
    rows = []
    for k in ("gru", "tcn", "transformer", "pool", "single"):
        for s in range(3):
            m = keras.models.load_model(CACHE / f"ctx_{k}_full_{s}.keras")
            a, b = metrics(va, *predict(m, va)), pair_scores(*predict(m, vp), vp, f)
            rows.append(dict(model=k, seed=s, val_sit_f1=a["sit_f1"], val_urg_f1=a["urg_f1"], val_pairs=b["pair_both"],
                             score=float(np.mean([a["sit_f1"], a["urg_f1"], b["pair_both"]]))))
            print({x: round(y, 3) if isinstance(y, float) else y for x, y in rows[-1].items()}, flush=True)
    mean = {k: float(np.mean([r["score"] for r in rows if r["model"] == k])) for k in {r["model"] for r in rows}}
    best = max(mean, key=mean.get)
    seed = max((r for r in rows if r["model"] == best), key=lambda r: r["score"])["seed"]
    (RESULTS / "selection.json").write_text(json.dumps(dict(rows=rows, mean=mean, best=best, seed=seed), indent=1))
    print("selected", best, seed)


def shortcut():
    te, pz, f = load("test"), load("pairs"), np.load(CACHE / "pairs_factor.npy")
    out = {}
    for name, d in (("before", CACHE / "v1"), ("after", CACHE)):
        R = []
        for s in range(3):
            m = keras.models.load_model(d / f"ctx_gru_full_{s}.keras")
            u = predict(m, pz); w = f == "delivery_word"
            R.append(metrics(te, *predict(m, te)) | {k: v for k, v in pair_scores(*u, pz, f).items() if k != "by_factor"}
                     | dict(calm_word_emergency=float((u[1][::2][w].argmax(1) == 3).mean()), stressed_word_emergency=float((u[1][1::2][w].argmax(1) == 3).mean())))
        out[name] = {k: float(np.mean([r[k] for r in R])) for k in R[0]}
    (RESULTS / "shortcut.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    {"select": main, "shortcut": shortcut}[sys.argv[1]]()
