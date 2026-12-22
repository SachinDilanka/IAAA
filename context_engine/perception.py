"""Perception graph: 0.975 s waveform -> (YAMNet embedding, AudioSet scores, prosody).

YAMNet (MobileNetV1, AudioSet) supplies open-vocabulary acoustic knowledge for 521 sound
types; the prosody branch measures *how* something sounds (pitch, pitch movement,
loudness, syllabic rate, voicing, brightness), which YAMNet is largely blind to.
"""
import h5py
import numpy as np
import tensorflow as tf
from keras import layers, Model
from tensorflow.python.framework.convert_to_constants import convert_variables_to_constants_v2

from .config import EXTERNAL, SR, WIN

FRAME, STEP, NF = 400, 160, 96
_DEFS = [(32, 2), (64, 1), (128, 2), (128, 1), (256, 2), (256, 1), (512, 2), (512, 1),
         (512, 1), (512, 1), (512, 1), (512, 1), (1024, 2), (1024, 1)]

PROSODY = ["level_db", "level_std", "peak_db", "peak_over_floor", "voiced_frac", "log_f0",
           "f0_std", "f0_range", "hnr", "syllabic_rate", "syllabic_strength", "tilt",
           "flux", "centroid", "attack"]


def frames(wave, nf=NF):
    idx = np.arange(FRAME)[None] + STEP * np.arange(nf)[:, None]
    return tf.gather(wave, idx.reshape(-1), axis=1)


def spectrum(wave, nfft, nf=NF):
    f = tf.reshape(frames(wave, nf), (-1, nf, FRAME))
    f = f * tf.constant(np.hanning(FRAME + 1)[:-1], tf.float32)
    f = tf.pad(f, [[0, 0], [0, 0], [0, nfft - FRAME]])
    return tf.abs(tf.signal.rfft(f, [nfft]))


