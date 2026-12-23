import 'package:flutter/material.dart';

import '../models/situation.dart';
import '../services/app_controller.dart';

class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key, required this.c});
  final AppController c;
  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  late final _url = TextEditingController(text: widget.c.online.url);
  String? _status;

  @override
  void dispose() {
    _url.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.c;
    Widget sw(String t, String s, bool v, String k) => SwitchListTile(
        contentPadding: EdgeInsets.zero,
        title: Text(t, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w600)),
        subtitle: Text(s),
        value: v,
        onChanged: (x) => c.setFlag(k, x));
    return ListView(padding: const EdgeInsets.fromLTRB(20, 16, 20, 24), children: [
      const Text('Settings', style: TextStyle(fontSize: 24, fontWeight: FontWeight.w700)),
      const SizedBox(height: 8),
      sw('Vibrate phone', 'A different rhythm for each level', c.alerts.vibrate, 'vibrate'),
      sw('Flash light', 'Camera light blinks with the vibration', c.alerts.flash, 'flash'),
      sw('Repeat on watch', 'More buzzes for more urgent alerts', c.alerts.watchMirror, 'watch'),
      sw('Notice new sounds', 'A light buzz for any sound that was not there before', c.noticeNewSounds, 'newSounds'),
      if (c.captions.supported) ...[
        sw('Live captions',
            'Your phone\'s speech service turns speech into text. It may send speech over the internet. This app saves nothing.',
            c.liveCaptions, 'captions'),
        if (c.liveCaptions)
          Wrap(spacing: 8, children: [
            for (final (code, name) in const [('si-LK', 'සිංහල'), ('en-US', 'English'), ('ta-LK', 'தமிழ்')])
              ChoiceChip(
                  label: Text(name),
                  selected: c.captionLanguage == code,
                  onSelected: (_) => c.setCaptionLanguage(code)),
          ]),
      ],
      sw('Second opinion online', 'When unsure, send the last 10 seconds of sound to your server. Alerts work without it.',
          c.online.enabled, 'online'),
      if (c.online.enabled) ...[
        const SizedBox(height: 8),
        TextField(
          controller: _url,
          keyboardType: TextInputType.url,
          decoration: const InputDecoration(
              labelText: 'Server address', hintText: 'http://192.168.1.20:8000', border: OutlineInputBorder()),
        ),
        const SizedBox(height: 10),
        OutlinedButton(
          onPressed: () async {
            final ok = await c.setUrl(_url.text);
            if (mounted) setState(() => _status = ok ? 'Server is ready.' : 'No answer from this address.');
          },
          child: const Text('Save and check'),
        ),
        if (_status != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text(_status!)),
      ],
      const SizedBox(height: 20),
      const Text('Sounds you taught', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
      if (c.taught.isEmpty)
        const Padding(
            padding: EdgeInsets.only(top: 6),
            child: Text('None yet. While listening, press "Name this sound" on the first screen.',
                style: TextStyle(fontSize: 15))),
      for (final t in [...c.taught])
        ListTile(
          contentPadding: EdgeInsets.zero,
          title: Text(t.name),
          subtitle: Text('${t.urgency.label}, ${t.examples.length} ${t.examples.length == 1 ? 'example' : 'examples'}'),
          trailing: IconButton(
              tooltip: 'Forget ${t.name}', onPressed: () => c.forget(t), icon: const Icon(Icons.delete_outline)),
        ),
      const SizedBox(height: 24),
      const Text(
          'This app helps you notice sounds. It can miss an emergency or raise a false alarm, '
          'so do not rely on it alone for your safety.',
          style: TextStyle(fontSize: 15, height: 1.4)),
    ]);
  }
}
