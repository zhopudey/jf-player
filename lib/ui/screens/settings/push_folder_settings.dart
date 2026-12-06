import 'dart:async';

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import '../../../data/services/push_folder_service.dart';
import '../../../preference/user_preferences.dart';
import '../../../l10n/app_localizations.dart';
import '../../../util/relative_time_label.dart';
import '../../widgets/adaptive/adaptive_list_section.dart';
import '../../widgets/focus/dpad_list_tile.dart';
import '../../widgets/settings/settings_section_header.dart';

/// Fork (PUSH_PLAN E1/E2): the "Push folder" section of Download settings.
/// Titles sent from the NAS (Cinephage / push.rohanfk.in) arrive here via
/// Syncthing and show up as downloads. English only, fork-local.
class PushFolderSettings extends StatelessWidget {
  const PushFolderSettings({super.key, required this.prefs});

  final UserPreferences prefs;

  @override
  Widget build(BuildContext context) {
    if (!PushFolderService.isSupported ||
        !GetIt.instance.isRegistered<PushFolderService>()) {
      return const SizedBox.shrink();
    }
    final service = GetIt.instance<PushFolderService>();
    return ListenableBuilder(
      listenable: service,
      builder: (context, _) => Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const SettingsSectionHeader('Push folder'),
          adaptiveListSection(
            children: [
              FutureBuilder<bool>(
                // Re-checked on every rebuild, so returning from Android's
                // settings page shows the new state after the next scan.
                future: PushFolderService.hasAccess(),
                builder: (context, snap) {
                  final granted = snap.data ?? false;
                  return DpadListTile(
                    useSettingsIconShell: true,
                    leading: Icon(
                      granted ? Icons.lock_open : Icons.lock_outline,
                    ),
                    title: const Text('All files access'),
                    subtitle: Text(
                      granted
                          ? 'Allowed'
                          : 'Needed to read pushed titles. Tap to allow.',
                    ),
                    onTap: granted
                        ? null
                        : () async {
                            await PushFolderService.requestAccess();
                            unawaited(service.scan());
                          },
                  );
                },
              ),
              DpadListTile(
                useSettingsIconShell: true,
                leading: const Icon(Icons.folder_shared_outlined),
                title: const Text('Folder'),
                subtitle: Text(service.root),
                onTap: () => _editPath(context, service),
              ),
              DpadListTile(
                useSettingsIconShell: true,
                leading: service.isScanning
                    ? const SizedBox(
                        width: 24,
                        height: 24,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.sync),
                title: const Text('Scan now'),
                subtitle: Text(_statusLine(context, service)),
                onTap: service.isScanning ? null : () => service.scan(),
              ),
            ],
          ),
        ],
      ),
    );
  }

  String _statusLine(BuildContext context, PushFolderService service) {
    final last = service.lastScan;
    if (service.isScanning || last == null) return service.status;
    final when = relativeTimeLabel(AppLocalizations.of(context), last);
    return '${service.status} · $when';
  }

  Future<void> _editPath(BuildContext context, PushFolderService service) async {
    final controller = TextEditingController(text: service.root);
    final result = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Push folder'),
        content: TextField(
          controller: controller,
          autofocus: true,
          decoration: const InputDecoration(
            helperText: 'The folder Syncthing receives into',
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, controller.text.trim()),
            child: const Text('Save'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (result == null || result.isEmpty) return;
    final path = result.endsWith('/')
        ? result.substring(0, result.length - 1)
        : result;
    await prefs.set(UserPreferences.pushFolderPath, path);
    unawaited(service.scan());
  }
}
