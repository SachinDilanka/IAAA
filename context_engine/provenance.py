"""Link clips that come from the same recording so splits can be made on whole groups.

Words : DTW distance between normalised MFCC sequences (robust to added noise and gain).
Sounds: cosine similarity of perception embeddings, plus neighbouring file numbers
        (long recordings were sliced into consecutive files).
Links are closed transitively. The aim is to over-merge rather than leak.
"""
import re
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
from scipy.sparse.csgraph import connected_components
from .config import CACHE, KEYWORDS, SR


def _mfcc(y):
    import librosa
    y, _ = librosa.effects.trim(y / 32767.0, top_db=18)
    M = librosa.feature.mfcc(y=y, sr=SR, n_mfcc=20, hop_length=480)[1:]
    return (M - M.mean(1, keepdims=True)) / (M.std(1, keepdims=True) + 1e-6)


def dtw_matrix(k):
    import librosa
    d = pd.read_csv(CACHE / "local_index.csv")
    a = np.load(CACHE / "local_audio.npy", mmap_mode="r")
    d = d[d.label == k]
    F = [_mfcc(np.array(a[s:s + n], np.float32)) for s, n in zip(d.start, d.n)]
    D = np.zeros((len(F),) * 2, np.float32)
    for i in range(len(F)):
        for j in range(i):
            C = librosa.sequence.dtw(F[i], F[j], metric="cosine", backtrack=False)
            D[i, j] = D[j, i] = C[-1, -1] / (F[i].shape[1] + F[j].shape[1]) * 2
    return k, d.index.to_numpy(), D


def main():
    with ProcessPoolExecutor(6) as ex:
        R = list(ex.map(dtw_matrix, KEYWORDS))
    np.save(CACHE / "dtw.npy", np.array([(k, i, D) for k, i, D in R], dtype=object), allow_pickle=True)


if __name__ == "__main__":
    main()
