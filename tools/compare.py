"""Compare source coverage and artist overlap without joining recordings."""

from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import re
from statistics import median

if __package__:
    from .match_vk import base_title, duration_delta, normalize, signature
    from .review import duration, label, ym_label
else:
    from match_vk import base_title, duration_delta, normalize, signature
    from review import duration, label, ym_label


SOURCES = {"local": "iPod", "vk": "VK", "ym": "ЯМ"}
UNKNOWN = {"", "unknown", "unknown artist", "various artists", "various",
           "неизвестный исполнитель", "неизвестен", "неизвестный"}


def recode(text):
    """Suggest a reversible repair of Windows-1251 bytes decoded as Latin-1."""
    if text and re.search("[À-ÿ]{3}", text):
        try:
            return text.encode("latin1").decode("cp1251")
        except UnicodeError:
            pass
    return text


def prepare(groups):
    known = {normalize(a) for source in ("vk", "ym") for r in groups[source]
             for a in r.get("artists", [])} - UNKNOWN
    indexes = {}
    repaired = 0
    for source, rows in groups.items():
        by_artist = indexes[source] = defaultdict(lambda: defaultdict(list))
        for row in rows:
            names = row.get("artists", [])
            if source == "local":
                guesses = [recode(a) if normalize(a) not in known and normalize(recode(a)) in known
                           else a for a in names]
                repaired += guesses != names
                names = guesses
            row["names"] = {normalize(a) for a in names} - UNKNOWN
            text = row.get("title") or ""
            row["key"] = base_title({"title": recode(text) if source == "local" else text})
            if row["key"]:
                for artist in row["names"]:
                    by_artist[artist][row["key"]].append(row)
    return indexes, repaired


def close(a, b):
    delta = duration_delta(a, b)
    return delta is not None and delta <= 3000


def overlap(rows, target):
    counts = Counter()
    for row in rows:
        if not row["key"] or not row["names"]:
            continue
        counts["usable"] += 1
        shared = row["names"].intersection(target)
        if not shared:
            continue
        counts["artist"] += 1
        candidates = [r for name in shared for r in target[name].get(row["key"], [])]
        if candidates:
            counts["title"] += 1
            if any(close(row, candidate) for candidate in candidates):
                counts["close"] += 1
        else:
            counts["different"] += 1
    return counts


def strict_overlap(rows, target):
    """Count complete field matches, allowing multiple candidates but one vote per source row."""
    by_fields = defaultdict(list)
    for r in target:
        if r.get("title") and r.get("artists") and (key := signature(r)):
            by_fields[key].append(r)
    return sum(any(close(r, t) for t in by_fields.get(signature(r), []))
               for r in rows if r.get("title") and r.get("artists"))


def pairs(indexes):
    """Contrast an iPod/VK candidate with a different title found only on Yandex."""
    local, vk, ym = (indexes[k] for k in ("local", "vk", "ym"))
    chosen = []
    used = set()
    for name in sorted(local.keys() & vk.keys() & ym.keys(), key=lambda s: sha256(s.encode()).digest()):
        repeated = local[name].keys() & vk[name].keys()
        different = ym[name].keys() - local[name].keys() - vk[name].keys()
        left = next(((a, b) for key in sorted(repeated - ym[name].keys())
                     for a in local[name][key] for b in vk[name][key]
                     if a["id"] not in used and b["id"] not in used
                     and len(a["names"]) == len(b["names"]) == 1 and close(a, b)), None)
        right = next((r for key in sorted(different) for r in ym[name][key]
                      if r["id"] not in used and len(r["names"]) == 1
                      and any(s["available"] for s in r["sources"])), None)
        if left and right:
            chosen.append((*left, right))
            used.update(r["id"] for r in (*left, right))
    return chosen


def metadata_summary(groups):
    ym = groups["ym"]
    lines = []

    def coverage(row, field, kind):
        return any(a.get(kind) and a.get(field) for a in row.get("ym_releases", []))

    if any(r.get("ym_releases") for r in ym):
        lines.extend(["## Метаданные ЯМ", "",
                      "| Поле | Есть у сохранённого альбома | Есть только у альбома из карточки | Нет данных |",
                      "| --- | ---: | ---: | ---: |"])
        for field, title in (("genre", "Жанр"), ("release_year", "Год выпуска")):
            saved = sum(coverage(r, field, "saved") for r in ym)
            listed = sum(not coverage(r, field, "saved") and coverage(r, field, "listed") for r in ym)
            lines.append(f"| {title} | {saved} | {listed} | {len(ym) - saved - listed} |")
        changed = 0
        for r in ym:
            releases = r.get("ym_releases", [])
            saved_ids = {a["id"] for a in releases if a.get("saved")}
            listed_ids = {a["id"] for a in releases if a.get("listed")}
            if saved_ids and listed_ids and saved_ids != listed_ids:
                changed += 1
        lines.extend(["", f"У {changed} треков, для которых есть оба набора ID альбомов, они различаются. "
                      "Одна строка каталога может ссылаться на несколько изданий. "
                      "Жанр альбома и год выпуска конкретного издания относятся к этому изданию. "
                      "У исполнителей есть отдельные жанровые метки. В VK и на iPod они не переносятся.", ""])
    local = groups["local"]
    if local:
        copies = sum(r["sources"][0]["copies"] for r in local)
        fields = [("title", "название"), ("artists", "исполнитель"), ("album", "альбом"),
                  ("genres", "жанр"), ("year_tag", "год из тега"), ("bpm", "BPM"), ("musicbrainz", "MusicBrainz ID")]
        lines.extend(["## Теги iPod", "",
                      f"Файлов в снимке — {copies}. Различных SHA-256 — {len(local)}. "
                      "Разные кодировки одной записи могут дать разные хеши. Даты в тегах не проверены.", "",
                      "| Поле | Файлов с тегом |", "| --- | ---: |"])
        lines.extend(f"| {label} | {sum(bool(r.get(key)) for r in local)} |" for key, label in fields)
        lines.append("")
    return lines


