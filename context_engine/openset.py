"""Open-set layer: names sounds outside the 8 trained situations, notices what is NEW here, and
matches sounds the user has taught. `lib/engine/open_set.dart` mirrors it; both read openset.json.

usage: python -m context_engine.openset        (calibrate on odd ESC-50 clips, test on even ones)
"""
import json
import shutil
import numpy as np
from .config import MODELS, RESULTS, ROOT

# (id, English, Sinhala, AudioSet class ranges). Names only: no priority is attached to any family.
FAMILIES = [
    ("siren", "Siren", "සයිරන් හඬක්", [(316, 319), (390, 391)]),
    ("alarm", "Alarm sounding", "අනතුරු ඇඟවීමේ හඬක්", [(304, 304), (313, 313), (382, 382), (392, 394), (475, 475)]),
    ("horn", "Vehicle horn", "වාහන නළා හඬක්", [(302, 303), (312, 312)]),
    ("shout", "Someone is shouting", "කෙනෙක් කෑගසනවා", [(6, 11)]),
    ("cry", "Someone is crying", "කෙනෙක් හඬනවා", [(19, 22)]),
    ("laugh", "Laughing", "සිනහ හඬක්", [(13, 18)]),
    ("cough", "Coughing or sneezing", "කැස්සක් හෝ කිඹුහුමක්", [(42, 45)]),
    ("breath", "Breathing sound", "හුස්ම ගන්නා හඬක්", [(36, 41)]),
    ("steps", "Footsteps", "අඩි ශබ්දයක්", [(46, 48)]),
    ("clap", "Clapping or cheering", "අත්පුඩි හෝ ප්‍රීති ඝෝෂා", [(56, 58), (61, 62)]),
    ("crowd", "Many people talking", "පිරිසක් කතා කරනවා", [(63, 66)]),
    ("music", "Music or singing", "සංගීතය හෝ ගායනයක්", [(24, 32), (132, 194), (199, 199), (203, 276)]),
    ("bell", "Bell ringing", "සීනු හඬක්", [(195, 198), (200, 202)]),
    ("dog", "Dog", "බල්ලෙක්", [(69, 75), (117, 117)]),
    ("bird", "Birds", "කුරුල්ලන්", [(93, 116)]),
    ("animal", "An animal", "සතෙක්", [(67, 68), (76, 92), (118, 131)]),
    ("weather", "Thunder or strong wind", "අකුණු හෝ තද සුළං", [(277, 277), (279, 281)]),
    ("water", "Rain or running water", "වැස්ස හෝ ගලා යන වතුර", [(282, 291), (364, 366), (368, 368), (438, 450)]),
    ("fire", "Fire crackling", "ගින්දර ඇවිලෙන හඬක්", [(292, 293)]),
    ("train", "Train", "දුම්රියක්", [(322, 328)]),
    ("aircraft", "Aircraft overhead", "ගුවන් යානයක්", [(329, 334)]),
    ("vehicle", "Vehicle or engine", "වාහනයක් හෝ එන්ජිමක්", [(294, 301), (305, 311), (314, 315), (320, 321), (335, 347)]),
    ("door", "Someone at the door", "දොරට තට්ටු කරනවා", [(348, 354)]),
    ("phone", "Phone or alarm clock ringing", "දුරකථනය හෝ එලාම් එක නාද වෙනවා", [(383, 389)]),
    ("kitchen", "Kitchen sounds", "කුස්සියේ ශබ්ද", [(356, 363)]),
    ("machine", "Machine running", "යන්ත්‍රයක් ක්‍රියා කරනවා", [(367, 367), (369, 371), (376, 376), (398, 399), (403, 409)]),
    ("clock", "Clock ticking", "ඔරලෝසු හඬක්", [(400, 402)]),
    ("typing", "Typing or writing", "ටයිප් කිරීම හෝ ලිවීම", [(378, 381)]),
    ("tools", "Tools or building work", "ආයුධ හෝ ඉදිකිරීම් වැඩ", [(412, 419)]),
    ("blast", "Explosion or fireworks", "පිපිරීමක් හෝ රතිඤ්ඤා", [(420, 430)]),
    ("glass", "Something breaking", "යමක් බිඳෙනවා", [(435, 437), (463, 464)]),
    ("bang", "A bang or thud", "හදිසි තදබල හඬක්", [(454, 455), (460, 462)]),
]
GENERIC = [(0, 5), (12, 12), (33, 35), (494, 520)]       # speech has its own path; the rest say nothing useful
PARENTS = {"animal", "vehicle"}                           # AudioSet scores these together with their children
EVERYDAY = {"cough", "breath", "laugh"}                    # named on screen, but no "new sound" buzz: people make them all day
BODY_NEAR = .1                                            # everyday body sound in the last 2 s; chosen on fold 1 of VocalSound
PARENT_WEIGHT = .5                                        # so a specific name wins unless the parent is far stronger
ALPHA = 1 / 60                                            # background memory, about 30 s
TRUTH = {"dog": "dog", "vacuum_cleaner": "machine", "thunderstorm": "weather", "clapping": "clap", "fireworks": "blast", "wind": "weather",
         "clock_alarm": "phone alarm", "footsteps": "steps", "helicopter": "aircraft", "crackling_fire": "fire", "coughing": "cough", "crying_baby": "cry",
         "church_bells": "bell", "washing_machine": "machine", "engine": "vehicle", "car_horn": "horn", "rain": "water", "laughing": "laugh", "crow": "bird",
         "train": "train", "keyboard_typing": "typing", "siren": "siren", "door_wood_knock": "door", "glass_breaking": "glass"}


