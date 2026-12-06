import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:permission_handler/permission_handler.dart';

import '../../preference/user_preferences.dart';
import '../database/offline_database.dart';
import '../models/aggregated_item.dart';
import '../models/download_source.dart';
import '../repositories/offline_repository.dart';
import 'download_service.dart';

/// One title the NAS push app put in this device's push folder.
@immutable
class PushManifestEntry {
  const PushManifestEntry({
    required this.path,
    required this.itemId,
    this.size,
    this.name,
  });

  /// Relative to the push folder root.
  final String path;
  final String itemId;
  final int? size;
  final String? name;

  String get label => name ?? path.split('/').last;
}

/// Reads `.jfpush.json`: `{"version": 1, "items": [{"path", "itemId",
/// "size", "name"}]}`. Entries without a path or item id are skipped.
List<PushManifestEntry> parsePushManifest(String raw) {
  final decoded = jsonDecode(raw);
  final items = decoded is Map<String, dynamic> ? decoded['items'] : null;
  if (items is! List) return const [];
  final out = <PushManifestEntry>[];
  for (final e in items) {
    if (e is! Map) continue;
    final path = e['path'];
    final itemId = e['itemId'];
    if (path is! String || path.isEmpty || itemId is! String || itemId.isEmpty) {
      continue;
    }
    // No escaping the push folder.
    if (path.startsWith('/') || path.split('/').contains('..')) continue;
    final size = e['size'];
    out.add(
      PushManifestEntry(
        path: path,
        itemId: itemId,
        size: size is int ? size : null,
        name: e['name'] is String ? e['name'] as String : null,
      ),
    );
  }
  return out;
}

/// Fork (PUSH_PLAN E1/E2): adopts titles that Syncthing put in the push
/// folder as finished downloads, and forgets the ones the NAS took away.
///
/// Runs when the account is ready and whenever the app comes back to the
/// foreground. A file that is still syncing is skipped until it is complete
/// (Syncthing only renames it into place when done; the size check covers
/// the rest). Nothing here ever deletes a file.
class PushFolderService extends ChangeNotifier with WidgetsBindingObserver {
  PushFolderService({
    required DownloadService downloads,
    required OfflineRepository repository,
    required UserPreferences prefs,
  }) : _downloads = downloads,
       _repo = repository,
       _prefs = prefs;

  static const manifestName = '.jfpush.json';
  static const _minRescanGap = Duration(seconds: 30);

  final DownloadService _downloads;
  final OfflineRepository _repo;
  final UserPreferences _prefs;

  bool _running = false;
  bool _disposed = false;
  DateTime? _lastScan;
  String _status = 'Not scanned yet';

  /// One short line for the settings screen: what the last scan did, or
  /// what the running one is doing now.
  String get status => _status;
  bool get isScanning => _running;
  DateTime? get lastScan => _lastScan;

  String get root => _prefs.get(UserPreferences.pushFolderPath);

  static bool get isSupported => !kIsWeb && Platform.isAndroid;

  static Future<bool> hasAccess() async =>
      isSupported && await Permission.manageExternalStorage.isGranted;

  /// Opens Android's "All files access" page for this app.
  static Future<bool> requestAccess() async =>
      isSupported && (await Permission.manageExternalStorage.request()).isGranted;

  void attach() {
    if (!isSupported) return;
    WidgetsBinding.instance.addObserver(this);
    unawaited(scan());
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed) return;
    final last = _lastScan;
    if (last != null && DateTime.now().difference(last) < _minRescanGap) return;
    unawaited(scan());
  }

  Future<void> scan() async {
    if (!isSupported || _running || _disposed) return;
    _running = true;
    _set('Scanning push folder…');
    try {
      if (!await hasAccess()) {
        _set('Needs "All files access" to read $root');
        return;
      }
      final manifest = File('$root/$manifestName');
      if (!await manifest.exists()) {
        // No manifest may mean the folder isn't there yet; never treat it
        // as "everything was removed".
        _set('No $manifestName in $root yet');
        return;
      }
      final entries = parsePushManifest(await manifest.readAsString());
      final rows = await _repo.getItems();
      final byId = {for (final r in rows) r.itemId: r};

      var added = 0, ready = 0, syncing = 0, failed = 0;
      final listed = <String>{};
      for (final e in entries) {
        listed.add(e.itemId);
        final file = File('$root/${e.path}');
        if (!await file.exists()) {
          syncing++;
          continue;
        }
        final length = await file.length();
        if (e.size != null && length != e.size) {
          syncing++;
          continue;
        }
        final row = byId[e.itemId];
        if (row != null && row.downloadStatus == 2) {
          // Already ours at this path, or downloaded by the app itself.
          if (row.downloadSource != DownloadSource.push.name ||
              row.localFilePath == file.path) {
            ready++;
            continue;
          }
        }
        _set('Adding ${e.label} (${added + failed + 1} new)');
        try {
          await _downloads.adoptPushedFile(
            itemId: e.itemId,
            path: file.path,
            sizeBytes: length,
          );
          added++;
        } catch (_) {
          failed++;
        }
      }

      var removed = 0;
      for (final r in rows) {
        if (r.downloadSource != DownloadSource.push.name) continue;
        final path = r.localFilePath;
        final gone =
            !listed.contains(r.itemId) ||
            path == null ||
            !await File(path).exists();
        if (!gone) continue;
        _set('Removing ${r.name}');
        await _downloads.deleteDownloadedFiles(
          AggregatedItem(
            id: r.itemId,
            serverId: r.serverId,
            rawData: r.parsedMetadata,
          ),
        );
        removed++;
      }

      final parts = <String>[
        '${ready + added} on device',
        if (added > 0) '$added added',
        if (removed > 0) '$removed removed',
        if (syncing > 0) '$syncing still syncing',
        if (failed > 0) '$failed waiting for server',
      ];
      _set(parts.join(' · '));
    } catch (e) {
      final msg = e.toString().split('\n').first;
      _set(
        'Scan failed: ${msg.length > 80 ? '${msg.substring(0, 80)}…' : msg}',
      );
    } finally {
      _running = false;
      _lastScan = DateTime.now();
      if (!_disposed) notifyListeners();
    }
  }

  void _set(String s) {
    _status = s;
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    if (isSupported) WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }
}
