"""Does the classification follow the audio when the scene changes?

Two held-out test scenes with different ground truth are played one after the other (about 10 s each)
through the shipped context network with the app's memory, smoothing and threshold.
"""
import json
import keras
import numpy as np
from .config import CACHE, HOP, MODELS, RESULTS, SEQ, SR
from .exp_context import load
from .scenes import SITUATIONS

N = 400


def decide(u, meta):                                          # pipeline.decide, for arrays
    return np.where(u[..., 3] >= meta["critical_threshold"], 3, np.where(u[..., 2] + u[..., 3] >= meta["warning_threshold"], 2, 1 - u[..., 0] >= meta["notice_threshold"]))


def smooth(p):
    out = p.copy()
    for k in range(1, p.shape[1]):
        out[:, k] = .5 * out[:, k - 1] + .5 * p[:, k]
    return out


def main():
    te, r = load("test"), np.random.default_rng(0)
    th = json.loads((MODELS / "bundle.json").read_text(encoding="utf8"))
    m = keras.models.load_model(CACHE / f"ctx_gru_full_{json.loads((RESULTS / 'selection.json').read_text())['seed']}.keras")
    n = len(te["sit"]); pairs = []
    while len(pairs) < N:
        a, b = r.integers(0, n, 2)
        if te["sit"][a] != te["sit"][b]:
            pairs.append((a, b))
    A, B = np.array(pairs).T
    S, U = [], []
    for c in range(0, N, 40):
        x = {k: np.concatenate([np.zeros_like(te[k][A[c:c + 40]]), te[k][A[c:c + 40]], te[k][B[c:c + 40]]], 1).astype("f") for k in ("emb", "pros")}
        w = {k: np.stack([v[:, t + 1:t + 1 + SEQ] for t in range(2 * SEQ)], 1) for k, v in x.items()}   # memory after each reading
        s, u = m.predict([w[k].reshape(-1, SEQ, w[k].shape[-1]) for k in ("emb", "pros")], verbose=0, batch_size=128)
        S.append(s.reshape(-1, 2 * SEQ, s.shape[-1])); U.append(u.reshape(-1, 2 * SEQ, u.shape[-1]))
    S, U = smooth(np.concatenate(S)).argmax(-1), decide(smooth(np.concatenate(U)), th)
    sa, sb, ua, ub = te["sit"][A], te["sit"][B], te["urg"][A], te["urg"][B]
    before, after = S[:, SEQ - 1] == sa, S[:, -1] == sb
    crit = lambda q: q == 3
    up, down = crit(ub) & ~crit(ua), crit(ua) & ~crit(ub)
    first = lambda M: np.where(M.any(1), M.argmax(1), -1)
    t_up = first((U[up][:, SEQ:] == 3) & (U[up][:, SEQ - 1:-1] == 3))                 # two in a row, as in the app
    # time until the emergency has cleared for good
    t_down = np.array([(np.flatnonzero(x == 3).max() + 1) if (x == 3).any() else 0 for x in U[down][:, SEQ:]])
    calm = ua <= 1; two = (U[:, 1:SEQ] == 3) & (U[:, :SEQ - 1] == 3)
    sec = HOP / SR
    res = dict(n=N, situation_right_before_change=float(before.mean()), situation_right_after_change=float(after.mean()), both_right=float((before & after).mean()),
               urgency_right_after_change=float((U[:, -1] == ub).mean()),
               became_emergency=dict(n=int(up.sum()), detected=float((t_up >= 0).mean()), median_seconds=float(np.median(t_up[t_up >= 0] + 1) * sec)),
               emergency_ended=dict(n=int(down.sum()), cleared_by_end=float((U[down][:, -1] != 3).mean()), median_seconds=float(np.median(t_down[U[down][:, -1] != 3]) * sec)),
               calm_first_scene=dict(n=int(calm.sum()), false_alert_first_5s=float(two[calm][:, :10].any(1).mean()), false_alert_5_to_10s=float(two[calm][:, 10:].any(1).mean())),
               per_target={k: dict(n=int((sb == i).sum()), right=float(after[sb == i].mean())) for i, k in enumerate(SITUATIONS)})
    (RESULTS / "transition.json").write_text(json.dumps(res, indent=1)); print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
