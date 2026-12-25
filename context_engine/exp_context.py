"""Experiment C: does temporal/prosodic context decide the situation better than labels do?

usage: exp_context run <model> [ablation]     models: rules single pool gb gru tcn transformer
ablations: full | no_prosody | no_embedding | ctx1 | ctx5 | ctx10
"""
import json
import sys
import numpy as np
from .config import CACHE, RESULTS, SEQ
from .scenes import SITUATIONS, URGENCY

NS, NU = len(SITUATIONS), len(URGENCY)


def load(name):
    z = np.load(CACHE / f"scenes_{name}.npz")
    return {k: z[k] for k in z.files}


def train_set():
    Z = [np.load(CACHE / f"scenes_train{i}.npz") for i in range(8)]
    return {k: np.concatenate([z[k] for z in Z]) for k in ("emb", "pros", "sit", "urg", "kind")}


def ablate(d, a):
    e, p = d["emb"], d["pros"]
    if a == "no_prosody": p = np.zeros_like(p)
    if a == "no_embedding": e = np.zeros_like(e)
    if a.startswith("ctx"):
        n = int(a[3:]); e = e.copy(); p = p.copy(); e[:, :SEQ - n] = 0; p[:, :SEQ - n] = 0
    return e, p


def build(kind, mu, sd):
    from keras import layers as L, Model
    e, p = L.Input((SEQ, 1024), name="emb"), L.Input((SEQ, 15), name="pros")
    q = L.Normalization(mean=mu, variance=sd ** 2)(p)
    x = L.Dropout(.3)(L.LayerNormalization()(L.Dense(96, activation="relu")(L.Dropout(.3)(e))))
    y = L.LayerNormalization()(L.Dense(48, activation="relu")(q))
    x = L.Concatenate()([x, y])
    if kind == "single":                                  # each window judged alone, votes averaged
        h = L.Dropout(.3)(L.Dense(128, activation="relu")(x))
        return Model([e, p], [L.Softmax(name="sit")(L.GlobalAveragePooling1D()(L.Dense(NS)(h))),
                              L.Softmax(name="urg")(L.GlobalAveragePooling1D()(L.Dense(NU)(h)))])
    if kind == "pool":
        x = L.GlobalAveragePooling1D()(x)
    elif kind == "gru":
        h = L.GRU(96, return_sequences=True, unroll=True)(x)
        x = L.Concatenate()([L.GlobalAveragePooling1D()(h), L.GlobalMaxPooling1D()(h), h[:, -1]])
    elif kind == "tcn":
        x = L.Dense(128)(x)
        for d in (1, 2, 4, 8):
            h = L.Conv1D(128, 3, padding="causal", dilation_rate=d, activation="relu")(L.LayerNormalization()(x))
            x = x + L.Dropout(.2)(h)
        x = L.Concatenate()([L.GlobalAveragePooling1D()(x), L.GlobalMaxPooling1D()(x)])
    elif kind == "transformer":
        import keras
        x = L.Dense(128)(x) + L.Embedding(SEQ, 128)(keras.ops.arange(SEQ))
        for _ in range(2):
            n = L.LayerNormalization()(x)
            x = x + L.MultiHeadAttention(4, 32, dropout=.1)(n, n)
            x = x + L.Dropout(.2)(L.Dense(128)(L.Dense(256, activation="gelu")(L.LayerNormalization()(x))))
        x = L.LayerNormalization()(x)
        x = L.Concatenate()([L.GlobalAveragePooling1D()(x), L.GlobalMaxPooling1D()(x)])
    x = L.Dropout(.3)(L.Dense(128, activation="relu")(x))
    return Model([e, p], [L.Dense(NS, activation="softmax", name="sit")(x), L.Dense(NU, activation="softmax", name="urg")(x)])


