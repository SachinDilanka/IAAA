"""Experiment E: ordinary life at home against real danger, through the shipped TFLite files.

Everyday sounds that must NOT raise an emergency (coughs, sneezes, laughter, excited, surprised or
high-pitched voices) and frightened voices that must. Each clip is played `times` in a row with the app's
memory, smoothing, threshold and two-readings rule. All clips come from fold 0: people (or, for the
one-speaker Sinhala set, sentences) never used in training or tuning.

usage: exp_home tune                   fold 1: sets the limits (2 % false emergencies, 5 % false warnings, 10 % false light notices)
       exp_home <name> [fold]          writes results/home_<name>.json (fold 0 = test, fold 1 = development)
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
from .config import CACHE, KEYWORDS, RESULTS, SR
from .scenes import SITUATIONS

_S = None


def groups(t, fold):
    """name: (clips, times played in a row, danger)"""
    f, st, src = t.fold == fold, t["style"], t.src
    act = src.isin(["ravdess", "crema"])
    return {
        "cough": (f & t.label.isin(["body_cough", "esc_coughing"]), 1, 0),
        "coughing fit (3 in a row)": (f & (t.label == "body_cough"), 3, 0),
        "sneeze": (f & (t.label == "body_sneeze"), 1, 0),
        "throat clearing, sigh, sniff": (f & t.label.isin(["body_throatclearing", "body_sigh", "body_sniff"]), 1, 0),
        "laughter": (f & t.label.isin(["body_laughter", "esc_laughing"]), 1, 0),
        "calm Sinhala": (f & (src == "slr52"), 2, 0),
        "Sinhala, high pitch, relaxed (pitch-shifted)": (f & (src == "bright") & (t.label == "speech_si"), 2, 0),
        "Sinhala emergency word, high pitch, relaxed": (f & (src == "bright") & t.label.isin(KEYWORDS), 1, 0),
        "Sinhala, happy (actor)": (f & (src == "sinemo") & (st == "happy"), 2, 0),
        "Sinhala, neutral or sad (actor)": (f & (src == "sinemo") & st.isin(["neutral", "sad"]), 2, 0),
        "English, happy (actors)": (f & act & (st == "happy"), 2, 0),
        "English, very happy or surprised (actors)": (f & act & st.isin(["happy+", "surprised", "surprised+"]), 2, 0),
        "one frightened sentence (actors)": (f & ((act & (st == "fearful+")) | ((src == "sinemo") & (st == "fear"))), 1, 1),
        "one strained Sinhala emergency word (simulated)": (f & (src == "effort") & t.label.isin(KEYWORDS[:5]), 1, 1),
        "frightened, continuing: English (actors)": (f & act & (st == "fearful+"), 3, 1),
        "frightened, continuing: Sinhala (actor)": (f & (src == "sinemo") & (st == "fear"), 3, 1),
        "strained Sinhala emergency word, repeated (simulated)": (f & (src == "effort") & t.label.isin(KEYWORDS[:5]), 3, 1),
        "angry, continuing (actors)": (f & ((act & (st == "angry+")) | ((src == "sinemo") & (st == "anger"))), 3, 1),
    }


def play(a):
    global _S
    from .pipeline import Stream
    _S = _S or Stream()
    src, s, n, times = a
    y = np.array(np.load(CACHE / f"{src}_audio.npy", mmap_mode="r")[s:s + n], np.float32)[:SR * 6] / 32767
    y = y * min(8, .5 / (np.abs(y).max() + 1e-4))
    y = np.concatenate([np.pad(y, (0, SR // 2))] * times)
    y = np.pad(y, (SR, SR)) + np.random.default_rng(0).normal(0, 3e-4, len(y) + 2 * SR).astype("f")
    r = _S.run(y)
    u = [x[1] for x in r]
    two = lambda v: max((min(a, b) for a, b in zip(v, v[1:])), default=0)
    level = two(u)
    k = max(range(len(r)), key=lambda i: (u[i], r[i][2].max()))
    return level, r[k][0], float(two([x[3][3] for x in r])), float(two([x[3][2] + x[3][3] for x in r])), float(two([1 - x[3][0] for x in r]))


def tune(emergency=.02, warning=.05, notice=.10):
    """Lowest limits that keep false alarms on everyday development clips at or under these rates."""
    from .export import update
    r = json.loads((RESULTS / "home_dev.json").read_text())
    calm = [v for v in r.values() if not v["danger"]]
    rate = lambda k, x: float(np.mean([(np.array(v[k]) >= x).mean() for v in calm]))      # every kind weighs the same
    grid = np.round(np.arange(.3, .96, .01), 2)
    c = float(next(x for x in grid if rate("critical", x) <= emergency))
    w = float(next(x for x in grid if rate("warning", x) <= warning))
    n = float(next(x for x in grid if rate("notice", x) <= notice))
    update(critical_threshold=c, warning_threshold=w, notice_threshold=n)
    print("notice", n, "false", rate("notice", n))
    print("emergency", c, "false", rate("critical", c), "| warning", w, "false", rate("warning", w))
    for k, v in r.items():
        print(f"{k:55s} emergency {(np.array(v['critical']) >= c).mean():.0%}  warning+ {np.maximum(np.array(v['critical']) >= c, np.array(v['warning']) >= w).mean():.0%}  any {(np.array(v['notice']) >= n).mean():.0%}")


def main(name, fold=0):
    t = pd.read_csv(CACHE / "table.csv", keep_default_na=False)
    out = {}
    with ProcessPoolExecutor(3) as ex:
        for k, (m, times, danger) in groups(t, int(fold)).items():
            d = t[m]; d = d.sample(min(60, len(d)), random_state=0)
            R = list(ex.map(play, zip(d.src, d.start, d.n, [times] * len(d)), chunksize=5))
            a = np.array([r[0] for r in R])
            out[k] = dict(n=len(d), danger=danger, emergency=float((a == 3).mean()), warning_or_more=float((a >= 2).mean()),
                          critical=[round(r[2], 3) for r in R], warning=[round(r[3], 3) for r in R], notice=[round(r[4], 3) for r in R], any_alert=float((a >= 1).mean()), situations=pd.Series([SITUATIONS[r[1]] for r in R]).value_counts().head(3).to_dict())
            print(f"{k:55s} n {len(d):3d}  emergency {out[k]['emergency']:.0%}  warning+ {out[k]['warning_or_more']:.0%}  any {out[k]['any_alert']:.0%}  {out[k]['situations']}", flush=True)
    (RESULTS / f"home_{name}.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    tune() if sys.argv[1] == "tune" else main(*sys.argv[1:])
