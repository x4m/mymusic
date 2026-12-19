import unittest

from tools.inventory import inventory


def snapshot(alias, entries):
    return {
        "provider": "yandex_music", "account_alias": alias, "account_key": alias,
        "access": "owner", "list_complete": True, "track_count": len(entries),
        "tracks": [
            {"position": pos, "track_id": key, "album_id": None, "liked_at": None,
             "metadata": None if title is None else {
                 "track_id": key, "title": title, "version": version,
                 "artists": [{"name": "Example"}], "available": available}}
            for pos, (key, title, version, available) in enumerate(entries)
        ],
    }


class InventoryTests(unittest.TestCase):
    def test_overlap_version_candidates_and_unknowns(self):
        a = snapshot("a", [("1", "Song", None, False), ("2", None, None, None)])
        b = snapshot("b", [("1", "Song", None, True), ("3", " SONG ", None, True),
                           ("4", "Song", "Live", False)])
        b.update(access="public", list_complete=False)
        rows, summary = inventory([a, b])
        self.assertEqual(len(rows), 4)
        self.assertEqual([s["account"] for s in rows[0]["sources"]], ["a", "b"])
        self.assertEqual(summary["intersections"][0]["count"], 1)
        self.assertEqual(summary["accounts"]["b"]["exclusive"], 2)
        self.assertEqual(summary["candidate_groups"], [["ym:1", "ym:3"]])
        self.assertEqual(summary["unverified_accounts"], ["b"])
        self.assertEqual(summary["unavailable_everywhere"], ["ym:4"])
        self.assertEqual(summary["missing_metadata"], ["ym:2"])