def fit(kind, seed, tr, va, abl="full", epochs=25):
    import keras
    keras.utils.set_random_seed(seed)
    rng = np.random.default_rng(seed)
    e, p = ablate(tr, abl)
    p32 = p.astype("f")
    mu, sd = p32.reshape(-1, 15).mean(0), p32.reshape(-1, 15).std(0) + .05
    m = build(kind, mu, sd)
    S, U = np.eye(NS, dtype="f")[tr["sit"]], np.eye(NU, dtype="f")[tr["urg"]]

    class Seq(keras.utils.PyDataset):
        def __len__(self): return len(S) // 64
        def on_epoch_end(self): self.o = rng.permutation(len(S))
        def __getitem__(self, k):
            i = np.sort(self.o[k * 64:k * 64 + 64])
            E, Q = e[i].astype("f"), p32[i].copy()
            Q[..., [0, 2]] += rng.normal(0, .25, (len(i), 1, 1))         # microphone sensitivity varies
            for b in np.flatnonzero(rng.random(len(i)) < .15):          # memory still filling after start-up
                n = rng.integers(1, 9); E[b, :n] = 0; Q[b, :n] = 0
            return (E, Q), (S[i], U[i])
    s = Seq(); s.on_epoch_end()
    st = len(s) * epochs
    m.compile(keras.optimizers.AdamW(keras.optimizers.schedules.CosineDecay(1e-4, st, warmup_target=1.2e-3, warmup_steps=st // 10), weight_decay=1e-3),
              [keras.losses.CategoricalCrossentropy(label_smoothing=.03)] * 2)
    ev, pv = ablate(va, abl)
    cb = keras.callbacks.EarlyStopping(patience=6, restore_best_weights=True)
    m.fit(s, validation_data=((ev.astype("f"), pv.astype("f")), (np.eye(NS)[va["sit"]], np.eye(NU)[va["urg"]])), epochs=epochs, verbose=0, callbacks=[cb])
    return m


def metrics(d, ps, pu):
    from sklearn.metrics import accuracy_score, f1_score, recall_score
    s, u = ps.argmax(1), pu.argmax(1)
    calm = d["urg"] <= 1
    return dict(sit_acc=accuracy_score(d["sit"], s), sit_f1=f1_score(d["sit"], s, average="macro"),
                urg_f1=f1_score(d["urg"], u, average="macro"), critical_recall=recall_score(d["urg"] == 3, u == 3),
                false_alarm=float((u[calm] == 3).mean()))


def pair_scores(ps, pu, z, f):
    ok = (pu.argmax(1) == z["urg"]) & (ps.argmax(1) == z["sit"])
    alarm = (pu.argmax(1) == 3) == (z["urg"] == 3)
    both, flip = ok[::2] & ok[1::2], alarm[::2] & alarm[1::2]
    return dict(pair_both=float(both.mean()), pair_alarm=float(flip.mean()), by_factor={k: float(both[f == k].mean()) for k in np.unique(f)})


def rules(tr_unused, sets):
    """Previous design: recognise a word/sound, look its priority up in a table."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from .config import KEYWORDS
    from .data import EVENTS
    z = np.load(CACHE / "events.npz")
    k = np.isin(z["fold"], [2, 3, 4]) & ~z["ext"]
    clf = make_pipeline(StandardScaler(), LogisticRegression(C=.02, max_iter=400)).fit(z["emb"][k][:, :1024], z["y"][k])
    tab = {**{w: ("distress", 3) for w in KEYWORDS[:5]}, "ginnak": ("fire", 3), "balagena": ("road_danger", 2), "ehata_wenna": ("road_danger", 2),
           "parissamin": ("road_danger", 1), "ambulance": ("medical", 3), "firetruck": ("fire", 3), "horn": ("road_danger", 3),
           "baby_cry": ("baby", 2), "dog_bark": ("animal", 2), "road_traffic": ("ambient", 0), "other": ("ambient", 0), "speech": ("conversation", 0)}
    out = []
    for d in sets:
        q = clf.predict_proba(d["emb"].astype("f").reshape(-1, 1024)).reshape(len(d["emb"]), SEQ, -1)
        ps, pu = np.zeros((len(q), NS)), np.zeros((len(q), NU))
        for i, x in enumerate(q):
            best = max(((tab[EVENTS[j]][1], x[t, j], j) for t in range(SEQ) for j in [x[t].argmax()] if x[t, j] > .6), default=(0, 0, EVENTS.index("road_traffic")))
            s, u = tab[EVENTS[best[2]]]
            ps[i, SITUATIONS.index(s)] = pu[i, u] = 1
        out.append((ps, pu))
    return out


def main(kind, abl="full", seeds=3):
    te, pz, f = load("test"), load("pairs"), np.load(CACHE / "pairs_factor.npy")
    runs, extra = [], {}
    if kind == "rules":
        P = [rules(None, [te, pz])]
    elif kind == "gb":
        from sklearn.ensemble import HistGradientBoostingClassifier as G
        tr = train_set()
        h = lambda d: np.concatenate([np.concatenate([a.mean(1), a.max(1), a.std(1)], 1) for a in (d["pros"].astype("f"), (d["emb"].astype("f") @ R))], 1)
        R = np.random.default_rng(0).normal(0, 1 / 32, (1024, 64)).astype("f")
        X = h(tr); P = [[tuple(G(max_iter=150, random_state=s).fit(X, tr[k]).predict_proba(x) for k in ("sit", "urg")) for x in (h(te), h(pz))] for s in range(1)]
    else:
        tr, va = train_set(), load("val")
        P = []
        for s in range(int(seeds)):
            m = fit(kind, s, tr, va, abl)
            P.append([tuple(m.predict([a.astype("f") for a in ablate(d, abl)], verbose=0, batch_size=128)) for d in (te, pz)])
            m.save(CACHE / f"ctx_{kind}_{abl}_{s}.keras")
            print(kind, abl, s, {k: round(v, 3) for k, v in metrics(te, *P[-1][0]).items()}, flush=True)
        extra["params"] = int(m.count_params())
    for a, b in P:
        runs.append(metrics(te, *a) | {k: v for k, v in pair_scores(*b, pz, f).items()})
    keys = [k for k in runs[0] if k != "by_factor"]
    r = dict(model=kind, ablation=abl, **extra, **{k: float(np.mean([x[k] for x in runs])) for k in keys},
             sd={k: float(np.std([x[k] for x in runs])) for k in keys},
             by_factor={k: float(np.mean([x["by_factor"][k] for x in runs])) for k in runs[0]["by_factor"]})
    (RESULTS / f"context_{kind}_{abl}.json").write_text(json.dumps(r, indent=1))
    np.savez(CACHE / f"ctxpred_{kind}_{abl}.npz", sit=np.stack([x[0][0] for x in P]), urg=np.stack([x[0][1] for x in P]))
    print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items() if k != "sd"}))


if __name__ == "__main__":
    main(*sys.argv[2:])
