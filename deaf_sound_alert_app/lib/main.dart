import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'screens/history_screen.dart';
import 'screens/monitor_screen.dart';
import 'screens/settings_screen.dart';
import 'screens/watch_screen.dart';
import 'services/app_controller.dart';

const blue = Color(0xFF1557D6);
const ink = Color(0xFF0A0F1A);
const mist = Color(0xFFF1F6FF);

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  SystemChrome.setSystemUIOverlayStyle(SystemUiOverlayStyle.dark);
  runApp(SoundAwareApp(controller: AppController()..init()));
}

ThemeData appTheme() {
  final scheme = ColorScheme.fromSeed(seedColor: blue).copyWith(
    primary: blue,
    onPrimary: Colors.white,
    surface: Colors.white,
    onSurface: ink,
    surfaceContainerHighest: mist,
    error: ink,
  );
  return ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    scaffoldBackgroundColor: Colors.white,
    fontFamilyFallback: const ['NotoSansSinhala'],
    appBarTheme: const AppBarTheme(
      backgroundColor: Colors.white,
      foregroundColor: ink,
      surfaceTintColor: Colors.white,
      titleTextStyle: TextStyle(color: ink, fontSize: 24, fontWeight: FontWeight.w700),
    ),
    navigationBarTheme: const NavigationBarThemeData(
      backgroundColor: Colors.white,
      indicatorColor: Color(0xFFD9E7FF),
    ),
  );
}

class SoundAwareApp extends StatelessWidget {
  const SoundAwareApp({super.key, required this.controller});
  final AppController controller;

  @override
  Widget build(BuildContext context) =>
      MaterialApp(title: 'Sound Aware', debugShowCheckedModeBanner: false, theme: appTheme(), home: Home(c: controller));
}

class Home extends StatefulWidget {
  const Home({super.key, required this.c});
  final AppController c;
  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> {
  int _tab = 0;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: widget.c,
        builder: (context, _) => Scaffold(
          body: SafeArea(
            child: [
              MonitorScreen(c: widget.c),
              HistoryScreen(c: widget.c),
              WatchScreen(c: widget.c),
              SettingsScreen(c: widget.c),
            ][_tab],
          ),
          bottomNavigationBar: NavigationBar(
            selectedIndex: _tab,
            onDestinationSelected: (i) => setState(() => _tab = i),
            destinations: const [
              NavigationDestination(icon: Icon(Icons.hearing), label: 'Listen'),
              NavigationDestination(icon: Icon(Icons.history), label: 'History'),
              NavigationDestination(icon: Icon(Icons.watch_outlined), label: 'Watch'),
              NavigationDestination(icon: Icon(Icons.settings_outlined), label: 'Settings'),
            ],
          ),
        ),
      );
}
