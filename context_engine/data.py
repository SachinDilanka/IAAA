"""Merge corpora, assign provenance groups and leakage-free folds."""
import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.sparse.csgraph import connected_components
from sklearn.model_selection import StratifiedGroupKFold
from .config import CACHE, KEYWORDS, SEED, SR

EVENTS = KEYWORDS + ["speech", "ambulance", "firetruck", "horn", "baby_cry", "dog_bark", "road_traffic", "other"]
ENV = ["ambulance", "firetruck", "horn", "baby_cry", "traffic", "road"]
SOURCES = ["local", "slr52", "ravdess", "esc50"]
LATER = ["effort", "sinemo", "vocal", "crema", "bright"]      # indexed in table.csv, after the folds were made
ALL = SOURCES + LATER
# ESC-50 classes that coincide with ours are kept out of training: cross-dataset test only.
ESC_TEST = {"esc_siren": "ambulance", "esc_car_horn": "horn", "esc_crying_baby": "baby_cry", "esc_dog": "dog_bark"}
SINGLE = ["amarui", "ane", "budu_ammo", "doctor", "ikmanta", "meheta_enna"]


class Store:
    """All corpora: table + audio + cached perception features."""

    def __init__(self, sources=SOURCES, features=True):
        self.audio, self.feat, tabs = {}, {}, []
        for s in sources:
            self.audio[s] = np.load(CACHE / f"{s}_audio.npy", mmap_mode="r")
            if s in LATER:
                if features and (CACHE / f"{s}_feat.npz").exists():
                    z = np.load(CACHE / f"{s}_feat.npz")
                    self.feat[s] = {k: z[k] for k in z.files}
                continue
            t = pd.read_csv(CACHE / f"{s}_index.csv", keep_default_na=False)
            t["row"] = np.arange(len(t))
            tabs.append(t)
            if features:
                z = np.load(CACHE / f"{s}_feat.npz")
                self.feat[s] = {k: z[k] for k in z.files}
        self.t = pd.concat(tabs, ignore_index=True)

    def wav(self, i):
        r = self.t.iloc[i]
        return np.array(self.audio[r.src][r.start:r.start + r.n], np.float32) / 32767

    def steps(self, i, key="emb"):
        r = self.t.iloc[i]
        f = self.feat[r.src]
        return f[key][f["off"][r.row]:f["off"][r.row + 1]].astype(np.float32)


def provenance(st):
    t = st.t
    g = t.group.astype(object).copy()
    for k, idx, D in np.load(CACHE / "dtw.npy", allow_pickle=True):
        c = connected_components((D < .5) & ~np.eye(len(D), dtype=bool))[1]
        g.iloc[idx.astype(int)] = [f"{k}_{x}" for x in c]
    for l in ENV:
        i = np.flatnonzero(t.label == l)
        X = np.stack([np.r_[(e := st.steps(j)).mean(0), e.std(0)] for j in i]) ** .5
        X /= np.linalg.norm(X, axis=1, keepdims=True)
        c = fcluster(linkage(X, "average", metric="cosine"), 25, "maxclust")
        g.iloc[i] = [f"{l}_{x}" for x in c]
    return g


def event_label(l):
    if l in EVENTS:
        return l
    if l in ("traffic", "road"):
        return "road_traffic"
    if l.startswith("speech"):
        return "speech"
    if l.startswith("esc_") and l not in ESC_TEST:
        return "other"
    return ""


def folds(st, k=5):
    t = st.t
    t["group"] = provenance(st)
    t["event"] = [event_label(l) for l in t.label]
    t["fold"] = -1
    use = np.flatnonzero(t.event != "")
    sg = StratifiedGroupKFold(k, shuffle=True, random_state=SEED)
    for f, (_, te) in enumerate(sg.split(use, t.event.iloc[use], t.group.iloc[use])):
        t.loc[use[te], "fold"] = f
    return t


def crop(y, n, shift=0.0):
    """n-sample crop centred on the energy, optional shift in seconds."""
    if len(y) <= n:
        p = n - len(y)
        a = int(np.clip(p // 2 + shift * SR, 0, p))
        return np.pad(y, (a, p - a))
    c = np.r_[0, np.cumsum(y ** 2)]
    e = c[n::160] - c[:-n:160][:len(c[n::160])]
    return y[(a := int(np.clip(e.argmax() * 160 + shift * SR, 0, len(y) - n))):a + n]
