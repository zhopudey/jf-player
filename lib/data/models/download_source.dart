/// Who asked for a download. Stored on the downloaded-items row so the
/// auto-download delete-after-watched rule never removes a manual download.
///
/// [push] (fork): the file was put on the device by Syncthing from the NAS
/// push folder and adopted by [PushFolderService]. The app never deletes a
/// pushed file; removing it is done on the NAS (see PUSH_PLAN.md).
enum DownloadSource {
  manual,
  auto,
  push;

  static DownloadSource fromName(String? name) => switch (name) {
    'auto' => auto,
    'push' => push,
    _ => manual,
  };
}
