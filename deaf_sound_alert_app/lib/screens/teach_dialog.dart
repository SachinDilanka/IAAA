import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../models/situation.dart';
import '../services/app_controller.dart';

/// Names the sound that was just heard. [example] is taken before the dialog opens.
class TeachDialog extends StatefulWidget {
  const TeachDialog({super.key, required this.c, required this.example, this.suggestion = ''});
  final AppController c;
  final Float32List example;
  final String suggestion;
  @override
  State<TeachDialog> createState() => _TeachDialogState();
}

class _TeachDialogState extends State<TeachDialog> {
  late final _name = TextEditingController(text: widget.suggestion);
  Urgency _urgency = Urgency.notice;

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        backgroundColor: Colors.white,
        title: const Text('Name this sound'),
        content: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('The app remembers the loudest sound of the last 10 seconds. '
                'Teach the same name three times for better results.'),
            const SizedBox(height: 14),
            TextField(
              controller: _name,
              autofocus: true,
              maxLength: 40,
              onChanged: (_) => setState(() {}),
              decoration: const InputDecoration(labelText: 'Name', hintText: 'My doorbell', border: OutlineInputBorder()),
            ),
            const Text('When it is heard again'),
            const SizedBox(height: 8),
            Wrap(spacing: 8, children: [
              for (final u in Urgency.values.skip(1))
                ChoiceChip(
                  label: Text(u.label),
                  selected: _urgency == u,
                  onSelected: (_) => setState(() => _urgency = u),
                ),
            ]),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          FilledButton(
            onPressed: _name.text.trim().isEmpty
                ? null
                : () {
                    widget.c.teach(_name.text.trim(), _urgency, widget.example);
                    Navigator.pop(context);
                  },
            child: const Text('Save sound'),
          ),
        ],
      );
}
