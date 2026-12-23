import 'package:flutter/material.dart';

import 'package:intl/intl.dart';

import '../main.dart';
import '../models/live_feed.dart';
import '../models/situation.dart';
import '../services/app_controller.dart';
import 'teach_dialog.dart';

class MonitorScreen extends StatelessWidget {
  const MonitorScreen({super.key, required this.c});
  final AppController c;

  @override
  Widget build(BuildContext context) {
    final r = c.reading;
    final same = c.active != null && r != null && c.active!.title == r.title;
    return Column(children: [
      Expanded(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 16),
          children: [
            Row(
              children: [
                const Expanded(
                  child: Text('Sound Aware', style: TextStyle(fontSize: 24, fontWeight: FontWeight.w700)),
                ),
                _Mode(c: c),
              ],
            ),
            const SizedBox(height: 14),
            if (c.error != null) _Notice(c.error!),
            if (c.listening && c.micTaken)
              const _Notice('No sound is reaching the app. Another app may be using the microphone, or it is switched off.'),
            if (c.active != null) ...[_AlertCard(a: c.active!, onDismiss: c.dismiss), const SizedBox(height: 14)],
            // The alert already says it: leave the room to the words being spoken.
            if (!same) ...[_SituationPanel(c: c, r: r), const SizedBox(height: 18)],
            _Live(c: c),
            const SizedBox(height: 24),
            if (r != null) _Evidence(r: r),
            if (!c.captions.supported) ...[const SizedBox(height: 16), _Captions(c: c)],
          ],
        ),
      ),
      Padding(
        padding: const EdgeInsets.fromLTRB(20, 8, 20, 10),
        child: Row(children: [
          Expanded(
            child: FilledButton.icon(
              onPressed: c.engine == null || c.captioning ? null : c.toggle,
              style: FilledButton.styleFrom(
                backgroundColor: c.listening ? ink : blue,
                minimumSize: const Size.fromHeight(58),
                textStyle: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
              ),
              icon: Icon(c.listening ? Icons.stop : Icons.mic),
              label: Text(c.listening ? 'Stop listening' : 'Start listening'),
            ),
          ),
          if (r != null) ...[
            const SizedBox(width: 10),
            OutlinedButton(
              onPressed: () => _teach(context),
              style: OutlinedButton.styleFrom(minimumSize: const Size(0, 58), foregroundColor: blue),
              child: const Text('Name this\nsound', textAlign: TextAlign.center),
            ),
          ],
        ]),
      ),
    ]);
  }

  void _teach(BuildContext context) {
    final e = c.engine?.example();
    if (e == null) return;
    showDialog<void>(
        context: context, builder: (_) => TeachDialog(c: c, example: e, suggestion: c.reading?.taught?.en ?? ''));
  }
}

/// What people say and what else is happening, newest first.
class _Live extends StatelessWidget {
  const _Live({required this.c});
  final AppController c;
  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: c.feed,
        builder: (_, __) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Live', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
          const SizedBox(height: 4),
          if (c.captionNote != null)
            Padding(padding: const EdgeInsets.only(bottom: 8), child: Text(c.captionNote!, style: const TextStyle(fontSize: 15))),
          if (c.feed.items.isEmpty)
            Text(
                c.reading?.speaking ?? false
                    ? 'Someone is speaking'
                    : 'Words people say and new sounds will appear here.',
                style: const TextStyle(fontSize: 16)),
          for (final (i, x) in c.feed.items.take(12).indexed) _FeedRow(x, newest: i == 0),
        ]),
      );
}

