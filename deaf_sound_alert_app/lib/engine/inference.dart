import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/services.dart';
import 'package:tflite_flutter/tflite_flutter.dart';

import 'open_set.dart';

const sampleRate = 16000;
const windowSamples = 15600; // 0.975 s
const hopSamples = 7680; // 0.48 s
const memorySteps = 20; // ~10 s of context
const eventSamples = 32000; // 2 s
const eventSteps = 4;
const embeddingSize = 1024;
const prosodySize = 15;

/// Output of one perception step.
class Percept {
  Percept(this.embedding, this.scores, this.prosody);
  final Float32List embedding;
  final Float32List scores;
  final Float32List prosody;

  // Prosody layout is defined in context_engine/perception.py.
  double get levelDb => (prosody[0] - 2) * 20;
  double get voiced => prosody[4];
  double get pitchHz => 100 * _pow2(prosody[5]);
  double get syllableRate => prosody[9] * 5;
  static double _pow2(double x) => x <= -8 ? 0 : _exp2(x);
  static double _exp2(double x) {
    var r = 1.0;
    var n = x.floor();
    final f = x - n;
    while (n > 0) {
      r *= 2;
      n--;
    }
    while (n < 0) {
      r /= 2;
      n++;
    }
    return r * (1 + f * (0.6931 + f * (0.2402 + f * 0.0558)));
  }
}

/// Everything the situation engine needs from the neural networks.
abstract class SoundModels {
  List<String> get events;
  OpenSetConfig get openSet;
  List<String> get audioSet;
  double get criticalThreshold;
  double get warningThreshold;
  double get noticeThreshold;

  /// AudioSet indices of alarm-type sounds, and the score from which they count as heard.
  List<int> get safety;
  double get safetyScore;
  Percept perceive(Float32List window);

  /// Event probabilities for the last 2 s.
  Float32List event(Float32List wave, List<Percept> last4);

  /// Vocal urgency 0..1 for the last 2 s.
  double voice(List<Percept> last4);

  /// (situation probabilities, urgency probabilities) for the memory, oldest first.
  (Float32List, Float32List) context(List<Percept?> memory);
}

class TfliteModels implements SoundModels {
  TfliteModels._(this._perception, this._event, this._voice, this._context, this._meta, this.openSet);

  final Interpreter _perception, _event, _voice, _context;
  final Map<String, dynamic> _meta;
  @override
  final OpenSetConfig openSet;

  static Future<TfliteModels> load() async {
    final meta = jsonDecode(await rootBundle.loadString('assets/models/bundle.json')) as Map<String, dynamic>;
    final openSet = OpenSetConfig.fromJson(
        jsonDecode(await rootBundle.loadString('assets/models/openset.json')) as Map<String, dynamic>);
    Future<Interpreter> open(String n) async {
      final i = await Interpreter.fromAsset('assets/models/$n.tflite', options: InterpreterOptions()..threads = 2);
      i.allocateTensors();
      return i;
    }

    return TfliteModels._(await open('perception'), await open('event'), await open('voice'), await open('context'), meta, openSet);
  }

  @override
  late final List<String> events = (_meta['events'] as List).cast<String>();
  @override
  late final List<String> audioSet = (_meta['audioset'] as List).cast<String>();
  @override
  double get criticalThreshold => (_meta['critical_threshold'] as num).toDouble();
  @override
  double get warningThreshold => (_meta['warning_threshold'] as num).toDouble();
  @override
  double get noticeThreshold => (_meta['notice_threshold'] as num).toDouble();

  @override
  late final List<int> safety = [for (final n in _meta['safety'] as List) audioSet.indexOf(n as String)];
  @override
  double get safetyScore => (_meta['safety_score'] as num).toDouble();

  /// Tensors are matched by element count, so graph output order does not matter.
  static Map<int, Float32List> _run(Interpreter m, Map<int, Float32List> inputs) {
    for (final t in m.getInputTensors()) {
      final n = t.shape.fold<int>(1, (a, b) => a * b);
      t.data = inputs[n]!.buffer.asUint8List(inputs[n]!.offsetInBytes, n * 4);
    }
    m.invoke();
    return {
      for (final t in m.getOutputTensors())
        t.shape.fold<int>(1, (a, b) => a * b): Float32List.fromList(
            Uint8List.fromList(t.data).buffer.asFloat32List())
    };
  }

  static Float32List _stack(List<Float32List?> rows, int width) {
    final out = Float32List(rows.length * width);
    for (var i = 0; i < rows.length; i++) {
      final r = rows[i];
      if (r != null) out.setAll(i * width, r);
    }
    return out;
  }

  @override
  Percept perceive(Float32List w) {
    final o = _run(_perception, {windowSamples: w});
    return Percept(o[embeddingSize]!, o[521]!, o[prosodySize]!);
  }

  @override
  Float32List event(Float32List wave, List<Percept> last4) => _run(_event, {
        eventSamples: wave,
        eventSteps * embeddingSize: _stack([for (final p in last4) p.embedding], embeddingSize),
      }).values.first;

  @override
  double voice(List<Percept> last4) => _run(_voice, {
        eventSteps * prosodySize: _stack([for (final p in last4) p.prosody], prosodySize),
      }).values.first[0];

  @override
  (Float32List, Float32List) context(List<Percept?> memory) {
    final o = _run(_context, {
      memorySteps * embeddingSize: _stack([for (final p in memory) p?.embedding], embeddingSize),
      memorySteps * prosodySize: _stack([for (final p in memory) p?.prosody], prosodySize),
    });
    return (o[8]!, o[4]!);
  }
}
