import 'package:flutter/material.dart';

import 'situation.dart';

enum FeedKind { speech, word, sound, situation }

class FeedItem {
  FeedItem(this.time, this.kind, this.text, {this.detail = '', this.urgency = Urgency.none, this.done = true});
  final DateTime time;
  final FeedKind kind;
  String text;
  String detail;
  Urgency urgency;
  bool done;

  /// Speech is green while things are normal; anything said or heard in an emergency is red.
  Color get color => urgency == Urgency.critical
      ? emergencyRed
      : kind == FeedKind.speech || kind == FeedKind.word
          ? conversationGreen
          : const Color(0xFF0A0F1A);
}

/// The running story of what is said and heard, newest first. Kept in memory only.
class LiveFeed extends ChangeNotifier {
  static const maxItems = 60;
  final items = <FeedItem>[];
  final _seen = <String, DateTime>{};
  FeedItem? _line;
  String? _situation;
  Urgency _now = Urgency.none;

  void clear() {
    items.clear();
    _seen.clear();
    _line = null;
    _situation = null;
    _now = Urgency.none;
    notifyListeners();
  }

  void _add(FeedItem i) {
    items.insert(0, i);
    if (items.length > maxItems) items.removeLast();
    notifyListeners();
  }

  void speech(String words, bool isFinal, DateTime now) {
    final text = words.trim();
    if (text.isEmpty) return;
    // The recogniser starts a new sentence without closing the last one: keep the old line.
    if (_line != null && _newSentence(_line!.text, text)) endLine();
    final l = _line;
    if (l == null) {
      _add(_line = FeedItem(now, FeedKind.speech, text, urgency: _now, done: isFinal));
    } else {
      l
        ..text = text
        ..done = isFinal
        ..urgency = l.urgency.atLeast(_now);
      notifyListeners();
    }
    if (isFinal) _line = null;
  }

  static bool _newSentence(String old, String text) =>
      text.length < old.length && text.split(' ').first != old.split(' ').first;

  /// Keeps an unfinished sentence when listening stops.
  void endLine() {
    _line?.done = true;
    _line = null;
    notifyListeners();
  }

  /// [wordCaptions] shows single recognised words when full captions are not running.
  void reading(Reading r, DateTime now, {required bool wordCaptions}) {
    _now = r.urgency;
    final l = _line;
    if (l != null && r.urgency.index > l.urgency.index) {
      l.urgency = r.urgency;
      notifyListeners();
    }
    if (r.urgency.index >= Urgency.warning.index) {
      final key = '${r.title}${r.urgency.name}';
      if (key != _situation) {
        _add(FeedItem(now, FeedKind.situation, r.title, detail: r.sinhala, urgency: r.urgency));
      }
      _situation = key;
    } else {
      _situation = null;
    }
    if (wordCaptions && r.word != null && _fresh('word:${r.word}', now, 4)) {
      _add(FeedItem(now, FeedKind.word, eventNames[r.word] ?? r.word!, detail: 'Word heard', urgency: r.urgency));
    }
    final s = r.taught ?? r.newSound;
    if (s != null && _fresh(s.id == 'other' ? s.en : s.id, now, 20)) {
      _add(FeedItem(now, FeedKind.sound, s.en, detail: s.si, urgency: r.urgency));
    }
  }

  /// True when [key] has not been heard for [seconds]; hearing it again restarts the wait.
  bool _fresh(String key, DateTime now, int seconds) {
    final last = _seen[key];
    _seen[key] = now;
    return last == null || now.difference(last).inSeconds >= seconds;
  }
}
