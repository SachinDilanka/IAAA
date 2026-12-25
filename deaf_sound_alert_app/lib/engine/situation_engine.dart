import 'dart:math' as math;
import 'dart:typed_data';

import '../models/situation.dart';
import 'inference.dart';
import 'open_set.dart';

/// Turns a 16 kHz stream into [Reading]s.
///
/// There is no word list or sound -> priority table here: urgency comes from the context
/// model, which sees ~10 s of acoustic embeddings and prosody. Recognised words and sounds are
/// only used to explain the result. [OpenSet] covers sounds outside the trained situations; it can
/// add a notice, and an emergency only for a sound the user marked as one.
class SituationEngine {
  SituationEngine(this.models) : openSet = OpenSet(models.openSet, models.audioSet);

  final SoundModels models;
  final OpenSet openSet;

  /// Buzz lightly for a sound that is new here.
  bool noticeNewSounds = true;

  /// How long the microphone has delivered nothing at all. Android does this when another app
  /// takes it over; real rooms are never exactly zero.
  double silencedSeconds = 0;
  final _audio = Float32List(eventSamples);
  final List<Percept?> _memory = List.filled(memorySteps, null, growable: true);
  int _pending = 0;
  int _received = 0;
  List<double>? _urgency, _situation;

  /// Sound level 0..1 for the live meter.
  double level = 0;

  void reset() {
    _audio.fillRange(0, _audio.length, 0);
    _memory.fillRange(0, memorySteps, null);
    _pending = _received = 0;
    _urgency = _situation = null;
    level = silencedSeconds = 0;
    openSet.reset();
  }

  /// Sound to remember when the user teaches the app; null until something was heard.
  Float32List? example() {
    final known = _memory.whereType<Percept>().toList();
    return known.isEmpty ? null : openSet.example(known);
  }

  /// The most recent audio (up to 2 s) is kept in [_audio]; a reading is made every hop.
  List<Reading> addPcm16(Uint8List bytes) {
    final n = bytes.length ~/ 2;
    final data = ByteData.sublistView(bytes);
    final out = <Reading>[];
    var i = 0;
    while (i < n) {
      final take = math.min(n - i, hopSamples - _pending);
      _audio.setRange(0, eventSamples - take, _audio, take);
      var e = 0.0;
      for (var k = 0; k < take; k++) {
        final v = data.getInt16((i + k) * 2, Endian.little) / 32767;
        _audio[eventSamples - take + k] = v;
        e += v * v;
      }
      final db = 10 * math.log(e / take + 1e-9) / math.ln10;
      silencedSeconds = e == 0 ? silencedSeconds + take / sampleRate : 0;
      level = ((db + 65) / 55).clamp(0.0, 1.0);
      i += take;
      _pending += take;
      _received += take;
      if (_pending == hopSamples) {
        _pending = 0;
        if (_received >= windowSamples) out.add(_step());
      }
    }
    return out;
  }

  Reading _step() {
    _memory
      ..removeAt(0)
      ..add(models.perceive(Float32List.fromList(
          Float32List.sublistView(_audio, eventSamples - windowSamples))));
    final known = _memory.whereType<Percept>().toList();
    final last = known.sublist(math.max(0, known.length - eventSteps));
    while (last.length < eventSteps) {
      last.insert(0, last.first);
    }

    final (s, u) = models.context(_memory);
    // Light smoothing: rises quickly (safety), decays slowly.
    _urgency = _smooth(_urgency, u);
    _situation = _smooth(_situation, s);
    var urgency = decide(_urgency!, models);
    final taught = openSet.match(last);
    final novel = openSet.newSound(last);
    // Safety floor: a clearly heard horn, siren or alarm is never silent. Notice only;
    // otherwise emergencies come from the context model, or from a sound the user marked as one.
    var floor = _alarmHeard(known) || (noticeNewSounds && novel != null) ? Urgency.notice : Urgency.none;
    if (taught != null) floor = floor.atLeast(taught.urgency);
    urgency = urgency.atLeast(floor);
    final si = _argmax(_situation!);

    final ev = models.event(Float32List.fromList(_audio), last);
    final e = _argmax(ev);
    final word = ev[e] > .6 && keywordKeys.contains(models.events[e]) ? models.events[e] : null;
    final now = known.last;
    final speaking = last.map((p) => p.voiced).reduce(math.max) > .15 && _speech(last) > .3;

    return Reading(
      situation: Situation.values[si],
      urgency: urgency,
      confidence: _situation![si],
      situationProbs: List.of(_situation!),
      urgencyProbs: List.of(_urgency!),
      floor: floor,
      sounds: openSet.name(last),
      newSound: novel,
      taught: taught == null ? null : NamedSound('taught:${taught.name}', taught.name, '', 1),
      taughtUrgency: taught?.urgency ?? Urgency.none,
      speaking: speaking,
      heard: _heard(last),
      word: word,
      voiceStress: speaking ? models.voice(last) : null,
      pitchHz: speaking && now.voiced > .15 ? now.pitchHz : null,
      syllableRate: speaking ? now.syllableRate : null,
      levelTrend: _trend(known),
    );
  }

