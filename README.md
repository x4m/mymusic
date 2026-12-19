# mymusic

A personal music collection and taste notebook, stored in Git.

The exporter reads Yandex Music likes, preserves unavailable entries and
keeps one snapshot per account. Compare the snapshots by track ID before
reviewing possible duplicates. Service writes and playback are outside the
current implementation.

## Getting started

Use Python 3.10 or later. Run these commands from the repository root.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-yandex.txt
.venv/bin/python tools/export_yandex.py --account ym-1
```

Choose the account on the Yandex device verification page. The optional
`--playlist` mode can preview publicly visible likes. That view can omit
tracks even when it reports the same revision as the owner's list.
See [import instructions](docs/yandex-import.md) for multi-account use.

Run `.venv/bin/python tools/inventory.py` after imports. It rebuilds
`catalog.jsonl` and `inventory.json` in the data repository. The catalog
retains each account's position, like time, album ID and availability. The
report counts distinct Yandex track IDs, intersections and exclusive items.
It flags public previews in `unverified_accounts`. Entries with different IDs
but the same normalized artist names, title and version appear in
`candidate_groups` for review. They stay separate in the catalog.

Keep the data in a separate private Git repository. The default destination
is `../mymusic-data`. Only normalized metadata and independently authored
notes belong there. Keep `.staging/`, credentials and media out of Git.

## Listening notes

A recording may be useful for running, yet distracting while writing.
Wanting to explore similar music is also different from wanting to play
the same recording again. Keep the original text so that labels can be
revised later. An unmentioned property remains unknown.

- [Annotation guide in Russian](docs/annotation-guide.md)
- [Annotation schema](schemas/annotation.schema.json)
- [Fictional annotations](examples/annotations.jsonl)
- [Data model](docs/data-model.md)
- [Product proposal](docs/product.md)
- [Sources and constraints](docs/sources.md)
- [Privacy](docs/privacy.md)

## License

Project code, documentation, schema, and fictional examples are MIT licensed. This grants no rights to service catalogs, recordings, cover art, lyrics, or future personal datasets.
