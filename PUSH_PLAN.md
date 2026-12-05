# PUSH — send library titles to phone/tab (living plan; tick items as they land)

**Opened 2026-12-05.** Replaces jf-player `PLAN.md` section 4. Each item states what **done** means: an observable fact.
New discoveries go into this list, or are named as a blocker on an item. Copy this file to
`/mnt/user/projects/jf-player/` after every edit.

**End goal:** Rohan is in Cinephage, sees a title, and presses **Send to Phone / Tab**. On home Wi-Fi, with the device
locked and Moonfin closed, the files arrive. Moonfin plays them as downloads and syncs progress to Jellyfin. Free space
is checked before a send is accepted. `push.rohanfk.in` shows what's on each device, the progress, and Remove.

## The pieces
| piece | does | built by | lives in |
|---|---|---|---|
| **Syncthing** | moves files NAS → device, also while locked | config only | container on vaikuntha `.40`; Syncthing-Fork on phone + tab |
| **HA companion app** | reports each device's free space every ~15 min, also while locked | config only | phone + tab, read through the HA API |
| **push app** | the engine: hardlinks, fit rule, manifest, API, Devices page | jf-player session | `push-app/` in this repo; container `push` on `.40`; `push.rohanfk.in` |
| **Cinephage button** | "Send to" on title pages, calls the push app | cinephage session | the cinephage fork: one new component + one server route + a one-line insert per page |
| **Moonfin** | adopts pushed files as downloads, syncs progress | jf-player session | this repo |

## Decisions (Rohan, 2026-12-05)
- [x] **D1** This replaces jf-player `PLAN.md` section 4 (the Jellyfin-playlist sync).
- [x] **D2** Titles come off a device **only through our UI** (Remove). Nothing is auto-removed.
- [x] **D3** Free space comes from the **HA companion app** storage sensor. Rohan installs it on the phone and tab.
- [x] **D4** The button sits **in Cinephage** ("most Apple-like": see a title, press there). The engine and the
      Devices page are a **standalone app** at `push.rohanfk.in`, so the Cinephage fork carries only a thin button
      and stays easy to sync with upstream. An Unraid tab was rejected because it's admin-only and poor on a phone.

## Calls made (change if wrong)
- **Hardlinks** go in `/mnt/user/data/push/<device>/`, in the same share as the library, so they take 0 extra NAS space.
  No symlinks, because Syncthing doesn't follow them. Library-relative paths are kept
  (`push/tab/movies/<Film (Year)>/…`), with external subtitle files next to the video.
- One Syncthing folder per device: **send-only** on the NAS, **receive-only** on the device.
- **Remove** = the push app unlinks the file from `push/<device>/`, and Syncthing deletes it on the device. The library
  file and the Jellyfin watch state are untouched.
- The push app resolves titles through the **Jellyfin API** (item id, path, size). Cinephage sends file paths, and the
  push app maps them to Jellyfin items.
- **Reserve** is 10 GB per device, editable on the Devices page.
- Moonfin reads the folder with "All files access" (`MANAGE_EXTERNAL_STORAGE`). That's fine for a sideloaded APK, and
  it gives plain paths, including `.srt`. Pushed titles show as downloaded, with Delete hidden and the line "Remove at
  push.rohanfk.in".
- The Cinephage button calls the push app **server-side** through its own Cinephage route to `http://10.0.10.40:<port>`.
  That avoids CORS, and the browser never has to cross CF Access.
- When a season won't fit, the Cinephage popover doesn't pick episodes itself. "Pick episodes" opens the push app's picker.

## A. Transport — prove it before anything is built (L3)
- [ ] **A1 Syncthing container on Unraid.** Done = container in autostart, `/mnt/user/data/push` mounted, REST on the
      LAN with its API key in `ananta-secrets.md`, appdata in the weekly Appdata Backup, and one line reported to
      vaikuntha-core. *Needs Rohan's OK: a new container on `.40`.*
- [ ] **A2 Hardlink check.** Done = `ln` of a library file into `/mnt/user/data/push/…` succeeds, and `stat` shows link count 2.
- [ ] **A3 Syncthing-Fork on the tab (Rohan, ~10 min).** Receive-only folder, run condition "Wi-Fi only", exempt from
      battery optimisation, ColorOS "allow background activity", `minDiskFree` = 10 GB on the folder.
- [ ] **A4 Locked-screen test on the tab.** Done = a 5 GB file dropped into `push/tab` with the tab locked for ≥1 h
      arrives complete in about size ÷ 40 MB/s plus a few minutes, and a second drop after the tab sat locked overnight
      also arrives. **If ColorOS kills Syncthing, stop here and rethink.**
