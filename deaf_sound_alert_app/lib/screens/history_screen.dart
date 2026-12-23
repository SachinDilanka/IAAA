import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../main.dart';
import '../models/situation.dart';
import '../services/app_controller.dart';

class HistoryScreen extends StatelessWidget {
  const HistoryScreen({super.key, required this.c});
  final AppController c;

  @override
  Widget build(BuildContext context) => Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 12, 8),
          child: Row(children: [
            const Expanded(child: Text('History', style: TextStyle(fontSize: 24, fontWeight: FontWeight.w700))),
            if (c.history.isNotEmpty) TextButton(onPressed: c.clearHistory, child: const Text('Clear history')),
          ]),
        ),
        Expanded(
          child: c.history.isEmpty
              ? const Center(
                  child: Padding(
                  padding: EdgeInsets.all(32),
                  child: Text('Alerts you receive will be listed here.',
                      textAlign: TextAlign.center, style: TextStyle(fontSize: 17)),
                ))
              : ListView.separated(
                  itemCount: c.history.length,
                  separatorBuilder: (_, __) => const Divider(height: 1, color: Color(0xFFDCE8FF)),
                  itemBuilder: (_, i) {
                    final h = c.history[i];
                    return ListTile(
                      contentPadding: const EdgeInsets.symmetric(horizontal: 20, vertical: 6),
                      leading: Icon(h.situation.icon, color: h.urgency == Urgency.critical ? emergencyRed : blue, size: 30),
                      title: Text(h.title,
                          style: TextStyle(
                              color: h.urgency == Urgency.critical ? emergencyRed : ink,
                              fontWeight: FontWeight.w600,
                              fontSize: 17)),
                      subtitle: Text([h.urgency.label, ...h.reasons].join('. ')),
                      trailing: Text(DateFormat('d MMM\nHH:mm').format(h.time), textAlign: TextAlign.end),
                    );
                  },
                ),
        ),
      ]);
}
