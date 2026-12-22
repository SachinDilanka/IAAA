"""Why did the previous model report 95.2 %? Re-run its recipe (1 s MFCC mean, 3 augmented copies per
clip, both copies of the dataset, THEN a random 85/15 split) and compare with a leak-free split."""
import json
import sys
import numpy as np
import pandas as pd
from .config import CACHE, RESULTS, SR
from .data import EVENTS, Store
from .exp_events import mfcc40, net


def feats(y):
    y = np.pad(y[:SR], (0, max(0, SR - len(y))))
    return [mfcc40(y), mfcc40(y + np.random.default_rng(len(y)).normal(0, .005, SR).astype("f")), mfcc40(y * 1.3)]


def main():
    from concurrent.futures import ProcessPoolExecutor
    import keras
    from sklearn.metrics import accuracy_score, f1_score
    st = Store(["local"])
    t = pd.read_csv(CACHE / "table.csv", keep_default_na=False)
    t = t[(t.src == "local") & (t.event != "")].reset_index()
    with ProcessPoolExecutor(2) as ex:
        F = np.stack(list(ex.map(feats, [st.wav(i) for i in t["index"]], chunksize=32)))     # clip, aug, 40
    y = np.array([EVENTS.index(e) for e in t.event])

    def score(Xa, ya, Xb, yb):
        mu, sd = Xa.mean(0), Xa.std(0) + 1e-6
        m = net("dnn_mfcc", len(EVENTS))
        m.compile("adam", "sparse_categorical_crossentropy")
        m.fit((Xa - mu) / sd, ya, batch_size=32, epochs=40, verbose=0)
        p = m.predict((Xb - mu) / sd, verbose=0).argmax(1)
        return dict(acc=accuracy_score(yb, p), macro_f1=f1_score(yb, p, average="macro"))
    out = {}
    X = np.concatenate([F.reshape(-1, 40)] * 2)                       # nested dataset/dataset copy
    Y = np.concatenate([np.repeat(y, 3)] * 2)
    k = np.random.default_rng(42).permutation(len(Y)); c = int(.85 * len(k))
    keras.utils.set_random_seed(0)
    out["original_recipe_random_split"] = score(X[k[:c]], Y[k[:c]], X[k[c:]], Y[k[c:]])
    r = []
    for f in (0, 1, 2):
        tr, te = (t.fold != f).to_numpy(), (t.fold == f).to_numpy()
        r.append(score(F[tr].reshape(-1, 40), np.repeat(y[tr], 3), F[te][:, 0], y[te]))
    out["same_model_group_split"] = {k: float(np.mean([x[k] for x in r])) for k in r[0]}
    (RESULTS / "leakage.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out))


if __name__ == "__main__":
    main()
