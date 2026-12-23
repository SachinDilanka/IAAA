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

**Situations outside the eight** go to an open-set layer (`context_engine/openset.py`, `lib/engine/open_set.dart`):

- *Naming:* 521 AudioSet sounds, grouped into 31 plain names in English and Sinhala ("Someone at the door"). Anything else keeps its AudioSet name.
- *Newness:* each sound has a running background of about 30 s. A sound that is clearly heard and was not there before gives a
  notice; a constant fan or television fades out. No list says which sounds matter.
- *Teaching:* the user names a sound just heard and chooses its priority. It is recognised later by embedding similarity, without retraining.

**Live screen.** Speech is captioned while alerts keep running: on Android 13+ the same microphone stream feeds both.
Ordinary conversation is green, emergencies are red, and each also has an icon and a text label.

![Calm Sinhala speech, a door knock, a siren](context_engine/results/fig_app.png)

*Android 16 emulator, real recordings replayed through the app (`tool/replay.dart`): calm Sinhala, a door knock, a siren.*

## How the panel comments were addressed

| Comment | Response | Evidence |
|---|---|---|
| Identify situations from context, not fixed values, predefined words or scenarios | Urgency is learned from 10 s of sound and prosody. Tested with *counterfactual pairs*: two scenes that differ in one contextual factor and need different answers | Results C |
| Recognise situations dynamically | A reading every 0.48 s; 521 sound names beyond the trained classes; trend, co-occurrence and delivery are used | `context_engine/scenes.py`, `lib/engine/` |
| More research depth | Leakage study, shortcut-learning study, vocal-effort modelling from real speakers, ablations, significance tests | Results A to D |
| Validation and performance evaluation | Splits by recording and speaker, a second dataset, three seeds, real recordings through the shipped files | Results A to D |
| Compare models, justify the final one | 8 recognition models, 7 voice models, 7 context models; the shipped one is chosen on validation data only | `results/selection.json` |

**Full tables and figures: [context_engine/results/RESULTS.md](context_engine/results/RESULTS.md)**

## Main findings

**1. Context beats fixed rules.** On 900 test scenes and 400 counterfactual pairs (mean of three seeds):

| | Fixed word/sound table (previous logic) | TCN context network (shipped) |
|---|---|---|
| Situation macro-F1 | 0.468 | **0.916** |
| Emergency recall | 0.623 | **0.942** |
| Calm scenes wrongly called an emergency | 32.8% | **5.2%** |
| Pairs with both twins judged correctly | 1.0% | **78.5%** |

**2. Why a TCN.** It had the best mean validation score (0.868) of the five neural context models. The margin over a GRU
(0.863) and simple averaging (0.862) is small. The clear gain is from using context at all, not from this one architecture.
It is weakest when meaning depends on which sounds occur together (55% of pairs) or on horn rhythm (69%).

**3. The earlier 95.2% accuracy came from data leakage.** Copies of the same recordings were on both sides of the split.
Repeating that recipe gives 0.990 accuracy; the same model reaches 0.552 on recordings it has not heard.

**4. Word and sound recognition: CNN on log-mel.** Grouped 5-fold accuracy is 0.878 (macro-F1 0.842), against 0.657 (0.509)
for the previous DNN. For the 8 Sinhala words alone it names 81% correctly, against 20% for the DNN, and mistakes 1.0% of
ordinary speech clips for a word. The CRNN is statistically level with it (McNemar p = 0.36); the CNN was kept as the
simpler network. The YAMNet fusion transfers better to another dataset's sounds (0.571 against 0.286 on 56 ESC-50 clips) but
names only 69% of the words. Words matter most here because general sounds already reach the context network through YAMNet.

**5. Balanced scenes prevent a shortcut.** The first simulator taught the network that a word heard alone means distress:
94% of calm words became emergencies. After balancing word, siren and noise use across situations this fell to 3.8%.

**6. Real, unmixed recordings through the shipped files.** Calm Sinhala sentences containing an emergency word raised an
emergency in 3% of clips (n = 90). Strong English fear or anger raised one in 94% (n = 16). Dataset clips labelled loud
or shouting raised none (n = 87), see Limits. The safety floor described above was added after seeing weak horn results on ESC-50,
so the ESC-50 "any alert" figures are not an independent test of it.

