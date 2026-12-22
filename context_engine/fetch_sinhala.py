"""Fetch a targeted subset of OpenSLR-52 (Sinhala ASR, CC BY-SA 4.0) by HTTP range requests.

Picks (a) read sentences that contain emergency words in calm delivery -- the hard negatives
the panel asked about -- and (b) ordinary sentences, spread over many speakers.
Usage: python -m context_engine.fetch_sinhala <hex-shard> [n_hard] [n_plain]
"""
import random
import sys
import pandas as pd
from remotezip import RemoteZip
from .config import EXTERNAL

STEMS = ["උදව්", "උදවු", "බේර", "ගින්න", "ගිනි", "අනතුර", "කරදර", "බලාගෙන", "පරිස්සම",
         "එහාට", "අමාරු", "අම්මෝ", "ඉක්මන", "ඩොක්ටර්", "වෛද්‍ය"]
URL = "https://www.openslr.org/resources/52/asr_sinhala_{}.zip"


def table():
    t = pd.read_csv(EXTERNAL / "utt_spk_text.tsv", sep="\t", header=None, names=["utt", "spk", "text"], quoting=3)
    t["hard"] = t.text.str.contains("|".join(STEMS), regex=True, na=False)
    return t


def main(shard, n_hard=130, n_plain=130):
    out = EXTERNAL / "slr52"
    out.mkdir(exist_ok=True)
    t = table()
    t = t[t.utt.str.startswith(shard)].sample(frac=1, random_state=7)
    cap = lambda d, n: d.groupby("spk").head(4).head(n)
    pick = pd.concat([cap(t[t.hard], n_hard), cap(t[~t.hard], n_plain)])
    with RemoteZip(URL.format(shard)) as z:
        names = {n.rsplit("/", 1)[-1][:-5]: n for n in z.namelist() if n.endswith(".flac")}
        for u in pick.utt:
            f = out / f"{u}.flac"
            if u in names and not f.exists():
                f.write_bytes(z.read(names[u]))
    print(shard, "done", len(pick), flush=True)


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0], *map(int, a[1:]))