def mel_matrix(n_mel=64, lo=125.0, hi=7500.0, nfft=512):
    with tf.init_scope():
        return tf.signal.linear_to_mel_weight_matrix(n_mel, nfft // 2 + 1, SR, lo, hi).numpy()


class LogMel(layers.Layer):
    def __init__(self, nf=NF, **k):
        super().__init__(**k)
        self.nf = nf

    def call(self, w):
        return tf.math.log(tf.tensordot(spectrum(w, 512, self.nf), tf.constant(mel_matrix()), 1) + 0.001)


class Prosody(layers.Layer):
    """Differentiable-op prosody so it converts to plain TFLite builtins."""

    def call(self, w):
        eps = 6e-4        # about -80 dBFS; must stay representable in float16 or silence gives log(0)
        mag = spectrum(w, 1024)                                   # B,96,513
        power = tf.square(mag)
        e = tf.maximum(tf.reduce_sum(power, -1), eps)                        # frame energy
        db = 10.0 * (tf.math.log(e) - np.log(60000.0)) / np.log(10.0)
        s = tf.sort(db, axis=1)
        floor = tf.reduce_mean(s[:, 4:20], 1)
        peak = tf.reduce_mean(s[:, -8:], 1)
        level = tf.reduce_mean(db, 1)
        lstd = tf.math.reduce_std(db, 1)
        # --- F0 through the autocorrelation (cosine transform of the power spectrum)
        lags = np.arange(32, 229)
        k = np.arange(513)
        wgt = np.where((k == 0) | (k == 512), 1.0, 2.0) * (k * SR / 1024 < 1500)
        cos = (np.cos(2 * np.pi * np.outer(k, lags) / 1024) * wgt[:, None]).astype("float32")
        hw = np.hanning(FRAME + 1)[:-1]
        wac = np.array([np.sum(hw[:FRAME - l] * hw[l:]) for l in lags]) / np.sum(hw ** 2)
        r0 = tf.tensordot(power, tf.constant(wgt.astype("float32")), 1) + 1e-4
        r = tf.tensordot(power, tf.constant(cos), 1) / r0[..., None]
        r = r / tf.constant(np.maximum(wac, .2).astype("float32"))
        r = r * tf.constant((1.0 - 0.0008 * (lags - 32)).astype("float32"))  # octave-error bias
        peak_r = tf.reduce_max(r, -1)
        lf0 = tf.gather(tf.constant(np.log2(SR / lags / 100.0).astype("float32")),
                        tf.argmax(r, -1, output_type=tf.int32))
        loud = tf.sigmoid((db - floor[:, None] - 6.0) * 1.0)
        v = tf.sigmoid((peak_r - 0.5) * 20.0) * loud              # soft voicing mask
        n = tf.reduce_sum(v, 1) + 1e-3
        f0 = tf.reduce_sum(lf0 * v, 1) / n
        dev = tf.abs(lf0 - f0[:, None]) * v
        f0std = tf.sqrt(tf.reduce_sum(tf.square(lf0 - f0[:, None]) * v, 1) / n + 1e-8)
        # --- temporal modulation of the energy envelope: 3-8 Hz is syllabic rhythm
        env = db - level[:, None]
        t = np.arange(NF) * STEP / SR
        fm = np.arange(1.0, 13.0)
        h = np.hanning(NF)
        c = (np.cos(2 * np.pi * np.outer(t, fm)) * h[:, None]).astype("float32")
        q = (np.sin(2 * np.pi * np.outer(t, fm)) * h[:, None]).astype("float32")
        m = tf.square(tf.matmul(env, tf.constant(c))) + tf.square(tf.matmul(env, tf.constant(q))) + 1e-3
        mt = tf.reduce_sum(m, 1)
        rate = tf.reduce_sum(m[:, 1:9] * tf.constant(fm[1:9], tf.float32), 1) / tf.reduce_sum(m[:, 1:9], 1)
        syl = tf.reduce_sum(m[:, 2:8], 1) / mt
        fr = np.arange(513) * SR / 1024
        hi = tf.reduce_sum(power * tf.constant((fr > 1000).astype("float32")), -1) + eps
        lo = tf.reduce_sum(power * tf.constant((fr <= 1000).astype("float32")), -1) + eps
        el = loud / (tf.reduce_sum(loud, 1, keepdims=True) + 1e-3)
        tilt = tf.reduce_sum(el * tf.math.log(hi / lo + 1e-4), 1)
        cen = tf.reduce_sum(el * tf.reduce_sum(mag * tf.constant((fr / 1000).astype("float32")), -1)
                            / (tf.reduce_sum(mag, -1) + 1e-3), 1)
        d = db[:, 1:] - db[:, :-1]
        flux = tf.reduce_mean(tf.abs(d), 1)
        attack = tf.reduce_max(d, 1)
        g = tf.minimum(1.0, tf.reduce_mean(v, 1) * 8.0)   # pitch is meaningless when unvoiced
        f0, f0std = f0 * g, f0std * g
        return tf.stack([level / 20 + 2, lstd / 10, peak / 20 + 2, (peak - floor) / 20,
                         tf.reduce_mean(v, 1), f0, f0std, tf.reduce_max(dev, 1),
                         tf.reduce_sum(peak_r * loud, 1) / (tf.reduce_sum(loud, 1) + 1e-3),
                         rate / 5, syl, tilt / 3, cen, flux / 3, attack / 20], 1)


def _load(model):
    """Load Google's yamnet.h5 by layer order (tf.keras 1 weight layout)."""
    with h5py.File(EXTERNAL / "yamnet.h5") as f:
        g = f["model_weights"] if "model_weights" in f else f
        names = [n.decode() if isinstance(n, bytes) else n for n in g.attrs["layer_names"]]
        w = []
        for n in names:
            ws = [x.decode() if isinstance(x, bytes) else x for x in g[n].attrs["weight_names"]]
            if ws:
                w.append([np.array(g[n][x]) for x in ws])
    mine = [l for l in model.layers if l.weights]
    assert len(mine) == len(w), (len(mine), len(w))
    for l, x in zip(mine, w):
        l.set_weights(x)


def build(batch=None):
    wave = layers.Input((WIN,), batch_size=batch, name="wave")
    x = layers.Reshape((96, 64, 1))(LogMel()(wave))
    conv = lambda f, s: layers.Conv2D(f, 3 if f == 32 else 1, strides=s, padding="same", use_bias=False)
    bn = lambda: layers.BatchNormalization(scale=False, epsilon=1e-4)
    for i, (f, s) in enumerate(_DEFS):
        if i:
            x = layers.ReLU()(bn()(layers.DepthwiseConv2D(3, strides=s, padding="same", use_bias=False)(x)))
            s = 1
        x = layers.ReLU()(bn()(conv(f, s)(x)))
    emb = layers.GlobalAveragePooling2D()(x)
    scores = layers.Dense(521, activation="sigmoid")(emb)
    m = Model(wave, [emb, scores, Prosody()(wave)])
    _load(m)
    m.trainable = False
    return m


def to_tflite(model, path, shape, quant=True):
    spec = lambda s: [spec(x) for x in s] if isinstance(s, list) else tf.TensorSpec(s, tf.float32)
    fn = tf.function(lambda w: model(w, training=False), input_signature=spec(shape))
    # Freeze explicitly: Keras 3 variables are otherwise dropped (NaN outputs).
    frozen = convert_variables_to_constants_v2(fn.get_concrete_function())
    c = tf.lite.TFLiteConverter.from_concrete_functions([frozen])
    if quant:
        c.optimizations = [tf.lite.Optimize.DEFAULT]
        c.target_spec.supported_types = [tf.float16]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(c.convert())
