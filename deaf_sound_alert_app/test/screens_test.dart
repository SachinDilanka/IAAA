import 'package:deaf_sound_alert_app/main.dart';
import 'package:deaf_sound_alert_app/models/situation.dart';
import 'package:deaf_sound_alert_app/services/app_controller.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  Future<void> show(WidgetTester t, AppController c) async {
    t.view.physicalSize = const Size(720, 1520); // small phone
    t.view.devicePixelRatio = 2;
    addTearDown(t.view.reset);
    await t.pumpWidget(MaterialApp(theme: appTheme(), home: Home(c: c)));
  }

  testWidgets('every tab opens on a small phone', (t) async {
    await show(t, AppController());
    for (final (tab, text) in [('History', 'Alerts you receive will be listed here.'), ('Watch', 'Yesido IO39'), ('Settings', 'Vibrate phone')]) {
      await t.tap(find.text(tab).last);
      await t.pump(const Duration(milliseconds: 400));
      expect(find.text(text), findsOneWidget);
      expect(t.takeException(), isNull);
    }
  });

  testWidgets('an emergency shows what, how urgent and why', (t) async {
    final c = AppController()
      ..active = AlertRecord(DateTime(2026), Situation.medical, Urgency.critical, .9,
          const ['Sounds like: Siren, Emergency vehicle', 'Getting louder']);
    await show(t, c);
    expect(find.text('Emergency'), findsOneWidget);
    expect(find.text('Ambulance / medical emergency'), findsOneWidget);
    expect(find.text('Getting louder'), findsOneWidget);
    expect(t.takeException(), isNull);
  });
}
