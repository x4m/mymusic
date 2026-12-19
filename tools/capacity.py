"""Estimate capacity from provider catalog counters, without retrieving recordings."""

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import mean, median

if __package__:
    from .compare import prepare, SOURCES
    from .inventory import load_index, save
    from .match_vk import normalize
else:
    from compare import prepare, SOURCES
    from inventory import load_index, save
    from match_vk import normalize


def estimate_tb(count, seconds, kbps):
    return count * seconds * kbps / 8e9


def number(value, digits=0):
    return format(value, f",.{digits}f").replace(",", "\u202f").replace(".", ",")


def report(rows, metadata):
    groups = {k: [] for k in SOURCES}
    for r in rows:
        groups[r["id"].partition(":")[0]].append(r.copy())
    prepare(groups)
    names = {source: set().union(*(r["names"] for r in items)) for source, items in groups.items()}
    tags = Counter(a for group in names.values() for a in group)
    artist_names = {str(a["id"]): normalize(a["name"]) for row in groups["ym"]
                    for a in row.get("ym_artists", []) if a.get("id")}
    counts = {key: meta["counts"]["tracks"] for key, meta in metadata.items()
              if key in artist_names and (meta.get("counts") or {}).get("tracks") is not None}
    if not counts:
        raise ValueError("Refresh Yandex artist counts and rebuild the inventory first.")
    shared = [v for k, v in counts.items() if artist_names[k] in names["vk"] | names["local"]]
    seconds = round(mean(r["duration_ms"] for r in rows if r.get("duration_ms")) / 1000)
    sizes = sorted(counts.values(), reverse=True)
    total = sum(sizes)
    head = sum(sizes[:10])
    lines = ["# Оценка места для коллекции", "",
             f"Имен в трёх источниках — {len(tags)}, хотя бы в двух — {sum(n >= 2 for n in tags.values())}. "
             "Написания и совместные проекты могут давать несколько имён одному артисту.", "",
             f"Есть счётчики tracks у {len(sizes)} исполнителей ЯМ. Медиана — {median(sizes):g} позиций. "
             f"На крупнейшие десять приходится {number(head)} позиций ({number(100 * head / total, 1)}%). "
             "Суммируем основные каталоги без also_tracks. В расчёте могут повторяться издания "
             "и совместные треки. Состав полного каталога может отличаться от доступного в ЯМ.", "",
             f"Средняя длительность по строкам каталога с известным временем — {seconds} с. "
             "Объём в десятичных ТБ равен числу позиций × секунды × средний битрейт в кбит/с ÷ 8 000 000 000. "
             "Без служебных данных, резервных копий и запаса свободного места.", "",
             "| Сценарий | Позиций | 192 кбит/с | 320 кбит/с | 900 кбит/с |",
             "| --- | ---: | ---: | ---: | ---: |"]
    for title, count in [
        (f"ЯМ, все {len(counts)} ID", total),
        ("ЯМ без десяти крупнейших каталогов", total - head),
        ("ЯМ, до 100 треков на один ID", sum(min(n, 100) for n in sizes)),
        (f"ЯМ, только {len(shared)} имён, встреченных также в VK или на iPod", sum(shared)),
        ("Условно по 100 треков на каждое имя во всех источниках", len(tags) * 100),
    ]:
        values = " | ".join(f"{number(estimate_tb(count, seconds, k), 3)} ТБ" for k in (192, 320, 900))
        lines.append(f"| {title} | {number(count)} | {values} |")
    lines.extend(["", "Строки показывают альтернативные сценарии, складывать их нельзя. "
                  "900 кбит/с — пример среднего битрейта. Реальный объём сжатия без потерь зависит от материала. "
                  "Для 24 координат float32 достаточно 96 байт на запись без учёта ID и индексов.", ""])
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path(__file__).resolve().parents[2] / "mymusic-data")
    root = parser.parse_args().dataset.resolve()
    if root.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Use a separate data repository.")
    rows = [json.loads(s) for s in (root / "catalog.jsonl").read_text(encoding="utf-8").splitlines()]
    save(root / "capacity.md", report(rows, load_index(root / "metadata/ym-artists.jsonl")))