**7. The hand-made prosody features add little.** Without the 15 pitch, level and rhythm features the TCN scores about the same
(urgency F1 0.908 against 0.914; pairs 0.810 against 0.785; emergency recall 0.913 against 0.942). The YAMNet embedding already
carries most of how a voice sounds. They remain because the voice-stress explanation on screen uses them. The context model's
advantage over a GRU is not statistically significant on urgency (p = 0.84); over single windows (p < 0.001) and the fixed table (p < 0.001) it is.

**8. About 10 seconds of memory matters.** TCNs retrained with less history (two seeds):

| Memory | Situation F1 | Emergency recall | Pairs with both twins right |
|---|---|---|---|
| Latest reading only (about 1 s) | 0.523 | 0.399 | 9.2% |
| 5 readings (about 3 s) | 0.680 | 0.550 | 45.5% |
| 20 readings (about 10 s, shipped) | 0.916 | 0.942 | 78.5% |

Part of this gap is simply that a sound heard earlier is no longer in view, not only that its order is lost: a network that scores
each window alone but still sees all 10 s reaches 0.889 and 64.2%. Removing the YAMNet embedding instead lowers the result to 0.777 and 51.2%.

**9. Sounds outside the training classes.** Thresholds set on 168 ESC-50 clips, tested on 168 others and 520 calm Sinhala sentences:

| | Result |
|---|---|
| Correct name, all 24 categories | 73% |
| Correct name, 20 categories never used as a trained situation | 70% |
| New sound strong enough to give a notice | 71% |
| Calm sentences that gave a false notice | 0.6% |
| Taught sound found again after 1 / 3 / 5 examples | 51% / 77% / 86% |
| Other sounds mistaken for a taught one | at most 1.0% |
| Main text on screen right most of the time: context network alone / with this layer | 12% / 58% |
| Calm sentences shown as conversation, before / after | 89% / 97% (n = 150) |

Washing machines (0 of 7), crackling fire and wind (1 of 7 each) and footsteps (2 of 7) are named poorly. The rule that a specific name wins over a parent
class ("dog" over "animal") and the rules for the main text were refined after seeing these results, so the figures are slightly optimistic
(the first run named 49%). Some ESC-50 non-test categories were used as
background in the training scenes. Numbers: `context_engine/results/openset.json`, `headline.json`.

**10. The classification follows a changing scene.** Two held-out scenes with different labels were played back to back (400 pairs). The new
situation was right after 92% of changes, and right both before and after in 85%. Weakest target: animals (69%). `context_engine/results/transition.json`.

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
- Run on an emulator only so far. Microphone, vibration and the watch still need a test on a real phone.
- Not yet tested with deaf users, nor over long real-world listening.
- Sinhala captions depend on the phone's speech service and normally need internet. Offline, only the 8 trained words are shown.
- The open-set layer can name a wrong sound or give none. "Any situation" is not solved, only degraded gracefully.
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
python -m context_engine.select select && python -m context_engine.openset && python -m context_engine.exp_headline && python -m context_engine.exp_transition && python -m context_engine.report
```

`external/` also needs `yamnet.h5` from Google's
[YAMNet](https://github.com/tensorflow/models/tree/master/research/audioset/yamnet) release.

## Privacy

Audio is analysed in memory and never saved. Captions stay on screen only and are not stored. Two features can send sound off the phone:

- *Live captions* (on by default, Android 13+): audio is passed to the phone's speech service **only while someone is speaking** (and 4 s after). That
  service is usually Google's and may use the internet. Switch it off in Settings.
- *Second opinion online* (off by default): the last 10 s go to the server address you typed. Use HTTPS outside your own network.

A taught sound is stored on the phone as 1,024 numbers, not as audio.

## Folders

`deaf_sound_alert_app/` app · `context_engine/` models, experiments, results · `server/` online ensemble ·
`flutter_mobile_app/`, `model-training/`, `ml_pipeline/`, `live-python-detector/`, `esp32-firmware/` earlier versions, kept for reference
