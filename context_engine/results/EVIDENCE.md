# Evidence for the panel comments

IT23218758, Suraweera T.R.S. All figures come from the saved results in this folder (`python -m context_engine.report`).
Full tables: [RESULTS.md](RESULTS.md). Limits: [README.md](../../README.md#limits).

## Checklist

| What was tested | Result | Evidence |
|---|---|---|
| 1. The same sound in different contexts | Both contexts right in 53% of 640 harder pairs; fixed rules 4% | [Table C](RESULTS.md), figure 1.2 |
| 2. Several sounds at once | 900 mixed scenes, situation F1 0.91. Dog and a cry for help together: 52% of pairs | [Table C](RESULTS.md), [scenes.py](../scenes.py) |
| 3. The scene changes while listening | New situation right after 90% of 400 changes; right both before and after in 80% | [transition.json](transition.json), [exp_transition.py](../exp_transition.py) |
| 4. Sounds that were not trained situations | 70% named correctly (20 categories); main text right for 57% of all 24 categories tested | [openset.json](openset.json), [headline.json](headline.json) |
| 5. Compared with ground truth labels | Accuracy, F1, recall, false alarm rate, AUC, confusion matrices, McNemar test | [RESULTS.md](RESULTS.md) |
| **6. Ordinary life is not an emergency** | Coughs, sneezes, laughter: 0% false emergencies (before 35%, 23%, 16%). Happy Sinhala: 0% (before 90%) | [Table E](RESULTS.md), figure 1.0, [exp_home.py](../exp_home.py) |

For test 3, two held-out scenes with different labels were played one after the other, about 10 s each. An emergency was detected after
86% of changes into one (n = 91, median 5.8 s after the new scene began), and cleared after 98% of changes out of one (n = 104, median 3.8 s).

## Comment 1: contextual understanding, dynamic classification, research depth

### 1.0 A cough or a high voice at home is not an emergency
People never heard in training or tuning (for the Sinhala actor: sentences never heard). An emergency now needs distress that continues; one strained cry gives a light notice or a warning.
Strong English fear is mostly graded as a warning (86%), not an emergency (25%).

![](fig_home.png)

![](fig_app_home.png)

*One continuous recording replayed through the app on an Android emulator: calm Sinhala, a cough (no alert, here misnamed "An animal"), a happy voice, a high-pitched voice, a frightened voice, an approaching siren.*

### 1.1 Context beats fixed words and values
The old logic used a fixed priority for each word or sound. Code: [context models](../exp_context.py), [scenes](../scenes.py).

![](fig_context.png)

### 1.2 Same sounds, different context
Each pair of scenes differs in one contextual factor and needs a different answer. Both must be right to count.

![](fig_pairs.png)

### 1.3 False emergencies
![](fig_false_alarms.png)

### 1.4 The system needs the surrounding context
Part of the gap is that a short memory no longer contains earlier sounds. Data: [1 s](context_gru_ctx1.json), [3 s](context_gru_ctx5.json), [10 s](context_gru_full.json).

![](fig_memory.png)

### 1.5 Which situations and urgency levels are confused
![](fig_confusion_situation.png)

![](fig_confusion_urgency.png)

### 1.6 Sounds outside the trained situations
Main text right for 57% of held-out everyday sounds, against 14% without this layer. Code: [openset.py](../openset.py). Data: [openset.json](openset.json), [headline.json](headline.json).

![](fig_app.png)

*Real recordings replayed through the app on an Android emulator: calm Sinhala, a door knock, a siren.*

## Comment 2: validation, model comparison, justification

### 2.1 Eight word and sound models
Tested on recordings never used in training. The CNN was chosen; the CRNN is statistically level with it (p = 0.36). Code: [exp_events.py](../exp_events.py).

![](fig_events.png)

### 2.2 Seven voice-urgency models
The best model scores 0.878, the MLP 0.869. The MLP was shipped because it converts to TensorFlow Lite. Code: [exp_voice.py](../exp_voice.py).

![](fig_voice.png)

### 2.3 Why the earlier 95% accuracy was wrong
Copies of the same recordings were in both training and test data. Code: [exp_leak.py](../exp_leak.py). Data: [leakage.json](leakage.json).

![](fig_leakage.png)

### 2.4 Why the GRU
Seven context models were compared (figure 1.1). The GRU had the best mean score on validation data: [selection.json](selection.json). It also has the fewest false emergencies on test
scenes (1.8%). Its lead over the TCN used in version 2.1 is not statistically significant (p = 0.20). Its lead over averaging, single windows and the fixed table is (p < 0.001).

## Still open
- Real emotional Sinhala comes from one actor; more speakers are needed.
- Context scenes were mixed from real recordings; they are not recordings of real emergencies.
- The app has run on an emulator, not yet on a real phone with the watch, nor with deaf users.
