# Evidence for the panel comments

IT23218758, Suraweera T.R.S. All figures come from the saved results in this folder (`python -m context_engine.report`).
Full tables: [RESULTS.md](RESULTS.md). Limits: [README.md](../../README.md#limits).

## Checklist

| What was tested | Result | Evidence |
|---|---|---|
| 1. The same sound in different contexts | Both contexts right in 79% of 400 pairs; fixed rules 1% | [Table C](RESULTS.md), figure 1.2 |
| 2. Several sounds at once | 900 mixed scenes, situation F1 0.92. Weakest: dog and a cry for help together, 55% of pairs | [Table C](RESULTS.md), [scenes.py](../scenes.py) |
| 3. The scene changes while listening | New situation right after 92% of 400 changes; right both before and after in 85% | [transition.json](transition.json), [exp_transition.py](../exp_transition.py) |
| 4. Sounds that were not trained situations | 70% named correctly (20 categories); main text right for 58% of all 24 categories tested | [openset.json](openset.json), [headline.json](headline.json) |
| 5. Compared with ground truth labels | Accuracy, F1, recall, false alarm rate, AUC, confusion matrices, McNemar test | [RESULTS.md](RESULTS.md) |

For test 3, two held-out scenes with different labels were played one after the other, about 10 s each. An emergency was detected after
91% of changes into one (n = 115, median 6.2 s after the new scene began), and cleared after 99% of changes out of one (n = 140, median 4.3 s).

## Comment 1: contextual understanding, dynamic classification, research depth

### 1.1 Context beats fixed words and values
The old logic used a fixed priority for each word or sound. Code: [context models](../exp_context.py), [scenes](../scenes.py).

![](fig_context.png)

### 1.2 Same sounds, different context
Each pair of scenes differs in one contextual factor and needs a different answer. Both must be right to count.

![](fig_pairs.png)

### 1.3 False emergencies
![](fig_false_alarms.png)

### 1.4 The system needs the surrounding context
Part of the gap is that a short memory no longer contains earlier sounds. Data: [1 s](context_tcn_ctx1.json), [3 s](context_tcn_ctx5.json), [10 s](context_tcn_full.json).

![](fig_memory.png)

### 1.5 Which situations and urgency levels are confused
![](fig_confusion_situation.png)

![](fig_confusion_urgency.png)

### 1.6 Sounds outside the trained situations
Main text right for 58% of held-out everyday sounds, against 12% without this layer. Code: [openset.py](../openset.py). Data: [openset.json](openset.json), [headline.json](headline.json).

![](fig_app.png)

*Real recordings replayed through the app on an Android emulator: calm Sinhala, a door knock, a siren.*

## Comment 2: validation, model comparison, justification

### 2.1 Eight word and sound models
Tested on recordings never used in training. The CNN was chosen; the CRNN is statistically level with it (p = 0.36). Code: [exp_events.py](../exp_events.py).

![](fig_events.png)

### 2.2 Seven voice-urgency models
Two tree models and the SVM score slightly higher. The MLP was shipped because it converts to TensorFlow Lite. Code: [exp_voice.py](../exp_voice.py).

![](fig_voice.png)

### 2.3 Why the earlier 95% accuracy was wrong
Copies of the same recordings were in both training and test data. Code: [exp_leak.py](../exp_leak.py). Data: [leakage.json](leakage.json).

![](fig_leakage.png)

### 2.4 Why the TCN
Seven context models were compared (figure 1.1). The TCN had the best mean score on validation data: [selection.json](selection.json).
Its lead over the GRU is not statistically significant (p = 0.84). Its lead over single windows and the fixed table is (p < 0.001).

## Still open
- Context scenes were mixed from real recordings; they are not recordings of real emergencies.
- The app has run on an emulator, not yet on a real phone with the watch, nor with deaf users.
