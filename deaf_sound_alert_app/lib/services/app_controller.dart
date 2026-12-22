import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:record/record.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:speech_to_text/speech_to_text.dart';

import '../engine/inference.dart';
import '../engine/situation_engine.dart';
import '../models/situation.dart';
import 'alert_service.dart';
import 'online_service.dart';
import 'watch_service.dart';

class AppController extends ChangeNotifier {
  AppController() {
    alerts = AlertService(watch);
    watch.addListener(notifyListeners);
  }

  final watch = WatchService();
  final online = OnlineService();
  late final AlertService alerts;
  final gate = AlertGate();
  final _recorder = AudioRecorder();
  final _stt = SpeechToText();
  static const _service = MethodChannel('com.deafalert.app/background_service');

  SituationEngine? engine;
  SharedPreferences? _prefs;
  StreamSubscription<Uint8List>? _sub;
  String? error;
  bool listening = false;
  bool captioning = false;
  String caption = '';
  Reading? reading;
  AlertRecord? active;
  final List<AlertRecord> history = [];
  final levels = ValueNotifier<List<double>>(List.filled(32, 0));
  final _clip = BytesBuilder();
  Uint8List _recent = Uint8List(0);
  bool _busy = false;

  Future<void> init() async {
    final p = _prefs = await SharedPreferences.getInstance();
    alerts
      ..vibrate = p.getBool('vibrate') ?? true
      ..flash = p.getBool('flash') ?? true
      ..watchMirror = p.getBool('watch') ?? true;
    online
      ..enabled = p.getBool('online') ?? false
      ..url = p.getString('url') ?? '';
    for (final s in p.getStringList('history') ?? const <String>[]) {
      try {
        history.add(AlertRecord.fromJson(jsonDecode(s) as Map<String, dynamic>));
      } catch (_) {
        // Skip a record that cannot be read rather than losing the rest.
      }
    }
    try {
      engine = SituationEngine(await TfliteModels.load());
    } catch (e) {
      error = 'The sound models could not be loaded: $e';
    }
    try {
      await alerts.init();
    } catch (_) {
      error ??= 'Notifications are not available on this phone.';
    }
    if (online.active) unawaited(online.ping().then((_) => notifyListeners()));
    notifyListeners();
  }

  Future<void> toggle() => listening ? stop() : start();

  Future<void> start() async {
    final e = engine;
    if (e == null || listening) return;
    error = null;
    if (!await Permission.microphone.request().isGranted) {
      error = 'Allow the microphone so the app can listen for you.';
      notifyListeners();
      return;
    }
    e.reset();
    gate.reset();
    _clip.clear();
    _recent = Uint8List(0);
    try {
      await _service.invokeMethod('startService');
    } catch (_) {}
    try {
      // Raw sound: phone noise suppression would remove the sirens we need to hear.
      final s = await _recorder.startStream(const RecordConfig(
        encoder: AudioEncoder.pcm16bits,
        sampleRate: sampleRate,
        numChannels: 1,
        autoGain: false,
        echoCancel: false,
        noiseSuppress: false,
      ));
      _sub = s.listen(_onAudio, onError: (Object x) {
        error = 'The microphone stopped: $x';
        stop();
      });
      listening = true;
    } catch (x) {
      error = 'The microphone could not start. Is another app using it?';
      await _service.invokeMethod('stopService').catchError((_) => null);
    }
    notifyListeners();
  }

  Future<void> stop() async {
    await _sub?.cancel();
    _sub = null;
    try {
      await _recorder.stop();
      await _service.invokeMethod('stopService');
    } catch (_) {}
    listening = false;
    reading = null;
    levels.value = List.filled(32, 0);
    notifyListeners();
  }

  void _onAudio(Uint8List b) {
    if (online.active) {
      _clip.add(b);
      if (_clip.length > sampleRate * 2 * 11) {
        final all = _clip.takeBytes();
        _clip.add(all.sublist(all.length - sampleRate * 2 * 10));
      }
    }
    final readings = engine!.addPcm16(b);
    levels.value = [...levels.value.skip(1), engine!.level];
    readings.forEach(_onReading);
  }

