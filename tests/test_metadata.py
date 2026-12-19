import contextlib
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from tools.compare import comparison, overlap, pairs, prepare, strict_overlap
from tools.enrich_yandex import collect
from tools.import_local import extract
from tools.inventory import add_local, inventory


def track(key, title, artist="Example", ms=100000):
    return {"id": key, "title": title, "artists": [artist], "duration_ms": ms,
            "sources": [{"account": "a", "available": True, "album_id": "10", "copies": 1}]}


class MetadataTests(unittest.TestCase):
    def test_extract_keeps_only_selected_tags_and_separates_mbid_types(self):
        uid = "12345678-1234-4abc-8000-123456789abc"
        row = extract({"title": [" Example "], "artist": ["A", "B"], "date": ["2002-07-12"],
                       "bpm": ["89.5"], "lyrics": ["discard"], "album": ["https://example.com"],
                       "musicbrainz_trackid": [uid], "musicbrainz_releasetrackid": ["invalid"]}, 12.34)
        self.assertEqual(row["duration_ms"], 12340)
        self.assertEqual(row["musicbrainz"], {"recording": [uid]})
        self.assertEqual(row["artists"], ["A", "B"])
        self.assertEqual(row["year_tag"], 2002)
        self.assertEqual(row["bpm"], 89.5)
        self.assertIsNone(row["album"])
        self.assertNotIn("lyrics", row)
        self.assertEqual(extract({}, 0)["artists"], [])

    def test_enrichment_preserves_saved_and_listed_releases(self):
        doc = {"account_alias": "test", "account_key": "owner", "provider": "yandex_music",
               "access": "owner", "list_complete": True, "track_count": 2, "tracks": []}
        for i in range(2):
            doc["tracks"].append({
                "position": i, "track_id": str(i), "album_id": "10", "liked_at": None,
                "metadata": {"track_id": str(i), "title": "T", "albums": [{"id": "11"}],
                             "artists": [{"id": "1", "name": "A"}]}})
        albums = {"10": {"id": "10", "genre": "old"}, "11": {"id": "11", "genre": "new"}}
        rows, summary = inventory([doc], albums, {"1": {"id": "1", "genres": ["a"]}})
        self.assertEqual(summary["accounts"]["test"]["distinct"], 2)
        self.assertEqual(rows[0]["ym_releases"], [dict(albums["10"], saved=True),
                                                  dict(albums["11"], listed=True)])
        self.assertEqual(rows[1]["ym_artists"][0]["genres"], ["a"])
        self.assertNotIn("saved", albums["10"])

    def test_cache_retries_missing_ids_and_excludes_unrequested_metadata(self):
        calls = []

        def artists(ids, timeout):
            calls.append(ids)
            return [SimpleNamespace(id=i, genres=["genre"], biography="discard")
                    for i in [ids[0], "extra"]]

        with TemporaryDirectory() as tmp, contextlib.redirect_stdout(StringIO()):
            for _ in range(3):
                collect(Path(tmp), SimpleNamespace(artists=artists), "artists", ["1", "2"], False)
            cached = (Path(tmp) / "metadata/ym-artists.jsonl").read_text().splitlines()
        self.assertEqual(calls, [["1", "2"], ["2"]])
        self.assertEqual([json.loads(s) for s in cached], [{"id": i, "genres": ["genre"]} for i in "12"])

    def test_local_copy_count_never_creates_extra_votes(self):
        record = dict(track("local:x", "X"), copies=3)
        catalog, report = [], {}
        add_local({"local:x": record}, catalog, report)
        self.assertEqual(report["local_files"], 3)
        self.assertEqual(report["distinct_track_ids"], 1)
        self.assertEqual(record["copies"], 3)
        self.assertEqual(catalog[0]["sources"], [{"collection": "ipod", "copies": 3}])

    def test_contrasts_and_reversible_cyrillic_lookup(self):
        name = "Пример"
        broken = name.encode("cp1251").decode("latin1")
        src = {"local": [track("local:1", "First", broken), track("local:2", None, name)],
               "vk": [track("vk:1", "First", name, 103000), track("vk:2", "First", name, None)],
               "ym": [track("ym:1", "Second", name)]}
        catalog = src["local"] + src["vk"] + src["ym"]
        before = json.dumps(catalog)
        self.assertIn("Second", comparison(catalog))
        self.assertEqual(json.dumps(catalog), before)
        indexes, repaired = prepare(src)
        self.assertEqual(repaired, 1)
        self.assertEqual(overlap(src["local"], indexes["vk"])["close"], 1)
        self.assertEqual(strict_overlap(src["local"], src["vk"]), 0)
        self.assertEqual(strict_overlap([track("v", "first", name)], src["vk"]), 1)
        self.assertEqual(overlap(src["local"], indexes["ym"])["different"], 1)
        self.assertEqual(len(pairs(indexes)), 1)
        src["vk"][0]["duration_ms"] += 1
        self.assertEqual(pairs(indexes), [])
        self.assertEqual(overlap(src["local"], indexes["vk"])["title"], 1)
