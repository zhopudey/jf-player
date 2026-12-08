"""PUSH_PLAN C1 tests: fit rule, manifest round-trip, send/remove on a fake /data tree.
Run: python3 -m unittest discover -s tests   (from push-app/)"""
import json
import os
import tempfile
import unittest

from pushapp.engine import GB, MANIFEST, Engine, Item, PushError, clean_name, fits


class FakeJF:
    def __init__(self, media):
        self.media, self.known = media, {}

    def add(self, rel, id, name):
        self.known[os.path.join(self.media, rel)] = Item(id, name)

    def item_for(self, path):
        return self.known.get(path)

    def paths(self):
        return list(self.known)


class FakeST:
    def __init__(self):
        self.scans = []

    def scan(self, folder, subs):
        self.scans.append((folder, subs))


class FitRule(unittest.TestCase):
    def test_fits_exactly_at_reserve(self):
        self.assertTrue(fits(free=30 * GB, pending=5 * GB, size=15 * GB, reserve=10 * GB))

    def test_one_byte_over(self):
        self.assertFalse(fits(free=30 * GB, pending=5 * GB, size=15 * GB + 1, reserve=10 * GB))

    def test_pending_counts(self):
        self.assertTrue(fits(free=30 * GB, pending=0, size=15 * GB, reserve=10 * GB))
        self.assertFalse(fits(free=30 * GB, pending=6 * GB, size=15 * GB, reserve=10 * GB))

    def test_already_below_reserve(self):
        self.assertFalse(fits(free=9 * GB, pending=0, size=1, reserve=10 * GB))