class _FeedRow extends StatelessWidget {
  const _FeedRow(this.x, {required this.newest});
  final FeedItem x;
  final bool newest;
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 7),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Padding(
            padding: const EdgeInsets.only(top: 3),
            child: Icon(
              switch (x.kind) {
                FeedKind.speech || FeedKind.word => Icons.forum_outlined,
                FeedKind.sound => Icons.hearing,
                FeedKind.situation => Icons.priority_high,
              },
              color: x.color,
              size: 22,
              semanticLabel: x.urgency == Urgency.critical ? 'Emergency' : null,
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(x.done ? x.text : '${x.text} …',
                  style: TextStyle(
                      color: x.color,
                      fontSize: newest ? 24 : 18,
                      height: 1.35,
                      fontWeight: x.urgency == Urgency.critical || newest ? FontWeight.w700 : FontWeight.w500)),
              if (x.detail.isNotEmpty) Text(x.detail, style: TextStyle(color: x.color, fontSize: 15)),
            ]),
          ),
          const SizedBox(width: 8),
          Text(DateFormat('HH:mm:ss').format(x.time), style: const TextStyle(fontSize: 13)),
        ]),
      );
}

class _Mode extends StatelessWidget {
  const _Mode({required this.c});
  final AppController c;
  @override
  Widget build(BuildContext context) {
    final on = c.online.active && c.online.reachable;
    return Row(mainAxisSize: MainAxisSize.min, children: [
      Icon(on ? Icons.cloud_done_outlined : Icons.phone_android, size: 18, color: blue),
      const SizedBox(width: 6),
      Text(on ? 'Phone + server' : 'On this phone', style: const TextStyle(color: blue, fontWeight: FontWeight.w600)),
    ]);
  }
}

class _Notice extends StatelessWidget {
  const _Notice(this.text);
  final String text;
  @override
  Widget build(BuildContext context) => Container(
        margin: const EdgeInsets.only(bottom: 16),
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(border: Border.all(color: ink), borderRadius: BorderRadius.circular(12)),
        child: Row(children: [
          const Icon(Icons.info_outline),
          const SizedBox(width: 12),
          Expanded(child: Text(text, style: const TextStyle(fontSize: 16))),
        ]),
      );
}

class _AlertCard extends StatelessWidget {
  const _AlertCard({required this.a, required this.onDismiss});
  final AlertRecord a;
  final VoidCallback onDismiss;
  @override
  Widget build(BuildContext context) {
    final fg = a.urgency.foreground;
    return Semantics(
      liveRegion: true,
      child: Container(
        padding: const EdgeInsets.all(20),
        decoration: BoxDecoration(
            color: a.urgency.background,
            borderRadius: BorderRadius.circular(16),
            border: a.urgency == Urgency.critical ? Border.all(color: emergencyRed, width: 3) : null),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Icon(a.situation.icon, color: fg, size: 44),
            const SizedBox(width: 14),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(a.urgency.label, style: TextStyle(color: fg, fontSize: 16, fontWeight: FontWeight.w600)),
                Text(a.title,
                    style: TextStyle(color: fg, fontSize: 26, height: 1.15, fontWeight: FontWeight.w800)),
              ]),
            ),
          ]),
          const SizedBox(height: 10),
          if (a.sinhala.isNotEmpty) Text(a.sinhala, style: TextStyle(color: fg, fontSize: 18)),
          for (final x in a.reasons)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(x, style: TextStyle(color: fg, fontSize: 15)),
            ),
          const SizedBox(height: 14),
          OutlinedButton(
            onPressed: onDismiss,
            style: OutlinedButton.styleFrom(
                foregroundColor: fg, side: BorderSide(color: fg), minimumSize: const Size.fromHeight(48)),
            child: const Text('I have seen this', style: TextStyle(fontSize: 16)),
          ),
        ]),
      ),
    );
  }
}