  static List<double> _smooth(List<double>? old, List<double> x) =>
      old == null ? List.of(x) : [for (var i = 0; i < x.length; i++) .5 * old[i] + .5 * x[i]];

  /// The highest level the network is sure enough of. Unsure about danger means a light notice, not
  /// silence and not an emergency. Limits are tuned on recordings of everyday life. Mirrors `pipeline.decide`.
  static Urgency decide(List<double> p, SoundModels m) {
    if (p[3] >= m.criticalThreshold) return Urgency.critical;
    if (p[2] + p[3] >= m.warningThreshold) return Urgency.warning;
    return 1 - p[0] >= m.noticeThreshold ? Urgency.notice : Urgency.none;
  }

  static int _argmax(List<double> x) {
    var b = 0;
    for (var i = 1; i < x.length; i++) {
      if (x[i] > x[b]) b = i;
    }
    return b;
  }

  double _speech(List<Percept> last) =>
      last.map((p) => math.max(p.scores[0], math.max(p.scores[6], p.scores[9]))).reduce(math.max);

  /// Open vocabulary: names from the 521 AudioSet classes, not only our training classes.
  List<String> _heard(List<Percept> last) {
    final m = Float32List(521);
    for (final p in last) {
      for (var i = 0; i < 521; i++) {
        m[i] += p.scores[i] / last.length;
      }
    }
    final idx = List.generate(521, (i) => i)..sort((a, b) => m[b].compareTo(m[a]));
    return [for (final i in idx.take(3)) if (m[i] > .25) models.audioSet[i]];
  }

  bool _alarmHeard(List<Percept> known) => known
      .skip(math.max(0, known.length - 2))
      .any((p) => models.safety.any((i) => p.scores[i] >= models.safetyScore));

  static double _trend(List<Percept> k) {
    if (k.length < 8) return 0;
    double mean(Iterable<Percept> x) => x.fold(0.0, (a, p) => a + p.levelDb) / x.length;
    return mean(k.skip(k.length ~/ 2)) - mean(k.take(k.length ~/ 2));
  }
}

/// Decides when a stream of readings becomes an alert the user should feel.
class AlertGate {
  DateTime? _last;
  String? _what;
  Urgency _urgency = Urgency.none;
  Urgency _previous = Urgency.none;

  static const _repeat = {
    Urgency.notice: Duration(seconds: 30),
    Urgency.warning: Duration(seconds: 15),
    Urgency.critical: Duration(seconds: 8),
  };

  void reset() {
    _last = null;
    _what = null;
    _urgency = _previous = Urgency.none;
  }

  /// Requires two consecutive readings, then re-alerts only on escalation, a different
  /// situation, or after the repeat interval.
  bool shouldAlert(Reading r, DateTime now) {
    final steady = Urgency.values[math.min(r.urgency.index, _previous.index)];
    _previous = r.urgency;
    if (steady == Urgency.none) return false;
    final last = _last;
    final escalated = steady.index > _urgency.index;
    final expired = last == null || now.difference(last) >= _repeat[steady]!;
    final what = r.taught?.id ?? r.newSound?.id ?? (r.situation == Situation.ambient ? _what : r.situation.name);
    final changed = what != _what &&
        steady.index >= _urgency.index &&
        (last == null || now.difference(last) > const Duration(seconds: 4));
    if (!escalated && !expired && !changed) return false;
    _last = now;
    _what = what;
    _urgency = steady;
    return true;
  }
}
