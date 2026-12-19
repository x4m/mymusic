import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace as Obj
import tempfile
import unittest
from unittest.mock import Mock


spec = importlib.util.spec_from_file_location(
    "export_yandex", Path(__file__).resolve().parents[1] / "tools" / "export_yandex.py"
)
exporter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exporter)


class FakeClient:
    def __init__(self, uid=123):
        self.me = Obj(account=Obj(uid=uid))
        self.refs = [Obj(id=11, album_id=21, timestamp="2026-01-01"),
                     Obj(id=12, album_id=22, timestamp="2026-01-02")]
        self.revision = 3
        self.calls = 0
        self.fail_metadata = False
        self.change_during_import = False

    def users_likes_tracks(self):
        self.calls += 1
        revision = self.revision + (self.change_during_import and self.calls % 2 == 0)
        return Obj(tracks=self.refs, revision=revision)

    def tracks(self, ids):
        if self.fail_metadata:
            raise ConnectionError("synthetic failure")
        return [Obj(id=12, title="Fictional second track", version=None,
                    duration_ms=120000, available=False, artists=[Obj(id=7, name="Example")],
                    albums=[Obj(id=22, title="Example album")])]


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dataset = Path(self.temp.name)
        self.client = FakeClient()

    def export(self, **kwargs):
        return exporter.export_likes(self.client, "ym-1", self.dataset, **kwargs)

    def test_missing_and_unavailable_tracks_are_retained_and_not_zipped(self):
        result = self.export(expected_count=2)
        self.assertEqual(result["track_count"], 2)
        self.assertEqual(result["metadata_missing"], 1)
        self.assertIsNone(result["tracks"][0]["metadata"])
        self.assertEqual(result["tracks"][1]["metadata"]["track_id"], "12")
        self.assertFalse(result["tracks"][1]["metadata"]["available"])

    def test_repeat_export_does_not_rewrite_snapshot(self):
        self.export()
        path = self.dataset / "sources/yandex/ym-1.json"
        original = path.read_bytes()
        original_mtime = path.stat().st_mtime_ns
        self.export()
        self.assertEqual(original, path.read_bytes())
        self.assertEqual(original_mtime, path.stat().st_mtime_ns)

    def test_failed_or_changed_import_preserves_last_good_snapshot(self):
        self.export()
        path = self.dataset / "sources/yandex/ym-1.json"
        original = path.read_bytes()
        self.client.fail_metadata = True
        with self.assertRaises(ConnectionError):
            self.export()
        self.assertEqual(original, path.read_bytes())
        self.client.fail_metadata = False
        self.client.change_during_import = True
        with self.assertRaises(exporter.ImportProblem):
            self.export()
        self.assertEqual(original, path.read_bytes())

    def test_account_mixups_are_rejected(self):
        self.export()
        with self.assertRaises(exporter.ImportProblem):
            exporter.export_likes(self.client, "ym-2", self.dataset)
        other = FakeClient(uid=999)
        with self.assertRaises(exporter.ImportProblem):
            exporter.export_likes(other, "ym-1", self.dataset)

    def test_expected_count_and_unsafe_alias_fail(self):
        with self.assertRaises(exporter.ImportProblem):
            self.export(expected_count=3)
        with self.assertRaises(exporter.ImportProblem):
            exporter.export_likes(self.client, "../escape", self.dataset)
        self.assertFalse((self.dataset / "sources").exists())

    def test_metadata_uses_an_allowlist(self):
        track = self.client.tracks([])[0]
        track.lyrics = "Must not be exported"
        track.download_url = "Must not be exported"
        encoded = json.dumps(exporter.metadata(track))
        self.assertNotIn("Must not", encoded)

    def test_public_favorites_can_omit_liked_tracks(self):
        playlist_id = "lk.00000000-0000-0000-0000-000000000001"
        sdk = Mock()
        track = self.client.tracks([])[0]
        sdk.playlist.return_value = Obj(kind=3, uid=123, playlist_uuid=playlist_id,
                                        tracks=[Obj(id=12, track=track)])
        sdk.users_likes_tracks.return_value = Obj(uid=123, playlist_uuid=playlist_id,
                                                  tracks=self.client.refs, revision=3)
        sdk.tracks.return_value = [Obj(id=11, title="Extra entry")]
        url = f"https://music.yandex.ru/playlists/{playlist_id}?source=share"
        result = exporter.export_likes(sdk, "ym-1", self.dataset, playlist_id=url)
        self.assertEqual([r["metadata"]["track_id"] for r in result["tracks"]], ["11", "12"])
        sdk.tracks.assert_called_once_with(["11:21"])
        self.assertEqual(sdk.users_likes_tracks.call_count, 2)
        self.assertFalse(result["list_complete"])

    def test_public_read_cannot_replace_owner_snapshot(self):
        self.export()
        path = self.dataset / "sources/yandex/ym-1.json"
        original = path.read_bytes()
        playlist_id = "lk.00000000-0000-0000-0000-000000000003"
        sdk = Mock()
        sdk.playlist.return_value = Obj(kind=3, uid=123, playlist_uuid=playlist_id, tracks=[])
        with self.assertRaisesRegex(exporter.ImportProblem, "Public likes"):
            exporter.export_likes(sdk, "ym-1", self.dataset, playlist_id=playlist_id)
        self.assertEqual(path.read_bytes(), original)

    def test_wrong_owner_and_unrelated_url_do_not_publish(self):
        playlist_id = "lk.00000000-0000-0000-0000-000000000002"
        sdk = Mock()
        sdk.playlist.return_value = Obj(kind=3, uid=123, playlist_uuid=playlist_id, tracks=[])
        sdk.users_likes_tracks.return_value = Obj(uid=456, playlist_uuid=playlist_id, tracks=[])
        with self.assertRaises(exporter.ImportProblem):
            exporter.export_likes(sdk, "ym-1", self.dataset, playlist_id=playlist_id)
        with self.assertRaises(exporter.ImportProblem):
            exporter.favorites_id(f"https://example.org/playlists/{playlist_id}")
        self.assertFalse((self.dataset / "sources").exists())


if __name__ == "__main__":
    unittest.main()
