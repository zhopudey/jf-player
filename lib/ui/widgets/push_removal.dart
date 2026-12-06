// Fork (PUSH_PLAN E3): titles the push app sent live in the Syncthing push
// folder, which the NAS owns. Deleting one here would only drop its row (the
// next scan adds it back), so the app points to the push app instead.
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../data/models/download_source.dart';
import '../../data/repositories/offline_repository.dart';

const pushRemoveUrl = 'https://push.rohanfk.in/#/devices';
const pushRemoveLabel = 'Remove at push.rohanfk.in';

Future<bool> isPushedItem(String itemId) async {
  if (!GetIt.instance.isRegistered<OfflineRepository>()) return false;
  final row = await GetIt.instance<OfflineRepository>().getItem(itemId);
  return row?.downloadSource == DownloadSource.push.name;
}

/// Splits [itemIds] into (pushed, the rest).
Future<(List<String>, List<String>)> splitPushed(List<String> itemIds) async {
  final pushed = <String>[], rest = <String>[];
  for (final id in itemIds) {
    (await isPushedItem(id) ? pushed : rest).add(id);
  }
  return (pushed, rest);
}

Future<void> showPushedInfo(BuildContext context, {int count = 1}) {
  final what = count == 1 ? 'This title was' : '$count titles were';
  return showDialog<void>(
    context: context,
    builder: (ctx) => AlertDialog.adaptive(
      title: const Text('Sent from the NAS'),
      content: Text(
        '$what sent here by the push app, so it is removed there: '
        'push.rohanfk.in → Devices → Remove. It then leaves Downloads '
        'here by itself.',
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(ctx),
          child: const Text('Close'),
        ),
        TextButton(
          onPressed: () {
            Navigator.pop(ctx);
            launchUrl(
              Uri.parse(pushRemoveUrl),
              mode: LaunchMode.externalApplication,
            );
          },
          child: const Text('Open push.rohanfk.in'),
        ),
      ],
    ),
  );
}