def groups():
    used = np.zeros(521, bool)
    G = []
    for *_, rs in FAMILIES + [("", "", "", GENERIC)]:
        i = np.concatenate([np.arange(a, b + 1) for a, b in rs])
        assert not used[i].any(), i[used[i]]
        used[i] = True
        G.append(i)
    return G[:-1] + [np.flatnonzero(~used)]               # last: anything else, shown by its AudioSet name


def family_scores(sc):
    return np.stack([sc[:, g].max(1) for g in groups()], 1)


class Novelty:
    """A family is new when it is clearly heard and was not part of the last ~30 s."""

    def __init__(self, th, n=None):
        self.b, self.th = np.zeros(n or len(FAMILIES) + 1), th
        self.last = []
        self.buzz = np.array([f[0] not in EVERYDAY for f in FAMILIES] + [True])

    def step(self, f):
        new = (f >= self.th) & (f - self.b >= self.th * .6) & self.buzz
        self.last = [*self.last[-3:], f[~self.buzz].max()]
        if max(self.last) >= BODY_NEAR:                   # a cough is often half-heard as an animal or an engine
            new[:] = False
        self.b += ALPHA * (f - self.b)
        return new


def unit(e, mu):
    v = e - mu
    return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-9)


def main():
    from .data import ALL, ESC_TEST, Store
    import pandas as pd
    from .config import CACHE
    st = Store(); t = pd.read_csv(CACHE / "table.csv", keep_default_na=False)
    esc = t[t.src == "esc50"].copy(); esc["cat"] = esc.label.str[4:]
    k = esc.groupby("cat").cumcount()
    cal, test = esc[k % 2 == 1], esc[k % 2 == 0]
    ids = [f[0] for f in FAMILIES] + ["other"]
    calm = t[(t.src == "slr52")]
    calm_cal, calm_te = calm.iloc[1::2], calm.iloc[::2]
    F = {i: family_scores(st.steps(i, "score")) for i in [*esc.index, *calm.index]}

    def heard(i, th):
        n = Novelty(th); return any(n.step(f).any() for f in F[i])

    rows = {}
    for th in np.arange(.1, .85, .05):
        rows[round(float(th), 2)] = (np.mean([heard(i, th) for i in calm_cal.index]), np.mean([heard(i, th) for i in cal.index]))
    print({a: tuple(np.round(b, 3)) for a, b in rows.items()})
    th = min(a for a, b in rows.items() if b[0] <= .02)       # buzzing: at most 2 % of calm speech clips
    show = min(a for a, b in rows.items() if b[0] <= .15)     # showing a name on screen costs less
    w = np.array([PARENT_WEIGHT if i in PARENTS else 1 for i in ids])

    def name(i):
        f = F[i].max(0) * w; return ids[f.argmax()] if f.max() >= show else None
    named = {i: name(i) for i in test.index}
    right = {i: named[i] is not None and named[i] in TRUTH[test.cat[i]].split() for i in test.index}
    per = {c: [int(sum(right[i] for i in g.index)), int(sum(named[i] is not None for i in g.index)), len(g)] for c, g in test.groupby("cat")}

    body = np.flatnonzero((t.src == "vocal") & (t.fold == 0)); every = Store(ALL); every.t = t
    def buzzes(i):
        n = Novelty(th); return any(n.step(f).any() for f in family_scores(every.steps(i, "score")))
    body_rate = float(np.mean([buzzes(i) for i in body]))

    # taught sounds: enrol k clips of one category, look for the rest among everything else
    E = {i: st.steps(i, "emb").astype("f") for i in F}
    mu = np.concatenate([E[i] for i in calm_cal.index] + [E[i] for i in cal.index]).mean(0)

    def clip(i):                                          # mean of the loudest run of up to 4 steps
        p = st.steps(i, "pros")[:, 0]; n = min(4, len(p))
        a = max(range(len(p) - n + 1), key=lambda q: p[q:q + n].sum()); return E[i][a:a + n].mean(0)
    V = {i: unit(clip(i), mu) for i in F}
    cats = sorted(esc.cat.unique()); ca, cb = cats[::2], cats[1::2]

    def sims(cs, calm_ids, shots):
        pos, neg = [], []
        for c in cs:
            own, rest = esc[esc.cat == c].index, esc[esc.cat.isin(cs) & (esc.cat != c)].index
            for r in range(6):
                pick = np.random.default_rng(r).permutation(own)
                s = lambda i: max(float(V[i] @ V[j]) for j in pick[:shots])
                pos += [s(i) for i in pick[shots:]]; neg += [s(i) for i in [*rest, *calm_ids[:200]]]
        return np.array(pos), np.array(neg)
    p, n = sims(ca, calm_cal.index, 3)
    tm = round(float(np.quantile(n, .99)), 2)
    teach = {f"{s}_example": dict(zip(("found", "false_match"), ((x >= tm).mean() for x in sims(cb, calm_te.index, s)))) for s in (1, 3, 5)}
    res = dict(body_sound_false_notice=body_rate, n_body=len(body), threshold=th, show_threshold=show, calm_speech_wrongly_named=float(np.mean([name(i) is not None for i in calm_te.index])), taught_threshold=tm, name_right=float(np.mean(list(right.values()))), name_given=float(np.mean([v is not None for v in named.values()])),
               new_sound_noticed=float(np.mean([heard(i, th) for i in test.index])), calm_speech_false_notice=float(np.mean([heard(i, th) for i in calm_te.index])),
               untrained_categories_right=float(np.mean([right[i] for i in test.index if test.label[i] not in ESC_TEST])),
               n_test=len(test), n_calm=len(calm_te), per_category_right_named_total=per, taught=teach)
    (RESULTS / "openset.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res))
    out = dict(threshold=th, show_threshold=show, novelty_margin=.6, weights=w.tolist(), alpha=ALPHA, taught_threshold=tm, everyday=sorted(EVERYDAY), everyday_near=BODY_NEAR, families=[dict(id=a, en=b, si=c, classes=g.tolist()) for (a, b, c, _), g in zip(FAMILIES, groups())],
               other=groups()[-1].tolist(), mean=[round(float(x), 4) for x in mu])
    (MODELS / "openset.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf8")
    shutil.copy(MODELS / "openset.json", ROOT / "deaf_sound_alert_app" / "assets" / "models")


if __name__ == "__main__":
    main()
