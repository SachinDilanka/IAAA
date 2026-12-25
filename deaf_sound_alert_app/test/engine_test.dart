import 'dart:typed_data';

import 'package:deaf_sound_alert_app/engine/inference.dart';
import 'package:deaf_sound_alert_app/engine/open_set.dart';
import 'package:deaf_sound_alert_app/engine/situation_engine.dart';
import 'package:deaf_sound_alert_app/models/live_feed.dart';
import 'package:deaf_sound_alert_app/models/situation.dart';
import 'package:deaf_sound_alert_app/services/alert_service.dart';
import 'package:deaf_sound_alert_app/services/online_service.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class FakeModels implements SoundModels {
  List<double> urgency = [1, 0, 0, 0];
  String said = 'speech';
  final filled = <int>[];
  @override
  List<String> get events => ['udaw', 'speech'];
  @override
  List<String> get audioSet => List.generate(521, (i) => 'class$i');
  @override
  double criticalThreshold = .5;
  @override
  double get warningThreshold => .5;
  @override
  double get noticeThreshold => .5;
  double horn = 0;
  double door = 0;
  double cough = 0;
  int shape = 0;
  int situation = 1;
  @override
  final openSet = OpenSetConfig(
      families: const [SoundFamily('horn', 'Vehicle horn', 'x', [302]), SoundFamily('door', 'Someone at the door', 'y', [353]), SoundFamily('cough', 'Coughing or sneezing', 'z', [42])],
      other: const [400, 401],
      weights: const [1, 1, 1, 1],
      mean: List.filled(embeddingSize, 0),
      newThreshold: .8,
      showThreshold: .3,
      taughtThreshold: .66,
      margin: .6,
      alpha: 1 / 60,
      everyday: const {'cough'});
  @override
  List<int> get safety => [302];
  @override
  double get safetyScore => .5;
  @override
  Percept perceive(Float32List w) {
    expect(w.length, windowSamples);
    final s = Float32List(521)
      ..[0] = .9
      ..[302] = horn
      ..[353] = door
      ..[42] = cough;
    final p = Float32List(prosodySize)
      ..[0] = 1
      ..[4] = .5
      ..[5] = 1;
    return Percept(Float32List(embeddingSize)..[shape] = 1, s, p);
  }

  @override
  Float32List event(Float32List wave, List<Percept> last4) {
    expect(last4.length, eventSteps);
    return Float32List.fromList(said == 'udaw' ? [.9, .1] : [.1, .9]);
  }

  @override
  double voice(List<Percept> l) => .2;
  @override
  (Float32List, Float32List) context(List<Percept?> m) {
    expect(m.length, memorySteps);
    filled.add(m.whereType<Percept>().length);
    return (Float32List(8)..[situation] = 1, Float32List.fromList(urgency));
  }
}

Reading reading(Urgency u, [Situation s = Situation.distress]) =>
    Reading(situation: s, urgency: u, confidence: 1, situationProbs: const [], urgencyProbs: const []);

final t0 = DateTime(2026);

