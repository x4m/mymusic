"""Read Yandex likes into a separate dataset; never write to the music service."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urlparse


class ImportProblem(Exception):
    """An error whose message is safe to show without service credentials."""


def atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as handle:
            name = handle.name
            json.dump(value, handle, ensure_ascii=False, sort_keys=True, indent=2)
            handle.write("\n")
        os.replace(name, path)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def text_id(value) -> str | None:
    return None if value is None else str(value)


def reference(track) -> dict:
    track_id = text_id(track.id)
    if not track_id:
        raise ImportProblem("A liked entry has no track ID; import stopped.")
    timestamp = getattr(track, "timestamp", None)
    if isinstance(timestamp, datetime):
        timestamp = timestamp.isoformat()
    return {
        "track_id": track_id,
        "album_id": text_id(getattr(track, "album_id", None)),
        "liked_at": timestamp,
    }


def metadata(track) -> dict:
    """Allowlist descriptive fields; exclude lyrics, media URLs, and account data."""
    return {
        "track_id": str(track.id),
        "title": getattr(track, "title", None),
        "version": getattr(track, "version", None),
        "duration_ms": getattr(track, "duration_ms", None),
        "available": getattr(track, "available", None),
        "artists": [
            {"id": text_id(getattr(artist, "id", None)), "name": artist.name}
            for artist in (getattr(track, "artists", None) or [])
        ],
        "albums": [
            {"id": text_id(getattr(album, "id", None)), "title": album.title}
            for album in (getattr(track, "albums", None) or [])
        ],
    }


def favorites_id(value: str) -> str:
    url = urlparse(value)
    if url.scheme == "https" and url.hostname in ("music.yandex.ru", "music.yandex.com"):
        value = url.path.removeprefix("/playlists/").rstrip("/")
    if not re.fullmatch(r"lk\.[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", value, re.I):
        raise ImportProblem("Expected a Yandex Music Favorites URL or lk. UUID.")
    return value


def export_likes(client, account: str, dataset: Path, expected_count=None, playlist_id=None) -> dict:
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", account):
        raise ImportProblem("Account alias must contain only letters, digits, _ or -.")
    dataset = dataset.resolve()
    project = Path(__file__).resolve().parents[1]
    if dataset == project or project in dataset.parents:
        raise ImportProblem("Choose a dataset directory outside the public software repository.")

    playlist = None
    if playlist_id is not None:
        playlist_id = favorites_id(playlist_id)
        playlist = client.playlist(playlist_id, timeout=30)
        if (not playlist or str(playlist.kind) != "3"
                or playlist.playlist_uuid != playlist_id):
            raise ImportProblem("Could not verify this Favorites playlist.")
        uid = playlist.uid
    else:
        uid = getattr(getattr(getattr(client, "me", None), "account", None), "uid", None)
    if uid is None:
        raise ImportProblem("The client has no authenticated account.")
    account_key = hashlib.sha256(f"yandex_music:{uid}".encode()).hexdigest()
    destination = dataset / "sources" / "yandex" / f"{account}.json"
    previous = read_json(destination)
    if previous and previous.get("account_key") != account_key:
        raise ImportProblem("This alias belongs to a different account; choose its original login.")
    if playlist is not None and previous and previous.get("access") != "public":
        raise ImportProblem("Public likes can omit tracks. Sign in to refresh this snapshot.")
    if destination.parent.exists():
        for other in destination.parent.glob("*.json"):
            if other != destination and read_json(other).get("account_key") == account_key:
                raise ImportProblem("This account was already imported under another alias.")

    def read_likes():
        result = (client.users_likes_tracks(user_id=uid, timeout=30)
                  if playlist is not None else client.users_likes_tracks())
        if result is None or getattr(result, "tracks", None) is None:
            raise ImportProblem("The API returned no likes list.")
        if str(getattr(result, "uid", uid)) != str(uid):
            raise ImportProblem("Likes belong to a different account.")
        if playlist is not None and result.playlist_uuid != playlist_id:
            raise ImportProblem("Likes point to a different playlist.")
        return result

    likes = read_likes()
    refs = [reference(track) for track in likes.tracks]
    if expected_count is not None and len(refs) != expected_count:
        raise ImportProblem(f"Expected {expected_count} entries; API returned {len(refs)}.")
    revision = getattr(likes, "revision", None)
    checkpoint_path = dataset / ".staging" / f"yandex-{account}.json"
    checkpoint = read_json(checkpoint_path)
    access = "public" if playlist is not None else "owner"
    identity = {"account_key": account_key, "access": access, "revision": revision, "references": refs}
    if any(checkpoint.get(key) != value for key, value in identity.items()):
        checkpoint = {**identity, "metadata": {}}
    cache = checkpoint.setdefault("metadata", {})
    if playlist is not None:
        # A playlist may omit liked items. Only the likes endpoint determines membership.
        liked_ids = {ref["track_id"] for ref in refs}
        for item in playlist.tracks or []:
            key = str(item.id)
            if key not in liked_ids:
                raise ImportProblem("Playlist and likes disagree about membership. Retry the export.")
            if item.track is not None and str(item.track.id) == key:
                cache[key] = metadata(item.track)
    atomic_json(checkpoint_path, checkpoint)

    pending = list(dict.fromkeys(
        f"{ref['track_id']}:{ref['album_id']}" if ref["album_id"] else ref["track_id"]
        for ref in refs if cache.get(ref["track_id"]) is None
    ))
    for offset in range(0, len(pending), 50):
        batch = pending[offset:offset + 50]
        returned = client.tracks(batch)
        if returned is None:
            raise ImportProblem("Metadata request returned no response; progress was saved.")
        requested = {key.split(":", 1)[0] for key in batch}
        for track in returned:
            if track is not None and str(track.id) in requested:
                cache[str(track.id)] = metadata(track)
        # Missing metadata does not remove a liked entry; a later run retries it.
        atomic_json(checkpoint_path, checkpoint)

    final = read_likes()
    if ([reference(track) for track in final.tracks] != refs
            or getattr(final, "revision", None) != revision):
        raise ImportProblem("Likes changed during export; rerun to obtain a stable snapshot.")

    rows = [
        {
            "position": position,
            **ref,
            "metadata_status": "returned" if cache.get(ref["track_id"]) else "not_returned",
            "metadata": cache.get(ref["track_id"]),
        }
        for position, ref in enumerate(refs)
    ]
    result = {
        "schema_version": "0.1",
        "provider": "yandex_music",
        "account_alias": account,
        "account_key": account_key,
        "revision": revision,
        "access": access,
        "list_complete": access == "owner",
        "track_count": len(rows),
        "metadata_missing": sum(row["metadata"] is None for row in rows),
        "tracks": rows,
    }
    previous_payload = {key: value for key, value in previous.items() if key != "captured_at"}
    if previous_payload != result:
        result["captured_at"] = datetime.now(timezone.utc).isoformat()
        atomic_json(destination, result)
    else:
        result = previous
    return result


def authenticate(token_env: str | None, account: str):
    try:
        from yandex_music import Client
        from yandex_music.exceptions import DeviceAuthError
        from yandex_music.utils.request import Request
    except ImportError:
        raise ImportProblem("Install requirements-yandex.txt in a virtual environment.") from None
    if token_env:
        token = os.environ.get(token_env)
        if not token:
            raise ImportProblem("The requested token environment variable is empty.")
        return Client(token, request=Request(timeout=45)).init()
    client = Client(request=Request(timeout=45))
    if not hasattr(client, "device_auth"):
        raise ImportProblem("Installed yandex-music lacks Device Flow; upgrade it.")

    def show_code(code):
        print(f"Account alias: {account}. Choose that account on the Yandex page.", flush=True)
        print(f"Open {code.verification_url} and enter {code.user_code} "
              f"within {code.expires_in} seconds.", flush=True)

    # Keep the access token only in this process; never print or persist it.
    try:
        client.device_auth(on_code=show_code, device_name=f"mymusic {account}")
    except DeviceAuthError:
        raise ImportProblem("Device sign-in failed. Restart the import to get a new code.") from None
    return client.init()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", required=True, help="Stable alias, e.g. ym-1 or ym-2")
    parser.add_argument("--dataset", type=Path,
                        default=Path(__file__).resolve().parents[2] / "mymusic-data")
    parser.add_argument("--expected-count", type=int)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--token-env", help="Use an existing token from this environment variable")
    source.add_argument("--playlist", help="Use your accessible Favorites URL without signing in")
    args = parser.parse_args(argv)
    try:
        if args.playlist:
            from yandex_music import Client
            from yandex_music.utils.request import Request
            client = Client(request=Request(timeout=45))
        else:
            client = authenticate(args.token_env, args.account)
        result = export_likes(client, args.account, args.dataset, args.expected_count, args.playlist)
    except ImportProblem as error:
        print(str(error), file=sys.stderr)
        return 1
    except Exception as error:
        # Avoid dumping an SDK response, headers, or credentials into the conversation.
        print(f"Import failed ({type(error).__name__}); no new final snapshot published.",
              file=sys.stderr)
        return 1
    print(f"{args.account}: {result['track_count']} liked entries; "
          f"{result['metadata_missing']} missing metadata. Saved to {args.dataset.resolve()}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