class EngineTest(unittest.TestCase):
    FILM = "rk-movies-english/Heat (1995)/Heat (1995).mkv"
    EP1 = "tv-shows-english/Show/Season 01/Show S01E01.mkv"
    EP2 = "tv-shows-english/Show/Season 01/Show S01E02.mkv"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = self.tmp.name
        self.media = os.path.join(self.data, "media")
        for rel, n in [(self.FILM, 1000), (self.EP1, 300), (self.EP2, 400)]:
            self._file(rel, n)
        self._file("rk-movies-english/Heat (1995)/Heat (1995).en.srt", 7)
        self._file("rk-movies-english/Heat (1995)/Heat (1995).nfo", 5)
        self._file("rk-movies-english/Heat (1995)/poster.jpg", 5)
        self.jf = FakeJF(self.media)
        self.jf.add(self.FILM, "heat", "Heat")
        self.jf.add(self.EP1, "e1", "Show S01E01")
        self.jf.add(self.EP2, "e2", "Show S01E02")
        self.st = FakeST()
        os.makedirs(os.path.join(self.data, "push", "tab"))
        self.eng = Engine(self.data, self.jf, self.st, {"tab": {"folder": "u554i"}}, owner=None)
        self.tab = os.path.join(self.data, "push", "tab")

    def tearDown(self):
        self.tmp.cleanup()

    def _file(self, rel, n):
        p = os.path.join(self.media, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(b"x" * n)

    def manifest(self):
        with open(os.path.join(self.tab, MANIFEST)) as f:
            return json.load(f)

    def test_send_hardlinks_video_and_subs_only(self):
        r = self.eng.send("tab", [os.path.join(self.media, self.FILM)])
        self.assertEqual([(x.status, x.size) for x in r], [("sent", 1007)])
        d = os.path.join(self.tab, "rk-movies-english/Heat (1995)")
        self.assertEqual(sorted(os.listdir(d)), ["Heat (1995).en.srt", "Heat (1995).mkv"])
        st = os.stat(os.path.join(d, "Heat (1995).mkv"))
        self.assertEqual(st.st_nlink, 2)
        self.assertTrue(os.path.samefile(os.path.join(d, "Heat (1995).mkv"), os.path.join(self.media, self.FILM)))
        self.assertEqual(self.st.scans, [("u554i", [MANIFEST, "rk-movies-english/Heat (1995)"])])

    def test_manifest_round_trip(self):
        self.eng.send("tab", [self.FILM, self.EP2])
        m = self.manifest()
        self.assertEqual(m, {"version": 1, "items": [
            {"path": self.FILM, "itemId": "heat", "size": 1000, "name": "Heat"},
            {"path": self.EP2, "itemId": "e2", "size": 400, "name": "Show S01E02"},
        ]})
        self.assertEqual(self.eng.read_manifest("tab"), m)
        # rebuilding from the folder gives the same manifest
        self.assertEqual(self.eng.build_manifest("tab"), (m, []))
        self.assertFalse(any(n.startswith(".syncthing") for n in os.listdir(self.tab)))

    def test_send_twice_is_already(self):
        self.eng.send("tab", [self.EP1])
        r = self.eng.send("tab", [self.EP1])
        self.assertEqual(r[0].status, "already")
        self.assertTrue(self.eng.on_device("tab", os.path.join(self.media, self.EP1)))

    def test_bad_path_changes_nothing(self):
        with self.assertRaises(PushError):
            self.eng.send("tab", [self.EP1, "tv-shows-english/Show/Season 01/missing.mkv"])
        self.assertEqual(self.eng.pushed("tab"), [])
        with self.assertRaises(PushError):
            self.eng.send("tab", ["/etc/passwd"])
        with self.assertRaises(PushError):
            self.eng.send("tab", ["../../etc/passwd"])
        with self.assertRaises(PushError):
            self.eng.send("phone", [self.EP1])

    def test_not_in_jellyfin_refused(self):
        self._file("rk-movies-english/New (2026)/New (2026).mkv", 10)
        with self.assertRaisesRegex(PushError, "Jellyfin"):
            self.eng.send("tab", ["rk-movies-english/New (2026)/New (2026).mkv"])

    def test_remove_unlinks_prunes_and_keeps_library(self):
        self.eng.send("tab", [self.FILM, self.EP1, self.EP2])
        r = self.eng.remove("tab", [self.FILM, self.EP1])
        self.assertEqual([(x.status, x.size) for x in r], [("removed", 1007), ("removed", 300)])
        self.assertEqual(self.eng.pushed("tab"), [self.EP2])
        self.assertFalse(os.path.exists(os.path.join(self.tab, "rk-movies-english")))  # pruned
        self.assertTrue(os.path.isdir(os.path.join(self.tab, "tv-shows-english/Show/Season 01")))
        self.assertEqual(os.stat(os.path.join(self.media, self.FILM)).st_nlink, 1)
        self.assertTrue(os.path.exists(os.path.join(self.media, "rk-movies-english/Heat (1995)/Heat (1995).en.srt")))
        self.assertEqual([e["itemId"] for e in self.manifest()["items"]], ["e2"])
        self.assertEqual(self.eng.remove("tab", [self.FILM])[0].status, "absent")

    def test_remove_accepts_pushed_path(self):
        self.eng.send("tab", [self.EP1])
        self.eng.remove("tab", [os.path.join(self.tab, self.EP1)])
        self.assertEqual(self.eng.pushed("tab"), [])
        self.assertEqual(self.manifest()["items"], [])

    def test_legacy_file_keeps_old_entry(self):
        # files pushed before the engine (movies/<folder>/…) don't mirror the library;
        # their hand-written manifest entry survives a rebuild
        p = os.path.join(self.tab, "movies/Old/Old.mkv")
        os.makedirs(os.path.dirname(p))
        with open(p, "wb") as f:
            f.write(b"y" * 50)
        with open(os.path.join(self.tab, MANIFEST), "w") as f:
            json.dump({"version": 1, "items": [{"path": "movies/Old/Old.mkv", "itemId": "old", "size": 50, "name": "Old"}]}, f)
        self.eng.send("tab", [self.EP1])
        self.assertEqual([e["itemId"] for e in self.manifest()["items"]], ["old", "e1"])  # folder order: movies/ < tv-shows-english/

    def test_unknown_file_reported(self):
        p = os.path.join(self.tab, "stray/x.mkv")
        os.makedirs(os.path.dirname(p))
        open(p, "wb").close()
        m, unknown = self.eng.build_manifest("tab")
        self.assertEqual(unknown, ["stray/x.mkv"])
        self.assertEqual(m["items"], [])

    def test_expand_folders(self):
        self.assertEqual(self.eng.expand([os.path.join(self.media, "tv-shows-english/Show")]), [self.EP1, self.EP2])
        self.assertEqual(self.eng.expand(["rk-movies-english/Heat (1995)", self.FILM]), [self.FILM])
        self.eng.send("tab", [self.EP1])
        self.assertEqual(self.eng.expand(["tv-shows-english/Show"], device="tab"), [self.EP1])

    def test_size_of_counts_subs(self):
        self.assertEqual(self.eng.size_of(self.FILM), 1007)
        self.assertEqual(self.eng.size_of(self.EP1), 300)


class ColonInPath(unittest.TestCase):
    """2026-12-08: Android cannot create `:` in a path, so a colon title never arrived on the phone
    or the tab (the hardlink was there and hashed; the devices sat at 0 %). See PUSH_PLAN.md."""

    FILM = "rk-movies-hindi/Dhurandhar: The Revenge/Dhurandhar The Revenge (2026) - x.mp4"
    SUB = "rk-movies-hindi/Dhurandhar: The Revenge/Dhurandhar The Revenge (2026) - x.en.srt"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = self.tmp.name
        self.media = os.path.join(self.data, "media")
        for rel, n in [(self.FILM, 100), (self.SUB, 7)]:
            p = os.path.join(self.media, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as f:
                f.write(b"x" * n)
        self.jf = FakeJF(self.media)
        self.jf.add(self.FILM, "revenge", "Dhurandhar: The Revenge")
        self.eng = Engine(self.data, self.jf, FakeST(), {"phone": {"folder": "md9n2"}}, owner=None)
        self.phone = os.path.join(self.data, "push", "phone")
        os.makedirs(self.phone)

    def tearDown(self):
        self.tmp.cleanup()

    def test_send_cleans_the_device_path(self):
        self.eng.send("phone", [self.FILM])
        d = os.path.join(self.phone, "rk-movies-hindi/Dhurandhar - The Revenge")
        self.assertEqual(sorted(os.listdir(d)),
                         ["Dhurandhar The Revenge (2026) - x.en.srt", "Dhurandhar The Revenge (2026) - x.mp4"])
        self.assertFalse(os.path.exists(os.path.join(self.phone, "rk-movies-hindi/Dhurandhar:")))

    def test_manifest_and_lookup_use_the_clean_path(self):
        self.eng.send("phone", [self.FILM])
        dev_rel = "rk-movies-hindi/Dhurandhar - The Revenge/Dhurandhar The Revenge (2026) - x.mp4"
        self.assertEqual(self.eng.read_manifest("phone")["items"],
                         [{"path": dev_rel, "itemId": "revenge", "size": 100,
                           "name": "Dhurandhar: The Revenge"}])
        # rebuilding from the folder keeps the item (the clean name has to map back to the library)
        self.assertEqual(self.eng.build_manifest("phone")[0], self.eng.read_manifest("phone"))
        self.assertTrue(self.eng.on_device("phone", self.FILM))       # library path
        self.assertTrue(self.eng.on_device("phone", dev_rel))         # device path
        self.assertEqual(self.eng.pushed("phone"), [dev_rel])

    def test_remove_accepts_either_path(self):
        dev_rel = "rk-movies-hindi/Dhurandhar - The Revenge/Dhurandhar The Revenge (2026) - x.mp4"
        self.eng.send("phone", [self.FILM])
        self.assertEqual(self.eng.remove("phone", [dev_rel])[0].status, "removed")
        self.assertEqual(self.eng.pushed("phone"), [])
        self.assertFalse(os.path.exists(os.path.join(self.phone, "rk-movies-hindi")))
        self.assertEqual(self.eng.remove("phone", [self.FILM])[0].status, "absent")

    def test_legacy_colon_link_still_removable(self):
        # a link made before the fix sits at the verbatim path; remove has to find it
        legacy = os.path.join(self.phone, self.FILM)
        os.makedirs(os.path.dirname(legacy))
        os.link(os.path.join(self.media, self.FILM), legacy)
        self.assertEqual(self.eng.remove("phone", [self.FILM])[0].status, "removed")
        self.assertEqual(self.eng.pushed("phone"), [])

    def test_clean_name(self):
        self.assertEqual(clean_name("Dhurandhar: The Revenge"), "Dhurandhar - The Revenge")
        self.assertEqual(clean_name('A?B*C"D<E>F|G'), "A-B-C-D-E-F-G")
        self.assertEqual(clean_name("Heat (1995)."), "Heat (1995)")
        self.assertEqual(clean_name("..."), "_")


if __name__ == "__main__":
    unittest.main()