void main() {
  test('one reading per 0.48 s once the first window is full', () {
    final m = FakeModels();
    final e = SituationEngine(m);
    final n = e.addPcm16(Uint8List(sampleRate * 2 * 12)).length; // 12 s in one block
    expect(n, 192000 ~/ hopSamples - 2);
    expect(m.filled.take(3), [1, 2, 3]);
    expect(m.filled.last, memorySteps);
  });

  test('chunk size does not change the number of readings', () {
    final e = SituationEngine(FakeModels());
    var n = 0;
    for (var i = 0; i < 1000; i++) {
      n += e.addPcm16(Uint8List(384)).length; // 192 samples
    }
    expect(n, 192000 ~/ hopSamples - 2);
  });

  test('an emergency word does not raise an alert by itself', () {
    final m = FakeModels()..said = 'udaw';
    final r = SituationEngine(m).addPcm16(Uint8List(sampleRate * 8)).last;
    expect(r.word, 'udaw');
    expect(r.urgency, Urgency.none);
    expect(AlertGate().shouldAlert(r, DateTime(2026)), isFalse);
  });

  test('a clear horn is at least a notice, never an emergency by itself', () {
    final m = FakeModels()..horn = .8;
    expect(SituationEngine(m).addPcm16(Uint8List(sampleRate * 8)).last.urgency, Urgency.notice);
    m.urgency = [0, 0, 0, 1];
    expect(SituationEngine(m).addPcm16(Uint8List(sampleRate * 8)).last.urgency, Urgency.critical);
  });

  test('critical uses its validated threshold', () {
    final m = FakeModels()..criticalThreshold = .35;
    expect(SituationEngine.decide([.55, .03, .02, .4], m), Urgency.critical);
    m.criticalThreshold = .45;
    expect(SituationEngine.decide([.55, .03, .02, .4], m), Urgency.none);
    expect(SituationEngine.decide([.1, .2, .6, .1], m), Urgency.warning);
    // Unsure between danger and nothing: a light notice, never silence.
    expect(SituationEngine.decide([.4, .15, .25, .2], m), Urgency.notice);
  });

  group('alert gate', () {
    final t = DateTime(2026);
    test('ignores a single spike', () {
      final g = AlertGate();
      expect(g.shouldAlert(reading(Urgency.critical), t), isFalse);
      expect(g.shouldAlert(reading(Urgency.none), t), isFalse);
    });
    test('fires on two in a row, then waits', () {
      final g = AlertGate()..shouldAlert(reading(Urgency.critical), t);
      expect(g.shouldAlert(reading(Urgency.critical), t), isTrue);
      expect(g.shouldAlert(reading(Urgency.critical), t.add(const Duration(seconds: 2))), isFalse);
      expect(g.shouldAlert(reading(Urgency.critical), t.add(const Duration(seconds: 9))), isTrue);
    });
    test('escalation is never held back', () {
      final g = AlertGate()
        ..shouldAlert(reading(Urgency.notice), t)
        ..shouldAlert(reading(Urgency.notice), t)
        ..shouldAlert(reading(Urgency.critical), t);
      expect(g.shouldAlert(reading(Urgency.critical), t.add(const Duration(milliseconds: 500))), isTrue);
    });
  });

  test('vibration and watch repeats increase with priority', () {
    int on(Urgency u) {
      final p = vibrationPatterns[u]!;
      return [for (var i = 1; i < p.length; i += 2) p[i]].reduce((a, b) => a + b);
    }

    expect(on(Urgency.notice) < on(Urgency.warning) && on(Urgency.warning) < on(Urgency.critical), isTrue);
    expect(watchRepeats[Urgency.critical]! > watchRepeats[Urgency.warning]!, isTrue);
  });

  test('history record round trip', () {
    final a = AlertRecord(DateTime(2026, 1, 2), Situation.fire, Urgency.critical, .9, const ['x']);
    final b = AlertRecord.fromJson(a.toJson());
    expect([b.time, b.situation, b.urgency, b.reasons], [a.time, a.situation, a.urgency, a.reasons]);
  });

  Uint8List seconds(int s) => Uint8List(sampleRate * 2 * s);

  test('a sound outside the trained situations is named and noticed, then fades into the background', () {
    final m = FakeModels()..situation = 0;
    final e = SituationEngine(m)..addPcm16(seconds(10));
    m.door = .95;
    final r = e.addPcm16(seconds(2));
    expect([r.last.title, r.last.urgency], ['Someone at the door', Urgency.notice]);
    final later = e.addPcm16(seconds(60)).last;
    expect([later.newSound, later.urgency], [null, Urgency.none]);
  });

  test('only an emergency says that someone needs help', () {
    expect(reading(Urgency.critical).title, Situation.distress.title);
    expect(reading(Urgency.warning).title, 'A raised voice nearby');
    expect(reading(Urgency.notice).title, 'A raised voice nearby');
  });

  test('a sudden cough is named on screen but never buzzes', () {
    final m = FakeModels()..situation = 0;
    final e = SituationEngine(m)..addPcm16(seconds(10));
    m
      ..cough = .95
      ..door = .9; // half-heard as something else
    final r = e.addPcm16(seconds(2));
    expect({for (final x in r) x.urgency}, {Urgency.none});
    expect([r.last.title, r.last.newSound], ['Coughing or sneezing', null]);
    m
      ..cough = 0
      ..door = 0;
    e.addPcm16(seconds(60));
    m.door = .95;
    expect(e.addPcm16(seconds(1)).last.newSound?.id, 'door'); // a real new sound still buzzes
  });

  test('new sounds stay silent when switched off, and never become an emergency', () {
    final m = FakeModels()..door = .95;
    expect((SituationEngine(m)..noticeNewSounds = false).addPcm16(seconds(4)).last.urgency, Urgency.none);
    expect(SituationEngine(m).addPcm16(seconds(20)).every((r) => r.urgency.index <= Urgency.notice.index), isTrue);
  });

  test('a taught sound is recognised with the name and priority the user chose', () {
    final m = FakeModels()..shape = 7;
    final e = SituationEngine(m)..addPcm16(seconds(4));
    final saved = TaughtSound.fromJson(TaughtSound('My kettle', Urgency.warning, [e.example()!]).toJson());
    e
      ..reset()
      ..openSet.taught = [saved];
    final r = e.addPcm16(seconds(4));
    expect(r.first.taught, isNull); // needs two in a row
    expect([r.last.title, r.last.urgency], ['My kettle', Urgency.warning]);
    m.shape = 9;
    expect(e.addPcm16(seconds(4)).last.taught, isNull);
  });

  test('a silenced microphone is detected', () {
    final e = SituationEngine(FakeModels())..addPcm16(seconds(3));
    expect(e.silencedSeconds, greaterThan(1.5));
    e.addPcm16(Uint8List(15360)..[0] = 1);
    expect(e.silencedSeconds, lessThan(.5));
  });

  test('"conversation" gives way to the real sound when nobody speaks', () {
    Reading r({required bool speaking}) => Reading(
        situation: Situation.conversation, urgency: Urgency.none, confidence: 1, situationProbs: const [], urgencyProbs: const [],
        speaking: speaking, sounds: const [NamedSound('door', 'Someone at the door', '', .5)]);
    expect(r(speaking: false).title, 'Someone at the door');
    expect(r(speaking: false).color, isNot(conversationGreen));
    expect(r(speaking: true).title, 'Normal conversation');
  });

  test('a danger is never named while the urgency is "no alert"', () {
    expect(reading(Urgency.none, Situation.distress).title, 'Background sounds');
    expect(reading(Urgency.critical, Situation.distress).title, 'Someone needs help');
  });

  test('conversation is green and an emergency is red', () {
    expect(reading(Urgency.none, Situation.conversation).color, conversationGreen);
    expect(reading(Urgency.critical, Situation.conversation).color, emergencyRed);
    expect(Urgency.critical.foreground, emergencyRed);
  });

  test('live feed: a sentence grows in one line and turns red if an emergency starts', () {
    final f = LiveFeed();
    f
      ..speech('උදව්', false, t0)
      ..speech('උදව් කරන්න', false, t0);
    expect([f.items.length, f.items.first.text, f.items.first.color], [1, 'උදව් කරන්න', conversationGreen]);
    f.reading(reading(Urgency.critical), t0, wordCaptions: false);
    expect(f.items.firstWhere((x) => x.kind == FeedKind.speech).color, emergencyRed);
    f
      ..speech('උදව් කරන්න', true, t0)
      ..speech('next', false, t0);
    expect(f.items.where((x) => x.kind == FeedKind.speech).length, 2);
  });

  test('live feed: a new sentence does not overwrite the last one', () {
    final f = LiveFeed();
    for (final s in ['ස්පර්ශය', ' ස්පර්ශය කියන්නේ ගැටීම', ' ස්වභාවයට', ' ස්වභාවයට පත්']) {
      f.speech(s, false, t0);
    }
    expect([for (final x in f.items) x.text], ['ස්වභාවයට පත්', 'ස්පර්ශය කියන්නේ ගැටීම']);
  });

  group('online second opinion', () {
    OnlineService service(http.Response r) => OnlineService(MockClient((_) async => r))
      ..enabled = true
      ..url = 'http://x';
    test('is used when valid', () async {
      final r = await service(http.Response(
              '{"situation":[0,0,1,0,0,0,0,0],"urgency":[0,0,0,1]}', 200))
          .analyse(Uint8List(4));
      expect(r!.urgency.last, 1);
    });
    test('failure falls back to the phone', () async {
      expect(await service(http.Response('no', 500)).analyse(Uint8List(4)), isNull);
      expect(await service(http.Response('{"situation":[1],"urgency":[1]}', 200)).analyse(Uint8List(4)), isNull);
    });
    test('nothing is sent when switched off', () async {
      final s = OnlineService(MockClient((_) async => fail('must not send')))..url = 'http://x';
      expect(await s.analyse(Uint8List(4)), isNull);
    });
  });
}
