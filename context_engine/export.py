"""Export the selected models to TFLite and copy them into the app.

usage: export perception | export event <kind> | export voice | export context <kind> <seed> [server kinds...]
The shipped context network is the exact evaluated one (no refit), so reported scores apply to it.
"""
import csv
import json
import shutil
import sys
import numpy as np
import tensorflow as tf
import keras
from keras import layers as L, Model
from .config import CACHE, EXTERNAL, KWS_WIN, MODELS, ROOT, SEQ, WIN
from .data import EVENTS
from .perception import LogMel, build, to_tflite
from .scenes import SITUATIONS, URGENCY

APP = ROOT / "deaf_sound_alert_app" / "assets" / "models"


# Alarm-type sounds that always deserve at least a "notice", whatever the context network thinks.
# This floor can never create an emergency.
SAFETY = ['Screaming', 'Vehicle horn, car horn, honking', 'Air horn, truck horn', 'Police car (siren)', 'Ambulance (siren)', 'Fire engine, fire truck (siren)', 'Emergency vehicle', 'Train horn', 'Alarm', 'Siren', 'Civil defense siren', 'Smoke detector, smoke alarm', 'Fire alarm', 'Car alarm', 'Shatter', 'Explosion', 'Gunshot, gunfire', 'Toot']
SAFETY_SCORE = .5


def update(**kv):
    f = MODELS / "bundle.json"
    MODELS.mkdir(exist_ok=True)
    d = json.loads(f.read_text()) if f.exists() else {}
    d.update(kv)
    f.write_text(json.dumps(d, indent=1))
    APP.mkdir(parents=True, exist_ok=True)
    shutil.copy(f, APP)
    for p in MODELS.glob("*.tflite"):
        shutil.copy(p, APP)


class NormMel(L.Layer):
    def call(self, m):
        mu = tf.reduce_mean(m, (1, 2), keepdims=True)
        return (m - mu) / (tf.sqrt(tf.reduce_mean(tf.square(m - mu), (1, 2), keepdims=True)) + .1)


def perception():
    """Used both for feature extraction and on the phone."""
    to_tflite(build(), CACHE / "perception.tflite", [(1, WIN)])
    MODELS.mkdir(exist_ok=True)
    shutil.copy(CACHE / "perception.tflite", MODELS)


def event(kind):
    from .exp_events import fit_predict
    z = np.load(CACHE / "events.npz")
    Z = {k: z[k] for k in z.files}
    tr = np.flatnonzero(~Z["ext"]); te = np.flatnonzero(Z["ext"])
    P, m = fit_predict(kind, Z, tr, te, Z["y"], seed=0, ret_model=True)
    acc = float((P.argmax(1) == Z["y"][te]).mean())
    w, e = L.Input((KWS_WIN,)), L.Input((4, 1024))
    pooled = L.Concatenate()([L.GlobalAveragePooling1D()(e), L.GlobalMaxPooling1D()(e)])
    mel = NormMel()(LogMel(198)(w))
    out = m([mel, pooled]) if kind == "fusion" else m(mel)
    to_tflite(Model([w, e], out), MODELS / "event.tflite", [[(1, KWS_WIN), (1, 4, 1024)]])
    update(events=EVENTS, event_model=kind, event_external_acc=acc)
    print("event external accuracy of shipped model", acc)


class VoiceStats(L.Layer):
    """Same statistics as exp_voice.data, over 4 perception steps; absolute level excluded."""

    def call(self, p):
        p = tf.gather(p, [1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14], axis=2)
        w = tf.maximum(p[:, :, 2:3], .02)
        mu = tf.reduce_mean(p, 1, keepdims=True)
        return tf.concat([tf.reduce_sum(p * w, 1) / tf.reduce_sum(w, 1), tf.reduce_max(p, 1),
                          tf.sqrt(tf.reduce_mean(tf.square(p - mu), 1) + 1e-12)], 1)


