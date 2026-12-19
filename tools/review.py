"""Render a private comparison of VK entries and Yandex likes in source order."""

from html import escape
import re


def plain(text):
    value = escape(" ".join(text.split()), quote=False)
    return re.sub(r"([\\|`*_\[\]~])", r"\\\1", value).replace("@", "&#64;")


def duration(row):
    if not row.get("duration_ms"):
        return "—"
    minutes, seconds = divmod(round(row["duration_ms"] / 1000), 60)
    return f"{minutes}:{seconds:02}"


def label(row):
    version = " · " + plain(row["version"]) if row.get("version") else ""
    return plain(", ".join(row["artists"])) + " — " + plain(row["title"]) + version


def ym_label(row):
    text = label(row)
    ident = row["id"].removeprefix("ym:")
    album = next((str(s["album_id"]) for s in row["sources"] if s["album_id"]), "")
    if album.isdigit() and ident.isdigit():
        text = f"[{text}](https://music.yandex.ru/album/{album}/track/{ident})"
    accounts = ", ".join(plain(s["account"]) for s in row["sources"])
    return f"{text} · {duration(row)} · {accounts}"


def explanation(row, candidate):
    reasons = {"spelling_or_version": "Написание или версия",
               "artist": "Состав исполнителей", "title": "Похожее название"}
    notes = []
    if len(row["candidates"]) > 1:
        notes.append("Несколько вариантов")
    if candidate["reason"] in reasons:
        notes.append(reasons[candidate["reason"]])
    delta = candidate["delta_ms"]
    if delta is None:
        notes.append("Нет длительности")
    else:
        notes.append(f"Δ {delta / 1000:.1f} с")
    if len(notes) == 1 and delta is not None and delta <= 3000 and row["match_status"] == "review":
        notes.insert(0, "Повтор в VK")
    return " · ".join(notes)


def pages(doc, indexed):
    alias = doc["account_alias"]
    groups = {"likely": [], "review": [], "unmatched": []}
    for source in doc["tracks"]:
        entry = indexed["vk:" + source["track_id"]]
        status = entry["match_status"]
        number = source["position"] + 1
        vk = label(source)
        if source["ui_disabled"]:
            vk += " · недоступен в VK"
        line = f"| {number} | {vk} | {duration(source)} |"
        if status == "unmatched":
            groups[status].append(line)
        else:
            listings = [ym_label(indexed[c["id"]]) for c in entry["candidates"]]
            notes = [explanation(entry, c) for c in entry["candidates"]]
            groups[status].append(line + " " + "<br>".join(listings) + " | " + "<br>".join(notes) + " |")
    total = len(doc["tracks"])
    intro = [
        f"# Сверка {alias} с лайками Яндекс Музыки", "",
        f"В файле VK {total} записей. Номера соответствуют порядку на сохранённой странице, начиная с 1.",
        "Указаны аккаунты ЯМ, где есть лайк. Каждая строка VK сохранена отдельно.", "",
        f"[Без найденной пары · {len(groups['unmatched'])}]({alias}-unmatched.md)", "",
    ]
    for status, title, rule in [
        ("likely", "Вероятные совпадения", "Совпадают исполнители, название и версия. Разница по времени до 3 секунд."),
        ("review", "Проверить вручную", "Сравни версии, исполнителей и длительность. При нескольких вариантах порядок пояснений совпадает с порядком ссылок."),
    ]:
        intro.extend([f"## {title} · {len(groups[status])}", "", rule, "",
                      "| № | VK | Время | Яндекс Музыка | Сравнение |",
                      "| ---: | --- | ---: | --- | --- |", *groups[status], ""])
    other = [
        f"# {alias} · без найденной пары в лайках ЯМ", "",
        f"[Вернуться к сверке]({alias}.md)", "",
        "Это кандидаты для дальнейшего поиска по каталогу. Записи с другими тегами могли остаться нераспознанными.", "",
        "| № | VK | Время |", "| ---: | --- | ---: |", *groups["unmatched"], "",
    ]
    return {f"{alias}.md": "\n".join(intro), f"{alias}-unmatched.md": "\n".join(other)}
