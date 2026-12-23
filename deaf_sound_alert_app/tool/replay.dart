// Test build only: plays a WAV file through the real app instead of the microphone.
//   flutter build apk --release --target-platform android-x64 -t tool/replay.dart
//   adb push clip.wav /sdcard/Android/data/com.deafalert.app.deaf_sound_alert_app/files/replay.wav
// ignore_for_file: avoid_print
import 'dart:async';
import 'dart:io';

import 'package:deaf_sound_alert_app/main.dart';
import 'package:deaf_sound_alert_app/services/app_controller.dart';
import 'package:flutter/material.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final c = AppController();
  runApp(SoundAwareApp(controller: c));
  await c.init();
  print('REPLAY captions supported ${c.captions.supported} error ${c.error}');
  final bytes = await File('/sdcard/Android/data/com.deafalert.app.deaf_sound_alert_app/files/replay.wav').readAsBytes();
  const block = 3200; // 0.1 s
  final clock = Stopwatch();
  var at = 44;
  final out = StreamController<List<int>>();
  await c.start(source: out.stream.map((b) => b as dynamic));
  clock.start();
  var last = '';
  Timer.periodic(const Duration(milliseconds: 50), (t) {
    while (at + block <= bytes.length && (at - 44) / 32000 < clock.elapsedMilliseconds / 1000) {
      out.add(bytes.sublist(at, at + block));
      at += block;
    }
    final r = c.reading;
    final f = c.feed.items.isEmpty ? '' : '${c.feed.items.first.kind.name}: ${c.feed.items.first.text}';
    final s = '${r?.title} | ${r?.urgency.name} | $f | ${c.captionNote ?? ''}';
    if (s != last) print('REPLAY ${(clock.elapsedMilliseconds / 1000).toStringAsFixed(1)} s | $s');
    last = s;
    if (at + block > bytes.length) t.cancel();
  });
}
