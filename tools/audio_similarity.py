"""Fit a local PCA index and audit genre retrieval with unseen artists."""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path

import numpy as np

if __package__:
    from .acoustic import VERSION
    from .compare import UNKNOWN, recode
    from .inventory import load_index, save
    from .match_vk import base_title, normalize
    from .review import plain
else:
    from acoustic import VERSION
    from compare import UNKNOWN, recode
    from inventory import load_index, save
    from match_vk import base_title, normalize
    from review import plain


RANK = 24


def fit(train, query, rank=RANK):
    center = train.mean(axis=0)
    scale = train.std(axis=0)
    scale[scale < 1e-8] = 1
    x = np.clip((train - center) / scale, -4, 4)
    q = np.clip((query - center) / scale, -4, 4)
    offset = x.mean(axis=0)
    x, q = x - offset, q - offset
    _, singular, vt = np.linalg.svd(x, full_matrices=False)
    basis = vt[:rank].copy()
    # Resolve the sign ambiguity for reproducible coordinates.
    peak = basis[np.arange(len(basis)), np.abs(basis).argmax(axis=1)]
    basis *= np.where(peak < 0, -1, 1)[:, None]
    energy = singular @ singular
    fraction = (singular[:rank] @ singular[:rank]) / energy if energy else 0
    return (x, q), (x @ basis.T, q @ basis.T), fraction


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12)


def labels(rows):
    seen = set()
    for i, row in enumerate(rows):
        if not row.get("title") or len(row["artists"]) != 1 or len(row["genres"]) != 1:
            continue
        artist = normalize(recode(row["artists"][0]))
        genre = normalize(recode(row["genres"][0]))
        title = base_title({"title": recode(row["title"])})
        if (artist in UNKNOWN or genre in UNKNOWN | {"misc", "other", "прочее"}
                or not title or (artist, title) in seen):
            continue
        seen.add((artist, title))
        yield i, artist, title, genre


def stable_key(s):
    return hashlib.sha256(s.encode()).digest()


def audit(matrix, subset, k=5):
    """Fit transforms inside artist folds. Labels are only used to score retrieved neighbors."""
    artists = sorted({a for _, a, _, _ in subset}, key=stable_key)
    fold = {artist: i % 5 for i, artist in enumerate(artists)}
    results = defaultdict(list)
    for f in range(5):
        train = [r for r in subset if fold[r[1]] != f]
        test = [r for r in subset if fold[r[1]] == f]
        if len(train) <= k or not test:
            continue
        raw, pca, _ = fit(matrix[[r[0] for r in train]], matrix[[r[0] for r in test]])
        scores = [unit(b) @ unit(a).T for a, b in (raw, pca)]
        for idx, (_, a, title, genre) in enumerate(test):
            pool = np.array([j for j, r in enumerate(train) if title != r[2]], dtype=int)
            if len(pool) < k:
                continue
            hits = np.array([train[j][3] == genre for j in pool])
            per_query = [hits.mean()]
            for score in scores:
                best = np.argsort(-score[idx, pool], kind="stable")[:k]
                per_query.append(hits[best].mean())
            results[a].append(per_query)
    if not results:
        return None
    by_artist = np.array([np.mean(v, axis=0) for v in results.values()])
    return len(results), sum(map(len, results.values())), by_artist.mean(axis=0)


def listening_test(subset, embedding, count=6):
    # Within a shared genre compare one nearest neighbor with a random alternative.
    rng = np.random.default_rng(814)
    available = rng.permutation(len(subset))
    used = set()
    trials = []
    for index in available:
        i, artist, title, genre = subset[index]
        if artist in used:
            continue
        pool = [r for r in subset if r[1] not in used | {artist} and r[2] != title and r[3] == genre]
        if len({r[1] for r in pool}) < 4:
            continue
        neighbor = max(pool, key=lambda r: embedding[r[0]] @ embedding[i])
        rest = [r for r in pool if r[1] != neighbor[1] and r[2] != neighbor[2]]
        if not rest:
            continue
        other = rest[rng.integers(len(rest))]
        used.update((artist, neighbor[1], other[1]))
        ab = [neighbor[0], other[0]]
        rng.shuffle(ab)
        trials.append((i, *ab, "A" if ab[0] == neighbor[0] else "B"))
        if len(trials) == count:
            break
    return trials


