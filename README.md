# mymusic

A personal music collection and taste notebook, stored in Git.

Import Yandex Music likes, a saved VK Music page and local file metadata.
Keep account history, unavailable entries and possible matches. The tools
for importing metadata leave the remote libraries unchanged.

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

## VK Music

Save your loaded My Tracks page as UTF-8 HTML outside the repository. The
offline reader uses the Python standard library. If you know the expected
number of saved rows, add `--expected-count N` to the import command.

```sh
python3 tools/import_vk.py ~/Documents/vk_music.html --account vk-1
python3 tools/inventory.py
```

The importer reads the music cells in order. It retains disabled entries
with missing duration and discards links, scripts, artwork and profile
details. VK identifiers include an owner component, so keep them private.
The page can contain only part of a library. A row count verifies the saved
file's contents. Its coverage of the live account remains unknown.

The catalog keeps `vk:` and `ym:` IDs separate. A VK entry means that
the track was in the saved list. The comparison uses the imported Yandex
likes only. Review `review/vk-1.md` and `review/vk-1-unmatched.md` for
the default alias. Regenerating the inventory replaces these reports.

- `likely` requires one candidate, matching normalized artists, title and
  version, no competing exact VK fields, and durations within three seconds.
- `review` covers ties, different durations, unavailable timing, variant
  credits, similar names and possible version differences.
- `unmatched` means the current rules found no candidate. The importer
  does not search the full Yandex catalog.

No inferred match joins two recordings. Store any manual decisions separately.

## Local files and metadata

Start with a directory of downloaded files. The read-only scanner uses
Mutagen to read common tags and container duration. It hashes the file
bytes locally, so it needs the contents to be available on disk.

```sh
.venv/bin/python -m pip install -r requirements-local.txt
.venv/bin/python tools/import_local.py /path/to/music
.venv/bin/python tools/enrich_yandex.py
.venv/bin/python tools/inventory.py
```

The local snapshot is `sources/local/ipod.jsonl`. A `local:` ID is the
SHA-256 of the entire file. Byte-for-byte copies share an entry and a
count. Retagging or transcoding changes the ID. No audio, paths, artwork,
lyrics or comments are exported. The scanner skips hidden files, symlinks,
cloud placeholders it can detect, and recently modified files. Check its
`pending` and `unreadable` counts and rerun after downloads finish.
Use `--allow-removal` only for intentional replacements or removals.

The optional Yandex step requests public release and artist details from
Yandex using numeric IDs already in the Yandex snapshots. It sends no
local or VK tags. Reruns reuse the JSONL indexes under `metadata/` unless
given `--refresh`. Inventory joins these fields offline. Each
`ym_releases` entry distinguishes the album in saved likes (`saved`) from
one in the track metadata (`listed`). A release year belongs to an edition.
Artist genres in `ym_artists` stay separate from release genres.

The generated `comparison.md` counts shared artist names, different
titles and possible repeats. It includes a stricter comparison and a
small sample of same-artist pairs for free-text notes. Legacy Cyrillic
decoding is a search suggestion. The snapshot keeps the imported tags.
One file copied between services can appear in several collections, so
these counts should not be used as preference weights. Keep notes outside
the generated files and refer to a specific Git revision when using pair numbers.

## Discovery batches

Use the numeric IDs of several Yandex artists as starting points. For example,
with a list of IDs already assigned to shell positional parameters:

```sh
.venv/bin/python tools/discover.py --batch 1 "$@"
.venv/bin/python tools/create_discovery_playlist.py --batch 1 --account ym-1
```

The first tool requests public similar-artist and track metadata. It excludes
known IDs, normalized names, common combined credits and previous batches.
It alternates between the first ten positions and later positions when possible,
prefers unused genre tags and selects up to one track per seed. The JSON and
Markdown under `review/discovery-01.*` contain the selections, not audio.
An absent name is a candidate for discovery. The listener may know it already.

The second tool previews the batch offline. Add `--apply` to sign in and create
a new private playlist. Only explicitly specified owner snapshots are allowed.
It checks the account fingerprint, track availability, privacy and final order.
It never changes likes or edits existing playlists. A matching playlist is
reported as already present. A failed operation may leave an empty playlist.
Device authorization stays in process memory.

## Audio similarity experiment

The [research review and evaluation design](docs/music-recommendation-research.md)
explain the difference between acoustic similarity, replay and discovery.
The optional experiment needs local files, NumPy and an FFmpeg executable.
It was tested on Python 3.14. Run the local importer first.

```sh
.venv/bin/python -m pip install -r requirements-audio.txt
.venv/bin/python tools/acoustic.py /path/to/music --workers 4
.venv/bin/python tools/audio_similarity.py
```

Only local files matching imported hashes are decoded. The cache in
`.staging/acoustic-v1.jsonl` holds aggregate descriptors only. Reruns
reuse it and retry skipped files. `acoustic.jsonl` contains one normalized
24-dimensional vector per analyzed file. Refit the entire index together.
Coordinates from different snapshots may have different axes. The report
`acoustic.md` compares the original space, PCA and random retrieval on
artist-disjoint folds and proposes a small listening test. No streaming
service credentials or external inference service are used.

For rough disk sizing, update the Yandex artist counters with
`tools/enrich_yandex.py --kind artists --refresh`, rebuild the inventory
and run `tools/capacity.py`. The output is `capacity.md`. Catalog counters
may include shared credits, duplicates and multiple editions.

## Optional downloads

To submit a local torrent to your own qBittorrent instance, use an SSH
account with key authentication and a verified host key. The remote host
needs Python 3 and a qBittorrent Web UI listening on a loopback HTTP port.
Store the Web UI username and password on separate lines in a protected
file on that host. Keep the file and torrent metadata outside Git.

~~~sh
python3 tools/upload_torrent.py --ssh-host media-box \
  --web-host media.example.org --web-port 8080 \
  --login-file /etc/media/web-login /path/to/recording.torrent
~~~

This sends the selected files over SSH and adds them to the remote queue.
qBittorrent may start downloading and sharing immediately. A successful
response confirms the request, not completion of the download. The upload
does not add anything to your music catalog.

## Storage

Keep the data in a separate private Git repository. The default destination
is `../mymusic-data`. Keep collection files limited to normalized metadata
and independently authored notes. Keep `.staging/`, credentials and media out of Git.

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
