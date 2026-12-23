"""What the screen finally says: context network alone vs context network + open-set naming.
Held-out ESC-50 clips (even ones) and calm Sinhala sentences, through the shipped TFLite files."""
import json
import numpy as np
import pandas as pd
from .config import CACHE, MODELS, RESULTS
from .data import Store
from .openset import FAMILIES, PARENT_WEIGHT, PARENTS, TRUTH, Novelty, family_scores
from .pipeline import Net, memory

SIT = {"dog": "animal", "siren": "medical fire", "crying_baby": "baby", "car_horn": "road_danger", "crackling_fire": "fire"}

DANGER = ("distress", "fire", "medical", "road_danger")


def main():
    st = Store(); t = pd.read_csv(CACHE / "table.csv", keep_default_na=False)
    meta = json.loads((MODELS / "bundle.json").read_text(encoding="utf8")); cfg = json.loads((MODELS / "openset.json").read_text(encoding="utf8"))
    ids = [f[0] for f in FAMILIES] + ["other"]; w = np.array(cfg["weights"])
    net = Net(MODELS / "context.tflite")
    esc = t[t.src == "esc50"]; esc = esc[esc.groupby("label").cumcount() % 2 == 0]
    calm = t[(t.src == "slr52") & (t.fold == 0)].iloc[:150]

    def headlines(i):
        emb, pros, sc = (st.steps(i, k).astype("f") for k in ("emb", "pros", "score"))
        f = family_scores(sc); nov = Novelty(cfg["threshold"]); su = ss = None; out = []
        for k in range(len(emb)):
            o = net(memory(emb[:k + 1]), memory(pros[:k + 1]))
            su = o[4] if su is None else .5 * su + .5 * o[4]; ss = o[8] if ss is None else .5 * ss + .5 * o[8]
            s = meta["situations"][int(ss.argmax())]; new = nov.step(f[k])
            urgent = su[3] >= meta["critical_threshold"] or su[:3].argmax() == 2
            a = slice(max(0, k - 3), k + 1); m = f[a].max(0); m = m * w * (m * w >= cfg["show_threshold"])
            speaking = pros[a, 4].max() > .15 and sc[a][:, [0, 6, 9]].max() > .3
            n = None
            if not urgent:
                if new.any(): n = ids[int((f[k] * new * w).argmax())]
                elif s == "ambient" or (s == "conversation" and not speaking) or (s in DANGER and su[:3].argmax() == 0):
                    n = ids[int(m.argmax())] if m.any() else "conversation" if speaking else "ambient"
            out.append((s, n, bool(urgent)))
        return out
    H = {i: headlines(i) for i in [*esc.index, *calm.index]}
    r = {"context_only": [], "with_open_set": [], "wrongly_conversation_before": [], "wrongly_conversation_after": [], "urgent": []}
    for i, l in esc.label.items():
        c = l[4:]
        # "right" = at least half of the readings after the first second say the right thing
        good = [s in SIT.get(c, "").split() for s, n, u in H[i][2:]]; good2 = [(n in TRUTH[c].split()) if n else g for g, (s, n, u) in zip(good, H[i][2:])]
        conv = [s == "conversation" for s, n, u in H[i][2:]]; conv2 = [(n or s) == "conversation" for s, n, u in H[i][2:]]
        for k, v in zip(r, (good, good2, conv, conv2, [u for *_, u in H[i][2:]])): r[k].append(np.mean(v) >= .5)
    out = {k: float(np.mean(v)) for k, v in r.items()} | {"n": len(esc), "calm_sentence_still_conversation": float(np.mean([np.mean([(n or s) == "conversation" for s, n, u in H[i]]) >= .5 for i in calm.index])),
           "calm_sentence_context_only": float(np.mean([np.mean([s == "conversation" for s, n, u in H[i]]) >= .5 for i in calm.index])), "n_calm": len(calm)}
    (RESULTS / "headline.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
