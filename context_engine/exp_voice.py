"""Experiment B: vocal urgency from *how* something is said. All clips are peak-normalised and
features exclude absolute level, so loudness cannot be used as a shortcut. Grouped 5-fold CV."""
import json
import sys
import numpy as np
from .config import CACHE, KEYWORDS, RESULTS, SEED

# Happy, surprised and high-pitched relaxed voices count as calm: lively is not the same as stressed.
CALM = ["soft", "normal", "neutral", "calm", "calm+", "sad", "calm_hard", "happy", "happy+", "surprised", "surprised+", "bright"]
URGENT = ["loud", "shouting", "angry", "angry+", "fearful", "fearful+", "anger", "fear"]
SPEECH = KEYWORDS + ["speech_en", "speech_si", "speech_si_acted"]
ACTED = ["ravdess", "crema", "sinemo"]


def data():
    import pandas as pd
    from .data import ALL, Store
    st = Store(ALL); st.t = pd.read_csv(CACHE / "table.csv", keep_default_na=False); t = st.t
    ids = np.flatnonzero((t["style"].isin(CALM + URGENT)) & (t.label.isin(SPEECH)))
    X = []
    for i in ids:
        p, e = st.steps(i, "pros"), st.steps(i)
        p = np.delete(p, [0, 2], 1)
        w = np.maximum(p[:, 2:3], .02)                         # weight steps by voicing
        X.append((np.r_[(p * w).sum(0) / w.sum(), p.max(0), p.std(0)], e.mean(0)))
    return (np.stack([x[0] for x in X]), np.stack([x[1] for x in X]), t["style"][ids].isin(URGENT).to_numpy().astype(int),
            t.group[ids].to_numpy(), t.src[ids].to_numpy())


def main():
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import f1_score, roc_auc_score
    from sklearn.model_selection import StratifiedGroupKFold, cross_val_predict
    from sklearn.neural_network import MLPClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVC
    p, e, y, g, src = data()
    pe = np.c_[p, e]
    sc = lambda m: make_pipeline(StandardScaler(), m)
    M = {"logreg_prosody": (sc(LogisticRegression(max_iter=2000, class_weight="balanced")), p),
         "svm_prosody": (sc(SVC(C=3, probability=True, class_weight="balanced")), p),
         "rf_prosody": (RandomForestClassifier(300, class_weight="balanced", random_state=0), p),
         "gb_prosody": (HistGradientBoostingClassifier(max_iter=150, random_state=0), p),
         "mlp_prosody": (sc(MLPClassifier((64, 32), alpha=1, max_iter=300, random_state=0)), p),
         "logreg_embedding": (sc(LogisticRegression(C=.003, max_iter=2000, class_weight="balanced")), e),
         "logreg_both": (sc(LogisticRegression(C=.003, max_iter=2000, class_weight="balanced")), pe)}
    cv = StratifiedGroupKFold(5, shuffle=True, random_state=SEED)
    out = {"n": len(y), "urgent": int(y.sum())}
    for k, (m, X) in M.items():
        q = cross_val_predict(m, X, y, groups=g, cv=cv, method="predict_proba", n_jobs=3)[:, 1]
        out[k] = dict(auc=roc_auc_score(y, q), f1=f1_score(y, q > .5, average="macro"),
                      **{f"auc_{s}": roc_auc_score(y[src == s], q[src == s]) for s in ("local", *ACTED)})
        print(k, {a: round(b, 3) for a, b in out[k].items()}, flush=True)
    (RESULTS / "voice.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