- [ ] **A5 Same as A3 + A4 on the phone.**
- [ ] **A6 Hard stop works.** Done = in a test with free space below `minDiskFree`, Syncthing pauses the folder with
      "insufficient space" instead of filling the disk.

## B. Free space
- [ ] **B1 HA companion app on the phone and tab (Rohan).** Storage sensor on. Done = the sensors show in HA for both devices.
- [ ] **B2 HA long-lived token for the push app.** Done = token in `ananta-secrets.md`, and the push app reads both
      sensors. Free-space readings older than 6 h are shown as "unknown since …" (A6 is the hard stop).

## C. Push app (`push-app/`, container `push`)
- [ ] **C1 Engine.** Hardlink in and unlink out; writes `push/<device>/.jfpush.json` (`relative path → Jellyfin item id,
      size`). **Fit rule:** `free − pending − this ≥ reserve`, where `pending` = Syncthing `needBytes` for that device and
      folder (`/rest/db/completion`). Done = unit tests for the fit rule and manifest round-trip, plus a send/remove on the
      NAS leaving the right files and manifest.
- [ ] **C2 API** (LAN, used by the Cinephage button and the app's own pages):
      `GET /api/devices` (name, connected, last seen, free + age, reserve, pending, on-device total) ·
      `POST /api/check {paths[]}` → per device: size, fits, already on device ·
      `POST /api/send {device, paths[]}` · `POST /api/remove {device, paths[]}` · `GET /api/items?device=` (per-item state
      *queued → syncing x % → on device*). Done = each endpoint exercised with curl against real library files.
- [ ] **C3 Devices page.** One block per device: connected / last seen (`/rest/system/connections`), free space and its
      age, total on device, and the queue with per-item state, rate and ETA. A stall is flagged when the device is
      connected but nothing moves for 5 min. Everything on the device is listed, with Remove per item and multi-select,
      shown as *removing… → gone*. Every error is one short line. Done = progress visibly moves while the tab is locked;
      a removed title is gone from the device and the freed space shows.
- [ ] **C4 Browse + episode picker.** Search the Jellyfin library; series → seasons → episodes with a running total
      against free space. This is where "Pick episodes" lands from Cinephage. Done = picking 3 of 10 episodes sends only those 3.
- [ ] **C5 Works on the phone.** Done = the full flow works in the Oppo's browser without zooming or horizontal scrolling.
- [ ] **C6 `push.rohanfk.in` public.** Same pattern as `rewatch`: ingress on the `ananta-ui` tunnel before the catch-all,
      a proxied CNAME, and a CF Access app allowing Rohan's email. Access is the only gate. Recorded in `ananta-caddy.md`,
      with one line to vaikuntha-core. Done = the public URL gives 302 → cloudflareaccess without a login and the app after
      one, and the other tunnel names still answer.

## D. Cinephage button (cinephage session builds this from this spec)
- [ ] **D-1 Hand-off.** Done = the cinephage `PLAN.md` has one line pointing to this section, after C2 is live.
- [ ] **D-2 Button + popover.** "Send to" on film, series, season and episode pages. The popover shows one row per device:
      size, free space with age, fits / doesn't fit, and "on device" if it's already there. A season that doesn't fit
      shows "Pick episodes", which opens the push app's picker (C4). After a send it shows "Sending to Tab — open
      progress" (link to C3). Built as new files: one component and one server route proxying to the C2 API, plus a
      one-line insert per page. Done = from the MacBook in Cinephage, press Send to Tab on a season; it shows on the
      Devices page, arrives on the locked tab, and the upstream-sync diff for the button is new files plus ≤4 inserted lines.

## E. Moonfin adopts pushed files
- [ ] **E1 All files access + folder setting.** Done = Moonfin can list `push/<device>/` on the tab after one permission prompt.
- [ ] **E2 Adopt from the manifest.** Moonfin scans `.jfpush.json` on start and on every Wi-Fi connect, and registers each
      file in the existing download store, so `OfflineFirstStreamResolver` and `SyncService` work unchanged. Files that
      disappear (removed via C3) drop out of Downloads. Done = a pushed film opened from the library in Moonfin shows as
      downloaded, plays the local file, and its progress/watched state lands on Jellyfin. Offline it plays from Downloads
      and syncs when the server is back (jf-player PLAN 5.1). A removed film is gone from Downloads after the next scan.
- [ ] **E3 Delete hidden for pushed titles.** Done = a pushed title shows "Remove at push.rohanfk.in" in place of Delete.
- [ ] **E4 Release.** Done = a GitHub release that Obtainium picks up on the phone and tab, with E2 passing on both.

## Done =
A title sent from Cinephage on the MacBook arrives on the locked tab and phone, plays in Moonfin with progress on
Jellyfin, and is removed again from `push.rohanfk.in`. Every box above is ticked.
