import 'package:flutter/material.dart';

/// Priority of an alert. Order matters: it is the model's urgency output.
enum Urgency { none, notice, warning, critical }

extension UrgencyStyle on Urgency {
  String get label => const ['No alert', 'Notice', 'Warning', 'Emergency'][index];

  /// White / blue / black only: darker means more urgent.
  Color get background => const [
        Color(0xFFFFFFFF),
        Color(0xFFE3EEFF),
        Color(0xFF1557D6),
        Color(0xFF0A0F1A),
      ][index];
  Color get foreground => index >= 2 ? Colors.white : const Color(0xFF0A0F1A);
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

  /// Plain-language evidence for the decision.
  List<String> get reasons => [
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
  AlertRecord(this.time, this.situation, this.urgency, this.confidence, this.reasons);

  final DateTime time;
  final Situation situation;
  final Urgency urgency;
  final double confidence;
  final List<String> reasons;

  Map<String, dynamic> toJson() => {
        't': time.toIso8601String(),
        's': situation.name,
        'u': urgency.name,
        'c': confidence,
        'r': reasons,
      };

  static AlertRecord fromJson(Map<String, dynamic> j) => AlertRecord(
        DateTime.parse(j['t'] as String),
        Situation.values.byName(j['s'] as String),
        Urgency.values.byName(j['u'] as String),
        (j['c'] as num).toDouble(),
        (j['r'] as List).cast<String>(),
      );
}
