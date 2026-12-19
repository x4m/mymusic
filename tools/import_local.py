"""Read a local music directory without copying audio or saving file paths."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time
import uuid

if __package__:
    from .inventory import save
else:
    from inventory import save


EXTENSIONS = {".mp3", ".flac", ".m4a", ".ogg", ".opus", ".aiff", ".wav"}
MBIDS = {
    "musicbrainz_trackid": "recording",
    "musicbrainz_releasetrackid": "release_track",
    "musicbrainz_albumid": "release",
    "musicbrainz_artistid": "artist",
}


def extract(tags, seconds):
    def values(key):
        # Old tags occasionally contain ad links, addresses or local paths.
        return [s.strip() for s in tags.get(key, []) if isinstance(s, str) and s.strip()
                and not re.search(r"https?://|www\.|\S+@\S+\.|/Users/|/home/|\x00", s, re.I)]

    def first(key):
        return next(iter(values(key)), None)

    year = re.match(r"^([12]\d{3})\b", first("date") or "")
    bpm = first("bpm") or ""
    mbids = {}
    for key, entity in MBIDS.items():
        for value in values(key):
            try:
                uid = str(uuid.UUID(value))
            except ValueError:
                continue
            mbids.setdefault(entity, []).append(uid)
    return {
        "title": first("title"), "artists": values("artist"),
        "album": first("album"), "genres": values("genre"),
        "year_tag": int(year[1]) if year else None,
        "bpm": float(bpm) if re.fullmatch(r"\d{1,3}(?:\.\d+)?", bpm) and float(bpm) > 0 else None,
        "duration_ms": round(seconds * 1000) if seconds else None,
        "musicbrainz": mbids,
    }


def fingerprint(s):
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def read_file(path, cutoff):
    import mutagen

    before = path.lstat()
    if not stat.S_ISREG(before.st_mode):
        return "ignored", None
    if (getattr(before, "st_flags", 0) & 0x40000000 or not before.st_size
            or not before.st_blocks or before.st_mtime > cutoff):
        return "pending", None
    with path.open("rb") as stream:
        info = mutagen.File(stream, easy=True)
        if info is None:
            return "unreadable", None
        row = extract(info.tags or {}, info.info.length)
        row["format"] = info.mime[0]
        stream.seek(0)
        digest = hashlib.sha256()
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
        if stream.tell() != before.st_size or fingerprint(before) != fingerprint(path.lstat()):
            return "pending", None
    row["id"] = "local:" + digest.hexdigest()
    return "indexed", row


def scan(directory, min_age):
    import mutagen

    cutoff = time.time() - min_age
    counts = Counter()
    rows = {}

    def fail(error):
        raise error

    for folder, dirs, names in os.walk(directory, onerror=fail):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not (Path(folder) / d).is_symlink()]
        for name in names:
            path = Path(folder) / name
            if name.startswith(".") or path.suffix.lower() not in EXTENSIONS:
                continue
            try:
                status, row = read_file(path, cutoff)
            except FileNotFoundError:
                status, row = "pending", None
            except (OSError, ValueError, mutagen.MutagenError):
                status, row = "unreadable", None
            counts[status] += 1
            if row:
                item = rows.setdefault(row["id"], row)
                item["copies"] = item.get("copies", 0) + 1
    return rows, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--dataset", type=Path, default=Path(__file__).resolve().parents[2] / "mymusic-data")
    parser.add_argument("--min-age", type=int, default=10, help="Seconds after last file modification")
    parser.add_argument("--allow-removal", action="store_true", help="Allow a smaller replacement snapshot")
    args = parser.parse_args()
    root = args.dataset.resolve()
    if root.is_relative_to(Path(__file__).resolve().parents[1]) or root.is_relative_to(args.directory.resolve()):
        parser.error("Use a separate data repository.")
    if not args.directory.is_dir() or args.min_age < 0:
        parser.error("Expected a directory and a nonnegative minimum age.")
    path = root / "sources/local/ipod.jsonl"
    rows, counts = scan(args.directory, args.min_age)
    print(json.dumps({**counts, "unique": len(rows),
                      "with_artist": sum(bool(r["artists"]) for r in rows.values()),
                      "with_mbid": sum(bool(r["musicbrainz"]) for r in rows.values())}))
    if not rows:
        parser.error("No stable files found. Previous snapshot unchanged.")
    if path.exists() and not args.allow_removal:
        for line in path.read_text(encoding="utf-8").splitlines():
            old = json.loads(line)
            if rows.get(old["id"], {}).get("copies", 0) < old["copies"]:
                parser.error("Files disappeared or changed. Check the directory before allowing removals.")
    path.parent.mkdir(parents=True, exist_ok=True)
    save(path, "".join(json.dumps(rows[k], ensure_ascii=False, sort_keys=True) + "\n" for k in sorted(rows)))


if __name__ == "__main__":
    main()
