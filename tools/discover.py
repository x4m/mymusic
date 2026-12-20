"""Build a read-only discovery shortlist using public Yandex Music metadata."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import time

if __package__:
    from .compare import recode
    from .inventory import save
    from .match_vk import normalize
    from .review import plain, duration
else:
    from compare import recode
    from inventory import save
    from match_vk import normalize
    from review import plain, duration


def key(name):
    return re.sub(r"[\W_]+", "", normalize(name).replace("ё", "е"))


def credits(name):
    """Some collections keep multiple performers in one string."""
    value = normalize(name)
    parts = re.split(r"\s+(?:&|и|and|feat\.?|featuring|ft\.?|vs\.?)\s+|[,;/]", value)
    return {key(value)} | {key(t) for t in parts if len(key(t)) >= 3}


def exclusions(catalog, previous):
    names, ids = set(), set()
    for row in catalog:
        for name in row.get("artists", []):
            names.update(credits(name) | credits(recode(name)))
        ids.update(str(a["id"]) for a in row.get("ym_artists", []) if a.get("id"))
    for item in previous:
        names.update(credits(item["artist"]))
        ids.add(str(item["artist_id"]))
    return names, ids


def candidates(similar, excluded, used_genres, seed, later):
    """Use two positions in the service list. Rank is not an acoustic distance."""
    names, ids = excluded
    pool = []
    for pos, artist in enumerate(similar, 1):
        aid, name = str(artist.id), artist.name
        if not aid.isdecimal() or aid in ids or not key(name) or credits(name) & names:
            continue
        if getattr(artist, "various", False):
            continue
        genres = sorted(set(artist.genres or []))
        # Prefer the chosen band and minimize repeated tags. Break ties reproducibly.
        score = ((pos > 10) != later, len(used_genres.intersection(genres)),
                 sha256(f"{seed}/{aid}".encode()).digest())
        pool.append((score, {"artist": name, "artist_id": aid, "genres": genres,
                             "position": pos}))
    return [item for _, item in sorted(pool, key=lambda pair: pair[0])]


def pick_track(artist, tracks):
    for track in tracks:
        if not track or not track.available or not track.title or not track.albums:
            continue
        if not track.duration_ms or not 90000 <= track.duration_ms <= 600000:
            continue
        if len(track.artists or []) != 1 or str(track.artists[0].id) != artist["artist_id"]:
            continue
        tid, album = str(track.id), str(track.albums[0].id)
        if not tid.isdecimal() or not album.isdecimal():
            continue
        return dict(artist, track_id=tid, album_id=album, title=track.title,
                    version=track.version, duration_ms=track.duration_ms)
    return None


def build(client, seed_ids, catalog, previous, batch, pause=time.sleep):
    excluded = exclusions(catalog, previous)
    excluded[1].update(seed_ids)
    used_genres = set()
    picks, skipped = [], []
    for n, aid in enumerate(seed_ids):
        listing = client.artists_similar(aid, timeout=20)
        pause(.4)
        if not listing or not listing.artist or str(listing.artist.id) != aid:
            skipped.append(aid)
            continue
        options = candidates(listing.similar_artists or [], excluded, used_genres,
                             f"{batch}/{aid}", (n + batch) % 2 == 0)
        for option in options[:5]:
            response = client.artists_tracks(option["artist_id"], page_size=20, timeout=20)
            pause(.4)
            selected = pick_track(option, (response.tracks or []) if response else [])
            if selected:
                excluded[0].update(credits(selected["artist"]))
                excluded[1].add(selected["artist_id"])
                used_genres.update(selected["genres"])
                picks.append(dict(selected, seed_artist=listing.artist.name, seed_id=aid))
                break
        else:
            skipped.append(aid)
    picks.sort(key=lambda p: sha256(f"{batch}/order/{p['artist_id']}".encode()).digest())
    return {"version": "discovery-v1", "batch": batch, "seeds": seed_ids,
            "skipped": skipped, "items": picks}


def page(doc):
    lines = ["# Что стоит попробовать", "",
             "Имен этих исполнителей не нашлось в снимках коллекций и предыдущих подборках. "
             "Если ты уже знаешь исполнителя, отметь это отдельно.", "",
             "До прослушивания можно отметить, что хочется попробовать. После — хочется ли "
             "повторить эту запись или послушать другую у того же исполнителя. "
             "Если времени мало, достаточно номера и пары слов. Пропуски остаются неизвестными.", "",
             "| № | Исполнитель и трек | Время |", "| ---: | --- | ---: |"]
    for i, p in enumerate(doc["items"], 1):
        title = p["artist"] + " — " + p["title"]
        if p.get("version"):
            title += " · " + p["version"]
        url = f"https://music.yandex.ru/album/{p['album_id']}/track/{p['track_id']}"
        lines.append(f"| {i} | [{plain(title)}]({url}) | {duration(p)} |")
    lines += ["", "<details><summary>Откуда взялись кандидаты</summary>", "",
              "На каждого исходного исполнителя выбираем максимум одно новое имя из похожих в ЯМ. "
              "Чередуем начало списка и позиции после десятой, стараемся меньше повторять жанровые теги. "
              "Берём первую подходящую запись без соисполнителей. Порядок в ЯМ не измеряет "
              "звуковую близость. Доступность может зависеть от региона.", ""]
    for i, p in enumerate(doc["items"], 1):
        lines.append(f"{i}. {plain(p['seed_artist'])} → {plain(p['artist'])}, позиция {p['position']}.")
    lines.extend(["", "</details>", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path(__file__).resolve().parents[2] / "mymusic-data")
    parser.add_argument("--batch", required=True, type=int)
    parser.add_argument("artist_ids", nargs="+", help="Yandex artist IDs")
    args = parser.parse_args()
    root = args.dataset.resolve()
    if root.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Use a separate data repository.")
    if args.batch < 1 or not all(a.isdecimal() for a in args.artist_ids):
        parser.error("Use a positive batch number and numeric artist IDs.")
    base = root / "review" / f"discovery-{args.batch:02d}"
    base.parent.mkdir(exist_ok=True)
    if base.with_suffix(".json").exists() or base.with_suffix(".md").exists():
        parser.error("Batch exists. Choose a new number to preserve existing selections.")
    catalog = [json.loads(s) for s in (root / "catalog.jsonl").read_text(encoding="utf-8").splitlines()]
    history = [item for path in sorted(base.parent.glob("discovery-[0-9]*.json"))
               for item in json.loads(path.read_text(encoding="utf-8"))["items"]]
    from yandex_music import Client
    result = build(Client(), list(dict.fromkeys(args.artist_ids)), catalog, history, args.batch)
    if not result["items"]:
        parser.error("No candidates found. Nothing written.")
    body = page(result)
    save(base.with_suffix(".json"), json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    save(base.with_suffix(".md"), body)
    print(f"selected={len(result['items'])} skipped={len(result['skipped'])}")


if __name__ == "__main__":
    main()
