from contextlib import redirect_stdout
from hashlib import sha256
from importlib.util import find_spec
from io import StringIO
import json
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock

from tools.create_discovery_playlist import ImportProblem, publish
from tools.discover import build, candidates, exclusions, pick_track


def artist(aid, name, genre="folk"):
    return Record(id=str(aid), name=name, genres=[genre])


def track(aid, tid, available=True):
    return Record(available=available, artists=[artist(aid, "Example")], albums=[Record(id=tid + 20)],
                  id=str(tid), duration_ms=205000, title="Example", version=None)


class DiscoveryTests(unittest.TestCase):
    def test_credit_variants_ids_and_previous_artists(self):
        names = exclusions([{"artists": ["First & Second", "Третий и Четвёртый"],
                             "ym_artists": [{"id": "5"}]}], [{"artist": "Fifth", "artist_id": "6"}])
        sample = [artist(n, label) for n, label in enumerate(
            ["first", "SECOND", "третий", "Четвертый", "fifth", "Alias", "Another", "Fresh"])]
        self.assertEqual([x["artist"] for x in candidates(sample, names, set(), "abc", False)], ["Fresh"])

    def test_bands_and_diversity(self):
        options = [artist(i, f"Band {i}", "new" if i == 7 else "old") for i in range(1, 12)]
        self.assertEqual(candidates(options, (set(), set()), {"old"}, "x", False)[0]["position"], 7)
        self.assertEqual(candidates(options, (set(), set()), {"old"}, "x", True)[0]["position"], 11)

    def test_filters_unavailable_or_unrelated_tracks(self):
        a = {"artist_id": "9"}
        self.assertIsNone(pick_track(a, [track(9, 1, False), track(8, 2)]))
        self.assertEqual(pick_track(a, [track(9, 3)])["album_id"], "23")

    def test_repeated_neighbor_does_not_repeat_in_batch(self):
        client = Mock()
        client.artists_similar.side_effect = lambda aid, **kw: Record(
            artist=artist(aid, "Seed"), similar_artists=[artist(3, "Shared")])
        client.artists_tracks.return_value = Record(tracks=[track(3, 10)])
        result = build(client, ["1", "2"], [], [], 1, pause=lambda seconds: None)
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["skipped"], ["2"])


class PlaylistTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.me.account.uid = 42
        self.client.users_playlists_list.return_value = []
        self.client.tracks.return_value = [track(2, 1), track(3, 2)]
        base = dict(uid=42, visibility="private", kind=7, title="Test")
        self.empty = Record(**base, track_count=0, revision=3, tracks=[])
        self.saved = Record(**base, track_count=2, revision=4, tracks=[Record(id=1), Record(id=2)])
        self.client.users_playlists_create.return_value = self.empty
        self.client.users_playlists.return_value = self.saved
        self.allowed = {sha256(b"yandex_music:42").hexdigest()}

    def run_publish(self):
        with redirect_stdout(StringIO()):
            return publish(self.client, self.allowed, "Test", [("1", "21"), ("2", "22")])

    def test_disallowed_account_cannot_write(self):
        self.allowed.clear()
        with self.assertRaises(ImportProblem):
            self.run_publish()
        self.client.users_playlists_create.assert_not_called()

    def test_unavailable_stops_before_creation(self):
        self.client.tracks.return_value = [track(2, 1)]
        with self.assertRaises(ImportProblem):
            self.run_publish()
        self.client.users_playlists_create.assert_not_called()

    def test_no_existing_playlist_is_modified(self):
        self.client.users_playlists_list.return_value = [self.saved]
        self.assertEqual(self.run_publish()[1], "already present")
        self.saved.tracks.reverse()
        with self.assertRaises(ImportProblem):
            self.run_publish()
        self.client.users_playlists_change.assert_not_called()
        self.client.users_playlists_create.assert_not_called()

    @unittest.skipUnless(find_spec("yandex_music"), "Optional Yandex SDK missing")
    def test_private_creation_and_single_insert(self):
        self.assertEqual(self.run_publish()[1], "created")
        self.client.users_playlists_create.assert_called_once_with(
            "Test", visibility="private", user_id=42, timeout=30)
        call = self.client.users_playlists_change.call_args
        self.assertEqual(call.kwargs["revision"], 3)
        self.assertEqual(json.loads(call.args[1]), [{"op": "insert", "at": 0, "tracks": [
            {"id": "1", "albumId": "21"}, {"id": "2", "albumId": "22"}]}])

    @unittest.skipUnless(find_spec("yandex_music"), "Optional Yandex SDK missing")
    def test_public_response_does_not_receive_tracks(self):
        self.empty.visibility = "public"
        with self.assertRaises(ImportProblem):
            self.run_publish()
        self.client.users_playlists_change.assert_not_called()

    @unittest.skipUnless(find_spec("yandex_music"), "Optional Yandex SDK missing")
    def test_readback_verifies_order_after_network_error(self):
        self.client.users_playlists_change.side_effect = TimeoutError()
        self.assertEqual(self.run_publish()[1], "created")
        self.client.users_playlists_change.assert_called_once()
        self.saved.tracks.reverse()
        with self.assertRaises(ImportProblem):
            self.run_publish()
