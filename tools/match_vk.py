"""Find possible Yandex listings for VK entries without merging recordings."""

from collections import Counter, defaultdict
from difflib import SequenceMatcher
import re
import unicodedata


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value or "").casefold().split())


def signature(item):
    artists = tuple(sorted(normalize(a) for a in item["artists"]))
    title = normalize(item["title"])
    if artists and all(artists) and title:
        return (artists, title, normalize(item.get("version")))
    return None


def words(value):
    return " ".join(re.findall(r"[^\W_]+", normalize(value).replace("ё", "е")))


def credits(item):
    return tuple(sorted(words(a) for a in item["artists"] if words(a)))


def base_title(item):
    # Version removal is only used to propose manual checks.
    prefix = re.split(r"\s*[\[(]|\s+[-–—]\s+|\s+(?:feat|ft)\.?\s+",
                      item["title"], maxsplit=1, flags=re.I)[0]
    return words(prefix) or words(item["title"])


def similar(a, b):
    return min(len(a), len(b)) >= 5 and SequenceMatcher(None, a, b).ratio() >= 0.88


def duration_delta(a, b):
    if a.get("duration_ms") and b.get("duration_ms"):
        return abs(a["duration_ms"] - b["duration_ms"])
    return None


def match(vk_rows, ym_rows):
    by_artist = defaultdict(set)
    by_title = defaultdict(set)
    ym = {r["id"]: r for r in ym_rows if r.get("title") and r.get("artists")}
    for key, row in ym.items():
        by_title[base_title(row)].add(key)
        by_artist[credits(row)].add(key)

    for row in vk_rows:
        candidates = []
        artist, title = credits(row), base_title(row)
        if artist and title:
            for key in sorted(by_artist[artist] | by_title[title]):
                other = ym[key]
                same_artist = artist == credits(other)
                same_title = title == base_title(other)
                delta = duration_delta(row, other)
                if signature(row) == signature(other):
                    reason = "same_fields"
                elif same_artist and same_title:
                    reason = "spelling_or_version"
                elif same_title and (set(artist) & set(credits(other))
                                     or similar(" ".join(artist), " ".join(credits(other)))):
                    reason = "artist"
                elif same_artist and similar(title, base_title(other)) and delta is not None and delta <= 3000:
                    reason = "title"
                else:
                    continue
                candidates.append({"id": key, "reason": reason, "delta_ms": delta})
        row["candidates"] = candidates

    # Even a close match can have another listing pointing to it. Keep ties for review.
    counts = Counter(c["id"] for r in vk_rows for c in r["candidates"] if c["reason"] == "same_fields")
    for row in vk_rows:
        choices = row["candidates"]
        row["match_status"] = "review" if choices else "unmatched"
        if len(choices) == 1:
            only = choices[0]
            if (only["reason"] == "same_fields" and counts[only["id"]] == 1
                    and only["delta_ms"] is not None and only["delta_ms"] <= 3000):
                row["match_status"] = "likely"


def add_vk(snapshots, catalog, report):
    """Append VK listings after Yandex records. Account intersections remain intra-service."""
    ym = list(catalog)
    vk = {}
    accounts = {}
    for doc in snapshots:
        alias = doc["account_alias"]
        if doc["provider"] != "vk_music" or doc["track_count"] != len(doc["tracks"]):
            raise ValueError(f"{alias}: unexpected provider or count")
        if alias in accounts or alias in report["accounts"] or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", alias):
            raise ValueError("Invalid or duplicate account alias")
        accounts[alias] = doc
        for n, row in enumerate(doc["tracks"]):
            if row["position"] != n or not re.fullmatch(r"-?\d+_\d+", row["track_id"]):
                raise ValueError(f"{alias}: invalid position or ID at {n}")
            key = "vk:" + row["track_id"]
            if key not in vk:
                vk[key] = {field: row[field] for field in ("artists", "title", "version", "duration_ms")}
                vk[key].update(id=key, sources=[])
            vk[key]["sources"].append({"account": alias, "position": n, "ui_disabled": row["ui_disabled"]})
    rows = [vk[k] for k in sorted(vk)]
    match(rows, ym)
    catalog.extend(rows)
    report["distinct_track_ids"] = len(catalog)
    report["provider_ids"] = {"yandex_music": len(ym), "vk_music": len(rows)}
    for alias, doc in accounts.items():
        entries = [vk["vk:" + r["track_id"]] for r in doc["tracks"]]
        report["accounts"][alias] = {
            "saved_rows": len(entries),
            "distinct": len({r["id"] for r in entries}),
            "ui_disabled": sum(r["ui_disabled"] for r in doc["tracks"]),
            "missing_duration": sum(r["duration_ms"] is None for r in doc["tracks"]),
            "vs_yandex": dict(Counter(r["match_status"] for r in entries)),
        }
        if not doc["list_complete"]:
            report["unverified_accounts"].append(alias)
    return vk
