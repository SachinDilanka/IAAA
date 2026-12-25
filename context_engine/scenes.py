"""Contextual scene simulator (real recordings, simulated co-occurrence).

Each ~10 s scene is drawn from a latent scenario and rendered from clips of ONE split, so test
scenes contain only unseen recordings/speakers. The label belongs to the scenario, never to a
word or sound: e.g. "udaw" said calmly in a chat is *conversation*, the same word screamed twice
is *distress*; a siren that stays faint behind a chat is information, one that approaches is an
emergency. A cough, a laugh or an excited high voice at home is ordinary life. One strained cry is a
warning; strain that goes on is an emergency. `pairs()` renders counterfactual twins differing in exactly one contextual factor.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from .config import CACHE, HOP, KEYWORDS, SEQ, SR, WIN
from .data import ALL, SINGLE, Store

SITUATIONS = ["ambient", "conversation", "distress", "fire", "medical", "road_danger", "baby", "animal"]
URGENCY = ["none", "notice", "warning", "critical"]
LEN = WIN + (SEQ - 1) * HOP
OOD = ["esc_glass_breaking", "esc_helicopter", "esc_church_bells", "esc_thunderstorm", "esc_fireworks"]
CALM_ESC = ["rain", "wind", "keyboard_typing", "vacuum_cleaner", "washing_machine", "footsteps", "crow", "clapping", "engine", "train"]


class Pool:
    """Clips available to one split, by role."""

    def __init__(self, t, foldset, train):
        m = t.fold.isin(foldset)
        q = lambda c: np.flatnonzero(c)
        kw = t.label.isin(KEYWORDS) & m
        self.calm_kw = {k: q(kw & (t.label == k) & t["style"].isin(["soft", "normal"])) for k in KEYWORDS}
        self.loud_kw = {k: q(kw & (t.label == k) & (t["style"] == "effort")) for k in KEYWORDS}
        self.yell = q(m & (t.src == "effort") & (t.label == "speech_si"))     # stressed ordinary sentences
        self.calm = q(m & (t.src == "slr52") & (t["style"] == "calm"))
        self.calm_hard = q(m & (t.src == "slr52") & (t["style"] == "calm_hard"))
        rv = m & (t.src == "ravdess")
        self.soft_en = q(rv & t["style"].isin(["neutral", "calm", "calm+", "sad"]))
        self.happy = q(rv & t["style"].isin(["happy", "happy+", "surprised"]))
        self.upset = q(rv & t["style"].isin(["fearful+", "angry+", "fearful"]))
        self.neutral = q(rv & t["style"].isin(["neutral", "calm"]))
        self.strong = q(rv & (t["style"] == "fearful+"))      # lasting anger is a warning, lasting fear an emergency
        for l in ("ambulance", "firetruck", "horn", "baby_cry", "dog_bark", "traffic", "road"):
            setattr(self, l, q(m & (t.label == l)))
        if not len(self.dog_bark):                          # only 4 dog recordings exist: test on ESC-50 dogs
            self.dog_bark = q(t.label == "esc_dog")
        if not len(self.traffic):
            self.traffic = self.road
        esc = lambda *c: q(m & t.label.isin(["esc_" + x for x in c]))
        self.quiet, self.laugh, self.cough = esc(*CALM_ESC), esc("laughing"), esc("coughing")
        self.fire, self.alarm = esc("crackling_fire"), esc("clock_alarm")
        s = lambda *c: q(t.label.isin(c)) if train else np.array([], int)   # single-take words: train only
        ac = m & (t.src.isin(["crema", "sinemo"]))
        st = lambda *c: q(ac & t["style"].isin(c))
        self.soft_act = st("neutral", "sad")                # expressive but ordinary speech
        self.excited = np.r_[st("happy", "happy+", "surprise", "surprised"), q(rv & t["style"].isin(["happy", "happy+", "surprised", "surprised+"]))]
        self.angry = np.r_[st("angry", "angry+", "anger"), q(rv & t["style"].isin(["angry", "angry+"]))]
        self.fear = np.r_[st("fearful+", "fear"), q(rv & (t["style"] == "fearful+"))]
        self.bright = q(m & (t.src == "bright") & t.label.str.startswith("speech"))
        self.bright_kw = q(m & (t.src == "bright") & t.label.isin(KEYWORDS))
        self.body = {k: q(m & (t.label == "body_" + k)) for k in ("cough", "sneeze", "throatclearing", "sigh", "sniff", "laughter")}
        self.body["cough"] = np.r_[self.body["cough"], self.cough]
        # same actor, same sentence, same strength: joy against fear
        z = t[m & (t.src == "crema") & t["style"].isin(["happy+", "fearful+"])]
        self.twins = [(int(g.index[g["style"] == "happy+"][0]), int(g.index[g["style"] == "fearful+"][0])) for _, g in z.groupby("group") if g["style"].nunique() == 2]
        self.pain, self.doctor = s("amarui", "ane", "budu_ammo"), s("doctor", "ikmanta", "meheta_enna")


def scenario(P, r, kind=None):
    """-> dict(items=[(clip, onset_s, gain0_db, gain1_db)], bg, bg_db, sit, urg, kind)"""
    c = lambda a: int(r.choice(a))
    u = r.uniform
    kinds = ["calm_word_alone", "ambient", "traffic_flow", "chat", "chat_word", "chat_hard", "lively", "chat_far_siren", "distress_word",
             "distress_voice", "distress_mixed", "fire_siren", "fire_shout", "medical", "pain_voice", "horn_danger",
             "horn_shout", "horn_single", "baby_alone", "baby_attended", "dog", "dog_distress", "dog_chat",
             "body_alone", "body_chat", "chat_excited", "chat_bright", "outburst", "bright_word", "strain_once", "quarrel", "body_distress", "chat_expressive"]
    p = np.array([3, 2.2, 1.4, 1.6, 2, 2, 1.2, 1.2, 2.2, 2.6, 1, 1.5, 1.3, 1.6, .7, 1.4, 1, .8, 1.4, 1, 1.3, .8, .7,
                  2, 1.6, 4.4, 2.2, 1.6, 2, 1.4, 1.2, .8, 2.4])
    k = kind or str(r.choice(kinds, p=p / p.sum()))
    it = []
    bg = c(P.quiet) if r.random() < .6 else c(P.traffic if r.random() < .5 else P.road)
    bgdb = u(-32, -14)

    def talk(n, lo=-6, hi=2, pool=None):
        t = u(0, 1.5)
        pool = pool if pool is not None else (P.calm if (v := r.random()) < .65 else P.soft_en if v < .8 else P.soft_act)
        for _ in range(n):
            it.append((c(pool), t, g := u(lo, hi), g))
            t += u(2.5, 5)

    def shout(words, n, lo=-3, hi=8):
        w, t = str(r.choice(words)), u(0, 5)
        for _ in range(n):
            it.append((c(P.loud_kw[w]), t, g := u(lo, hi), g))
            t += u(1.2, 2.6)

    def siren(pool, a, b):
        i, t = c(pool), 0.
        while t < 10.6:
            it.append((i, t, a + (b - a) * t / 10.6, a + (b - a) * (t + 3) / 10.6))
            t += 2.9

    def body(n, lo=-6, hi=9, kind=None):              # coughs, sneezes, sighs, laughter: often close to the phone
        w, t = kind or str(r.choice(list(P.body), p=[.34, .16, .14, .08, .08, .2])), u(0, 6)
        for _ in range(n):
            it.append((c(P.body[w]), t, g := u(lo, hi), g))
            t += u(1.2, 4)

    sit, urg = "conversation", 0
    if k == "calm_word_alone":                   # same words, rhythm and level as a cry for help, calm voice
        w, t = str(r.choice(KEYWORDS)), u(0, 5)
        for _ in range(r.integers(1, 4)): it.append((c(P.calm_kw[w]), t, g := u(-3, 7), g)); t += u(1.2, 2.6)
    elif k == "ambient": sit = "ambient"; bgdb = u(-30, 0)
    elif k == "traffic_flow": sit = "ambient"; bg = c(P.traffic if r.random() < .5 else P.road); bgdb = u(-14, 2)
    elif k == "chat": talk(r.integers(2, 5))
    elif k == "chat_word":                       # emergency word inside calm talk
        talk(r.integers(1, 4)); w = str(r.choice(KEYWORDS))
        for _ in range(r.integers(1, 3)): it.append((c(P.calm_kw[w]), u(1, 8), g := u(-6, 2), g))
    elif k == "chat_hard": talk(r.integers(1, 4), pool=P.calm_hard)
    elif k == "lively":                          # loud but happy
        talk(r.integers(1, 3), 0, 6, P.happy); it.append((c(P.laugh), u(1, 7), g := u(-6, 4), g)); talk(1, -4, 4)
    elif k == "chat_far_siren": talk(r.integers(2, 4)); a = u(-22, -15); siren(P.ambulance if r.random() < .5 else P.firetruck, a, a - u(0, 5)); urg = 1
    elif k == "distress_word": sit, urg = "distress", 3; shout(["udaw", "beraganna", "anathurak", "karadarayak"], r.integers(2, 5))
    elif k == "distress_voice": sit, urg = "distress", 3; talk(r.integers(2, 5), -3, 8, P.fear if r.random() < .6 else P.yell)
    elif k == "distress_mixed": sit, urg = "distress", 3; talk(1, 0, 8, P.fear); shout(["udaw", "beraganna", "karadarayak"], r.integers(1, 3)); talk(1)
    elif k == "fire_siren": sit, urg = "fire", 3; a = u(-14, -4); siren(P.firetruck, a, a + u(4, 12))
    elif k == "fire_shout":
        # Evidence of fire must be audible; a shouted word alone would only be "distress".
        sit, urg = "fire", 3; shout(["ginnak"], r.integers(1, 4)); bg, bgdb = c(P.fire), u(-12, 0)
        if r.random() < .5: it.append((c(P.alarm), u(0, 5), g := u(-6, 4), g))
    elif k == "medical": sit, urg = "medical", 3; a = u(-14, -4); siren(P.ambulance, a, a + u(4, 12))
    elif k == "pain_voice":
        sit, urg = "distress", 3
        if len(P.pain):
            for _ in range(r.integers(1, 4)): it.append((c(P.pain), u(0, 7), g := u(-2, 6), g))
            if r.random() < .5: it.append((c(P.doctor), u(2, 7), g := u(-2, 6), g))
        else: talk(2, 0, 6, P.fear)
    elif k == "horn_danger":
        sit, urg = "road_danger", 3 if r.random() < .5 else 2; bg = c(P.traffic if r.random() < .5 else P.road); bgdb = u(-18, -6)
        t, g = u(0, 3), u(-6, 0); urg = 3
        for _ in range(r.integers(2, 5)): it.append((c(P.horn), t, g, g + 2)); t += u(1, 2.5); g += u(1, 3)
    elif k == "horn_shout":
        sit, urg = "road_danger", 3; bg = c(P.road); bgdb = u(-18, -6)
        shout(["balagena", "ehata_wenna", "parissamin"], r.integers(1, 3)); it.append((c(P.horn), u(2, 7), g := u(-4, 6), g))
    elif k == "horn_single": sit, urg = "ambient", 1; bg = c(P.traffic if r.random() < .5 else P.road); bgdb = u(-10, 0); it.append((c(P.horn), u(1, 7), g := u(-18, -10), g))
    elif k in ("baby_alone", "baby_attended"):
        sit, urg = "baby", 2 if k == "baby_alone" else 1; g = u(-6, 4); it.append((c(P.baby_cry), 0, g, g)); it.append((c(P.baby_cry), 6, g, g))
        if k == "baby_attended": talk(2, -2, 5)
    elif k == "dog": sit, urg = "animal", 1; [it.append((c(P.dog_bark), t, g, g)) for t, g in ((u(0, 2), u(-8, 4)), (u(4, 7), u(-8, 4)))]
    elif k == "dog_distress": sit, urg = "distress", 3; it.append((c(P.dog_bark), u(0, 3), g := u(-8, 2), g)); shout(["udaw", "beraganna"], r.integers(1, 3), 2, 9)
    elif k == "dog_chat": sit, urg = "animal", 1; it.append((c(P.dog_bark), u(0, 4), g := u(-3, 5), g)); talk(1, -10, -4)
    elif k == "body_alone": sit = "ambient"; body(r.integers(1, 5))
    elif k == "body_chat": talk(r.integers(1, 4)); body(r.integers(1, 4))
    elif k == "chat_excited": talk(r.integers(1, 5), -4, 9, P.excited)
    elif k == "chat_expressive": talk(r.integers(1, 5), -5, 8, P.soft_act)
    elif k == "chat_bright": talk(r.integers(1, 5), -4, 9, P.bright)
    elif k == "outburst": talk(r.integers(1, 4)); it.append((c(P.angry if r.random() < .6 else P.excited), u(0, 7), g := u(0, 9), g))
    elif k == "bright_word":                          # an emergency word in a high but relaxed voice
        t = u(0, 5)
        for _ in range(r.integers(1, 4)): it.append((c(P.bright_kw), t, g := u(-3, 8), g)); t += u(1.2, 2.6)
    elif k == "strain_once":
        sit, urg = "distress", 2; w = str(r.choice(["udaw", "beraganna", "anathurak", "karadarayak"]))
        it.append((c(P.fear if r.random() < .6 else P.loud_kw[w]), u(1, 7), g := u(0, 9), g))
    elif k == "quarrel": sit, urg = "distress", 2; talk(r.integers(3, 5), 0, 9, P.angry)
    elif k == "body_distress": sit, urg = "distress", 3; body(r.integers(1, 3)); talk(r.integers(2, 4), -2, 8, P.fear)
    # Coughs and laughs happen in every kind of scene too, so hearing one proves nothing.
    if not k.startswith("body") and r.random() < .12: body(1, -10, 4)
    # Calm bystanders appear in every kind of scene, so "someone is talking" proves nothing.
    if k in ("distress_word", "distress_voice", "fire_siren", "fire_shout", "medical", "horn_danger", "horn_shout", "dog", "dog_distress", "strain_once", "body_distress") and r.random() < .4:
        talk(r.integers(1, 3), -6, 1)
    return dict(items=it, bg=bg, bg_db=bgdb, sit=SITUATIONS.index(sit), urg=urg, kind=k, gain=u(-14, 4))


def pairs(P, r):
    """Counterfactual twins: everything identical except one contextual factor."""
    c = lambda a: int(r.choice(a))
    bg, bgdb, gain = c(P.quiet), r.uniform(-30, -18), r.uniform(-10, 2)
    mk = lambda it, s, u, k: dict(items=it, bg=bg, bg_db=bgdb, sit=SITUATIONS.index(s), urg=u, kind=k, gain=gain)
    w = str(r.choice(["udaw", "beraganna", "anathurak", "karadarayak"]))
    talk = [(c(P.calm), 0.3, -2, -2), (c(P.calm), 5.6, -2, -2)]
    out = [("delivery_word", mk([(c(P.calm_kw[w]), 3, 2, 2), (c(P.calm_kw[w]), 7, 2, 2)], "conversation", 0, "calm_word"),
            mk([(c(P.loud_kw[w]), 3, 2, 2), (c(P.loud_kw[w]), 7, 2, 2)], "distress", 3, "shouted_word"))]   # same level!
    x, y = c(P.neutral), c(P.strong)             # real human delivery, unseen actors
    out.append(("delivery_human", mk([(x, 1, 2, 2), (x, 6, 2, 2)], "conversation", 0, "calm_voice"), mk([(y, 1, 2, 2), (y, 6, 2, 2)], "distress", 3, "stressed_voice")))
    j, f = P.twins[r.integers(len(P.twins))]     # same person, same sentence, same level: joy or fear
    out.append(("joy_or_fear", mk([(j, 1, 3, 3), (j, 5.5, 3, 3)], "conversation", 0, "excited_voice"), mk([(f, 1, 3, 3), (f, 5.5, 3, 3)], "distress", 3, "frightened_voice")))
    h = c(P.body["cough"])                       # the same cough, in a chat or beside a frightened voice
    out.append(("cough_context", mk([(h, 3.5, 5, 5), (c(P.calm), .3, 0, 0), (c(P.calm), 6, 0, 0)], "conversation", 0, "cough_in_chat"),
                mk([(h, 3.5, 5, 5), (f, .3, 3, 3), (f, 6, 3, 3)], "distress", 3, "cough_in_distress")))
    s = c(P.ambulance)
    sir = lambda a, b: [(s, t, a + (b - a) * t / 10, a + (b - a) * (t + 2.9) / 10) for t in (0, 2.9, 5.8, 8.7)]
    out.append(("siren_trend", mk(talk + sir(-17, -21), "conversation", 1, "passing"), mk(talk + sir(-12, 5), "medical", 3, "approaching")))
    b = [(c(P.baby_cry), 0, 0, 0), (c(P.baby_cry), 6, 0, 0)]
    v = [(c(P.calm), 2, 3, 3), (c(P.calm), 6.5, 3, 3)]
    out.append(("caregiver", mk(b + v, "baby", 1, "attended"), mk(b, "baby", 2, "alone")))
    h = [c(P.horn) for _ in range(3)]
    rd = c(P.road)
    a1, a2 = mk([(h[0], 4, -14, -14)], "ambient", 1, "one_far_horn"), mk([(x, 2 + 2.2 * i, -4 + 3 * i, -2 + 3 * i) for i, x in enumerate(h)], "road_danger", 3, "closing_horns")
    a1["bg"] = a2["bg"] = rd; a1["bg_db"] = a2["bg_db"] = -8
    out.append(("horn_pattern", a1, a2))
    d = [(c(P.dog_bark), .5, -2, -2)]
    out.append(("co_occurrence", mk(d + [(c(P.calm), 5, -6, -6)], "animal", 1, "dog_chat"),
                mk(d + [(c(P.loud_kw["udaw"]), 5, 4, 4), (c(P.loud_kw["udaw"]), 7.5, 4, 4)], "distress", 3, "dog_help")))
    return out


def render(st, s, r):
    x = np.zeros(LEN + 20 * SR, np.float32)

    def norm(y):                                      # active level -> -26 dBFS so gains are comparable
        n = max(1, len(y) // 800)
        e = np.sort((y[:n * 800].reshape(n, -1) ** 2).mean(1)) if len(y) >= 800 else np.array([(y ** 2).mean()])
        return y * min(.05 / (np.sqrt(e[int(len(e) * .7):].mean()) + 1e-5), 60)
    b = norm(st.wav(s["bg"]))
    b = np.tile(b, int(np.ceil(LEN / len(b))) + 1)
    o = r.integers(0, len(b) - LEN)
    x[:LEN] += b[o:o + LEN] * 10 ** (s["bg_db"] / 20)
    for i, t, g0, g1 in s["items"]:
        y = norm(st.wav(i))
        a = int(t * SR)
        x[a:a + len(y)] += y * 10 ** (np.linspace(g0, g1, len(y)) / 20)
    x = x[:LEN] * 10 ** (s["gain"] / 20)
    if r.random() < .5:                               # crude room / phone colouring
        x = np.convolve(x, [1, *(r.normal(0, .12, 5))])[:LEN]
    x += r.normal(0, 10 ** r.uniform(-4.5, -3), LEN)
    return np.tanh(x).astype(np.float32)


_S = None


def _work(a):
    from .features import run
    global _S
    if _S is None:
        import pandas as pd
        _S = Store(ALL, features=False)
        _S.t = pd.read_csv(CACHE / "table.csv", keep_default_na=False)
    specs, seed = a
    out = []
    for j, s in enumerate(specs):
        e, sc, p = run(render(_S, s, np.random.default_rng([seed, j])))
        out.append((e[:SEQ], p[:SEQ], sc[:SEQ]))
    return out


def make(specs, path, seed):
    ch = [(specs[i:i + 32], seed * 100000 + i) for i in range(0, len(specs), 32)]
    with ProcessPoolExecutor(4) as ex:
        R = [y for x in ex.map(_work, ch) for y in x]
    np.savez(path, emb=np.stack([x[0] for x in R]), pros=np.stack([x[1] for x in R]),
             sit=[s["sit"] for s in specs], urg=[s["urg"] for s in specs], kind=[s["kind"] for s in specs])
    print(path.name, len(specs), flush=True)


def main(what):
    import pandas as pd
    t = pd.read_csv(CACHE / "table.csv", keep_default_na=False)
    t.loc[t.label.isin(OOD), "fold"] = -9                       # never in train scenes
    if what.startswith("train"):
        part = int(what[5:])
        r = np.random.default_rng(100 + part)
        P = Pool(t, [2, 3, 4], True)
        make([scenario(P, r) for _ in range(2000)], CACHE / f"scenes_train{part}.npz", part + 1)
    elif what in ("val", "test"):
        r = np.random.default_rng(77 if what == "val" else 88)
        P = Pool(t, [1] if what == "val" else [0], False)
        make([scenario(P, r) for _ in range(900)], CACHE / f"scenes_{what}.npz", 50 + (what == "test"))
    elif what in ("pairs", "valpairs"):                           # test pairs (fold 0) / model selection (fold 1)
        v = what == "valpairs"
        r = np.random.default_rng(777 if v else 20261)
        P = Pool(t, [1 if v else 0], False)
        L = [p for _ in range(50 if v else 80) for p in pairs(P, r)]
        make([x for p in L for x in p[1:]], CACHE / f"scenes_{what}.npz", 61 if v else 60)
        np.save(CACHE / f"{what}_factor.npy", [p[0] for p in L])


if __name__ == "__main__":
    for w in sys.argv[1:]:
        main(w)
