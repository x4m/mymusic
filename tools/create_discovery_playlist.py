"""Preview a local discovery batch or create one private Yandex Music playlist."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import uuid

if __package__:
    from .export_yandex import authenticate, ImportProblem
else:
    from export_yandex import authenticate, ImportProblem


def read_plan(root, batch):
    doc = json.loads((root / "review" / f"discovery-{batch:02d}.json").read_text(encoding="utf-8"))
    pairs = [(r["track_id"], r["album_id"]) for r in doc["items"]]
    if (doc["version"] != "discovery-v1" or doc["batch"] != batch or not pairs
            or len({t for t, _ in pairs}) != len(pairs)
            or not all(isinstance(s, str) and s.isdecimal() for row in pairs for s in row)):
        raise ImportProblem("Invalid or duplicate entries in discovery batch.")
    return pairs


def accounts(root, aliases):
    allowed = set()
    for alias in aliases:
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", alias):
            raise ImportProblem("Invalid alias.")
        doc = json.loads((root / "sources" / "yandex" / (alias + ".json")).read_text(encoding="utf-8"))
        if doc["account_alias"] != alias or doc["access"] != "owner" or doc["provider"] != "yandex_music":
            raise ImportProblem("Select an imported owner account.")
        allowed.add(doc["account_key"])
    return allowed


def verify_owner(playlist, uid, title):
    if (not playlist or str(playlist.uid) != str(uid) or playlist.title != title
            or playlist.visibility != "private"):
        raise ImportProblem("Could not verify title, owner and privacy. No further changes attempted.")


def contents(playlist):
    return [str(t.id) for t in (playlist.tracks or [])]


def publish(client, allowed, title, pairs):
    uid = client.me.account.uid
    if not uid or sha256(f"yandex_music:{uid}".encode()).hexdigest() not in allowed:
        raise ImportProblem("Wrong signed-in account. No changes.")
    existing = client.users_playlists_list(user_id=uid, timeout=30)
    if existing is None:
        raise ImportProblem("Could not check existing playlists. No changes.")
    track_ids = [t for t, _ in pairs]
    matches = [p for p in existing if p.title == title]
    if matches:
        if len(matches) == 1:
            same = client.users_playlists(matches[0].kind, user_id=uid, timeout=30)
            verify_owner(same, uid, title)
            if contents(same) == track_ids and same.track_count == len(pairs):
                return same, "already present"
        raise ImportProblem("A different playlist has this name. Existing playlists are never edited.")

    tracks = client.tracks(track_ids, timeout=30)
    by_id = {str(t.id): t for t in tracks if t and t.available}
    for tid, aid in pairs:
        if tid not in by_id or aid not in {str(a.id) for a in by_id[tid].albums}:
            raise ImportProblem("Track or edition unavailable for this account. No changes.")
    from yandex_music.utils.difference import Difference
    diff = Difference().add_insert(0, [{"id": t, "album_id": a} for t, a in pairs]).to_json()
    print("Creating a new private playlist.", flush=True)
    created = client.users_playlists_create(title, visibility="private", user_id=uid, timeout=30)
    verify_owner(created, uid, title)
    if created.track_count != 0 or created.revision is None:
        raise ImportProblem("Unexpected state after creation. Stopped before insert.")
    try:
        client.users_playlists_change(created.kind, diff, revision=created.revision,
                                     user_id=uid, timeout=30)
    except Exception:
        # Never blindly retry a write. Read back once in case the change landed.
        pass
    saved = client.users_playlists(created.kind, user_id=uid, timeout=30)
    verify_owner(saved, uid, title)
    if (str(saved.kind) != str(created.kind) or saved.track_count != len(pairs)
            or contents(saved) != track_ids):
        raise ImportProblem("A playlist was created but the complete ordered track list was not verified.")
    return saved, "created"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path(__file__).resolve().parents[2] / "mymusic-data")
    parser.add_argument("--batch", required=True, type=int)
    parser.add_argument("--account", action="append", required=True, help="Permitted owner alias, repeatable.")
    parser.add_argument("--apply", action="store_true", help="Sign in and create a private playlist.")
    args = parser.parse_args()
    if args.batch < 1:
        parser.error("Use a positive batch number.")
    root = args.dataset.resolve()
    try:
        title = f"На пробу · {args.batch:02d}"
        pairs = read_plan(root, args.batch)
        allowed = accounts(root, args.account)
        print(f"{title} · {len(pairs)} tracks · private", flush=True)
        if not args.apply:
            print("Preview only. No service access.")
            return
        client = authenticate(None, " or ".join(args.account))
        playlist, state = publish(client, allowed, title, pairs)
        print(f"Verified private playlist ({state}) with {playlist.track_count} tracks in order.")
        ident = getattr(playlist, "playlist_uuid", None)
        if ident:
            try:
                print(f"https://music.yandex.ru/playlists/{uuid.UUID(str(ident))}")
            except ValueError:
                pass
    except ImportProblem as exc:
        sys.exit(str(exc))
    except Exception as exc:
        sys.exit(f"Playlist operation stopped ({type(exc).__name__}). Check the library before retrying.")


if __name__ == "__main__":
    main()
