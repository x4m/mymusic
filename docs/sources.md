# Sources and integration constraints

Checked 2026-12-12. These notes identify engineering constraints and issues to resolve; they do not establish legal permission for every planned use.

## Spotify: official documentation

- [Personal access tiers](https://developer.spotify.com/personal/documentation/web-api/concepts/access-tiers): new apps start on Personal; the app owner needs Premium. The current tier page says owner plus up to five other users. The December announcement says up to five users; use the actual dashboard as the operational limit.
- [December 2026 announcement](https://developer.spotify.com/personal/blog/2026-12-08-updates-to-spotify-for-developers): new terms apply to new developers at signup and existing developers from 2027-01-07.
- [Saved tracks](https://developer.spotify.com/personal/documentation/web-api/reference/get-users-saved-tracks), [February changes](https://developer.spotify.com/personal/documentation/web-api/references/changes/february-2026), and [December changes](https://developer.spotify.com/personal/documentation/web-api/references/changes/december-2026): saved-track reading, library writes, and catalog search exist; verify the current tier reference before implementation rather than copying old endpoints from tutorials.
- [Developer Policy](https://developer.spotify.com/personal/documentation/policy), III.9 and III.13–14: personal-data/own-playlist transfers have an exception; profiling/analysis and Spotify Content input to ML/AI are restricted.
- [Developer Terms](https://developer.spotify.com/personal/documentation/terms), IV.2–4: Spotify Content includes metadata and user data, not only audio. Persistent storage, redistribution, stream ripping, and AI inputs have restrictions. Temporary caching is not permission for an indefinite Git archive.

Implementation implication: keep a transfer adapter distinct from a taste-research pipeline. Do not promise that saving API data in a personal repository, or converting it into vectors, makes it eligible for permanent storage or ML. Establish the exact permitted path before importing Spotify-derived data into the canonical dataset. Independently authored notes and appropriately sourced metadata need their own provenance; relabeling API data is not a workaround.

## Yandex Music

- [Community client repository](https://github.com/MarshalX/yandex-music-api) and [documentation](https://ym.marshal.dev/) are primary sources for this unofficial library, not an official service API contract.
- [Likes/dislikes methods](https://ym.marshal.dev/yandex_music._client.likes/) document reading likes and adding/removing marks, including the side effect that adding a like removes a "do not recommend" mark.
- [Service terms](https://yandex.ru/legal/music_termsofuse/ru/), 2.7: personal use is limited to the service's technical capabilities; copying and other uses are restricted. A subscription alone does not establish permission to export unrestricted audio.

Implementation implication: run a small authorized access experiment before promising a reliable multi-account adapter. Tokens, API stability, retention, and permitted exports remain integration questions. The existence of a community method does not grant service permission.

## VK, local files, and original recordings

The VK importer reads a user-saved HTML file offline. Its scope is the audio rows present in the file. The website may render fewer rows than the service holds. Keep the original file outside Git. YouTube is deferred.

Local file indexing does not require catalog membership. Record known provenance separately from the ability to identify/play a file. Torrent distribution is a transport mechanism; permissions depend on the material and its license. Original recordings may still contain third-party compositions or performances, so recording something does not automatically grant every redistribution right.

The project can develop file indexing, personal annotations, and local playback without promising a universal acquisition tool.