def voice():
    """Small MLP on level-free prosody. Trees scored about 0.015 AUC higher but have no TFLite path.
    The dataset's own loud/shouting labels are not used: they mostly encode gain."""
    import pandas as pd
    from sklearn.metrics import roc_auc_score
    from .config import KEYWORDS
    from .data import Store
    from .exp_voice import CALM, URGENT
    st = Store(); t = st.t = pd.read_csv(CACHE / "table.csv", keep_default_na=False)
    z = np.load(CACHE / "effort_feat.npz"); st.feat["effort"] = {k: z[k] for k in z.files}
    speech = t.label.isin(KEYWORDS + ["speech_en", "speech_si"])
    urgent = (t.src == "effort") | ((t.src == "ravdess") & t["style"].isin(URGENT))
    calm = (t.src != "effort") & t["style"].isin(CALM + ["happy"])
    ids = np.flatnonzero(speech & (urgent | calm))
    P = []
    for i in ids:                                       # most-voiced 4 steps (2.4 s), as on the phone
        p = st.steps(i, "pros"); p = np.pad(p, ((0, max(0, 4 - len(p))), (0, 0)), "edge")
        a = max(range(len(p) - 3), key=lambda k: p[k:k + 4, 4].sum()); P.append(p[a:a + 4])
    P = np.stack(P).astype("f"); y = urgent[ids].to_numpy().astype("f")
    fold, src = t.fold[ids].to_numpy(), t.src[ids].to_numpy()
    tr, va, te = np.isin(fold, [2, 3, 4]), fold == 1, fold == 0
    X = VoiceStats()(P).numpy()
    keras.utils.set_random_seed(0)
    i = L.Input((4, 15))
    h = L.Normalization(mean=X[tr].mean(0), variance=X[tr].var(0) + 1e-4)(VoiceStats()(i))
    h = L.Dropout(.3)(L.Dense(64, activation="relu", kernel_regularizer="l2")(h))
    m = Model(i, L.Dense(1, activation="sigmoid")(L.Dense(32, activation="relu")(h)))
    m.compile(keras.optimizers.Adam(1e-3), "binary_crossentropy")
    w = y[tr].mean()
    m.fit(P[tr], y[tr], validation_data=(P[va], y[va]), epochs=80, batch_size=64, verbose=0, class_weight={0: w, 1: 1 - w},
          callbacks=[keras.callbacks.EarlyStopping(patience=10, restore_best_weights=True)])
    q = m.predict(P, verbose=0)[:, 0]
    r = {"all": float(roc_auc_score(y[te], q[te])), "ravdess_unseen_actors": float(roc_auc_score(y[te & (src == "ravdess")], q[te & (src == "ravdess")])),
         "sinhala_simulated_effort": float(roc_auc_score(y[te & (src != "ravdess")], q[te & (src != "ravdess")])),
         "calm_sinhala_flagged_stressed": float((q[te & (src == "slr52")] > .65).mean())}
    (MODELS.parent / "results" / "voice_shipped.json").write_text(json.dumps(r, indent=1))
    to_tflite(m, MODELS / "voice.tflite", [(1, 4, 15)], quant=False)
    update(voice_holdout_auc=r["all"])
    print("voice", r)


def threshold(pu, urg, max_false=.05):
    """Lowest emergency threshold whose validation false-alarm rate stays under 5 %."""
    calm = urg <= 1
    for th in np.arange(.2, .9, .01):
        if (pu[calm, 3] >= th).mean() <= max_false:
            return round(float(th), 2)
    return .9


def context(kind, seed, *server):
    from .exp_context import load
    va = load("val")
    m = keras.models.load_model(CACHE / f"ctx_{kind}_full_{seed}.keras")
    pu = m.predict([va["emb"].astype("f"), va["pros"].astype("f")], verbose=0)[1]
    th = threshold(pu, va["urg"])
    shape = [[(1, SEQ, 1024), (1, SEQ, 15)]]
    to_tflite(m, MODELS / "context.tflite", shape)
    if not (MODELS / "perception.tflite").exists():
        to_tflite(build(), MODELS / "perception.tflite", [(1, WIN)])
    names = [r[2] for r in list(csv.reader(open(EXTERNAL / "yamnet_class_map.csv", encoding="utf8")))[1:]]
    update(audioset=names, safety=SAFETY, safety_score=SAFETY_SCORE, situations=SITUATIONS, urgency=URGENCY, context_model=kind, critical_threshold=th)
    out = ROOT / "server" / "models"
    out.mkdir(parents=True, exist_ok=True)
    for k in server:
        for s in range(3):
            to_tflite(keras.models.load_model(CACHE / f"ctx_{k}_full_{s}.keras"), out / f"{k}_{s}.tflite", shape)
    print("critical threshold", th)


if __name__ == "__main__":
    globals()[sys.argv[1]](*sys.argv[2:])
