import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../models/situation.dart';

/// Optional second opinion from the Python server (larger ensemble). Never required: any
/// failure returns null and the phone's own result stands.
class OnlineService {
  OnlineService([http.Client? client]) : _client = client ?? http.Client();
  final http.Client _client;
  String url = '';
  bool enabled = false;
  bool reachable = false;

  bool get active => enabled && url.isNotEmpty;

  Future<bool> ping() async {
    try {
      final r = await _client.get(Uri.parse('$url/health')).timeout(const Duration(seconds: 3));
      reachable = r.statusCode == 200;
    } catch (_) {
      reachable = false;
    }
    return reachable;
  }

  Future<({List<double> situation, List<double> urgency})?> analyse(Uint8List pcm16) async {
    if (!active) return null;
    try {
      final r = await _client
          .post(Uri.parse('$url/analyse'), headers: {'content-type': 'application/octet-stream'}, body: pcm16)
          .timeout(const Duration(seconds: 3));
      if (r.statusCode != 200) throw http.ClientException('status ${r.statusCode}');
      final j = jsonDecode(r.body) as Map<String, dynamic>;
      List<double> d(String k) => [for (final x in j[k] as List) (x as num).toDouble()];
      final s = d('situation'), u = d('urgency');
      if (s.length != Situation.values.length || u.length != Urgency.values.length) {
        throw const FormatException('shape');
      }
      reachable = true;
      return (situation: s, urgency: u);
    } catch (_) {
      reachable = false;
      return null;
    }
  }
}
