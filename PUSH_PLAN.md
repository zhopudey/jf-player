# PUSH — send library titles to phone/tab (living plan; tick items as they land)

**Opened 2026-12-05.** Replaces jf-player `PLAN.md` section 4. Each item states what **done** means: an observable fact.
New discoveries go into this list, or are named as a blocker on an item. Copy this file to
`/mnt/user/projects/jf-player/` after every edit.

**End goal:** Rohan is in Cinephage, sees a title, and presses **Send to Phone / Tab**. On home Wi-Fi, with the device
locked and Moonfin closed, the files arrive. Moonfin plays them as downloads and syncs progress to Jellyfin. Free space
is checked before a send is accepted. `push.rohanfk.in` shows what's on each device, the progress, and Remove.

## Handover (2026-12-07 07:45) — start here next session
**State:** A1, A2, B1, B2, C1, C2, C4, C6, D-1, E1, E3 ticked. Built but waiting on a device check: C3, E2.
E3 is proven on the phone (pushed title shows "Remove at push.rohanfk.in", which opens the app's Devices page, and
deleting there removes the title). E2's removal half is proven too — Rohan cleared the phone and the tab from the
Devices page, and the tab folder went to 0 titles. Still unproven for E2: playback position/watched state reaching
Jellyfin (Jellyfin still shows `PlaybackPositionTicks 0` on every pushed title) and offline play.
The push app is live: container `push` on `.40:8097` (LAN) and `https://push.rohanfk.in` (CF Access); code
`push-app/`, rebuild with `push-app/deploy.sh`; config + HA/Jellyfin/Syncthing keys in `/mnt/cache/appdata/push/config.json`.
Moonfin `v3.1.1-30000174` (branch `push-adopt`, worktree `/home/rohan/jf-push`) is the Latest GitHub release.

