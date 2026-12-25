import 'package:flutter/material.dart';

const emergencyRed = Color(0xFFC4161C);
const conversationGreen = Color(0xFF0B7A3B);

/// Priority of an alert. Order matters: it is the model's urgency output.
enum Urgency { none, notice, warning, critical }

extension UrgencyStyle on Urgency {
  String get label => const ['No alert', 'Notice', 'Warning', 'Emergency'][index];

  Urgency atLeast(Urgency o) => index >= o.index ? this : o;

  /// Red is used for emergencies only.
  Color get background => const [
        Color(0xFFFFFFFF),
        Color(0xFFE3EEFF),
        Color(0xFF1557D6),
        Color(0xFFFFFFFF),
      ][index];
  Color get foreground => switch (this) {
        Urgency.critical => emergencyRed,
        Urgency.warning => Colors.white,
        _ => const Color(0xFF0A0F1A),
      };
}

/// Situations, in the order of the context model's output.
enum Situation { ambient, conversation, distress, fire, medical, roadDanger, baby, animal }

extension SituationText on Situation {
  String get title => const [
        'Background sounds',
        'Normal conversation',
        'Someone needs help',
        'Fire emergency',
        'Ambulance / medical emergency',
        'Danger on the road',
        'Baby is crying',
        'Dog barking',
      ][index];

  String get sinhala => const [
        'පසුබිම් ශබ්ද',
        'සාමාන්‍ය කතාබහක්',
        'කෙනෙකුට උදව් අවශ්‍යයි',
        'ගිනි අනතුරක්',
        'ගිලන් රථය / හදිසි වෛද්‍ය අවස්ථාවක්',
        'මාර්ගයේ අනතුරක්',
        'ළදරුවා හඬනවා',
        'බල්ලෙක් බුරනවා',
      ][index];

  IconData get icon => const [
        Icons.graphic_eq,
        Icons.forum_outlined,
        Icons.sos,
        Icons.local_fire_department,
        Icons.medical_services,
        Icons.directions_car,
        Icons.child_care,
        Icons.pets,
      ][index];
}

/// Display names for the event model (words are captions, never the alert trigger).
const eventNames = <String, String>{
  'udaw': 'උදව් (help)',
  'beraganna': 'බේරගන්න (save me)',
  'ginnak': 'ගින්නක් (fire)',
  'anathurak': 'අනතුරක් (danger)',
  'karadarayak': 'කරදරයක් (trouble)',
  'balagena': 'බලාගෙන (watch out)',
  'ehata_wenna': 'එහාට වෙන්න (move aside)',
  'parissamin': 'පරිස්සමින් (carefully)',
  'speech': 'Speech',
  'ambulance': 'Ambulance siren',
  'firetruck': 'Fire engine siren',
  'horn': 'Vehicle horn',
  'baby_cry': 'Baby crying',
  'dog_bark': 'Dog barking',
  'road_traffic': 'Traffic',
};
const keywordKeys = {
  'udaw', 'beraganna', 'ginnak', 'anathurak', 'karadarayak', 'balagena', 'ehata_wenna', 'parissamin',
};

/// A sound named by the open-set layer or by the user.
class NamedSound {
  const NamedSound(this.id, this.en, this.si, this.score);
  final String id, en, si;
  final double score;
}

/// One reading of the situation, made every 0.48 s from the last ~10 s of sound.
class Reading {
  const Reading({
    required this.situation,
    required this.urgency,
    required this.confidence,
    required this.situationProbs,
    required this.urgencyProbs,
    this.heard = const [],
    this.word,
    this.voiceStress,
    this.pitchHz,
    this.syllableRate,
    this.levelTrend = 0,
    this.checkedOnline = false,
    this.floor = Urgency.none,
    this.sounds = const [],
    this.newSound,
    this.taught,
    this.taughtUrgency = Urgency.none,
    this.speaking = false,
  });

  final Situation situation;
  final Urgency urgency;
  final double confidence;
  final List<double> situationProbs;
  final List<double> urgencyProbs;
  final List<String> heard;
  final String? word;

  /// 0..1, null when nobody is speaking.
  final double? voiceStress;
  final double? pitchHz;
  final double? syllableRate;

  /// dB change between the first and second half of the context memory.
  final double levelTrend;
  final bool checkedOnline;

