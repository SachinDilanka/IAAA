import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:vibration/vibration.dart';

import '../models/situation.dart';
import 'watch_service.dart';

/// Vibration patterns are different in rhythm, not only in strength, so they can be told
/// apart by feel. Values: wait, vibrate, wait, vibrate ... in ms.
const vibrationPatterns = <Urgency, List<int>>{
  Urgency.notice: [0, 250],
  Urgency.warning: [0, 450, 200, 450, 200, 450],
  Urgency.critical: [0, 900, 120, 900, 120, 900, 120, 200, 80, 200, 80, 200, 120, 1200],
};
const _strength = {Urgency.notice: 110, Urgency.warning: 190, Urgency.critical: 255};

/// How many times the notification is re-sent. The Yesido IO39 mirrors phone notifications and
/// chooses its own buzz, so repetition is the only priority signal that reaches the wrist.
const watchRepeats = {Urgency.notice: 1, Urgency.warning: 2, Urgency.critical: 4};

class AlertService {
  AlertService(this.watch);

  final WatchService watch;
  final _notifications = FlutterLocalNotificationsPlugin();
  static const _torch = MethodChannel('com.deafalert.app/flashlight');
  final _timers = <Timer>[];
  bool _amplitude = false;
  bool flash = true;
  bool vibrate = true;
  bool watchMirror = true;

  Future<void> init() async {
    await _notifications.initialize(
        const InitializationSettings(android: AndroidInitializationSettings('@mipmap/ic_launcher')));
    final android = _notifications
        .resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>();
    await android?.requestNotificationsPermission();
    for (final u in [Urgency.notice, Urgency.warning, Urgency.critical]) {
      await android?.createNotificationChannel(AndroidNotificationChannel(
        'situation_${u.name}',
        '${u.label} alerts',
        importance: u == Urgency.notice ? Importance.high : Importance.max,
        // The phone buzz is produced by [_vibrate]; the channel stays silent on the phone.
        enableVibration: false,
        playSound: false,
      ));
    }
    try {
      _amplitude = await Vibration.hasAmplitudeControl();
    } catch (_) {}
  }

  Future<void> alert(Reading r) async {
    stop();
    if (vibrate) unawaited(_vibrate(r.urgency));
    if (flash) {
      unawaited(_torch
          .invokeMethod('flashPattern', {'pattern': vibrationPatterns[r.urgency]!.skip(1).toList()})
          .catchError((_) => null));
    }
    unawaited(watch.sendImmediateAlert(r.urgency));
    final n = watchMirror ? watchRepeats[r.urgency]! : 1;
    for (var i = 0; i < n; i++) {
      _timers.add(Timer(Duration(milliseconds: 2500 * i), () => _notify(r, i)));
    }
  }

  void stop() {
    for (final t in _timers) {
      t.cancel();
    }
    _timers.clear();
    Vibration.cancel();
    _torch.invokeMethod('turnOff').catchError((_) => null);
  }

  Future<void> _vibrate(Urgency u) async {
    final p = vibrationPatterns[u]!;
    try {
      await Vibration.vibrate(
        pattern: p,
        intensities: _amplitude ? [for (var i = 0; i < p.length; i++) i.isOdd ? _strength[u]! : 0] : const [],
      );
    } catch (_) {
      await HapticFeedback.heavyImpact();
    }
  }

  Future<void> _notify(Reading r, int i) => _notifications.show(
        // A fresh id each time, otherwise watches treat it as a silent update.
        r.title.hashCode % 100000 * 10 + i,
        '${r.urgency.label.toUpperCase()}: ${r.title}',
        '${r.sinhala}. ${r.reasons.take(2).join('. ')}',
        NotificationDetails(
          android: AndroidNotificationDetails(
            'situation_${r.urgency.name}',
            '${r.urgency.label} alerts',
            importance: Importance.max,
            priority: Priority.max,
            category: AndroidNotificationCategory.alarm,
            visibility: NotificationVisibility.public,
            fullScreenIntent: r.urgency == Urgency.critical,
            color: r.urgency == Urgency.critical ? emergencyRed : const Color(0xFF1557D6),
          ),
        ),
      );
}
