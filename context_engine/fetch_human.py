"""Real human voices for the hardest question: excited, coughing or laughing at home, or in danger?

  sinemo  acted Sinhala emotional speech, 500 clips         jithara/sinhala-emotional-tts-dataset (CC BY 4.0)
  vocal   coughs, sneezes, throat clearing, sighs, sniffs, laughter; one speaker per id   VocalSound (CC BY-SA 4.0)
  crema   English happy / neutral / angry / fearful speech, 91 actors                     CREMA-D (ODbL)

usage: python -m context_engine.fetch_human sinemo|vocal|crema
"""
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
import requests
from .config import EXTERNAL

HF = "https://huggingface.co/"
SPEAKERS = 160


def listing(repo):
    j = requests.get(f"{HF}api/datasets/{repo}", timeout=60).json()
    return [x["rfilename"] for x in j["siblings"] if x["rfilename"].endswith(".wav")], f"{HF}datasets/{repo}/resolve/main/"


def jobs(what):
    if what == "sinemo":
        L, base = listing("jithara/sinhala-emotional-tts-dataset")
        return [(base + quote(f), f.replace("/", "__").replace(".wav.wav", ".wav")) for f in L]
    if what == "vocal":
        L, base = listing("maoxx241/audio_vocalsound_16k_subset")
        by = {}
        for f in L:
            by.setdefault(f.split("/")[-1].split("_")[0], []).append(f)
        spk = random.Random(0).sample(sorted(by), SPEAKERS)
        return [(base + quote(f), f.split("/")[-1]) for s in spk for f in by[s]]
    base = "https://media.githubusercontent.com/media/CheyneyComputerScience/CREMA-D/master/AudioWAV/"
    names = [f"IEO_{e}_{v}" for e in ("HAP", "FEA", "ANG") for v in ("HI", "MD")] + ["IEO_NEU_XX", "TIE_HAP_XX", "IOM_HAP_XX", "TIE_FEA_XX", "TIE_NEU_XX"]
    return [(f"{base}{a}_{n}.wav", f"{a}_{n}.wav") for a in range(1001, 1092) for n in names]


def main(what):
    out = EXTERNAL / what
    out.mkdir(parents=True, exist_ok=True)
    s = requests.Session()

    def get(j):
        u, n = j
        p = out / n
        for _ in range(4):
            if p.exists():
                return 1
            try:
                r = s.get(u, timeout=60)
                if r.status_code == 404:
                    return 0
                r.raise_for_status()
                p.write_bytes(r.content)
            except requests.RequestException:
                pass
        return 0
    J = jobs(what)
    with ThreadPoolExecutor(12) as ex:
        print(what, sum(ex.map(get, J)), "of", len(J))


if __name__ == "__main__":
    main(sys.argv[1])
