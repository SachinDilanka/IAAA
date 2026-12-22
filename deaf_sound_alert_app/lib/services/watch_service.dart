import 'package:flutter/foundation.dart';
import 'package:flutter_blue_plus/flutter_blue_plus.dart';
import 'package:permission_handler/permission_handler.dart';

import '../models/situation.dart';

/// Watch link. State shown to the user is always the real one.
///
/// Route 1 (works with any watch, incl. Yesido IO39): the watch's own companion app mirrors
///   this app's notifications.
/// Route 2 (only if the watch exposes it): the standard Bluetooth Immediate Alert Service
///   (0x1802 / 0x2A06), which takes a level 0-2 and buzzes directly.
class WatchService extends ChangeNotifier {
  BluetoothDevice? device;
  BluetoothCharacteristic? _alert;
  bool connected = false;
  bool scanning = false;
  String? message;
  List<ScanResult> found = [];

  bool get directAlerts => connected && _alert != null;

  Future<void> scan() async {
    message = null;
    try {
      await [Permission.bluetoothScan, Permission.bluetoothConnect].request();
      if (!await FlutterBluePlus.isSupported) {
        message = 'This phone has no Bluetooth LE.';
        return;
      }
      scanning = true;
      notifyListeners();
      final sub = FlutterBluePlus.onScanResults.listen((r) {
        found = r.where((x) => x.device.platformName.isNotEmpty).toList();
        notifyListeners();
      });
      await FlutterBluePlus.startScan(timeout: const Duration(seconds: 8));
      await FlutterBluePlus.isScanning.where((s) => !s).first;
      await sub.cancel();
      if (found.isEmpty) message = 'No watch found. Is it awake and near the phone?';
    } catch (_) {
      message = 'Could not scan. Turn Bluetooth on and allow Nearby devices.';
    } finally {
      scanning = false;
      notifyListeners();
    }
  }

  Future<void> connect(BluetoothDevice d) async {
    message = null;
    try {
      await d.connect(timeout: const Duration(seconds: 10));
      d.connectionState.listen((s) {
        connected = s == BluetoothConnectionState.connected;
        if (!connected) _alert = null;
        notifyListeners();
      });
      device = d;
      connected = true;
      for (final s in await d.discoverServices()) {
        for (final c in s.characteristics) {
          if (c.uuid == Guid('2a06') && s.uuid == Guid('1802')) _alert = c;
        }
      }
      message = _alert != null
          ? 'Connected. This watch accepts direct alerts.'
          : 'Connected, but this watch only buzzes through its own app\'s notifications.';
    } catch (_) {
      connected = false;
      message = 'Could not connect to ${d.platformName}.';
    }
    notifyListeners();
  }

  Future<void> disconnect() async {
    await device?.disconnect();
    device = null;
    _alert = null;
    connected = false;
    notifyListeners();
  }

  Future<void> sendImmediateAlert(Urgency u) async {
    final c = _alert;
    if (!connected || c == null) return;
    try {
      await c.write([u == Urgency.critical ? 2 : 1], withoutResponse: c.properties.writeWithoutResponse);
    } catch (_) {
      // The mirrored notification is still sent.
    }
  }
}