def report(rows, total, fraction, metrics, trials):
    def percent(v, digits):
        return format(v, f".{digits}%").replace(".", ",")

    limited = sum((r.get("duration_ms") or 0) > 600000 for r in rows)
    lines = ["# Поиск по звучанию", "",
             f"Обработано {len(rows)} из {total} уникальных файлов. "
             "В расчёт векторов входят только акустические признаки. "
             f"После сжатия 138 признаков до {RANK} координат осталось {percent(fraction, 1)} дисперсии. "
             "Доля дисперсии описывает сжатие признаков. Качество рекомендаций проверяем отдельно.", "",
             "Из первых десяти минут брали до шести фрагментов по 12 секунд. "
             f"Записей длиннее десяти минут — {limited}. Файлы короче двух секунд пропускали.", ""]
    if metrics:
        artists, n, scores = metrics
        lines.extend(["## Проверка по жанру из тегов", "",
                      f"Число записей в проверке — {n}, имён исполнителей — {artists}. "
                      "Для каждого запроса смотрим, у какой доли пяти соседей совпадает жанровый тег.", "",
                      "| Метод | Совпадение жанра в первой пятёрке |", "| --- | ---: |"])
        for method, v in zip(("Случайный выбор, математическое ожидание", "Все признаки", f"SVD, {RANK} координаты"), scores):
            lines.append(f"| {method} | {percent(v, 2)} |")
        lines.extend(["", "Пять частей по исполнителям. Для каждой части нормализация и SVD рассчитаны "
                      "заново по остальным четырём. Там же ищем соседей, исключив совпадения основного "
                      "названия. Берём записи с одним именем и одним жанровым тегом, по одной на пару "
                      "имя–название. Усредняем сначала по трекам исполнителя, затем по исполнителям. "
                      "Разные написания имени и ошибки тегов могут искажать результат.", "",
                      "Жанр даёт грубую проверку. Без личных ответов неизвестно, насколько удачны "
                      "подборки для конкретного занятия.", ""])
    if trials:
        def display(i):
            row = rows[i]
            return plain(recode(row["artists"][0]) + " — " + recode(row["title"]))

        lines.extend(["## Проверка на слух", "",
                      "В каждой строке три разных исполнителя с одинаковым жанровым тегом. "
                      "Один вариант выбран по близости звука, другой случайно. Порядок перемешан. "
                      "Здесь использованы координаты, рассчитанные на всей коллекции iPod.", "",
                      "1. Что ближе к исходному треку по звучанию, A или B?",
                      "2. Что поставишь следом для конкретного занятия и почему? Можно выбрать оба или ни один.", "",
                      "Ответы оставляй отдельно с указанием версии отчёта. Названия видны, поэтому это проба формата.", "",
                      "| № | Исходный трек | A | B |", "| ---: | --- | --- | --- |"])
        for n, (i, a, b, _) in enumerate(trials, 1):
            lines.append(f"| {n} | {display(i)} | {display(a)} | {display(b)} |")
        lines.extend(["", "<details><summary>Какой вариант выбрал SVD</summary>", "",
                      " · ".join(f"{n} — {t[-1]}" for n, t in enumerate(trials, 1)), "", "</details>"])
    return "\n".join(lines).rstrip() + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path(__file__).resolve().parents[2] / "mymusic-data")
    root = parser.parse_args().dataset.resolve()
    if root.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Use a separate data repository.")
    source = load_index(root / "sources/local/ipod.jsonl")
    features = load_index(root / ".staging" / (VERSION + ".jsonl"))
    rows = [source[k] for k in sorted(source.keys() & features.keys()) if features[k]["version"] == VERSION]
    if len(rows) <= RANK:
        parser.error("Run acoustic.py first. Need more rows than PCA dimensions.")
    matrix = np.array([features[r["id"]]["features"] for r in rows])
    _, (vectors, _), fraction = fit(matrix, matrix[:0])
    embedding = unit(vectors)
    subset = list(labels(rows))
    metrics = audit(matrix, subset)
    trials = listening_test(subset, embedding)
    body = report(rows, len(source), fraction, metrics, trials)
    save(root / "acoustic.jsonl", "".join(
        json.dumps({"id": r["id"], "vector": v.round(7).tolist(), "version": VERSION}, sort_keys=True) + "\n"
        for r, v in zip(rows, embedding)))
    save(root / "acoustic.md", body)
    print("files", len(rows), "variance", round(float(fraction), 4), "audit", metrics, "trials", len(trials))


if __name__ == "__main__":
    main()
