"""Experiment A: which model recognises sounds and Sinhala words best?

usage: exp_events prep | exp_events run <model> [random]   (random = the old, leaky split)
"""
import json
import sys
import numpy as np
from .config import CACHE, KWS_WIN, RESULTS, SEED, SR
from .data import ESC_TEST, EVENTS, Store, crop, folds

N_FR = 198


def mfcc40(y):
    import librosa
    return librosa.feature.mfcc(y=y, sr=SR, n_mfcc=40).mean(1)


def hand(y):
    import librosa
    m = librosa.feature.mfcc(y=y, sr=SR, n_mfcc=40, n_fft=1024, hop_length=512)
    s = [f(y=y, sr=SR) for f in (librosa.feature.spectral_centroid, librosa.feature.spectral_bandwidth, librosa.feature.spectral_rolloff)]
    s += [librosa.feature.zero_crossing_rate(y), librosa.feature.rms(y=y)]
    return np.r_[m.mean(1), m.std(1), librosa.feature.delta(m).std(1), [v for x in s for v in (x.mean(), x.std())]]


def logmel(y):
    from .perception import mel_matrix
    global _M
    if "_M" not in globals():
        _M = mel_matrix()
    fr = np.lib.stride_tricks.sliding_window_view(y, 400)[::160] * np.hanning(401)[:-1]
    return np.log(np.abs(np.fft.rfft(fr, 512)) @ _M + .001).astype(np.float16)


def _feat(y):
    c = [crop(y, KWS_WIN, s) for s in (0, -.25, .25)]
    return mfcc40(np.pad(y[:SR], (0, max(0, SR - len(y))))), hand(c[0]), np.stack([logmel(x) for x in c])


def prep():
    from concurrent.futures import ProcessPoolExecutor
    from .features import run
    st = Store()
    t = folds(st)
    rng = np.random.default_rng(SEED)
    r = np.flatnonzero(t.event == "road_traffic")
    drop = rng.permutation(r)[500:]                        # traffic is 4x over-represented
    ids = np.flatnonzero(((t.event != "") | t.label.isin(ESC_TEST)) & ~t.index.isin(drop))
    ys = [st.wav(i) for i in ids]
    with ProcessPoolExecutor(6) as ex:
        F = list(ex.map(_feat, ys, chunksize=16))
        E = list(ex.map(run, [crop(y, KWS_WIN) for y in ys], chunksize=16))
    ev = [t.event[i] or ESC_TEST[t.label[i]] for i in ids]
    np.savez(CACHE / "events.npz", ids=ids, y=[EVENTS.index(e) for e in ev], fold=t.fold[ids].to_numpy(),
             ext=t.label[ids].isin(ESC_TEST).to_numpy(), mfcc=np.stack([f[0] for f in F]), hand=np.stack([f[1] for f in F]),
             mel=np.stack([f[2] for f in F]), emb=np.stack([np.concatenate([e[0].mean(0), e[0].max(0)]) for e in E]))
    t.to_csv(CACHE / "table.csv", index=False)
    print(t[t.event != ""].groupby("event").agg(clips=("group", "size"), groups=("group", "nunique")))


# ------------------------------------------------------------------ neural models
def net(kind, n):
    from keras import layers as L, Model, regularizers
    out = lambda x: L.Dense(n, activation="softmax")(x)
    if kind == "dnn_mfcc":                                  # the component's previous model
        i = L.Input((40,)); x = i
        for u, d in ((512, .25), (256, .2), (128, .15), (64, 0)):
            x = L.Dropout(d)(L.Dense(u, activation="relu")(x))
        return Model(i, out(x))
    if kind == "yamnet_mlp":
        i = L.Input((2048,))
        x = L.Dropout(.4)(L.Dense(256, activation="relu")(L.Dropout(.3)(i)))
        return Model(i, out(x))
    m = L.Input((N_FR, 64)); x = L.Reshape((N_FR, 64, 1))(m)
    for f in (16, 32, 64, 96) if kind != "crnn" else (16, 32, 64):
        x = L.ReLU()(L.BatchNormalization()(L.Conv2D(f, 3, strides=2, padding="same", use_bias=False)(x) if f > 16
                                             else L.Conv2D(f, 5, strides=2, padding="same", use_bias=False)(x)))
        x = L.Dropout(.1)(x)                                 # strides instead of pooling: light on phone and laptop
    if kind == "crnn":
        x = L.Reshape((x.shape[1], -1))(x)
        x = L.Bidirectional(L.GRU(64))(x)
    else:                                                    # keep time order: words are sequences
        x = L.Reshape((x.shape[1], -1))(L.Conv2D(64, (1, x.shape[2]), activation="relu")(x))
        x = L.Concatenate()([L.GlobalMaxPooling1D()(L.Conv1D(96, 5, padding="same", activation="relu")(x)), L.Flatten()(L.Dropout(.3)(x))])
    x = L.Dropout(.4)(L.Dense(128, activation="relu")(x))
    if kind != "fusion":
        return Model(m, out(x))
    e = L.Input((2048,))
    z = L.Dense(128, activation="relu")(L.Dropout(.4)(e))
    return Model([m, e], out(L.Dropout(.3)(L.Concatenate()([x, z]))))


def norm_mel(m):
    m = m.astype(np.float32)
    return (m - m.mean((1, 2), keepdims=True)) / (m.std((1, 2), keepdims=True) + .1)