def comparison(catalog):
    groups = {k: [] for k in SOURCES}
    for row in catalog:
        groups[row["id"].partition(":")[0]].append(row.copy())
    indexes, repaired = prepare(groups)
    present = [k for k in groups if groups[k]]
    lines = ["# Как пересекаются коллекции", "",
             "Часть файлов могла попасть на iPod из VK. Повтор между ними не даёт второго независимого "
             "свидетельства предпочтений. Отсутствие трека в другом источнике ничего не говорит о неприязни.", "",
             "| Источник | Записей | Есть имя и название | Есть длительность | Медиана |",
             "| --- | ---: | ---: | ---: | ---: |"]
    for k in present:
        rows = groups[k]
        times = [r["duration_ms"] for r in rows if r.get("duration_ms")]
        usable = sum(bool(r["names"] and r["key"]) for r in rows)
        typical = duration({"duration_ms": median(times) if times else None})
        lines.append(f"| {SOURCES[k]} | {len(rows)} | {usable} | {len(times)} | {typical} |")
    if len(present) > 1:
        lines.extend(["", "## Совпадения по метаданным", "",
                      "| Откуда → где ищем | Сравнимо | Совпало имя | Только имя, название другое | "
                      "Имя и название | Имя, название и время ±3 с | Строгая проверка |",
                      "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"])
        for src, dst in combinations(present, 2):
            c = overlap(groups[src], indexes[dst])
            strict = strict_overlap(groups[src], groups[dst])
            lines.append(f"| {SOURCES[src]} → {SOURCES[dst]} | {c['usable']} | {c['artist']} | "
                         f"{c['different']} | {c['title']} | {c['close']} | {strict} |")
        lines.extend(["", "Каждая запись слева учитывается один раз. Для сравнения нужны название и хотя бы "
                      "один исполнитель. Сверяем имя без учёта регистра и лишних пробелов. "
                      "В названии отбрасываем часть пометок о версиях и гостевых исполнителях. "
                      "Совпадение имени может быть случайным. Разные написания могут скрывать совпадения. "
                      "Ничего автоматически не объединяется.", "",
                      "Последний столбец проверяет весь состав исполнителей, полное название и версию "
                      "без исправления кодировки, с тем же допуском в три секунды. В обоих вариантах "
                      "достаточно одного подходящего кандидата, даже если есть другие. "
                      "В отдельном отчёте по VK спорные случаи отправляются на ручную проверку.", ""])
    if groups["local"]:
        lines.extend([f"Строк iPod, где имя удалось сопоставить после смены кодировки, — {repaired}. "
                      "Для поиска пробуем прочитать подозрительные фрагменты Latin-1 как Windows-1251 "
                      "в именах и названиях. Исходные значения остались в снимке.", ""])
    if len(present) == 3:
        common = set.intersection(*(set(i) for i in indexes.values()))
        choices = pairs(indexes)
        both = sum(bool(overlap([r], indexes["vk"])["close"] and overlap([r], indexes["ym"])["close"])
                   for r in groups["local"])
        lines.extend([f"Общих имён исполнителей во всех трёх коллекциях — {len(common)}. "
                      f"Файлов iPod, для которых нашлись кандидаты и в VK, и в ЯМ по имени, "
                      f"названию и длительности, — {both}.", ""])
        if choices:
            lines.extend(["## Пары для заметок", "",
                          f"Подходящих исполнителей — {len(choices)}. Ниже первые {min(6, len(choices))} "
                          "в порядке хеша имени. Слева у iPod и VK совпали имя, основное название и длительность "
                          "с допуском в три секунды. Справа другая песня с тем же именем исполнителя в ЯМ. "
                          "Для этой пары каждое название встречается только на своей стороне.", "",
                          "Что хочется услышать ещё раз в каждой из них? Когда одна подойдёт, а другая помешает? "
                          "Можно ответить свободным текстом по номеру пары. Страница пересобирается, заметки храни отдельно.", "",
                          "| № | iPod и VK | ЯМ |", "| ---: | --- | --- |"])
            for i, (a, b, y) in enumerate(choices[:6], 1):
                lines.append(f"| {i} | {label(b)} · {duration(a)} / {duration(b)} | {ym_label(y)} |")
            lines.append("")
    lines.extend(metadata_summary(groups))
    return "\n".join(lines).rstrip() + "\n"
