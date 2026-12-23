import 'package:flutter/services.dart';

/// Live captions fed from the app's own microphone stream (Android 13+), see CaptionStream.kt.
class CaptionService {
  static const _ch = MethodChannel('com.deafalert.app/captions');

  /// Words so far, and whether the sentence is finished.
  void Function(String text, bool isFinal)? onText;

  /// offline | language | permission | unsupported. All but `offline` end the captions.
  void Function(String status)? onStatus;

  bool supported = false;
  bool running = false;
  DateTime? _woken;

  /// True while the speech service has probably been asked to listen.
  bool get inUse => running && _woken != null && DateTime.now().difference(_woken!).inSeconds < 8;

  Future<void> init() async {
    _ch.setMethodCallHandler((c) async {
      if (c.method == 'text') {
        final m = c.arguments as Map;
        onText?.call(m['text'] as String, m['final'] as bool);
      } else if (c.method == 'status') {
        final s = c.arguments as String;
        if (s != 'offline') running = false;
        onStatus?.call(s);
      }
    });
    try {
      supported = await _ch.invokeMethod<bool>('supported') ?? false;
    } catch (_) {
      supported = false;
    }
  }

  Future<void> start(String language) async {
    if (!supported) return;
    try {
      await _ch.invokeMethod('start', language);
      _woken = null;
      running = true;
    } catch (_) {
      running = false;
    }
  }

  Future<void> stop() async {
    if (!running) return;
    running = false;
    await _ch.invokeMethod('stop').catchError((_) => null);
  }

  void feed(Uint8List b) {
    if (running) _ch.invokeMethod('feed', b).catchError((_) => null);
  }

  void wake() {
    if (!running) return;
    _woken = DateTime.now();
    _ch.invokeMethod('wake').catchError((_) => null);
  }
}