def spec_aug(x, rng):
    x = x.copy()
    for a in x:
        t, f = rng.integers(0, 170), rng.integers(0, 52)
        a[t:t + rng.integers(1, 28)] = 0
        a[:, f:f + rng.integers(1, 12)] = 0
    return np.roll(x, rng.integers(-10, 10), 1) + rng.normal(0, .15, x.shape).astype("f")


def fit_predict(kind, Z, tr, te, y, seed=0, ret_model=False, epochs=None):
    epochs = epochs or (25 if kind in ("cnn", "crnn", "fusion") else 45)
    rng = np.random.default_rng(seed)
    n = len(EVENTS)
    if kind in ("svm", "rf", "gb", "logreg"):
        from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        from sklearn.svm import SVC
        c = {"svm": lambda: make_pipeline(StandardScaler(), SVC(C=10, probability=False, class_weight="balanced")),
             "rf": lambda: RandomForestClassifier(400, class_weight="balanced_subsample", n_jobs=3, random_state=seed),
             "gb": lambda: HistGradientBoostingClassifier(max_iter=120, learning_rate=.1, random_state=seed)}[kind]()
        c.fit(Z["hand"][tr], y[tr])
        P = c.decision_function(Z["hand"][te]) if kind == "svm" else c.predict_proba(Z["hand"][te])
        return P
    import keras
    keras.utils.set_random_seed(seed)
    m = net(kind, n)
    w = len(tr) / (n * np.maximum(np.bincount(y[tr], minlength=n), 1))
    w = np.clip(w, .3, 3)
    steps = epochs * (len(tr) // 64)
    m.compile(keras.optimizers.AdamW(keras.optimizers.schedules.CosineDecay(1e-3, steps, warmup_target=2.5e-3, warmup_steps=steps // 10), weight_decay=1e-3),
              keras.losses.CategoricalCrossentropy(label_smoothing=.05))
    Y = np.eye(n, dtype="f")[y]
    if kind == "dnn_mfcc":
        mu, sd = Z["mfcc"][tr].mean(0), Z["mfcc"][tr].std(0) + 1e-6
        X = ((Z["mfcc"] - mu) / sd).astype("f")
        m.fit(X[tr], Y[tr], batch_size=32, epochs=epochs, verbose=0, class_weight=dict(enumerate(w)))
        return m.predict(X[te], verbose=0)
    E = Z["emb"].astype("f")
    inp = lambda idx, c: [norm_mel(Z["mel"][idx, c]), E[idx]] if kind == "fusion" else (E[idx] if kind == "yamnet_mlp" else norm_mel(Z["mel"][idx, c]))

    class Seq(keras.utils.PyDataset):
        def __len__(self): return len(tr) // 64
        def on_epoch_end(self): self.o = rng.permutation(tr)
        def __getitem__(self, k):
            i = self.o[k * 64:k * 64 + 64]
            j = rng.permutation(i); lam = rng.beta(.2, .2)
            X = inp(i, rng.integers(0, 3)); X2 = inp(j, rng.integers(0, 3))
            mel = lambda a, b: spec_aug(lam * a + (1 - lam) * b, rng)
            if kind == "fusion": X = (mel(X[0], X2[0]), lam * X[1] + (1 - lam) * X2[1])
            elif kind == "yamnet_mlp": X = lam * X + (1 - lam) * X2
            else: X = mel(X, X2)
            sw = (w[y[i]] * lam + w[y[j]] * (1 - lam)).astype("f")
            return X, lam * Y[i] + (1 - lam) * Y[j], sw
    s = Seq(); s.on_epoch_end()
    m.fit(s, epochs=epochs, verbose=0)
    P = m.predict(inp(te, 0), verbose=0, batch_size=128) if len(te) else None
    return (P, m) if ret_model else P


def main(kind, split="group"):
    from sklearn.metrics import accuracy_score, f1_score
    z = np.load(CACHE / "events.npz")
    Z = {k: z[k] for k in z.files}
    y, ext = Z["y"], Z["ext"]
    fold = Z["fold"].copy()
    if split == "random":
        fold = np.where(ext, -1, np.random.default_rng(1).integers(0, 5, len(y)))
    P = np.zeros((len(y), len(EVENTS)))
    for f in range(5):
        tr, te = np.flatnonzero((fold != f) & ~ext), np.flatnonzero((fold == f) | ext)
        p = fit_predict(kind, Z, tr, te, y, seed=f)
        e = ext[te]
        P[te[~e]] = p[~e]
        P[te[e]] += p[e] / 5
        print(kind, split, f, round(accuracy_score(y[te[~e]], p[~e].argmax(1)), 3), flush=True)
    a = ~ext
    pf = [f1_score(y[fold == f], P[fold == f].argmax(1), average="macro") for f in range(5)]
    r = dict(model=kind, split=split, acc=accuracy_score(y[a], P[a].argmax(1)), macro_f1=f1_score(y[a], P[a].argmax(1), average="macro"),
             f1_folds=pf, external_acc=accuracy_score(y[ext], P[ext].argmax(1)),
             per_class=dict(zip(EVENTS, f1_score(y[a], P[a].argmax(1), average=None).round(4).tolist())))
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"events_{kind}_{split}.json").write_text(json.dumps(r, indent=1))
    np.save(CACHE / f"events_{kind}_{split}.npy", P)
    print(json.dumps({k: v for k, v in r.items() if k != "per_class"}))


if __name__ == "__main__":
    prep() if sys.argv[1] == "prep" else main(*sys.argv[2:])