  void _onReading(Reading r) {
    reading = r;
    if (gate.shouldAlert(r, DateTime.now())) _raise(r);
    notifyListeners();
    // Ask the server only when the phone is unsure; saves data and privacy.
    final top = r.urgencyProbs.reduce(math.max);
    if (online.active && !_busy && top < .75 && _clip.length > sampleRate * 2 * 3) {
      _busy = true;
      _recent = Uint8List.fromList(_clip.toBytes());
      unawaited(_secondOpinion(r));
    }
  }

  Future<void> _secondOpinion(Reading r) async {
    final o = await online.analyse(_recent);
    if (o != null && listening) {
      List<double> mix(List<double> a, List<double> b) => [for (var i = 0; i < a.length; i++) (a[i] + b[i]) / 2];
      final s = mix(r.situationProbs, o.situation), u = mix(r.urgencyProbs, o.urgency);
      final c = s.reduce(math.max);
      final m = Reading(
        situation: Situation.values[s.indexOf(c)],
        urgency: SituationEngine.decide(u, engine!.models.criticalThreshold),
        confidence: c,
        situationProbs: s,
        urgencyProbs: u,
        heard: r.heard,
        word: r.word,
        voiceStress: r.voiceStress,
        pitchHz: r.pitchHz,
        syllableRate: r.syllableRate,
        levelTrend: r.levelTrend,
        checkedOnline: true,
      );
      reading = m;
      if (m.urgency.index > r.urgency.index && gate.shouldAlert(m, DateTime.now())) _raise(m);
    }
    notifyListeners();
    // At most one request every 3 s.
    Timer(const Duration(seconds: 3), () => _busy = false);
  }

  void _raise(Reading r) {
    active = AlertRecord(DateTime.now(), r.situation, r.urgency, r.confidence, r.reasons);
    history.insert(0, active!);
    if (history.length > 200) history.removeLast();
    _saveHistory();
    unawaited(alerts.alert(r));
  }

  void dismiss() {
    alerts.stop();
    active = null;
    notifyListeners();
  }

  /// Fires a clearly marked test so the user can learn each vibration.
  Future<void> testAlert(Urgency u) => alerts.alert(Reading(
        situation: Situation.ambient,
        urgency: u,
        confidence: 1,
        situationProbs: const [],
        urgencyProbs: const [],
        heard: const ['this is only a test'],
      ));

  void clearHistory() {
    history.clear();
    _saveHistory();
    notifyListeners();
  }

  void _saveHistory() =>
      _prefs?.setStringList('history', [for (final h in history) jsonEncode(h.toJson())]);

  Future<void> setFlag(String k, bool v) async {
    switch (k) {
      case 'vibrate':
        alerts.vibrate = v;
      case 'flash':
        alerts.flash = v;
      case 'watch':
        alerts.watchMirror = v;
      case 'online':
        online.enabled = v;
        if (v && online.url.isNotEmpty) await online.ping();
        if (!v) _clip.clear();
    }
    await _prefs?.setBool(k, v);
    notifyListeners();
  }

  Future<bool> setUrl(String u) async {
    online.url = u.trim().replaceAll(RegExp(r'/+$'), '');
    await _prefs?.setString('url', online.url);
    final ok = online.url.isNotEmpty && await online.ping();
    notifyListeners();
    return ok;
  }

  /// Live Sinhala captions use the phone's speech service, which needs the microphone to
  /// itself, so sound monitoring pauses and resumes afterwards.
  Future<void> toggleCaptions() async {
    if (captioning) {
      await _stt.stop();
      return _endCaptions();
    }
    final resume = listening;
    _resumeAfterCaptions = resume;
    if (resume) await stop();
    final ok = await _stt.initialize(
      onStatus: (s) {
        if (s == 'done' && captioning) _endCaptions();
      },
      onError: (_) => _endCaptions(),
    );
    if (!ok) {
      error = 'Captions need the phone\'s speech service.';
      if (resume) await start();
      notifyListeners();
      return;
    }
    captioning = true;
    caption = '';
    notifyListeners();
    await _stt.listen(
      onResult: (r) {
        caption = r.recognizedWords;
        notifyListeners();
      },
      listenOptions: SpeechListenOptions(
        partialResults: true,
        listenFor: const Duration(minutes: 1),
        pauseFor: const Duration(seconds: 6),
        localeId: 'si_LK',
      ),
    );
  }

  bool _resumeAfterCaptions = false;
  void _endCaptions() {
    if (!captioning) return;
    captioning = false;
    notifyListeners();
    if (_resumeAfterCaptions) start();
  }
}
