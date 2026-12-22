# Sound Aware: context-aware acoustic situation understanding for deaf users

IT23218758, Suraweera T.R.S. Branch `Sound-Detection-Module`.

An offline-first Android app that listens to the surroundings, works out **what is happening** (not only which
sound was heard), and alerts a deaf user with priority-based vibration, light, screen and watch notifications.

## Research question

*Can a phone tell an emergency from an ordinary situation using how things sound together over time, instead of a
list of words and a fixed priority per sound?*

The same word or siren can mean different things. "උදව්" in a calm chat is conversation; the same word in a strained
voice is a call for help. A siren that stays faint is information; one that approaches is an emergency.

## How it works

```
microphone 16 kHz
   │  every 0.48 s
   ▼
Perception (one TFLite graph)
   ├─ YAMNet embedding, 1024 values: what it sounds like
   ├─ 521 AudioSet scores: open-vocabulary names, used for explanation
   └─ 15 prosody features: pitch, pitch movement, level, syllable rate, voicing, tilt, attack ...
   ▼
Context memory: last 20 steps (about 10 s)
   ▼
Context network ──► situation (8)  +  urgency: none / notice / warning / emergency
   ▼
Alert gate (two readings in a row, repeat limits, escalation) ──► vibration, light, screen, watch
```

Word recognition (8 Sinhala words) and the voice-stress score run beside this path. They **explain** the decision on
screen; they never trigger an alert. There is no word list in the alert path. One deliberate exception exists for safety:
a clearly heard horn, siren, alarm or scream always gives at least a *notice*. It can never create an emergency by itself.

## How the panel comments were addressed

| Comment | Response | Evidence |
|---|---|---|
| Identify situations from context, not fixed values, predefined words or scenarios | Urgency is learned from 10 s of sound and prosody. Tested with *counterfactual pairs*: two scenes that differ in one contextual factor and need different answers | Results C |
| Recognise situations dynamically | A reading every 0.48 s; 521 sound names beyond the trained classes; trend, co-occurrence and delivery are used | `context_engine/scenes.py`, `lib/engine/` |
| More research depth | Leakage study, shortcut-learning study, vocal-effort modelling from real speakers, ablations, significance tests | Results A to D |
| Validation and performance evaluation | Splits by recording and speaker, a second dataset, three seeds, real recordings through the shipped files | Results A to D |
| Compare models, justify the final one | 8 recognition models, 7 voice models, 7 context models; the shipped one is chosen on validation data only | `results/selection.json` |

**Full tables and figures: [context_engine/results/RESULTS.md](context_engine/results/RESULTS.md)**

<!--FINDINGS-->

## Data

| Source | Use | Licence |
|---|---|---|
| Project dataset (4,034 unique files; the folder also contained a complete second copy) | words, sirens, horns, babies, dogs, traffic | own |
| [OpenSLR-52 Sinhala ASR](https://www.openslr.org/52/), 1,040 utterances; half contain emergency words in calm sentences | calm speech, hard negatives | CC BY-SA 4.0 |
| [RAVDESS](https://zenodo.org/records/1188976), 624 clips, 24 actors | real calm and stressed voices | CC BY-NC-SA 4.0 |
| [ESC-50](https://github.com/karolpiczak/ESC-50), 336 clips | other sounds; sirens, horns, babies, dogs kept for testing only | CC BY-NC 3.0 |

RAVDESS and ESC-50 are for non-commercial use. Audio is not stored in this repository.

## Limits

- **Scenes are simulated** by mixing real recordings. Situation labels come from the scenario design, not from human listeners.
- **Stressed Sinhala is simulated.** The dataset's "shouting" clips are close to amplified normal speech: with level removed,
  pitch does not separate them (AUC about 0.5). Pitch and spectral changes were measured on real actors and applied to Sinhala clips.
- Dog barks come from 4 original recordings and fire crackle from 14 clips.
- Not yet tested with deaf users, nor over long real-world listening.
- It can miss an emergency. It must not be a person's only safety measure.

**Next study:** 10 to 15 consenting Sinhala speakers, calm and genuinely raised voices; three listeners rating urgency
(report Krippendorff's alpha); 24 h of everyday recordings to measure false alarms per hour; a usability study with deaf participants.

## Watch: Yesido IO39

No public programming interface for this watch was found. The app therefore uses what works with it: the watch's own app
mirrors phone notifications. Priority reaches the wrist as the **number of buzzes** (1 / 2 / 4), because the watch decides
the strength itself. If a watch offers the standard Bluetooth *Immediate Alert* service, the app also buzzes it directly.
The Watch screen shows the true connection state; earlier versions showed "connected" even when connecting had failed.

## Run

```bash
# App
cd deaf_sound_alert_app && flutter pub get && flutter test && flutter run --release

# Online second opinion (optional; used only if switched on in Settings and the phone is unsure)
pip install -r server/requirements.txt
uvicorn server.main:app --host 0.0.0.0 --port 8000

# Reproduce the study (dataset/ and external/ beside this folder)
pip install -r context_engine/requirements.txt
python -m context_engine.fetch_public esc && python -m context_engine.fetch_public ravdess
for s in 0 3 7 a; do python -m context_engine.fetch_sinhala $s; done     # needs utt_spk_text.tsv from OpenSLR-52
python -m context_engine.corpus local slr52 ravdess esc50
python -m context_engine.export perception
python -m context_engine.features local slr52 ravdess esc50
python -m context_engine.provenance && python -m context_engine.exp_events prep
python -m context_engine.effort && python -m context_engine.features effort
python -m context_engine.scenes train0 train1 train2 train3 val test pairs valpairs
PY=python LOGS=logs bash context_engine/run_all.sh
python -m context_engine.select select && python -m context_engine.report
```

`external/` also needs `yamnet.h5` from Google's
[YAMNet](https://github.com/tensorflow/models/tree/master/research/audioset/yamnet) release.

## Privacy

Audio is analysed in memory and never saved. Nothing leaves the phone unless *Second opinion online* is on; then only the
last 10 s are sent, to the server address you typed. Use HTTPS outside your own network.

## Folders

`deaf_sound_alert_app/` app · `context_engine/` models, experiments, results · `server/` online ensemble ·
`flutter_mobile_app/`, `model-training/`, `ml_pipeline/`, `live-python-detector/`, `esp32-firmware/` earlier versions, kept for reference
