import 'package:flutter/material.dart';

import '../main.dart';
import '../models/situation.dart';
import '../services/alert_service.dart';
import '../services/app_controller.dart';

class WatchScreen extends StatelessWidget {
  const WatchScreen({super.key, required this.c});
  final AppController c;

  @override
  Widget build(BuildContext context) {
    final w = c.watch;
    const body = TextStyle(fontSize: 16, height: 1.4);
    const head = TextStyle(fontSize: 18, fontWeight: FontWeight.w700);
    return ListView(padding: const EdgeInsets.fromLTRB(20, 16, 20, 24), children: [
      const Text('Watch', style: TextStyle(fontSize: 24, fontWeight: FontWeight.w700)),
      const SizedBox(height: 16),
      const Text('Yesido IO39', style: head),
      const SizedBox(height: 6),
      const Text(
          'The watch buzzes when its own app passes on phone notifications. '
          'Pair the watch in the app that came with it, then turn on notifications there for Sound Aware.',
          style: body),
      const SizedBox(height: 20),
      const Text('Feel each alert', style: head),
      const SizedBox(height: 4),
      const Text('Each one also sends a test notification to the watch.', style: body),
      for (final u in [Urgency.notice, Urgency.warning, Urgency.critical])
        ListTile(
          contentPadding: EdgeInsets.zero,
          title: Text(u.label, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w600)),
          subtitle: Text(watchRepeats[u] == 1 ? 'Watch buzzes once' : 'Watch buzzes ${watchRepeats[u]} times'),
          trailing: OutlinedButton(onPressed: () => c.testAlert(u), child: const Text('Try it')),
        ),
      const SizedBox(height: 20),
      const Text('Direct Bluetooth link', style: head),
      const SizedBox(height: 6),
      const Text('Some watches can also be buzzed directly. Connect to check if yours can.', style: body),
      const SizedBox(height: 12),
      if (w.message != null) Padding(padding: const EdgeInsets.only(bottom: 12), child: Text(w.message!, style: body.copyWith(color: blue))),
      if (w.connected)
        OutlinedButton(onPressed: w.disconnect, child: Text('Disconnect ${w.device?.platformName ?? 'watch'}'))
      else
        OutlinedButton.icon(
          onPressed: w.scanning ? null : w.scan,
          icon: const Icon(Icons.bluetooth_searching),
          label: Text(w.scanning ? 'Looking for watches' : 'Find watch'),
        ),
      if (!w.connected)
        for (final r in w.found)
          ListTile(
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.watch_outlined, color: blue),
            title: Text(r.device.platformName),
            trailing: TextButton(onPressed: () => w.connect(r.device), child: const Text('Connect')),
          ),
    ]);
  }
}
