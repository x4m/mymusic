"""Cache release and artist fields by the IDs already present in owner exports."""

import argparse
import json
from pathlib import Path
import time

if __package__:
    from .inventory import save
else:
    from inventory import save


def source_ids(root):
    albums, artists = set(), set()
    for path in sorted((root / "sources/yandex").glob("*.json")):
        for r in json.loads(path.read_text(encoding="utf-8"))["tracks"]:
            meta = r["metadata"] or {}
            albums.add(str(r.get("album_id")))
            albums.update(str(a["id"]) for a in meta.get("albums", []))
            artists.update(str(a["id"]) for a in meta.get("artists", []))
    return {k: sorted(i for i in v if i.isdecimal())
            for k, v in (("albums", albums), ("artists", artists))}


def details(kind, obj):
    data = {"id": str(obj.id)}
    if kind == "albums":
        data.update(genre=obj.genre or None, release_year=obj.year or None,
                    original_release_year=obj.original_release_year or None)
    else:
        data["genres"] = sorted(set(obj.genres or []))
        if counts := getattr(obj, "counts", None):
            data["counts"] = {k: getattr(counts, k, None)
                              for k in ("tracks", "direct_albums", "also_tracks", "also_albums")}
    return data


def collect(root, client, kind, ids, refresh):
    path = root / "metadata" / f"ym-{kind}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    pending_path = root / ".staging" / path.name
    pending_path.parent.mkdir(exist_ok=True)
    rows = {}
    if not refresh:
        for f in (path, pending_path):
            if f.exists():
                for line in f.read_text(encoding="utf-8").splitlines():
                    row = json.loads(line)
                    rows[row["id"]] = row

    def serialize():
        return "".join(json.dumps(rows[k], ensure_ascii=False, sort_keys=True) + "\n"
                       for k in ids if k in rows)

    missing = [k for k in ids if k not in rows]
    query = getattr(client, kind)
    for i in range(0, len(missing), 50):
        batch = missing[i:i + 50]
        for attempt in range(3):
            try:
                results = query(batch, timeout=40)
                break
            except Exception as exc:
                if attempt == 2 or type(exc).__name__ not in {"TimedOutError", "NetworkError"}:
                    raise
                time.sleep(2 ** (attempt + 1))
        for obj in results:
            if obj is not None and str(obj.id) in batch:
                rows[str(obj.id)] = details(kind, obj)
        save(pending_path, serialize())
        print(f"{kind} {min(i + 50, len(missing))}/{len(missing)} requested", flush=True)
    save(path, serialize())
    pending_path.unlink(missing_ok=True)
    print(f"{kind} {len(set(ids) & rows.keys())}/{len(ids)} returned", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path(__file__).resolve().parents[2] / "mymusic-data")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--kind", choices=("albums", "artists"), help="Limit requests to a single index")
    args = parser.parse_args()
    root = args.dataset.resolve()
    if root.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Use a separate data repository.")
    from yandex_music import Client
    client = Client()
    for kind, ids in source_ids(root).items():
        if ids and args.kind in (None, kind):
            collect(root, client, kind, ids, args.refresh)


if __name__ == "__main__":
    main()