**First thing (the session's own job):**
1. ~~Read the overnight A4 logs and record them.~~ Done 2026-12-07 07:10 (see A4/A5). Phone passed (5.1 GB in
   ~100 s, ColorOS left Syncthing alone); the **tab dropped off ~22:00 and only pulled its 5.4 GB when Rohan woke it
   at 06:27** — so the tab, not the phone, is the problem. Next: find out why (Wi-Fi sleep policy / Syncthing-Fork
   background exemption on the tablet), then re-run the tab overnight drop.
2. ~~Re-send the old `movies/<folder>` test drops.~~ Done 2026-12-07 07:05: removed Rushmore from the phone and The
   Insider from the tab and re-sent both from their library paths, so every pushed file mirrors the library and has a
   manifest row. `push-app/write_manifest.py` is now unused — delete it with the next C1 change.
3. First real push to the phone: Children of Men (6.6 GB) sent 07:00, on device ~2 min later with its `.en.srt`.
4. Rohan then sent Chernobyl S01 (5 episodes, 17.9 GB) to the phone and the tab from Browse; both landed (Syncthing
   `needBytes 0`, ~3 min hashing + ~4 min transfer each). That is the first season send and it owns the "Preparing on
   NAS" finding in C3 (the page now shows how many are hashed and only counts delivered rows as on device).

**Waiting on Rohan (asked 2026-12-06, not yet answered):**
- Update the tab to 30000174 via Obtainium. (Phone: push build installed and All files access granted, 2026-12-07.)
- Play a pushed title on the phone for a couple of minutes, then let it sync: closes E2 if the position reaches
  Jellyfin. Offline play + sync on return is the other half.
- One send with the tab confirmed locked (closes C3).
- Receive Only + 10 GB min-free on both device folders in Syncthing-Fork (A3/A6), never confirmed.
- Full flow in the Oppo's browser on push.rohanfk.in (C5).
- Battery-reminder automation: offered earlier, never answered.

**Next build (after the above):** A6 hard-stop test, then F0 (measure upstream Smart downloads on a locked tab overnight)
before any F work. D-2 (the Cinephage button) belongs to the cinephage session; its contract is in section D.

**Know before touching:** Syncthing 2.1.7 `db/browse` returns 500 while a new folder is mid-scan (the API falls back
per file); its `RemoteDownloadProgress` events stay empty, so per-title % is shown only when one title is in flight. The
HA storage sensor reports whole GB (`"127GB"`); freshness uses `last_reported`. Headless UI checks:
`push-app/tools/{shot,live,c4}.py` run in a throwaway `python:3.12-slim` + Playwright container on `.40` (setup in the
file headers; `--with-deps` fails on trixie). flutterdev (`lxc-start -n flutterdev` on `.40`) builds with
`~/build_push.sh <buildNumber>` (~20 min); stop it afterwards.
**Multi-version films (2026-12-08):** Jellyfin reports a film with two files as ONE item whose `Path` is only the
primary file; `clients.py` `_fetch` now indexes every `MediaSources[].path`, so a 1080p tier maps to the same item
instead of landing in the manifest as `unknown`. Deployed; Dhurandhar (2025) 4K + 1080p is the proven case.
**Android cannot take `:` in a path — the push blocker (2026-12-08, FIXED).** The device folder mirrors the library path
verbatim, so a colon title produced `rk-movies-hindi/Dhurandhar: The Revenge/…`, and neither Android device would create
it: the push sat at 0 % from 00:00 (`remoteneed` = that `.mp4` 4.17 GB + its `.srt`; NAS side fully hashed, no errors).
Probed 07:30 with two 7-byte files — `_probe/plain/a.txt` arrived on both devices in under a minute,
`_probe/colon: test/b.txt` never did. 58 folders under `data/media` contain a colon (`Avengers: Infinity War`,
`Dune: Part Two`, …), so every such title was un-pushable. Fixed in `engine.py`: `clean_name` rewrites each device path
component (`:` → ` - `, the arrs' convention; `* ? " < > |` → `-`), `dev_rel` applies it to send/remove/on-device, and
`lib_rel` maps a cleaned name back to its library path so the manifest keeps the Jellyfin `itemId`. Deployed 07:37,
removed the two colon links and re-sent: both devices now show `pending 0`, 8 titles, 27.6 GB on device.
**What is left on the devices** (not this bug): the stale test-drop folders are still flagged
`deleted` — phone `movies/The Greatest Showman` + `rk-movies-english/Rushmore (1998)`, tab `movies/The Gentlemen`;
they are local changes on a receive-only folder, so **Revert Local Changes** on each device clears them.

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
- [x] **D2** Titles come off a device through our UI (Remove). The one exception is series with **smart mode** on (F,
      added later by Rohan the same day): their watched episodes are auto-removed.
- [x] **D3** Free space comes from the **HA companion app** storage sensor. Rohan installs it on the phone and tab.
- [x] **D4** The button sits **in Cinephage** ("most Apple-like": see a title, press there). The engine and the
      Devices page are a **standalone app** at `push.rohanfk.in`, so the Cinephage fork carries only a thin button
      and stays easy to sync with upstream. An Unraid tab was rejected because it's admin-only and poor on a phone.

## Calls made (change if wrong)
- **Hardlinks** go in `/mnt/user/data/push/<device>/`, in the same share as the library, so they take 0 extra NAS space.
  No symlinks, because Syncthing doesn't follow them. Library-relative paths are kept
  (`push/tab/movies/<Film (Year)>/…`), with external subtitle files next to the video — but every component is cleaned
  for Android (`:` → ` - `; see the colon blocker above).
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
- [x] **A1 Syncthing container on Unraid.** *(2026-12-05: Rohan installed it; settings corrected. Container `syncthing`, mounts only `/mnt/user/data/push/:/push`; GUI `http://10.0.10.40:8384` rohan/pass1234; LAN-only (no global discovery, relays or NAT); send-only folders `push-phone`, `push-tab`; device ID in `ananta-secrets.md`.)* Done = container in autostart, `/mnt/user/data/push` mounted, REST on the
      LAN with its API key in `ananta-secrets.md`, appdata in the weekly Appdata Backup, and one line reported to
      vaikuntha-core. 
- [x] **A2 Hardlink check.** Done = `ln` of a library file into `/mnt/user/data/push/…` succeeds, and `stat` shows link count 2. *(2026-12-05: link count went up by one, same inode; test link removed.)*
- [ ] **A3 Syncthing-Fork on the tab (Rohan, ~10 min).** *(2026-12-06: phone + tab connected. Both created their own folder instead of accepting the NAS offer, so the NAS adopted their IDs: phone `md9n2-olhrp`, tab `u554i-2u8xk` (first tab folder pointed at the root of internal storage; removed and recreated 2026-12-06). The push app must map device → folder ID from config, not assume `push-<device>`. Receive Only + minDiskFree not yet confirmed by Rohan.)* Receive-only folder, run condition "Wi-Fi only", exempt from
      battery optimisation, ColorOS "allow background activity", `minDiskFree` = 10 GB on the folder.
- [ ] **A4 Locked-screen test on the tab.** *(first data point 2026-12-06 09:12: a 1.8 GB film reached the phone ~1 min after it was locked, and the tab while it was in use. Test script `/mnt/cache/appdata/syncthing/a4.sh`. Phone overnight test armed: drop 2026-12-07 03:00 (Rushmore 5.1 GB, log `push/a4_phone.log`). **Tab 1-hour result (2026-12-06):** tab idle and locked since 09:20; 5.3 GB dropped 10:26:57; NAS scan (hashing) took ~70 s; transfer 10:28:07 → done by 10:29:37, i.e. **~60 MB/s, whole thing 2 min 40 s** (log `push/a4_tab_1h.log`). The tab stayed connected the whole hour. **Tab after a full day locked (2026-12-06 19:22):** 4.8 GB (Prisoners) dropped 19:22:44, scanned by 19:23:49, on the tab by 19:24:49, i.e. ~80 MB/s, 2 min total; the tab had stayed connected since 09:07 (log `push/a4_tab_day.log`). Overnight drops armed for 2026-12-07: phone 03:00 (Rushmore 5.1 GB), tab 03:05 (The Insider 5.4 GB). **Overnight 2026-12-07 result: FAILED as an overnight test.** 5.4 GB dropped 03:05, scanned 03:06:35, but the tab was disconnected — it had flapped from ~20:55 on 2026-12-06 and gone silent ~22:00 (Syncthing "read timeout"; no tab events until morning). It reconnected 06:27:49 and pulled the whole 5.4 GB by 06:28:49 (~65 MB/s, inside a minute). So a drop arrives within a minute of the tablet waking, but the tab does not stay reachable while it sleeps — the phone does. Suspect the tab's Wi-Fi sleep policy or Syncthing-Fork's background exemption; check before re-running the overnight drop.)* Done = a 5 GB file dropped into `push/tab` with the tab locked for ≥1 h
      arrives complete in about size ÷ 40 MB/s plus a few minutes, and a second drop after the tab sat locked overnight
      also arrives. **If ColorOS kills Syncthing, stop here and rethink.**
- [ ] **A5 Same as A3 + A4 on the phone.** *(2026-12-07: overnight drop 03:00 (Rushmore 5.1 GB) scanned 03:01:11,
      complete 03:02:41 — ~51 MB/s, ~100 s, connection up throughout, so ColorOS did not kill Syncthing. All files
      access granted on the phone 2026-12-07. Receive Only + `minDiskFree` still unconfirmed. That drop was in the old
      `movies/…` layout so it had no manifest row (`itemId: null`) — removed and re-sent from its library path.)*
- [ ] **A6 Hard stop works.** Done = in a test with free space below `minDiskFree`, Syncthing pauses the folder with
      "insufficient space" instead of filling the disk.

## B. Free space
- [x] **B1 HA companion app on the phone and tab (Rohan).** *(2026-12-06: tab `sensor.op_tab_internal_storage`, phone re-registered as `oppox8pro` → `sensor.oppox8pro_internal_storage`.)* Storage sensor on. Done = the sensors show in HA for both devices.
- [x] **B2 HA long-lived token for the push app.** *(2026-12-06 20:45: token "push app (jf-player)" (10 y) minted via
      login_flow + WS `auth/long_lived_access_token`, in `/mnt/cache/appdata/push/config.json` (`ha` block) + secrets.
      **Tab done:** `sensor.op_tab_internal_storage` — state is % free, attribute `"Free internal storage": "127GB"`
      (whole GB, no space); push app reads 127 GB, `fits` true for a 13 GB season, false with reserve 120. Freshness
      uses `last_reported`, since `last_updated` only moves when the value changes. **Phone done 20:50:** 293 GB free read
      via `sensor.oppox8pro_internal_storage`.)* Done = token in `ananta-secrets.md`, and the push app reads both
      sensors. Free-space readings older than 6 h are shown as "unknown since …" (A6 is the hard stop).

## C. Push app (`push-app/`, container `push`)
- [x] **C1 Engine.** *(2026-12-06: `push-app/pushapp/` — `engine.py` (send/remove/manifest/fit rule), `clients.py`
      (Jellyfin path→item index, Syncthing scan + needBytes), CLI `python -m pushapp`. Push folder **mirrors the media
      library**: `/data/media/<rel>` → `/data/push/<device>/<rel>`, so a pushed file maps back to its Jellyfin item with no
      extra state; `.srt` etc. go with the video. Manifest is rebuilt from the folder after every change (written via a
      `.syncthing.*.tmp` name so a half-written one never syncs); hand-written entries for the old `movies/…` test files
      survive. Sends are refused for files Jellyfin doesn't know. 14 unit tests pass. NAS run: Friends S04E01 sent to the tab
      → same inode, 2 links, `.en.srt` along, on the tab ~30 s later with no manual rescan; removed → Syncthing deleted both
      files on the tab, empty dirs pruned, library file back to 1 link. Config with API keys at
      `/mnt/cache/appdata/push/config.json` on `.40` (code copy in `…/push/app/`), run as
      `docker run --rm -v /mnt/user/data:/data -v /mnt/cache/appdata/push:/config -w /config/app python:3.12-slim python -m pushapp …`.
      `/data` must be ONE bind mount — hardlinks fail across two.)* Hardlink in and unlink out; writes `push/<device>/.jfpush.json` (`relative path → Jellyfin item id,
      size`). **Fit rule:** `free − pending − this ≥ reserve`, where `pending` = Syncthing `needBytes` for that device and
      folder (`/rest/db/completion`). Done = unit tests for the fit rule and manifest round-trip, plus a send/remove on the
      NAS leaving the right files and manifest.
- [x] **C2 API** *(2026-12-06 20:00: `pushapp/server.py`, stdlib `ThreadingHTTPServer`, container **`push`** on `.40`
      port **8097** (`push-app/deploy.sh` builds + restarts it; restart unless-stopped, runs as 99:100, mounts
      `/mnt/user/data:/data` + `/mnt/cache/appdata/push:/config`; reserve overrides in `state.json` there;
      CLI: `docker exec push python -m pushapp ls tab`). Extras: paths may be folders (film, season, series) and
      `/mnt/user/data/…` host paths are accepted; `PUT /api/devices/<name> {reserve_gb}` for C3. Curl run: devices
      (both connected, on-device totals right), check on Spider-Noir S01 (8 eps, "1 of 8 already on Tab"), send E02+E03 →
      items went syncing → 93 % → on device in ~35 s (3.2 GB), remove by series folder → all 3 gone, errors one line
      each (400/404). **Measured:** Syncthing's `RemoteDownloadProgress` events stay empty here (v2.1.7), so per-title
      % is shown only when one title is in flight; otherwise the device-level pending/rate/ETA. **`fits` is `null`
      until B1/B2** (free space unknown); the HA storage-sensor parser is written but unverified.)*
      (LAN, used by the Cinephage button and the app's own pages):
      `GET /api/devices` (name, connected, last seen, free + age, reserve, pending, on-device total) ·
      `POST /api/check {paths[]}` → per device: size, fits, already on device ·
      `POST /api/send {device, paths[]}` · `POST /api/remove {device, paths[]}` · `GET /api/items?device=` (per-item state
      *queued → syncing x % → on device*). Done = each endpoint exercised with curl against real library files.
- [ ] **C3 Devices page.** *(2026-12-06 20:40: built — `pushapp/static/index.html` at `http://10.0.10.40:8097/`, LAN only
      until C6. Live test via headless Chromium (`push-app/tools/live.py`): two episodes queued → "3.5 GB left ·
      starting…" → rate + ETA climbing to ~100 MB/s → on Tab in ~45 s; multi-select remove of 3 → "Removing from
      device…" → "Gone from Tab · 1.7 GB freed" in ~10 s. Phone width 412 px: no horizontal scroll, no JS errors.
      Screenshots in `/projects/jf-player/push/`. Fixed on the way: Syncthing 2.1.7's `db/browse` 500s while a new
      folder is mid-scan (fallback: per-file `db/file`). "Preparing on NAS" lasted under one 2.5 s poll, never seen.
      **2026-12-07: "Preparing on NAS" is a real wait, not a blink** — a season send (Chernobyl S01, 17.9 GB) sat
      there ~3 min while the NAS hashed the five hardlinks (~100 MB/s, i.e. about a minute per 6 GB), then both devices
      pulled it to `needBytes 0` in ~4 min. Rohan read it as "stuck". Fixed the same day: the queue sub-line now says
      "preparing 2 of 5 on the NAS" and a line under it explains the hashing wait; `/api/devices` now counts a title as
      on-device only once Syncthing has indexed it *and* the device no longer needs it (before, every queued row counted
      as delivered, so the page claimed 17.9 GB on device while nothing had moved).
      **Not ticked:** (1) the locked-tab half — I can't tell whether the tab was locked during the test; (2) "freed
      space shows" as device free space needs B1/B2; the page shows freed size per title meanwhile.)* One block per device: connected / last seen (`/rest/system/connections`), free space and its
      age, total on device, and the queue with per-item state, rate and ETA. A stall is flagged when the device is
      connected but nothing moves for 5 min. Everything on the device is listed, with Remove per item and multi-select,
      shown as *removing… → gone*. Every error is one short line. Done = progress visibly moves while the tab is locked;
      a removed title is gone from the device and the freed space shows.
- [x] **C4 Browse + episode picker.** *(2026-12-06 21:10: "Browse" tab — search (films + series, posters proxied via
      `/api/image/<id>`), film sheet (Send per device, fits/doesn't fit, "On Tab"), series → seasons (the first with
      something unwatched opens) → episodes with watched state (Jellyfin user `rohan`), "Pick unwatched"/"Pick all",
      device switch, sticky bar "3 episodes · 4.8 GB · Tab: 127 GB free → 122 GB after", Send disabled when it doesn't fit.
      API refuses a send that doesn't fit, and won't push a second copy of a title already there under another path.
      Headless test (`push-app/tools/c4.py`): picked E02/E05/E07 of Spider-Noir's 8 → exactly those 3 in `push/tab/`
      (removed again). Deep link `/#/pick?path=…Season 01&device=phone` opens that season with Phone selected.
      Screenshots `/projects/jf-player/push/browse-*.png`.)* Search the Jellyfin library; series → seasons → episodes with a running total
      against free space. This is where "Pick episodes" lands from Cinephage. Done = picking 3 of 10 episodes sends only those 3.
- [ ] **C5 Works on the phone.** Done = the full flow works in the Oppo's browser without zooming or horizontal scrolling.
- [x] **C6 `push.rohanfk.in` public.** *(2026-12-06 21:30: Access app `push` (created first) → tunnel config v22→v23 →
      CNAME. Public 302 → cloudflareaccess, connector `.26` → `/api/health` 200, rewatch/cinephage/oc/sutra/grantha/
      ananta/files unchanged. Recorded in `ananta-caddy.md`.)* Same pattern as `rewatch`: ingress on the `ananta-ui` tunnel before the catch-all,
      a proxied CNAME, and a CF Access app allowing Rohan's email. Access is the only gate. Recorded in `ananta-caddy.md`,
      with one line to vaikuntha-core. Done = the public URL gives 302 → cloudflareaccess without a login and the app after
      one, and the other tunnel names still answer.

## D. Cinephage button (cinephage session builds this from this spec)
- **Contract for the button (live on `http://10.0.10.40:8097`, all JSON, errors `{"error": "<one line>"}`):**
  - `POST /api/check {"paths": [<file or folder>…]}` → `{"items": [{path, name, size, known}], "devices": [{device, label,
    size (to add), total, on_device (count), of, fits (true/false/null = free unknown), free, free_age_s, pending, reserve}]}`.
    Folders work (film folder, season, whole series); `/data/…` and `/mnt/user/data/…` both accepted.
  - `POST /api/send {"device": "tab", "paths": […]}` → `{"results": [{rel, status: sent|already, size}]}`; 400 with
    "Doesn't fit on Tab: …" when it doesn't.
  - "Pick episodes" → open `https://push.rohanfk.in/#/pick?path=<season folder>&device=<name>` (until C6:
    `http://10.0.10.40:8097/…`). "Open progress" → `…/#/devices`.
- [x] **D-1 Hand-off.** *(2026-12-06: cinephage `PLAN.md` P15 rewritten to point here.)* Done = the cinephage `PLAN.md` has one line pointing to this section, after C2 is live.
- [x] **D-2 Button + popover.** *(2026-12-07, cinephage `fork-c191630d`: built on the film page, the series page and every season/episode row. New files `src/lib/components/fork/SendToDevice.svelte`, `src/lib/server/fork/push-app.ts`, `src/routes/api/fork/push/+server.ts`; the only upstream edits are new optional `seriesFolder` props on SeasonAccordion/EpisodeRow. Server-side proxy to `PUSH_APP_URL`, which defaults to `http://172.17.0.1:8097`: the Cinephage container rides `binhex-privoxyvpn`'s netns, where `10.0.10.40` is not routable but the docker bridge gateway reaches the published port. Popover: per device size, free space + age, fits, on-device; "Pick episodes" opens this app's picker; "Open progress" opens `#/devices`. Proven through the real route: an already-on-device send returned `already`; Friends S01E06 (161 MB) sent to the **phone** went `on device` and was removed again. The locked-tab arrival is A4/E2, not this item.)* "Send to" on film, series, season and episode pages. The popover shows one row per device:
      size, free space with age, fits / doesn't fit, and "on device" if it's already there. A season that doesn't fit
      shows "Pick episodes", which opens the push app's picker (C4). After a send it shows "Sending to Tab — open
      progress" (link to C3). Built as new files: one component and one server route proxying to the C2 API, plus a
      one-line insert per page. Done = from the MacBook in Cinephage, press Send to Tab on a season; it shows on the
      Devices page, arrives on the locked tab, and the upstream-sync diff for the button is new files plus ≤4 inserted lines.

## E. Moonfin adopts pushed files
**Status 2026-12-06:** E1 + E2 coded on branch `push-adopt` (from `upstream-3.1`, commit `188db2dc3`) and released as
`v3.1.1-30000173` (same signing cert, versionCode 30000173). Pushed files become download rows with source `push`;
`_deleteStoredFile` never deletes a push file. Scans on account ready + app resume + "Scan now" (Settings → Downloads →
Push folder). Interim manifest writer: `push-app/write_manifest.py <device>` (C1 replaces it); Jellyfin key `push`.
Analyzer: info lints only; manifest unit test passes. Nothing ticked until it works on the devices. ⚠️ Installing
30000173 on the tab is also jf-player PLAN 6.5 (first 3.1-based install over the old fork): check downloads survive.

**Status 2026-12-07:** phone has the push build in with All files access granted. First real push to it: Children of Men
(6.6 GB) sent 07:00 via `POST /api/send`, on device ~2 min later (~88 MB/s) with its `.en.srt`, and in `.jfpush.json`
under its library path. Rushmore (phone) and The Insider (tab) were re-sent the same way after their old-layout drops
were removed. Nothing on the phone's Downloads has been looked at yet — that is the E2/E3 check.
- [x] **E1 All files access + folder setting.** *(2026-12-06, tab, 30000173: access allowed, folder `/storage/emulated/0/Push`. 2026-12-07: phone granted All files access and the folder lists — pushed titles show in Downloads on the phone (Rohan).)* Done = Moonfin can list `push/<device>/` on the tab after one permission prompt.
- [ ] **E2 Adopt from the manifest.** *(2026-12-06 tab: scan "2 on device · 2 added"; The Gentlemen plays, and Jellyfin got the position (20.4 min, last played 11:00:30). 2026-12-07 phone: pushed films list in Downloads (Rohan), and removal works end to end — Rohan removed the phone's films and all four tab titles from the Devices page, the tab folder is 0 titles, and the programme data went with them. Still to check: play a phone push and see the position reach Jellyfin (it is still 0 for every pushed title), offline play + sync on return, and a removal dropping out of the tab's Downloads once 30000174 is on it.)* Moonfin scans `.jfpush.json` on start and on every Wi-Fi connect, and registers each
      file in the existing download store, so `OfflineFirstStreamResolver` and `SyncService` work unchanged. Files that
      disappear (removed via C3) drop out of Downloads. Done = a pushed film opened from the library in Moonfin shows as
      downloaded, plays the local file, and its progress/watched state lands on Jellyfin. Offline it plays from Downloads
      and syncs when the server is back (jf-player PLAN 5.1). A removed film is gone from Downloads after the next scan.
- [x] **E3 Delete hidden for pushed titles.** *(2026-12-06 21:35: built + released `v3.1.1-30000174` (branch `push-adopt`
      `d2a1e7f9c`, same cert, Latest). Detail page: Delete → "Remove at push.rohanfk.in" (explains + opens
      `push.rohanfk.in/#/devices`); episode-row delete and Downloads multi-select skip pushed titles with one dialog.
      Analyzer: no errors/warnings in the changed files. **2026-12-07 phone: works** — Rohan sees the replaced button,
      it opens the Devices page in the browser, and deleting from there removes the title.)* Done = a pushed title shows "Remove at push.rohanfk.in" in place of Delete.
- [ ] **E4 Release.** Done = a GitHub release that Obtainium picks up on the phone and tab, with E2 passing on both.

## F. Later: Netflix-style smart episodes (Rohan, 2026-12-05) — after A–E
**Wanted:** per series, new episodes are pushed automatically, the next unwatched ones are kept ready, and watched ones
are deleted. ⚠️ **Upstream Moonfin 3.1 already has this in-app** (in `upstream-3.1`, not yet installed on the tab):
"auto-download" follows a series and fetches new episodes, and "Smart downloads" (`smart_download_planner.dart`) keeps the next N
unwatched episodes and deletes watched ones it queued itself, run by a background refresh task. Open question: does that
task fire on a locked tab in Doze / ColorOS? Probably only in rare maintenance windows. That's why F0 comes first.
- [ ] **F0 Measure upstream first (L3).** On the 3.1 build, follow one series with Smart downloads on, Wi-Fi only, tab
      locked overnight. Done = recorded here: did a new or next episode land while locked, and how late? If yes, F is
      settings only and F1–F4 are dropped. If no, build F1–F4 on the push side, where A4 already proved the transport.
- [ ] **F1 Smart mode per series and device** (push app + Cinephage popover: "Keep next [N] ready on Tab").
      Done = the setting is saved and shown on the Devices page.
- [ ] **F2 Top-up.** A push-app job (every 15 min, plus on Jellyfin's new-item / played events) keeps the next N
      unwatched episodes after the furthest watched one in `push/<device>/`, inside the fit rule. Done = a newly imported
      episode of a followed series reaches the locked tab without anyone touching anything.
- [ ] **F3 Auto-remove watched.** An episode Jellyfin marks played (synced from Moonfin, E2) is unlinked after a grace
      period (default 1 day, so a half-finished rewatch isn't yanked). Only episodes smart mode pushed itself are removed;
      hand-sent ones stay (same rule as upstream's planner). Done = watch an episode on the tab, and a day later it's gone
      and the next one is there.
- [ ] **F4 It never fills the device.** When the next episode won't fit, it's skipped with one line on the Devices page
      ("Tab: no room for S02E05"), never a half-sync. Done = a test with low free space shows the line and no partial file.

## Done =
A title sent from Cinephage on the MacBook arrives on the locked tab and phone, plays in Moonfin with progress on
Jellyfin, and is removed again from `push.rohanfk.in`. Every box above is ticked.
