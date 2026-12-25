import 'dart:convert';
import 'dart:math' as math;
import 'dart:typed_data';

import '../models/situation.dart';
import 'inference.dart';

class SoundFamily {
  const SoundFamily(this.id, this.en, this.si, this.classes);
  final String id, en, si;
  final List<int> classes;
}

/// Settings measured by `context_engine/openset.py`; both sides read the same file.
class OpenSetConfig {
  const OpenSetConfig({
    required this.families,
    required this.other,
    required this.weights,
    required this.mean,
    required this.newThreshold,
    required this.showThreshold,
    required this.taughtThreshold,
    required this.margin,
    required this.alpha,
    this.everyday = const {},
    this.everydayNear = .1,
  });

  factory OpenSetConfig.fromJson(Map<String, dynamic> j) {
    double d(String k) => (j[k] as num).toDouble();
    List<double> doubles(String k) => [for (final x in j[k] as List) (x as num).toDouble()];
    return OpenSetConfig(
      families: [
        for (final f in (j['families'] as List).cast<Map<String, dynamic>>())
          SoundFamily(f['id'] as String, f['en'] as String, f['si'] as String, (f['classes'] as List).cast<int>())
      ],
      other: (j['other'] as List).cast<int>(),
      weights: doubles('weights'),
      mean: doubles('mean'),
      newThreshold: d('threshold'),
      showThreshold: d('show_threshold'),
      taughtThreshold: d('taught_threshold'),
      margin: d('novelty_margin'),
      alpha: d('alpha'),
      everyday: {...(j['everyday'] as List? ?? const []).cast<String>()},
      everydayNear: (j['everyday_near'] as num? ?? .1).toDouble(),
    );
  }

  final List<SoundFamily> families;
  final List<int> other;
  final List<double> weights, mean;
  final double newThreshold, showThreshold, taughtThreshold, margin, alpha;

  /// Coughs, breathing and laughter: shown on screen, but never a "new sound" buzz.
  final Set<String> everyday;

  /// Score from which such a sound counts as just heard.
  final double everydayNear;
}

/// A sound the user named. Several examples may share one name.
class TaughtSound {
  TaughtSound(this.name, this.urgency, this.examples);
  final String name;
  final Urgency urgency;
  final List<Float32List> examples;

  Map<String, dynamic> toJson() => {
        'n': name,
        'u': urgency.name,
        'e': [for (final e in examples) base64Encode(e.buffer.asUint8List(e.offsetInBytes, e.lengthInBytes))],
      };

  static TaughtSound fromJson(Map<String, dynamic> j) => TaughtSound(
        j['n'] as String,
        Urgency.values.byName(j['u'] as String),
        [for (final e in j['e'] as List) Float32List.fromList(Uint8List.fromList(base64Decode(e as String)).buffer.asFloat32List())],
      );
}

/// Handles what the eight trained situations cannot: names any of 521 kinds of sound, notices
/// sounds that are new in this place, and recognises sounds the user has taught.
class OpenSet {
  OpenSet(this.config, this.audioSet) : _background = List.filled(config.families.length + 1, 0);

  final OpenSetConfig config;
  final List<String> audioSet;
  final List<double> _background;
  List<TaughtSound> taught = [];
  TaughtSound? _candidate;

  void reset() {
    _background.fillRange(0, _background.length, 0);
    _candidate = null;
  }

  int get _n => config.families.length;
  List<int> _classes(int f) => f < _n ? config.families[f].classes : config.other;

  static double _max(Float32List s, List<int> c) => c.fold(0.0, (m, i) => math.max(m, s[i]));

  NamedSound _named(int f, double score, Iterable<Percept> from) {
    if (f < _n) return NamedSound(config.families[f].id, config.families[f].en, config.families[f].si, score);
    var best = config.other.first;
    var top = -1.0;
    for (final p in from) {
      for (final i in config.other) {
        if (p.scores[i] > top) {
          top = p.scores[i];
          best = i;
        }
      }
    }
    return NamedSound('other', audioSet[best], 'වෙනත් ශබ්දයක්', score);
  }

  /// Sounds heard in the last few steps, most certain first.
  List<NamedSound> name(List<Percept> last) {
    final found = <(double, NamedSound)>[];
    for (var f = 0; f <= _n; f++) {
      final s = last.map((p) => _max(p.scores, _classes(f))).reduce(math.max);
      final w = s * config.weights[f];
      if (w >= config.showThreshold) found.add((w, _named(f, s, last)));
    }
    found.sort((a, b) => b.$1.compareTo(a.$1));
    return [for (final x in found.take(3)) x.$2];
  }

  /// The strongest sound that is clearly heard now and was not part of the last ~30 s.
  /// No list says which sounds matter: constant ones (fan, traffic, TV) fade into the background.
  NamedSound? newSound(List<Percept> last) {
    final now = last.last;
    // A cough is often half-heard as an animal or an engine: do not call that a new sound.
    final body = last.any((p) => config.families
        .any((f) => config.everyday.contains(f.id) && _max(p.scores, f.classes) >= config.everydayNear));
    NamedSound? best;
    var top = 0.0;
    for (var f = 0; f <= _n; f++) {
      final s = _max(now.scores, _classes(f));
      final isNew = !body && s >= config.newThreshold && s - _background[f] >= config.newThreshold * config.margin;
      if (isNew && s * config.weights[f] > top) {
        top = s * config.weights[f];
        best = _named(f, s, [now]);
      }
      _background[f] += config.alpha * (s - _background[f]);
    }
    return best;
  }

  Float32List vector(List<Percept> steps) {
    final v = Float32List(embeddingSize);
    for (final p in steps) {
      for (var i = 0; i < embeddingSize; i++) {
        v[i] += p.embedding[i] / steps.length;
      }
    }
    var n = 0.0;
    for (var i = 0; i < embeddingSize; i++) {
      v[i] -= config.mean[i];
      n += v[i] * v[i];
    }
    n = math.sqrt(n) + 1e-9;
    for (var i = 0; i < embeddingSize; i++) {
      v[i] /= n;
    }
    return v;
  }

  /// The loudest two seconds of the memory, which is what the user most likely means.
  Float32List example(List<Percept> known) {
    final n = math.min(eventSteps, known.length);
    var at = 0;
    var top = double.negativeInfinity;
    for (var a = 0; a + n <= known.length; a++) {
      final s = known.sublist(a, a + n).fold(0.0, (x, p) => x + p.levelDb);
      if (s > top) {
        top = s;
        at = a;
      }
    }
    return vector(known.sublist(at, at + n));
  }

  /// Two matching readings in a row are needed.
  TaughtSound? match(List<Percept> last) {
    TaughtSound? best;
    if (taught.isNotEmpty) {
      final v = vector(last);
      var top = config.taughtThreshold;
      for (final t in taught) {
        for (final e in t.examples) {
          var s = 0.0;
          for (var i = 0; i < embeddingSize; i++) {
            s += v[i] * e[i];
          }
          if (s >= top) {
            top = s;
            best = t;
          }
        }
      }
    }
    final steady = best != null && identical(best, _candidate);
    _candidate = best;
    return steady ? best : null;
  }
}
