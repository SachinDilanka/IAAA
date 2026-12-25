"""Reference implementation of the phone pipeline using only the shipped TFLite files.
The Dart engine mirrors `Stream` step for step; the server reuses the perception part."""
import json
import numpy as np
import tensorflow as tf
from .config import HOP, KWS_WIN, MODELS, SEQ, WIN


class Net:
    def __init__(self, path):
        self.i = tf.lite.Interpreter(str(path), num_threads=2)
        self.i.allocate_tensors()

    def __call__(self, *xs):
        by = {int(np.prod(d["shape"])): d for d in self.i.get_input_details()}
        for x in xs:
            d = by[x.size]
            self.i.set_tensor(d["index"], np.ascontiguousarray(x, np.float32).reshape(d["shape"]))
        self.i.invoke()
        return {int(np.prod(d["shape"])): self.i.get_tensor(d["index"]).ravel() for d in self.i.get_output_details()}


def perceive(net, y):
    n = max(1, (len(y) - WIN) // HOP + 1)
    y = np.pad(y, (0, max(0, WIN - len(y))))
    o = [net(y[k * HOP:k * HOP + WIN]) for k in range(n)]
    return np.stack([x[1024] for x in o]), np.stack([x[15] for x in o]), np.stack([x[521] for x in o])


def memory(x):
    """Last SEQ steps, zero-padded in front while the memory is filling."""
    x = x[-SEQ:]
    return np.pad(x, ((SEQ - len(x), 0), (0, 0)))


def decide(u, meta):
    """The highest level the network is sure enough of ("at least this urgent"). Unsure about danger means a
    light notice, not silence and not an emergency. All limits are tuned on development recordings."""
    if u[3] >= meta["critical_threshold"]:
        return 3
    if u[2] + u[3] >= meta["warning_threshold"]:
        return 2
    return int(1 - u[0] >= meta["notice_threshold"])


class Stream:
    def __init__(self):
        self.meta = json.loads((MODELS / "bundle.json").read_text())
        self.p, self.c = Net(MODELS / "perception.tflite"), Net(MODELS / "context.tflite")
        self._event = None

    def run(self, y):
        """All readings for a clip, with the app's smoothing and decision rule."""
        emb, pros, sc = perceive(self.p, y)
        safe = [self.meta["audioset"].index(x) for x in self.meta["safety"]]
        out, su, ss = [], None, None
        for k in range(len(emb)):
            o = self.c(memory(emb[:k + 1]), memory(pros[:k + 1]))
            u, s = o[4], o[8]
            su = u if su is None else .5 * su + .5 * u
            ss = s if ss is None else .5 * ss + .5 * s
            urg = decide(su, self.meta)
            if sc[max(0, k - 1):k + 1, safe].max() >= self.meta["safety_score"]:
                urg = max(urg, 1)                                 # safety floor: notice only
            out.append((int(ss.argmax()), urg, ss, su))
        return out

    def event(self, y):
        """Word/sound caption for the last 2 s."""
        self._event = self._event or Net(MODELS / "event.tflite")
        y = np.pad(y, (max(0, KWS_WIN - len(y)), 0))[-KWS_WIN:]
        emb = perceive(self.p, y)[0]
        emb = np.pad(emb, ((4 - len(emb), 0), (0, 0)), "edge")[-4:]
        p = next(iter(self._event(y, emb).values()))
        return self.meta["events"][int(p.argmax())], float(p.max())