class _SituationPanel extends StatelessWidget {
  const _SituationPanel({required this.c, required this.r});
  final AppController c;
  final Reading? r;
  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.all(20),
        decoration: BoxDecoration(color: mist, borderRadius: BorderRadius.circular(16)),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(
            !c.listening
                ? (c.engine == null && c.error == null ? 'Loading sound models' : 'Not listening')
                : r == null
                    ? 'Listening'
                    : 'Right now',
            style: const TextStyle(color: blue, fontSize: 15, fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 6),
          Text(
            r?.title ?? (c.listening ? 'Getting to know the surroundings' : 'Press start to hear what is around you'),
            style: TextStyle(color: r?.color, fontSize: 24, height: 1.2, fontWeight: FontWeight.w700),
          ),
          if (r != null)
            Text(
                [
                  if (r!.sinhala.isNotEmpty) r!.sinhala,
                  if (r!.isOpenSet) 'best guess' else '${(r!.confidence * 100).round()}% sure',
                  if (r!.checkedOnline) 'checked online',
                ].join('  ·  '),
                style: TextStyle(color: r!.color, fontSize: 16)),
          const SizedBox(height: 10),
          SizedBox(
            height: 44,
            width: double.infinity,
            child: ValueListenableBuilder(
              valueListenable: c.levels,
              builder: (_, v, __) => CustomPaint(painter: _LevelPainter(v)),
            ),
          ),
        ]),
      );
}

/// Real microphone level; it is flat when it is quiet.
class _LevelPainter extends CustomPainter {
  _LevelPainter(this.v);
  final List<double> v;
  @override
  void paint(Canvas canvas, Size s) {
    final w = s.width / v.length;
    final p = Paint()..color = blue;
    for (var i = 0; i < v.length; i++) {
      final h = 4 + v[i] * (s.height - 4);
      canvas.drawRRect(
          RRect.fromRectAndRadius(
              Rect.fromLTWH(i * w + w * .2, (s.height - h) / 2, w * .6, h), const Radius.circular(4)),
          p);
    }
  }

  @override
  bool shouldRepaint(_LevelPainter o) => o.v != v;
}

class _Evidence extends StatelessWidget {
  const _Evidence({required this.r});
  final Reading r;
  @override
  Widget build(BuildContext context) {
    final p = r.urgencyProbs;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const Text('Why', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
      const SizedBox(height: 8),
      if (r.reasons.isEmpty) const Text('Nothing unusual heard.', style: TextStyle(fontSize: 16)),
      for (final x in r.reasons)
        Padding(padding: const EdgeInsets.only(bottom: 6), child: Text(x, style: const TextStyle(fontSize: 16))),
      const SizedBox(height: 10),
      _Bar('Emergency', p[3]),
      if (r.voiceStress != null) _Bar('Voice stress', r.voiceStress!),
      if (r.pitchHz != null || r.syllableRate != null)
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Text(
            [
              if (r.pitchHz != null) 'Pitch ${r.pitchHz!.round()} Hz',
              if (r.syllableRate != null) 'Speed ${r.syllableRate!.toStringAsFixed(1)} beats/s',
            ].join('  ·  '),
            style: const TextStyle(fontSize: 15),
          ),
        ),
    ]);
  }
}

class _Bar extends StatelessWidget {
  const _Bar(this.name, this.v);
  final String name;
  final double v;
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Row(children: [
          SizedBox(width: 104, child: Text(name, style: const TextStyle(fontSize: 15))),
          Expanded(
            child: ClipRRect(
              borderRadius: BorderRadius.circular(5),
              child: LinearProgressIndicator(
                  value: v, minHeight: 10, color: v > .6 ? emergencyRed : blue, backgroundColor: const Color(0xFFDCE8FF)),
            ),
          ),
          SizedBox(width: 48, child: Text('${(v * 100).round()}%', textAlign: TextAlign.end)),
        ]),
      );
}

class _Captions extends StatelessWidget {
  const _Captions({required this.c});
  final AppController c;
  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        OutlinedButton.icon(
          onPressed: c.toggleCaptions,
          style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(50), foregroundColor: blue),
          icon: const Icon(Icons.closed_caption_outlined),
          label: Text(c.captioning ? 'Stop captions' : 'Show Sinhala captions'),
        ),
        const SizedBox(height: 8),
        Text(
          c.captioning
              ? (c.caption.isEmpty ? 'Listening for speech. Sound alerts are paused.' : c.caption)
              : c.caption.isNotEmpty
                  ? c.caption
                  : 'Captions pause sound alerts for up to a minute.',
          style: TextStyle(fontSize: c.caption.isEmpty ? 14 : 20),
        ),
      ]);
}
