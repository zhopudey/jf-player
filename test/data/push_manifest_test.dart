import 'package:flutter_test/flutter_test.dart';
import 'package:moonfin/data/services/push_folder_service.dart';

void main() {
  test('parses entries and skips bad ones', () {
    const raw = '''
{"version": 1, "items": [
  {"path": "movies/A (2020)/a.mkv", "itemId": "abc", "size": 10, "name": "A"},
  {"path": "", "itemId": "x"},
  {"path": "b.mkv"},
  {"path": "../escape.mkv", "itemId": "y"},
  {"path": "/abs.mkv", "itemId": "z"},
  {"path": "tv/S/e1.mkv", "itemId": "def"}
]}''';
    final entries = parsePushManifest(raw);
    expect(entries.map((e) => e.itemId), ['abc', 'def']);
    expect(entries.first.size, 10);
    expect(entries.first.label, 'A');
    expect(entries.last.size, isNull);
    expect(entries.last.label, 'e1.mkv');
  });

  test('tolerates a manifest without items', () {
    expect(parsePushManifest('{"version": 1}'), isEmpty);
    expect(parsePushManifest('[]'), isEmpty);
  });
}