  /// Lowest urgency allowed by the safety floor, a new sound or a taught sound.
  final Urgency floor;
  final List<NamedSound> sounds;
  final NamedSound? newSound;
  final NamedSound? taught;
  final Urgency taughtUrgency;
  final bool speaking;

  /// The same moment with the server's view mixed in.
  Reading withOpinion({
    required Situation situation,
    required Urgency urgency,
    required double confidence,
    required List<double> situationProbs,
    required List<double> urgencyProbs,
  }) =>
      Reading(
        situation: situation,
        urgency: urgency,
        confidence: confidence,
        situationProbs: situationProbs,
        urgencyProbs: urgencyProbs,
        heard: heard,
        word: word,
        voiceStress: voiceStress,
        pitchHz: pitchHz,
        syllableRate: syllableRate,
        levelTrend: levelTrend,
        checkedOnline: true,
        floor: floor,
        sounds: sounds,
        newSound: newSound,
        taught: taught,
        taughtUrgency: taughtUrgency,
        speaking: speaking,
      );

  /// The context model must pick one of eight. Do not say "conversation" when nobody speaks, nor
  /// name a danger while the model itself sees no urgency.
  Situation get _shown {
    const danger = {Situation.distress, Situation.fire, Situation.medical, Situation.roadDanger};
    final quietDanger = urgency == Urgency.none && danger.contains(situation);
    if (quietDanger) return speaking ? Situation.conversation : Situation.ambient;
    return situation == Situation.conversation && !speaking && sounds.isNotEmpty ? Situation.ambient : situation;
  }

  /// What the open-set layer adds when the trained situations do not describe the moment.
  NamedSound? get _named {
    if (taught != null && taughtUrgency.index >= urgency.index) return taught;
    if (urgency.index >= Urgency.warning.index) return null;
    if (newSound != null) return newSound;
    final vague = _shown == Situation.ambient || _shown != situation;
    return vague && sounds.isNotEmpty ? sounds.first : null;
  }

  /// One strained or angry voice is not yet a call for help, so it is not announced as one.
  bool get _raisedVoice => _shown == Situation.distress && urgency != Urgency.critical;

  String get title => _named?.en ?? (_raisedVoice ? 'A raised voice nearby' : _shown.title);
  String get sinhala => _named?.si ?? (_raisedVoice ? 'අසලින් උස් වූ කටහඬක්' : _shown.sinhala);
  bool get isOpenSet => _named != null;
  IconData get icon => _named == null
      ? _shown.icon
      : _named == taught
          ? Icons.bookmark
          : Icons.hearing;

  /// Green for ordinary conversation, red for an emergency.
  Color get color => urgency == Urgency.critical
      ? emergencyRed
      : !isOpenSet && _shown == Situation.conversation
          ? conversationGreen
          : const Color(0xFF0A0F1A);

  /// Plain-language evidence for the decision.
  List<String> get reasons => [
        if (taught != null) 'You taught the app this sound: ${taught!.en}',
        if (newSound != null) 'New here: ${newSound!.en}',
        if (word != null) 'Heard the word ${eventNames[word] ?? word}',
        if (heard.isNotEmpty) 'Sounds like: ${heard.join(', ')}',
        if (voiceStress != null)
          voiceStress! > .65
              ? 'The voice sounds stressed'
              : voiceStress! < .35
                  ? 'The voice sounds calm'
                  : 'The voice is slightly raised',
        if (levelTrend > 5) 'Getting louder' else if (levelTrend < -5) 'Fading away',
      ];
}

class AlertRecord {
  AlertRecord(this.time, this.situation, this.urgency, this.confidence, this.reasons, {String? title, String? sinhala})
      : title = title ?? situation.title,
        sinhala = sinhala ?? situation.sinhala;

  final DateTime time;
  final Situation situation;
  final Urgency urgency;
  final double confidence;
  final List<String> reasons;
  final String title, sinhala;

  Map<String, dynamic> toJson() => {
        't': time.toIso8601String(),
        's': situation.name,
        'u': urgency.name,
        'c': confidence,
        'r': reasons,
        'n': title,
        'l': sinhala,
      };

  static AlertRecord fromJson(Map<String, dynamic> j) => AlertRecord(
        DateTime.parse(j['t'] as String),
        Situation.values.byName(j['s'] as String),
        Urgency.values.byName(j['u'] as String),
        (j['c'] as num).toDouble(),
        (j['r'] as List).cast<String>(),
        title: j['n'] as String?,
        sinhala: j['l'] as String?,
      );
}
