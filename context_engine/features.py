"""Run the perception graph over a corpus and cache per-step features (0.48 s hop)."""
import sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
from .config import CACHE, HOP, WIN

_I = None


def windows(y):
    y = np.asarray(y, np.float32) / (32767 if np.abs(y).max() > 1.5 else 1)
    n = max(1, int(np.ceil((len(y) - WIN) / HOP)) + 1)
    y = np.pad(y, (0, max(0, (n - 1) * HOP + WIN - len(y))))
    return np.stack([y[i * HOP:i * HOP + WIN] for i in range(n)])


def run(y):
    """-> embeddings [T,1024], scores [T,521], prosody [T,15]"""
    global _I
    if _I is None:
        import tensorflow as tf
        it = tf.lite.Interpreter(str(CACHE / "perception.tflite"), num_threads=1)
        it.allocate_tensors()
        outs = {int(d["shape"][-1]): d["index"] for d in it.get_output_details()}
        _I = it, it.get_input_details()[0]["index"], outs
    it, i, o = _I
    r = [[], [], []]
    for w in windows(y):
        it.set_tensor(i, w[None])
        it.invoke()
        for k, n in enumerate((1024, 521, 15)):
            r[k].append(it.get_tensor(o[n])[0])
    return [np.stack(x).astype(np.float16) for x in r]


def _job(a):
    src, s, n = a
    return run(np.array(np.load(CACHE / f"{src}_audio.npy", mmap_mode="r")[s:s + n]))


def build(src):
    d = pd.read_csv(CACHE / f"{src}_index.csv")
    with ProcessPoolExecutor(6) as ex:
        R = list(ex.map(_job, [(src, s, n) for s, n in zip(d.start, d.n)], chunksize=16))
    T = np.array([len(r[0]) for r in R])
    np.savez(CACHE / f"{src}_feat.npz", emb=np.concatenate([r[0] for r in R]), score=np.concatenate([r[1] for r in R]),
             pros=np.concatenate([r[2] for r in R]), off=np.r_[0, np.cumsum(T)])
    print(src, "steps", T.sum())


if __name__ == "__main__":
    for s in sys.argv[1:]:
        build(s)
