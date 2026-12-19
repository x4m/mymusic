"""Compare saved music snapshots, keeping provider identities and source positions."""

import argparse
from collections import defaultdict
from itertools import combinations
import json
import os
from pathlib import Path
import tempfile
if __package__:
    from .compare import comparison
    from .match_vk import add_vk, signature
    from .review import pages
else:
    from compare import comparison
    from match_vk import add_vk, signature
    from review import pages


def inventory(snapshots, albums=None, artists=None):
    by_id = {}
    accounts = {}
    owners = set()
    pending = []
    for doc in snapshots:
        alias = doc["account_alias"]
        if doc["provider"] != "yandex_music" or doc["track_count"] != len(doc["tracks"]):
            raise ValueError(f"{alias}: unexpected provider or count")
        if alias in accounts or doc["account_key"] in owners:
            raise ValueError(f"{alias}: duplicate account or alias")
        owners.add(doc["account_key"])
        if doc.get("access") != "owner" or not doc["list_complete"]:
            pending.append(alias)
        ids = accounts[alias] = set()
        for n, row in enumerate(doc["tracks"]):
            key, meta = row["track_id"], row["metadata"]
            if not key or row["position"] != n or (meta and meta["track_id"] != key):
                raise ValueError(f"{alias}: inconsistent item at position {n}")
            ids.add(key)
            item = by_id.setdefault(key, {"id": f"ym:{key}", "sources": []})
            item["sources"].append({
                "account": alias, "position": n, "liked_at": row["liked_at"],
                "album_id": row["album_id"], "available": meta.get("available") if meta else None,
            })
            if meta and "title" not in item:
                item.update(title=meta["title"], version=meta.get("version"),
                            artists=[a["name"] for a in meta["artists"]],
                            duration_ms=meta.get("duration_ms"))
                if artists:
                    item["ym_artists"] = [dict(a, genres=artists.get(str(a.get("id")), {}).get("genres"))
                                          for a in meta["artists"]]
            if albums:
                # The album on a saved like can differ from today's track listing.
                refs = item.setdefault("ym_releases", {})
                for kind, album_ids in (("saved", [row["album_id"]]),
                                        ("listed", [a["id"] for a in (meta or {}).get("albums", [])])):
                    for album_id in album_ids:
                        if album_id is not None:
                            album_key = str(album_id)
                            ref = refs.setdefault(album_key, dict(albums.get(album_key, {"id": album_key})))
                            ref[kind] = True

    candidates = defaultdict(list)
    for item in sorted(by_id.values(), key=lambda row: row["id"]):
        if "title" in item:
            sig = signature(item)
            if sig:
                candidates[sig].append(item["id"])
    review = [group for group in candidates.values() if len(group) > 1]
    summary = {
        "distinct_track_ids": len(by_id),
        "unverified_accounts": sorted(pending),
        "accounts": {},
        "intersections": [],
        "missing_metadata": [],
        "unavailable_everywhere": [],
        "candidate_groups": review,
    }
    for doc in snapshots:
        alias = doc["account_alias"]
        others = set().union(*(ids for a, ids in accounts.items() if a != alias))
        summary["accounts"][alias] = {
            "likes": doc["track_count"],
            "distinct": len(accounts[alias]),
            "exclusive": len(accounts[alias] - others),
            "unavailable": sum((r["metadata"] or {}).get("available") is False
                               for r in doc["tracks"]),
            "missing_metadata": sum(r["metadata"] is None for r in doc["tracks"]),
        }
    for a, b in combinations(sorted(accounts), 2):
        summary["intersections"].append({"accounts": [a, b], "count": len(accounts[a] & accounts[b])})
    for item in by_id.values():
        if "ym_releases" in item:
            refs = item["ym_releases"]
            item["ym_releases"] = [refs[k] for k in sorted(refs)]
        if "title" not in item:
            summary["missing_metadata"].append(item["id"])
        if all(src["available"] is False for src in item["sources"]):
            summary["unavailable_everywhere"].append(item["id"])
    return [by_id[k] for k in sorted(by_id)], summary


def load_index(path):
    if not path.exists():
        return {}
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["id"] in rows:
            raise ValueError(f"Duplicate ID in {path.name}")
        rows[row["id"]] = row
    return rows


def add_local(rows, catalog, report):
    if not rows:
        return
    counts = report.setdefault("provider_ids", {"yandex_music": len(catalog)})
    counts["local"] = len(rows)
    report["local_files"] = sum(row["copies"] for row in rows.values())
    for key in sorted(rows):
        row = rows[key].copy()
        row["sources"] = [{"collection": "ipod", "copies": row.pop("copies")}]
        catalog.append(row)
    report["distinct_track_ids"] = len(catalog)


def save(path, text):
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as out:
        out.write(text)
    os.replace(out.name, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path(__file__).resolve().parents[2] / "mymusic-data")
    root = parser.parse_args().dataset.resolve()
    if root.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Keep the dataset outside the software repository.")
    inputs = sorted((root / "sources" / "yandex").glob("*.json"))
    vk_inputs = sorted((root / "sources" / "vk").glob("*.json"))
    local = load_index(root / "sources/local/ipod.jsonl")
    if not inputs and not vk_inputs and not local:
        parser.error("No snapshots found")
    catalog, report = inventory([json.loads(f.read_text(encoding="utf-8")) for f in inputs],
                                load_index(root / "metadata/ym-albums.jsonl"),
                                load_index(root / "metadata/ym-artists.jsonl"))
    if vk_inputs:
        snapshots = [json.loads(f.read_text(encoding="utf-8")) for f in vk_inputs]
        add_vk(snapshots, catalog, report)
        indexed = {row["id"]: row for row in catalog}
        (root / "review").mkdir(exist_ok=True)
        for doc in snapshots:
            for name, body in pages(doc, indexed).items():
                save(root / "review" / name, body)
    add_local(local, catalog, report)
    save(root / "comparison.md", comparison(catalog))
    save(root / "catalog.jsonl", "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
                                        for row in catalog))
    save(root / "inventory.json", json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    for field in ("candidate_groups", "missing_metadata", "unavailable_everywhere"):
        report[field] = len(report[field])
    print(json.dumps(report))


if __name__ == "__main__":
    main()
